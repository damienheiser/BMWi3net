#!/usr/bin/env python3
"""
BMW ECU Communication Library
Standard library for all BMW ECU diagnostic tools.

Features:
- Centralized logging of all TX/RX communications
- Read-before-write protection (refuses writes without prior reads)
- Automatic data capture and backup before modifications
- Session management with TesterPresent keepalive
- Security access state tracking

Usage:
    from bmw_ecu_lib import SafeECUClient, ECULogger, SessionManager

    async with SafeECUClient("100.99.99.99") as client:
        # Read first (required before any write)
        value = await client.read_did(0x07, 0xDD80)

        # Now write is allowed
        await client.write_did(0x07, 0xDD80, new_value)
"""

import asyncio
import json
import logging
import os
import socket
import struct
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import IntEnum
from pathlib import Path
from typing import Optional, Dict, List, Any, Callable, Set, Tuple
from contextlib import asynccontextmanager
import threading


# ============================================================================
# Constants and Enums
# ============================================================================

class HSFZMessageType(IntEnum):
    """HSFZ protocol message types"""
    DIAG_DATA = 0x01
    ACK = 0x02
    ALIVE_CHECK = 0x12
    ALIVE_RESP = 0x13
    CHANNEL_NAK = 0x41
    CHANNEL_CLOSED = 0x42
    CHANNEL_OK = 0x43
    NACK = 0xFF


class UDSService(IntEnum):
    """UDS service identifiers"""
    DIAGNOSTIC_SESSION = 0x10
    ECU_RESET = 0x11
    READ_DATA_BY_ID = 0x22
    READ_MEMORY = 0x23
    SECURITY_ACCESS = 0x27
    COMMUNICATION_CONTROL = 0x28
    WRITE_DATA_BY_ID = 0x2E
    IO_CONTROL = 0x2F
    ROUTINE_CONTROL = 0x31
    REQUEST_DOWNLOAD = 0x34
    REQUEST_UPLOAD = 0x35
    TRANSFER_DATA = 0x36
    TRANSFER_EXIT = 0x37
    TESTER_PRESENT = 0x3E


class DiagnosticSession(IntEnum):
    """UDS diagnostic session types"""
    DEFAULT = 0x01
    PROGRAMMING = 0x02
    EXTENDED = 0x03
    SAFETY_SYSTEM = 0x04
    BMW_DEVELOPMENT = 0x60
    BMW_EOL = 0x61


class NRC(IntEnum):
    """Negative Response Codes"""
    GENERAL_REJECT = 0x10
    SERVICE_NOT_SUPPORTED = 0x11
    SUBFUNCTION_NOT_SUPPORTED = 0x12
    INCORRECT_MESSAGE_LENGTH = 0x13
    RESPONSE_TOO_LONG = 0x14
    BUSY_REPEAT_REQUEST = 0x21
    CONDITIONS_NOT_CORRECT = 0x22
    REQUEST_SEQUENCE_ERROR = 0x24
    REQUEST_OUT_OF_RANGE = 0x31
    SECURITY_ACCESS_DENIED = 0x33
    INVALID_KEY = 0x35
    EXCEEDED_ATTEMPTS = 0x36
    TIME_DELAY_NOT_EXPIRED = 0x37
    UPLOAD_DOWNLOAD_NOT_ACCEPTED = 0x70
    TRANSFER_SUSPENDED = 0x71
    PROGRAMMING_FAILURE = 0x72
    WRONG_BLOCK_SEQUENCE = 0x73
    RESPONSE_PENDING = 0x78
    SERVICE_NOT_SUPPORTED_IN_SESSION = 0x7F


