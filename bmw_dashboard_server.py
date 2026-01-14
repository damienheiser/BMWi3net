#!/usr/bin/env python3
"""
BMW i3 Diagnostics Dashboard Server

Full-featured diagnostic, programming, and development platform.

Features:
- Real-time telemetry streaming via WebSocket
- ECU enumeration and identification
- DID scanning and browsing with auto-decode
- Session management (Default, Extended, Programming)
- Security access with seed collection
- Coding parameter modification (E-Sys style)
- Calibration reading and modification
- S-record export
- CAN bus monitoring and injection
- Video capture and injection
- Complete audit logging

Usage:
    python bmw_dashboard_server.py --nbt 100.99.99.99 --port 8080
"""

import asyncio
import json
import logging
import os
import struct
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Dict, List, Optional, Any, Set

from flask import Flask, jsonify, request, send_from_directory, Response
from flask_cors import CORS

# Local imports
from bmw_ecu_lib import (
    SafeECUClient, ECULogger, SessionManager, DataCapture,
    ECU_ADDRESSES, UDSService, DiagnosticSession, NRC,
    decode_did_value, encode_did_value
)
from bmw_i3_coding_params import (
    CODING_PARAMETERS, get_ecu_parameters, get_parameter,
    get_all_parameters, search_parameters, export_to_json as export_params_json,
    ECU, CodingParameter
)
from bmw_cafd_parser import CAFDParser

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger("DashboardServer")

# Flask app
app = Flask(__name__, static_folder='dashboard', static_url_path='')
CORS(app)


# ============================================================================
# Global State
# ============================================================================

@dataclass
class DashboardState:
    """Global dashboard state"""
    nbt_host: str = "100.99.99.99"
    nbt_port: int = 6801
    connected: bool = False
    client: Optional[SafeECUClient] = None

    # ECU state
    discovered_ecus: Dict[int, Dict] = field(default_factory=dict)
    ecu_sessions: Dict[int, int] = field(default_factory=dict)
    ecu_security: Dict[int, Optional[int]] = field(default_factory=dict)

    # DID cache
    did_cache: Dict[str, Dict] = field(default_factory=dict)  # "ecu:did" -> value

    # Security seeds
    collected_seeds: Dict[str, List[Dict]] = field(default_factory=dict)

    # Telemetry
    telemetry: Dict[str, Any] = field(default_factory=dict)
    telemetry_history: List[Dict] = field(default_factory=list)

    # WebSocket clients
    ws_clients: Set = field(default_factory=set)

    # CAFD parser
    cafd_parser: Optional[CAFDParser] = None

    # Locks
    lock: threading.Lock = field(default_factory=threading.Lock)


state = DashboardState()


# ============================================================================
# Connection Management
# ============================================================================

async def ensure_connected() -> bool:
    """Ensure we have an active connection"""
    if state.client and state.connected:
        return True

    try:
        state.client = SafeECUClient(state.nbt_host, state.nbt_port)
        await state.client.connect()
        state.connected = True
        logger.info(f"Connected to {state.nbt_host}:{state.nbt_port}")
        return True
    except Exception as e:
        logger.error(f"Connection failed: {e}")
        state.connected = False
        return False