# BMW i3 ECU Addresses
ECU_ADDRESSES = {
    0x00: "BDC",      # Body Domain Controller
    0x01: "CAS",      # Car Access System
    0x03: "DSC",      # Dynamic Stability Control
    0x06: "ACSM",     # Airbag Control Module
    0x07: "SME",      # Battery Management (Speicher Management Elektronik)
    0x08: "VCM",      # Vehicle Control Module (REX control logic)
    0x0A: "EKP",      # Electric Fuel Pump (Elektrische Kraftstoffpumpe) - REX
    0x10: "ZGW",      # Central Gateway
    0x11: "DME",      # Digital Motor Electronics (REX Engine ECU)
    0x12: "EME",      # Electric Motor Electronics (Elektrische Maschine Elektronik)
    0x13: "IHKA",     # Climate Control (Integrierte Heizung Klima Automatik)
    0x14: "REMS",     # REX Motor Steuerung (Range Extender Motor Control)
    0x15: "REX_GEN",  # REX Generator Controller
    0x1A: "OBC",      # On-Board Charger (AC Charging)
    0x1B: "DCDC",     # DC-DC Converter (12V supply)
    0x1C: "HVPM",     # High Voltage Power Module
    0x28: "KOMBI",    # Instrument Cluster (Kombiinstrument)
    0x29: "DSC2",     # DSC Secondary
    0x2A: "FRM",      # Footwell Module
    0x32: "EPS",      # Electric Power Steering
    0x3B: "IHKA2",    # Climate Control Secondary
    0x40: "NBT",      # Head Unit (Navigation Business Terminal)
    0x42: "EGS",      # Electronic Gear Selector
    0x56: "BDC2",     # BDC Secondary
    0x5A: "LHM",      # Lenkrad Heating Module (Steering Wheel)
    0x60: "ICM",      # Integrated Chassis Management
    0x63: "NBT2",     # NBT Secondary / Telematics
    0x70: "SZL",      # Steering Column Switch Center
    0x72: "PDC",      # Park Distance Control
}


# ============================================================================
# Logging System
# ============================================================================

@dataclass
class LogEntry:
    """Single log entry for ECU communication"""
    timestamp: str
    direction: str  # "TX" or "RX"
    ecu_address: int
    ecu_name: str
    service: int
    service_name: str
    raw_hex: str
    decoded: Optional[Dict] = None
    response_time_ms: Optional[float] = None
    error: Optional[str] = None