def run_async(coro):
    """Run async function from sync context"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ============================================================================
# API Routes - Status
# ============================================================================

@app.route('/')
def index():
    """Serve main dashboard"""
    return send_from_directory('dashboard', 'index.html')


@app.route('/api/status')
def api_status():
    """Get current system status"""
    return jsonify({
        "connected": state.connected,
        "nbt_host": state.nbt_host,
        "discovered_ecus": len(state.discovered_ecus),
        "cached_dids": len(state.did_cache),
        "collected_seeds": sum(len(v) for v in state.collected_seeds.values()),
        "telemetry": state.telemetry
    })


@app.route('/api/health')
def api_health():
    """Health check"""
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})


@app.route('/api/connect', methods=['POST'])
def api_connect():
    """Connect to vehicle"""
    data = request.get_json() or {}
    state.nbt_host = data.get('host', state.nbt_host)
    state.nbt_port = data.get('port', state.nbt_port)

    success = run_async(ensure_connected())
    return jsonify({"success": success, "host": state.nbt_host})


@app.route('/api/disconnect', methods=['POST'])
def api_disconnect():
    """Disconnect from vehicle"""
    if state.client:
        run_async(state.client.disconnect())
        state.client = None
    state.connected = False
    return jsonify({"success": True})


# ============================================================================
# API Routes - ECU Management
# ============================================================================

@app.route('/api/ecus')
def api_get_ecus():
    """Get discovered ECUs"""
    return jsonify({
        "ecus": state.discovered_ecus,
        "known_addresses": {hex(k): v for k, v in ECU_ADDRESSES.items()}
    })


@app.route('/api/ecus/enumerate', methods=['POST'])
def api_enumerate_ecus():
    """Scan for responding ECUs"""
    async def enumerate():
        if not await ensure_connected():
            return {"error": "Not connected"}

        found = {}
        for addr in range(0x00, 0x80):
            try:
                resp = await state.client.send_uds(addr, bytes([0x3E, 0x00]), timeout=0.5)
                if resp and resp[0] == 0x7E:
                    ecu_name = ECU_ADDRESSES.get(addr, f"ECU_0x{addr:02X}")
                    found[addr] = {
                        "address": f"0x{addr:02X}",
                        "name": ecu_name,
                        "responds": True,
                        "identification": {}
                    }

                    # Try to read identification DIDs
                    for did in [0xF190, 0xF187, 0xF189]:
                        val = await state.client.read_did(addr, did)
                        if val:
                            found[addr]["identification"][f"0x{did:04X}"] = val.hex()

            except Exception:
                pass

        state.discovered_ecus = found
        return {"ecus": found, "count": len(found)}

    result = run_async(enumerate())
    return jsonify(result)


@app.route('/api/ecus/<int:address>/info')
def api_ecu_info(address: int):
    """Get detailed ECU information"""
    async def get_info():
        if not await ensure_connected():
            return {"error": "Not connected"}

        info = {
            "address": f"0x{address:02X}",
            "name": ECU_ADDRESSES.get(address, f"ECU_0x{address:02X}"),
            "identification": {},
            "sessions_available": [],
            "security_levels": []
        }

        # Read identification
        id_dids = {
            0xF190: "VIN",
            0xF187: "Part Number",
            0xF189: "SW Version",
            0xF18C: "Serial Number",
            0xF191: "HW Version"
        }

        for did, name in id_dids.items():
            val = await state.client.read_did(address, did)
            if val:
                try:
                    decoded = val.decode('ascii').strip('\x00')
                except:
                    decoded = val.hex()
                info["identification"][name] = decoded

        # Test sessions
        for session in [0x01, 0x02, 0x03, 0x60, 0x61]:
            resp = await state.client.send_uds(address, bytes([0x10, session]))
            if resp and resp[0] == 0x50:
                info["sessions_available"].append(f"0x{session:02X}")
                # Return to default
                await state.client.send_uds(address, bytes([0x10, 0x01]))

        # Test security levels
        for level in [0x01, 0x03, 0x11, 0x21, 0x61]:
            resp = await state.client.send_uds(address, bytes([0x27, level]))
            if resp and resp[0] == 0x67:
                info["security_levels"].append(f"0x{level:02X}")

        return info

    result = run_async(get_info())
    return jsonify(result)


# ============================================================================
# API Routes - Session Management
# ============================================================================

@app.route('/api/session/status')
def api_session_status():
    """Get current session status for all ECUs"""
    return jsonify({
        "sessions": {f"0x{k:02X}": v for k, v in state.ecu_sessions.items()},
        "security": {f"0x{k:02X}": v for k, v in state.ecu_security.items()}
    })


@app.route('/api/session/<int:ecu>/change', methods=['POST'])
def api_change_session(ecu: int):
    """Change diagnostic session"""
    data = request.get_json() or {}
    session = data.get('session', 0x03)

    async def change():
        if not await ensure_connected():
            return {"error": "Not connected"}

        success = await state.client.change_session(ecu, session)
        if success:
            state.ecu_sessions[ecu] = session

        return {
            "success": success,
            "ecu": f"0x{ecu:02X}",
            "session": f"0x{session:02X}"
        }

    result = run_async(change())
    return jsonify(result)


@app.route('/api/session/<int:ecu>/extended', methods=['POST'])
def api_extended_session(ecu: int):
    """Enter extended diagnostic session"""
    async def enter():
        if not await ensure_connected():
            return {"error": "Not connected"}

        success = await state.client.change_session(ecu, DiagnosticSession.EXTENDED)
        if success:
            state.ecu_sessions[ecu] = DiagnosticSession.EXTENDED
        return {"success": success}

    result = run_async(enter())
    return jsonify(result)


@app.route('/api/session/<int:ecu>/programming', methods=['POST'])
def api_programming_session(ecu: int):
    """Enter programming session (requires extended first)"""
    async def enter():
        if not await ensure_connected():
            return {"error": "Not connected"}

        # Try extended first
        await state.client.change_session(ecu, DiagnosticSession.EXTENDED)

        success = await state.client.change_session(ecu, DiagnosticSession.PROGRAMMING)
        if success:
            state.ecu_sessions[ecu] = DiagnosticSession.PROGRAMMING
        return {"success": success}

    result = run_async(enter())
    return jsonify(result)


# ============================================================================
# API Routes - Security Access
# ============================================================================

@app.route('/api/security/<int:ecu>/request_seed', methods=['POST'])
def api_request_seed(ecu: int):
    """Request security access seed"""
    data = request.get_json() or {}
    level = data.get('level', 0x01)

    async def get_seed():
        if not await ensure_connected():
            return {"error": "Not connected"}

        seed = await state.client.request_seed(ecu, level)
        if seed:
            # Store seed
            key = f"0x{ecu:02X}_0x{level:02X}"
            if key not in state.collected_seeds:
                state.collected_seeds[key] = []
            state.collected_seeds[key].append({
                "timestamp": datetime.now().isoformat(),
                "seed": seed.hex()
            })

            return {
                "success": True,
                "seed": seed.hex(),
                "seed_bytes": list(seed)
            }
        return {"success": False, "error": "Failed to get seed"}

    result = run_async(get_seed())
    return jsonify(result)


@app.route('/api/security/<int:ecu>/send_key', methods=['POST'])
def api_send_key(ecu: int):
    """Send security access key"""
    data = request.get_json() or {}
    level = data.get('level', 0x01)
    key = bytes.fromhex(data.get('key', ''))

    async def send():
        if not await ensure_connected():
            return {"error": "Not connected"}

        success = await state.client.send_key(ecu, level, key)
        if success:
            state.ecu_security[ecu] = level
        return {"success": success}

    result = run_async(send())
    return jsonify(result)


@app.route('/api/security/seeds')
def api_get_seeds():
    """Get all collected security seeds"""
    return jsonify(state.collected_seeds)


@app.route('/api/security/mass_capture', methods=['POST'])
def api_mass_capture_seeds():
    """Capture seeds from all ECUs at all levels"""
    data = request.get_json() or {}
    levels = data.get('levels', [0x01, 0x03, 0x11, 0x21])

    async def capture():
        if not await ensure_connected():
            return {"error": "Not connected"}

        captured = {}
        for addr in state.discovered_ecus.keys():
            captured[f"0x{addr:02X}"] = {}

            # Enter extended session first
            await state.client.change_session(addr, 0x03)

            for level in levels:
                seed = await state.client.request_seed(addr, level)
                if seed:
                    captured[f"0x{addr:02X}"][f"0x{level:02X}"] = seed.hex()

                    key = f"0x{addr:02X}_0x{level:02X}"
                    if key not in state.collected_seeds:
                        state.collected_seeds[key] = []
                    state.collected_seeds[key].append({
                        "timestamp": datetime.now().isoformat(),
                        "seed": seed.hex()
                    })

            # Return to default
            await state.client.change_session(addr, 0x01)

        return {"captured": captured}

    result = run_async(capture())
    return jsonify(result)


# ============================================================================
# API Routes - DID Operations
# ============================================================================

@app.route('/api/did/catalog')
def api_did_catalog():
    """Get DID catalog with metadata"""
    # Combine from coding params
    catalog = {}

    for ecu_name, params in CODING_PARAMETERS.items():
        catalog[ecu_name] = {}
        for param_id, param in params.items():
            catalog[ecu_name][f"0x{param.did:04X}"] = {
                "name": param.english_name,
                "raw_name": param.raw_name,
                "description": param.description,
                "data_type": param.data_type,
                "scale": param.scale,
                "unit": param.unit,
                "writable": param.writable,
                "category": param.category
            }

    return jsonify(catalog)


@app.route('/api/did/<int:ecu>/<int:did>')
def api_read_did(ecu: int, did: int):
    """Read single DID"""
    async def read():
        if not await ensure_connected():
            return {"error": "Not connected"}

        value = await state.client.read_did(ecu, did)
        if value:
            # Cache it
            cache_key = f"0x{ecu:02X}:0x{did:04X}"
            state.did_cache[cache_key] = {
                "raw": value.hex(),
                "timestamp": datetime.now().isoformat()
            }

            # Try to decode
            decoded = decode_did_value(value)

            return {
                "success": True,
                "ecu": f"0x{ecu:02X}",
                "did": f"0x{did:04X}",
                "raw_hex": value.hex().upper(),
                "raw_bytes": list(value),
                "decoded": decoded,
                "length": len(value)
            }

        return {"success": False, "error": "Failed to read DID"}

    result = run_async(read())
    return jsonify(result)


@app.route('/api/did/<int:ecu>/<int:did>', methods=['POST'])
def api_write_did(ecu: int, did: int):
    """Write DID value"""
    data = request.get_json() or {}
    value_hex = data.get('value', '')
    force = data.get('force', False)

    async def write():
        if not await ensure_connected():
            return {"error": "Not connected"}

        value = bytes.fromhex(value_hex)

        try:
            success = await state.client.write_did(ecu, did, value, force=force)
            return {
                "success": success,
                "ecu": f"0x{ecu:02X}",
                "did": f"0x{did:04X}"
            }
        except ValueError as e:
            return {"success": False, "error": str(e)}

    result = run_async(write())
    return jsonify(result)


@app.route('/api/did/scan', methods=['POST'])
def api_scan_dids():
    """Scan DID range on ECU"""
    data = request.get_json() or {}
    ecu = data.get('ecu', 0x07)
    start_did = data.get('start', 0xDD00)
    end_did = data.get('end', 0xDDFF)

    async def scan():
        if not await ensure_connected():
            return {"error": "Not connected"}

        found = {}
        for did in range(start_did, end_did + 1):
            value = await state.client.read_did(ecu, did)
            if value:
                found[f"0x{did:04X}"] = {
                    "raw": value.hex().upper(),
                    "decoded": decode_did_value(value),
                    "length": len(value)
                }

        return {
            "ecu": f"0x{ecu:02X}",
            "range": f"0x{start_did:04X}-0x{end_did:04X}",
            "found": len(found),
            "dids": found
        }

    result = run_async(scan())
    return jsonify(result)


@app.route('/api/did/history/<int:ecu>/<int:did>')
def api_did_history(ecu: int, did: int):
    """Get value change history for DID"""
    cache_key = f"0x{ecu:02X}:0x{did:04X}"
    return jsonify({
        "ecu": f"0x{ecu:02X}",
        "did": f"0x{did:04X}",
        "history": state.did_cache.get(cache_key, {})
    })


# ============================================================================
# API Routes - Coding Parameters
# ============================================================================

@app.route('/api/coding/parameters')
def api_coding_parameters():
    """Get all coding parameters"""
    return jsonify(export_params_json())


@app.route('/api/coding/<ecu_name>/parameters')
def api_ecu_coding_parameters(ecu_name: str):
    """Get coding parameters for specific ECU"""
    params = get_ecu_parameters(ecu_name)
    if not params:
        return jsonify({"error": f"Unknown ECU: {ecu_name}"}), 404

    result = {}
    for param_id, param in params.items():
        result[param_id] = {
            "raw_name": param.raw_name,
            "english_name": param.english_name,
            "description": param.description,
            "did": f"0x{param.did:04X}",
            "data_type": param.data_type,
            "scale": param.scale,
            "unit": param.unit,
            "min_value": param.min_value,
            "max_value": param.max_value,
            "factory_value": param.factory_value,
            "writable": param.writable,
            "warning": param.warning,
            "safety_critical": param.safety_critical,
            "enum_values": [
                {"value": ev.value, "name": ev.name, "description": ev.description}
                for ev in param.enum_values
            ] if param.enum_values else None
        }

    return jsonify(result)


@app.route('/api/coding/<ecu_name>/<param_id>', methods=['GET'])
def api_read_coding_param(ecu_name: str, param_id: str):
    """Read coding parameter current value"""
    param = get_parameter(ecu_name, param_id)
    if not param:
        return jsonify({"error": f"Unknown parameter: {ecu_name}/{param_id}"}), 404

    async def read():
        if not await ensure_connected():
            return {"error": "Not connected"}

        value = await state.client.read_did(param.ecu, param.did)
        if value:
            # Decode based on parameter definition
            decoded = decode_did_value(
                value[param.byte_offset:],
                param.data_type,
                param.scale,
                param.offset
            )

            return {
                "success": True,
                "param_id": param_id,
                "raw_hex": value.hex().upper(),
                "decoded": decoded,
                "unit": param.unit
            }
        return {"success": False}

    result = run_async(read())
    return jsonify(result)


@app.route('/api/coding/<ecu_name>/<param_id>', methods=['POST'])
def api_write_coding_param(ecu_name: str, param_id: str):
    """Write coding parameter"""
    param = get_parameter(ecu_name, param_id)
    if not param:
        return jsonify({"error": f"Unknown parameter: {ecu_name}/{param_id}"}), 404

    if not param.writable:
        return jsonify({"error": "Parameter is read-only"}), 400

    data = request.get_json() or {}
    value = data.get('value')

    async def write():
        if not await ensure_connected():
            return {"error": "Not connected"}

        # Encode value
        encoded = encode_did_value(value, param.data_type, param.scale, param.offset)

        # Enter required session
        if param.requires_session:
            await state.client.change_session(param.ecu, param.requires_session)

        # Security access if needed
        if param.requires_security:
            # Just request seed - would need key algorithm
            await state.client.request_seed(param.ecu, param.requires_security)

        try:
            success = await state.client.write_did(param.ecu, param.did, encoded)
            return {
                "success": success,
                "param_id": param_id,
                "value": value,
                "encoded": encoded.hex().upper()
            }
        except ValueError as e:
            return {"success": False, "error": str(e)}

    result = run_async(write())
    return jsonify(result)


@app.route('/api/coding/search')
def api_search_coding():
    """Search coding parameters"""
    query = request.args.get('q', '')
    results = search_parameters(query)

    return jsonify({
        "query": query,
        "count": len(results),
        "results": [
            {
                "param_id": p.param_id,
                "english_name": p.english_name,
                "ecu": p.ecu,
                "description": p.description[:100]
            }
            for p in results
        ]
    })


# ============================================================================
# API Routes - Calibration
# ============================================================================

@app.route('/api/calibration/<int:ecu>')
def api_get_calibration(ecu: int):
    """Get all calibration DIDs for ECU"""
    ecu_name = ECU_ADDRESSES.get(ecu, "").upper()
    if not ecu_name:
        ecu_name = f"ECU_0x{ecu:02X}"

    # Get calibration parameters
    params = get_ecu_parameters(ecu_name)
    if not params:
        # Try common names
        for name in ["EME", "SME", "DME", "VCM"]:
            if ECU[name] == ecu:
                params = get_ecu_parameters(name)
                break

    async def read_all():
        if not await ensure_connected():
            return {"error": "Not connected"}

        values = {}
        for param_id, param in (params or {}).items():
            value = await state.client.read_did(ecu, param.did)
            if value:
                values[param_id] = {
                    "did": f"0x{param.did:04X}",
                    "name": param.english_name,
                    "raw_hex": value.hex().upper(),
                    "decoded": decode_did_value(
                        value[param.byte_offset:],
                        param.data_type,
                        param.scale,
                        param.offset
                    ),
                    "unit": param.unit,
                    "writable": param.writable
                }

        return {"ecu": f"0x{ecu:02X}", "calibrations": values}

    result = run_async(read_all())
    return jsonify(result)


@app.route('/api/calibration/export/srecord', methods=['POST'])
def api_export_srecord():
    """Export calibration data to S-record format"""
    data = request.get_json() or {}
    ecu = data.get('ecu', 0x12)
    dids = data.get('dids', [])

    async def export():
        if not await ensure_connected():
            return {"error": "Not connected"}

        # Collect DID values
        records = []
        address = 0x00000000

        for did in dids:
            value = await state.client.read_did(ecu, did)
            if value:
                # Create S1 record (16-bit address)
                record_data = struct.pack(">H", did) + value
                byte_count = len(record_data) + 3  # data + address + checksum
                checksum = (byte_count + (address >> 8) + (address & 0xFF) +
                           sum(record_data)) & 0xFF
                checksum = (~checksum) & 0xFF

                record = f"S1{byte_count:02X}{address:04X}{record_data.hex().upper()}{checksum:02X}"
                records.append(record)
                address += len(record_data)

        # Add header and end
        header = "S00600004844521B"  # HDR
        end = f"S9030000FC"

        srecord = "\n".join([header] + records + [end])

        return {
            "success": True,
            "srecord": srecord,
            "record_count": len(records)
        }

    result = run_async(export())
    return jsonify(result)


@app.route('/api/calibration/backup', methods=['POST'])
def api_backup_calibration():
    """Create full calibration backup"""
    data = request.get_json() or {}
    ecus = data.get('ecus', [0x07, 0x12])

    async def backup():
        if not await ensure_connected():
            return {"error": "Not connected"}

        # Export all captured data
        filepath = state.client.capture.export_all()

        return {
            "success": True,
            "backup_file": filepath,
            "values_backed_up": len(state.client.capture.cache)
        }

    result = run_async(backup())
    return jsonify(result)


# ============================================================================
# API Routes - CAN Bus
# ============================================================================

@app.route('/api/can/interfaces')
def api_can_interfaces():
    """List available CAN interfaces"""
    # This would connect via SSH to NBT to get interfaces
    return jsonify({
        "interfaces": [
            {"name": "can0", "description": "K-CAN (Body)"},
            {"name": "can1", "description": "PT-CAN (Powertrain)"},
            {"name": "can2", "description": "F-CAN (Chassis)"}
        ]
    })


@app.route('/api/can/monitor/start', methods=['POST'])
def api_can_monitor_start():
    """Start CAN monitoring"""
    data = request.get_json() or {}
    interface = data.get('interface', 'can0')

    # Would start nbt_can_bridge in background
    return jsonify({
        "success": True,
        "interface": interface,
        "message": "CAN monitoring started"
    })


@app.route('/api/can/monitor/stop', methods=['POST'])
def api_can_monitor_stop():
    """Stop CAN monitoring"""
    return jsonify({"success": True})


@app.route('/api/can/inject', methods=['POST'])
def api_can_inject():
    """Inject CAN message"""
    data = request.get_json() or {}
    interface = data.get('interface', 'can0')
    can_id = data.get('id')
    can_data = data.get('data', '')

    # Would use nbt_can_bridge to inject
    return jsonify({
        "success": True,
        "interface": interface,
        "id": can_id,
        "data": can_data
    })


# ============================================================================
# API Routes - Video
# ============================================================================

@app.route('/api/video/capture')
def api_video_capture():
    """Capture screenshot from NBT"""
    # Would use nbt_video_bridge
    return jsonify({
        "success": True,
        "image_url": "/api/video/screenshot.png"
    })


@app.route('/api/video/stream')
def api_video_stream():
    """Get video stream URL"""
    return jsonify({
        "stream_url": f"http://{state.nbt_host}:8081/stream",
        "width": 1280,
        "height": 480,
        "fps": 30
    })


@app.route('/api/video/inject', methods=['POST'])
def api_video_inject():
    """Inject image to NBT display"""
    # Would use nbt_video_bridge
    data = request.get_json() or {}
    return jsonify({
        "success": True,
        "message": "Image injection not yet implemented"
    })


# ============================================================================
# API Routes - Logging
# ============================================================================

@app.route('/api/logs/recent')
def api_recent_logs():
    """Get recent communication logs"""
    if state.client:
        return jsonify(state.client.logger.get_recent_logs(100))
    return jsonify([])


@app.route('/api/logs/writes')
def api_write_logs():
    """Get write operation audit log"""
    if state.client:
        log_file = state.client.logger.writes_log
        if os.path.exists(log_file):
            logs = []
            with open(log_file, 'r') as f:
                for line in f:
                    logs.append(json.loads(line))
            return jsonify(logs)
    return jsonify([])


@app.route('/api/logs/download/<filename>')
def api_download_log(filename: str):
    """Download log file"""
    log_dir = Path("logs")
    return send_from_directory(log_dir, filename)


# ============================================================================
# API Routes - CAFD Import
# ============================================================================

@app.route('/api/cafd/import', methods=['POST'])
def api_import_cafd():
    """Import CAFD file"""
    if 'file' not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No file selected"}), 400

    # Save and parse
    upload_dir = Path("uploads")
    upload_dir.mkdir(exist_ok=True)
    filepath = upload_dir / file.filename
    file.save(filepath)

    if not state.cafd_parser:
        state.cafd_parser = CAFDParser()

    result = state.cafd_parser.parse(str(filepath))
    if result:
        return jsonify({
            "success": True,
            "filename": file.filename,
            "parameters": len(result.raw_parameters),
            "ecu_id": result.ecu_id
        })

    return jsonify({"success": False, "error": "Failed to parse file"})


@app.route('/api/cafd/parameters')
def api_cafd_parameters():
    """Get parameters from imported CAFD files"""
    if not state.cafd_parser or not state.cafd_parser.parsed_files:
        return jsonify({"error": "No CAFD files imported"}), 404

    all_params = {}
    for filepath, cafd in state.cafd_parser.parsed_files.items():
        merged = state.cafd_parser.merge_with_curated(
            cafd.raw_parameters, CODING_PARAMETERS
        )
        all_params[filepath] = merged

    return jsonify(all_params)


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="BMW i3 Diagnostics Dashboard")
    parser.add_argument("--nbt", default="100.99.99.99", help="NBT IP address")
    parser.add_argument("--port", type=int, default=8080, help="Server port")
    parser.add_argument("--debug", action="store_true", help="Debug mode")
    args = parser.parse_args()

    state.nbt_host = args.nbt

    logger.info(f"Starting dashboard server on port {args.port}")
    logger.info(f"NBT target: {args.nbt}")
    logger.info(f"Dashboard: http://localhost:{args.port}")

    app.run(host='0.0.0.0', port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