class ECULogger:
    """
    Centralized logging for all ECU communications.

    Logs all TX/RX with timestamps, ECU info, and decoded data.
    Maintains separate logs for all traffic and write operations.
    """

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Create subdirectories
        (self.log_dir / "ecu_comms").mkdir(exist_ok=True)
        (self.log_dir / "writes").mkdir(exist_ok=True)
        (self.log_dir / "backups").mkdir(exist_ok=True)

        # Initialize log files
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.comms_log = self.log_dir / "ecu_comms" / f"session_{self.session_id}.jsonl"
        self.writes_log = self.log_dir / "writes" / f"writes_{self.session_id}.jsonl"

        # In-memory buffer for WebSocket broadcast
        self.log_buffer: List[LogEntry] = []
        self.buffer_lock = threading.Lock()
        self.max_buffer_size = 1000

        # Callbacks for real-time log streaming
        self.log_callbacks: List[Callable[[LogEntry], None]] = []

        # Setup Python logging
        self._setup_python_logging()

    def _setup_python_logging(self):
        """Configure Python logging module"""
        self.logger = logging.getLogger("ECULib")
        self.logger.setLevel(logging.DEBUG)

        # Console handler
        console = logging.StreamHandler()
        console.setLevel(logging.INFO)
        console.setFormatter(logging.Formatter(
            '%(asctime)s [%(levelname)s] %(message)s'
        ))
        self.logger.addHandler(console)

        # File handler for detailed logs
        file_handler = logging.FileHandler(
            self.log_dir / f"eculib_{self.session_id}.log"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
        ))
        self.logger.addHandler(file_handler)

    def _get_service_name(self, service: int) -> str:
        """Get human-readable service name"""
        try:
            return UDSService(service).name
        except ValueError:
            if service >= 0x40:
                # Positive response
                try:
                    return f"{UDSService(service - 0x40).name}_RESPONSE"
                except ValueError:
                    pass
            return f"UNKNOWN_0x{service:02X}"

    def log_tx(self, ecu_address: int, data: bytes, decoded: Optional[Dict] = None):
        """Log transmitted data"""
        entry = LogEntry(
            timestamp=datetime.now().isoformat(),
            direction="TX",
            ecu_address=ecu_address,
            ecu_name=ECU_ADDRESSES.get(ecu_address, f"ECU_0x{ecu_address:02X}"),
            service=data[0] if data else 0,
            service_name=self._get_service_name(data[0]) if data else "EMPTY",
            raw_hex=data.hex().upper() if data else "",
            decoded=decoded
        )
        self._write_entry(entry)
        return entry

    def log_rx(self, ecu_address: int, data: bytes, response_time_ms: float,
               decoded: Optional[Dict] = None, error: Optional[str] = None):
        """Log received data"""
        entry = LogEntry(
            timestamp=datetime.now().isoformat(),
            direction="RX",
            ecu_address=ecu_address,
            ecu_name=ECU_ADDRESSES.get(ecu_address, f"ECU_0x{ecu_address:02X}"),
            service=data[0] if data else 0,
            service_name=self._get_service_name(data[0]) if data else "EMPTY",
            raw_hex=data.hex().upper() if data else "",
            decoded=decoded,
            response_time_ms=response_time_ms,
            error=error
        )
        self._write_entry(entry)
        return entry

    def log_write_operation(self, ecu_address: int, did: int,
                           old_value: bytes, new_value: bytes,
                           success: bool, error: Optional[str] = None):
        """Log write operations to separate audit log"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "ecu_address": ecu_address,
            "ecu_name": ECU_ADDRESSES.get(ecu_address, f"ECU_0x{ecu_address:02X}"),
            "did": f"0x{did:04X}",
            "old_value": old_value.hex().upper() if old_value else None,
            "new_value": new_value.hex().upper() if new_value else None,
            "success": success,
            "error": error
        }

        with open(self.writes_log, "a") as f:
            f.write(json.dumps(entry) + "\n")

        self.logger.info(
            f"WRITE {'OK' if success else 'FAIL'}: "
            f"{entry['ecu_name']} DID {entry['did']} "
            f"{entry['old_value']} -> {entry['new_value']}"
        )

    def _write_entry(self, entry: LogEntry):
        """Write entry to log file and buffer"""
        # Write to file
        with open(self.comms_log, "a") as f:
            f.write(json.dumps(asdict(entry)) + "\n")

        # Add to buffer
        with self.buffer_lock:
            self.log_buffer.append(entry)
            if len(self.log_buffer) > self.max_buffer_size:
                self.log_buffer = self.log_buffer[-self.max_buffer_size:]

        # Notify callbacks
        for callback in self.log_callbacks:
            try:
                callback(entry)
            except Exception as e:
                self.logger.error(f"Log callback error: {e}")

        # Also log to Python logger
        msg = f"{entry.direction} [{entry.ecu_name}]: {entry.raw_hex}"
        if entry.direction == "TX":
            self.logger.debug(msg)
        else:
            self.logger.debug(f"{msg} ({entry.response_time_ms:.1f}ms)")

    def add_callback(self, callback: Callable[[LogEntry], None]):
        """Add callback for real-time log streaming"""
        self.log_callbacks.append(callback)

    def remove_callback(self, callback: Callable[[LogEntry], None]):
        """Remove log callback"""
        if callback in self.log_callbacks:
            self.log_callbacks.remove(callback)

    def get_recent_logs(self, count: int = 100) -> List[Dict]:
        """Get recent log entries"""
        with self.buffer_lock:
            return [asdict(e) for e in self.log_buffer[-count:]]


# ============================================================================
# Data Capture and Backup
# ============================================================================

@dataclass
class CapturedValue:
    """Captured DID value with metadata"""
    ecu_address: int
    did: int
    value: bytes
    timestamp: str
    session: int
    security_level: Optional[int] = None


class DataCapture:
    """
    Automatic data capture and backup before modifications.

    Maintains a cache of all read values and creates backups
    before any write operations.
    """

    def __init__(self, backup_dir: str = "logs/backups"):
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

        # Cache: (ecu_address, did) -> CapturedValue
        self.cache: Dict[Tuple[int, int], CapturedValue] = {}
        self.cache_lock = threading.Lock()

        # Session backup file
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")

    def capture(self, ecu_address: int, did: int, value: bytes,
                session: int = DiagnosticSession.DEFAULT,
                security_level: Optional[int] = None):
        """Capture a read value"""
        captured = CapturedValue(
            ecu_address=ecu_address,
            did=did,
            value=value,
            timestamp=datetime.now().isoformat(),
            session=session,
            security_level=security_level
        )

        with self.cache_lock:
            self.cache[(ecu_address, did)] = captured

    def has_capture(self, ecu_address: int, did: int) -> bool:
        """Check if DID has been captured (read)"""
        with self.cache_lock:
            return (ecu_address, did) in self.cache

    def get_capture(self, ecu_address: int, did: int) -> Optional[CapturedValue]:
        """Get captured value"""
        with self.cache_lock:
            return self.cache.get((ecu_address, did))

    def create_backup(self, ecu_address: int, did: int) -> str:
        """Create backup file before write operation"""
        captured = self.get_capture(ecu_address, did)
        if not captured:
            raise ValueError(f"No captured value for ECU 0x{ecu_address:02X} DID 0x{did:04X}")

        # Create backup file
        ecu_name = ECU_ADDRESSES.get(ecu_address, f"ECU_{ecu_address:02X}")
        backup_file = self.backup_dir / f"{self.session_id}_{ecu_name}_0x{did:04X}.json"

        backup_data = {
            "ecu_address": ecu_address,
            "ecu_name": ecu_name,
            "did": f"0x{did:04X}",
            "value_hex": captured.value.hex().upper(),
            "value_bytes": list(captured.value),
            "captured_at": captured.timestamp,
            "backup_created": datetime.now().isoformat(),
            "session": captured.session,
            "security_level": captured.security_level
        }

        with open(backup_file, "w") as f:
            json.dump(backup_data, f, indent=2)

        return str(backup_file)

    def export_all(self, filename: Optional[str] = None) -> str:
        """Export all captured values to JSON"""
        if not filename:
            filename = f"capture_{self.session_id}.json"

        filepath = self.backup_dir / filename

        with self.cache_lock:
            export_data = {
                "session_id": self.session_id,
                "exported_at": datetime.now().isoformat(),
                "values": []
            }

            for (ecu, did), captured in self.cache.items():
                export_data["values"].append({
                    "ecu_address": ecu,
                    "ecu_name": ECU_ADDRESSES.get(ecu, f"ECU_0x{ecu:02X}"),
                    "did": f"0x{did:04X}",
                    "value_hex": captured.value.hex().upper(),
                    "captured_at": captured.timestamp
                })

        with open(filepath, "w") as f:
            json.dump(export_data, f, indent=2)

        return str(filepath)


# ============================================================================
# Session Manager
# ============================================================================

@dataclass
class ECUState:
    """Track state for a single ECU"""
    current_session: int = DiagnosticSession.DEFAULT
    security_level: Optional[int] = None
    security_seeds: Dict[int, bytes] = field(default_factory=dict)
    last_communication: float = 0
    tester_present_active: bool = False


class SessionManager:
    """
    Manages diagnostic sessions and TesterPresent keepalive.

    Tracks current session per ECU, manages security access state,
    and provides automatic session recovery.
    """

    def __init__(self, tester_present_interval: float = 2.0):
        self.ecu_states: Dict[int, ECUState] = {}
        self.tester_present_interval = tester_present_interval
        self._keepalive_tasks: Dict[int, asyncio.Task] = {}
        self._lock = asyncio.Lock()

    def get_state(self, ecu_address: int) -> ECUState:
        """Get or create ECU state"""
        if ecu_address not in self.ecu_states:
            self.ecu_states[ecu_address] = ECUState()
        return self.ecu_states[ecu_address]

    async def set_session(self, ecu_address: int, session: int):
        """Update session state for ECU"""
        async with self._lock:
            state = self.get_state(ecu_address)
            state.current_session = session
            state.last_communication = time.time()

    async def set_security_level(self, ecu_address: int, level: int):
        """Update security level for ECU"""
        async with self._lock:
            state = self.get_state(ecu_address)
            state.security_level = level
            state.last_communication = time.time()

    async def store_seed(self, ecu_address: int, level: int, seed: bytes):
        """Store captured security seed"""
        async with self._lock:
            state = self.get_state(ecu_address)
            state.security_seeds[level] = seed

    def get_seeds(self, ecu_address: int) -> Dict[int, bytes]:
        """Get all captured seeds for ECU"""
        state = self.get_state(ecu_address)
        return state.security_seeds.copy()

    async def start_keepalive(self, ecu_address: int, send_func: Callable):
        """Start TesterPresent keepalive for ECU"""
        async with self._lock:
            if ecu_address in self._keepalive_tasks:
                return

            state = self.get_state(ecu_address)
            state.tester_present_active = True

            async def keepalive_loop():
                while state.tester_present_active:
                    try:
                        await send_func(ecu_address, bytes([0x3E, 0x00]))
                        state.last_communication = time.time()
                    except Exception:
                        pass
                    await asyncio.sleep(self.tester_present_interval)

            self._keepalive_tasks[ecu_address] = asyncio.create_task(keepalive_loop())

    async def stop_keepalive(self, ecu_address: int):
        """Stop TesterPresent keepalive for ECU"""
        async with self._lock:
            if ecu_address in self._keepalive_tasks:
                state = self.get_state(ecu_address)
                state.tester_present_active = False
                self._keepalive_tasks[ecu_address].cancel()
                del self._keepalive_tasks[ecu_address]

    async def stop_all_keepalive(self):
        """Stop all keepalive tasks"""
        for ecu in list(self._keepalive_tasks.keys()):
            await self.stop_keepalive(ecu)


# ============================================================================
# Safe ECU Client
# ============================================================================

class SafeECUClient:
    """
    Safe ECU communication client with logging and read-before-write protection.

    Features:
    - All communications are logged
    - Write operations require prior read of the same DID
    - Automatic backup creation before writes
    - Session and security state tracking

    Usage:
        async with SafeECUClient("100.99.99.99") as client:
            value = await client.read_did(0x07, 0xDD80)
            await client.write_did(0x07, 0xDD80, new_value)
    """

    TESTER_ADDRESS = 0xF4
    HSFZ_PORT = 6801

    def __init__(self, host: str, port: int = 6801, log_dir: str = "logs"):
        self.host = host
        self.port = port

        # Initialize components
        self.logger = ECULogger(log_dir)
        self.capture = DataCapture(f"{log_dir}/backups")
        self.session_manager = SessionManager()

        # Connection state
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self._connected = False
        self._lock = asyncio.Lock()

    async def connect(self):
        """Establish connection to ECU gateway"""
        self.reader, self.writer = await asyncio.open_connection(
            self.host, self.port
        )
        self._connected = True
        self.logger.logger.info(f"Connected to {self.host}:{self.port}")

    async def disconnect(self):
        """Close connection"""
        await self.session_manager.stop_all_keepalive()
        if self.writer:
            self.writer.close()
            await self.writer.wait_closed()
        self._connected = False
        self.logger.logger.info("Disconnected")

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.disconnect()

    def _build_hsfz_frame(self, msg_type: int, payload: bytes) -> bytes:
        """Build HSFZ protocol frame"""
        length = len(payload)
        return struct.pack(">IH", length, msg_type) + payload

    def _build_diagnostic_frame(self, target: int, data: bytes) -> bytes:
        """Build diagnostic request frame"""
        payload = bytes([self.TESTER_ADDRESS, target]) + data
        return self._build_hsfz_frame(HSFZMessageType.DIAG_DATA, payload)

    async def _send_raw(self, data: bytes):
        """Send raw data"""
        self.writer.write(data)
        await self.writer.drain()

    async def _recv_frame(self, timeout: float = 5.0) -> Tuple[int, bytes]:
        """Receive and parse HSFZ frame"""
        try:
            header = await asyncio.wait_for(
                self.reader.readexactly(6), timeout=timeout
            )
            length, msg_type = struct.unpack(">IH", header)

            if length > 0:
                payload = await asyncio.wait_for(
                    self.reader.readexactly(length), timeout=timeout
                )
            else:
                payload = b""

            return msg_type, payload

        except asyncio.TimeoutError:
            return -1, b""

    async def send_uds(self, target: int, data: bytes,
                       timeout: float = 5.0) -> Optional[bytes]:
        """
        Send UDS request and wait for response.

        All communications are logged automatically.
        """
        async with self._lock:
            # Log TX
            self.logger.log_tx(target, data)
            start_time = time.time()

            # Build and send frame
            frame = self._build_diagnostic_frame(target, data)
            await self._send_raw(frame)

            # Wait for response
            while True:
                msg_type, payload = await self._recv_frame(timeout)

                if msg_type == HSFZMessageType.ACK:
                    continue

                if msg_type == HSFZMessageType.DIAG_DATA:
                    if len(payload) >= 2:
                        response_data = payload[2:]  # Skip src/dst
                        response_time = (time.time() - start_time) * 1000

                        # Check for response pending
                        if (len(response_data) >= 3 and
                            response_data[0] == 0x7F and
                            response_data[2] == NRC.RESPONSE_PENDING):
                            continue

                        # Log RX
                        error = None
                        if len(response_data) >= 3 and response_data[0] == 0x7F:
                            try:
                                nrc = NRC(response_data[2])
                                error = f"NRC: {nrc.name}"
                            except ValueError:
                                error = f"NRC: 0x{response_data[2]:02X}"

                        self.logger.log_rx(target, response_data,
                                          response_time, error=error)

                        return response_data

                if msg_type == HSFZMessageType.ALIVE_CHECK:
                    # Respond to alive check
                    await self._send_raw(
                        self._build_hsfz_frame(HSFZMessageType.ALIVE_RESP, b"")
                    )
                    continue

                if msg_type < 0:
                    # Timeout
                    self.logger.log_rx(target, b"",
                                      (time.time() - start_time) * 1000,
                                      error="Timeout")
                    return None

    async def read_did(self, target: int, did: int) -> Optional[bytes]:
        """
        Read Data By Identifier (UDS 0x22).

        Automatically captures the value for later reference.
        """
        request = bytes([UDSService.READ_DATA_BY_ID, (did >> 8) & 0xFF, did & 0xFF])
        response = await self.send_uds(target, request)

        if response and response[0] == 0x62:
            # Positive response: 0x62 + DID echo + data
            value = response[3:]

            # Capture for read-before-write tracking
            state = self.session_manager.get_state(target)
            self.capture.capture(
                target, did, value,
                session=state.current_session,
                security_level=state.security_level
            )

            return value

        return None

    async def write_did(self, target: int, did: int, value: bytes,
                        force: bool = False) -> bool:
        """
        Write Data By Identifier (UDS 0x2E).

        REQUIRES prior read of the same DID unless force=True.
        Automatically creates backup before writing.

        Args:
            target: ECU address
            did: Data Identifier
            value: New value to write
            force: Skip read-before-write check (dangerous)

        Returns:
            True if write succeeded

        Raises:
            ValueError: If DID hasn't been read first (and force=False)
        """
        # Check read-before-write
        if not force and not self.capture.has_capture(target, did):
            raise ValueError(
                f"Cannot write DID 0x{did:04X} on ECU 0x{target:02X}: "
                f"DID must be read first. Use force=True to override."
            )

        # Create backup
        old_value = b""
        if self.capture.has_capture(target, did):
            backup_file = self.capture.create_backup(target, did)
            captured = self.capture.get_capture(target, did)
            old_value = captured.value if captured else b""
            self.logger.logger.info(f"Backup created: {backup_file}")

        # Send write request
        request = bytes([UDSService.WRITE_DATA_BY_ID,
                        (did >> 8) & 0xFF, did & 0xFF]) + value
        response = await self.send_uds(target, request)

        success = response is not None and response[0] == 0x6E
        error = None

        if response and response[0] == 0x7F and len(response) >= 3:
            try:
                nrc = NRC(response[2])
                error = nrc.name
            except ValueError:
                error = f"NRC 0x{response[2]:02X}"

        # Log write operation
        self.logger.log_write_operation(
            target, did, old_value, value, success, error
        )

        return success

    async def change_session(self, target: int, session: int) -> bool:
        """Change diagnostic session"""
        request = bytes([UDSService.DIAGNOSTIC_SESSION, session])
        response = await self.send_uds(target, request)

        if response and response[0] == 0x50:
            await self.session_manager.set_session(target, session)
            return True
        return False

    async def request_seed(self, target: int, level: int) -> Optional[bytes]:
        """Request security access seed"""
        request = bytes([UDSService.SECURITY_ACCESS, level])
        response = await self.send_uds(target, request)

        if response and response[0] == 0x67 and len(response) > 2:
            seed = response[2:]
            await self.session_manager.store_seed(target, level, seed)
            return seed
        return None

    async def send_key(self, target: int, level: int, key: bytes) -> bool:
        """Send security access key"""
        request = bytes([UDSService.SECURITY_ACCESS, level + 1]) + key
        response = await self.send_uds(target, request)

        if response and response[0] == 0x67:
            await self.session_manager.set_security_level(target, level)
            return True
        return False

    async def tester_present(self, target: int) -> bool:
        """Send TesterPresent to keep ECU awake"""
        response = await self.send_uds(target, bytes([0x3E, 0x00]))
        return response is not None and response[0] == 0x7E

    async def start_keepalive(self, target: int):
        """Start automatic TesterPresent keepalive"""
        await self.session_manager.start_keepalive(
            target,
            lambda t, d: self.send_uds(t, d)
        )

    async def stop_keepalive(self, target: int):
        """Stop automatic TesterPresent keepalive"""
        await self.session_manager.stop_keepalive(target)

    async def read_memory(self, target: int, address: int, size: int) -> Optional[bytes]:
        """Read memory by address (UDS 0x23)"""
        # Build address/size format based on values
        if address <= 0xFFFFFF and size <= 0xFF:
            addr_len, size_len = 3, 1
        elif address <= 0xFFFFFFFF and size <= 0xFFFF:
            addr_len, size_len = 4, 2
        else:
            addr_len, size_len = 4, 4

        format_byte = (addr_len << 4) | size_len

        addr_bytes = address.to_bytes(addr_len, 'big')
        size_bytes = size.to_bytes(size_len, 'big')

        request = bytes([UDSService.READ_MEMORY, format_byte]) + addr_bytes + size_bytes
        response = await self.send_uds(target, request)

        if response and response[0] == 0x63:
            return response[1:]
        return None

    async def routine_control(self, target: int, routine_id: int,
                             sub_func: int = 0x01,
                             data: bytes = b"") -> Optional[bytes]:
        """Execute routine control (UDS 0x31)"""
        request = bytes([UDSService.ROUTINE_CONTROL, sub_func,
                        (routine_id >> 8) & 0xFF, routine_id & 0xFF]) + data
        response = await self.send_uds(target, request)

        if response and response[0] == 0x71:
            return response[4:]  # Skip service ID, sub-func, routine ID
        return None


# ============================================================================
# Utility Functions
# ============================================================================

def decode_did_value(data: bytes, data_type: str = "auto",
                     scale: float = 1.0, offset: float = 0.0) -> Any:
    """
    Decode DID value based on data type.

    Args:
        data: Raw bytes
        data_type: "uint8", "uint16", "uint32", "int16", "int32", "ascii", "auto"
        scale: Divide value by this (e.g., 10 for 0.1 resolution)
        offset: Add this after scaling

    Returns:
        Decoded value
    """
    if not data:
        return None

    if data_type == "auto":
        # Auto-detect
        if all(0x20 <= b < 0x7F for b in data):
            data_type = "ascii"
        elif len(data) == 1:
            data_type = "uint8"
        elif len(data) == 2:
            data_type = "uint16"
        elif len(data) == 4:
            data_type = "uint32"
        else:
            data_type = "hex"

    if data_type == "ascii":
        return data.decode('ascii', errors='replace').strip('\x00')
    elif data_type == "uint8":
        return (data[0] / scale) + offset
    elif data_type == "uint16":
        val = struct.unpack(">H", data[:2])[0]
        return (val / scale) + offset
    elif data_type == "uint32":
        val = struct.unpack(">I", data[:4])[0]
        return (val / scale) + offset
    elif data_type == "int16":
        val = struct.unpack(">h", data[:2])[0]
        return (val / scale) + offset
    elif data_type == "int32":
        val = struct.unpack(">i", data[:4])[0]
        return (val / scale) + offset
    else:
        return data.hex().upper()


def encode_did_value(value: Any, data_type: str,
                     scale: float = 1.0, offset: float = 0.0) -> bytes:
    """
    Encode value to bytes for DID write.

    Args:
        value: Value to encode
        data_type: "uint8", "uint16", "uint32", "int16", "int32", "ascii"
        scale: Multiply value by this before encoding
        offset: Subtract this before scaling

    Returns:
        Encoded bytes
    """
    if data_type == "ascii":
        return str(value).encode('ascii')

    # Apply offset and scale
    if isinstance(value, (int, float)):
        value = int((value - offset) * scale)

    if data_type == "uint8":
        return bytes([value & 0xFF])
    elif data_type == "uint16":
        return struct.pack(">H", value & 0xFFFF)
    elif data_type == "uint32":
        return struct.pack(">I", value & 0xFFFFFFFF)
    elif data_type == "int16":
        return struct.pack(">h", value)
    elif data_type == "int32":
        return struct.pack(">i", value)
    else:
        if isinstance(value, bytes):
            return value
        return bytes.fromhex(str(value))


# ============================================================================
# Main Entry Point
# ============================================================================

async def main():
    """Example usage"""
    import argparse

    parser = argparse.ArgumentParser(description="BMW ECU Library Test")
    parser.add_argument("--host", default="100.99.99.99", help="NBT IP address")
    parser.add_argument("--ecu", type=lambda x: int(x, 0), default=0x07,
                       help="ECU address (hex)")
    parser.add_argument("--did", type=lambda x: int(x, 0), default=0xDDBC,
                       help="DID to read (hex)")
    args = parser.parse_args()

    print(f"Connecting to {args.host}...")

    async with SafeECUClient(args.host) as client:
        # Read DID
        ecu_name = ECU_ADDRESSES.get(args.ecu, f"ECU_0x{args.ecu:02X}")
        print(f"\nReading DID 0x{args.did:04X} from {ecu_name}...")

        value = await client.read_did(args.ecu, args.did)

        if value:
            print(f"Raw: {value.hex().upper()}")
            print(f"Decoded: {decode_did_value(value)}")
        else:
            print("Failed to read DID")

        # Show captured data
        print(f"\nCaptured values: {len(client.capture.cache)}")
        print(f"Log file: {client.logger.comms_log}")


if __name__ == "__main__":
    asyncio.run(main())
