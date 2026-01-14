#!/usr/bin/env python3
"""
BMW Calibration Modification Tool

Provides capabilities to:
1. Read calibration IDs and values from ECUs
2. Export calibration data in S-record format (S19/S28/S29)
3. Modify calibration values (requires security access)
4. Generate proper UDS write sequences

S-Record Formats:
- S0: Header record
- S1/S2/S3: Data records (16/24/32-bit addresses)
- S5/S6: Record count
- S7/S8/S9: End records (32/24/16-bit start address)

Usage:
    python3 bmw_calibration_tool.py --nbt 100.99.99.99 --ecu 0x12 read
    python3 bmw_calibration_tool.py --nbt 100.99.99.99 --ecu 0x12 export --output eme_cal.s19
    python3 bmw_calibration_tool.py --nbt 100.99.99.99 --ecu 0x12 modify --did 0x2001 --value 2700
"""

import socket
import struct
import json
import sys
import time
import argparse
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field, asdict
from enum import IntEnum
import hashlib

sys.stdout.reconfigure(line_buffering=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Protocol constants
HSFZ_PORT = 6801
TESTER_ADDRESS = 0xF4


class UDSService(IntEnum):
    DIAGNOSTIC_SESSION = 0x10
    SECURITY_ACCESS = 0x27
    READ_DATA_BY_ID = 0x22
    WRITE_DATA_BY_ID = 0x2E
    READ_MEMORY = 0x23
    WRITE_MEMORY = 0x3D
    ROUTINE_CONTROL = 0x31
    REQUEST_DOWNLOAD = 0x34
    REQUEST_UPLOAD = 0x35
    TRANSFER_DATA = 0x36
    TRANSFER_EXIT = 0x37
    TESTER_PRESENT = 0x3E
    NEGATIVE_RESPONSE = 0x7F


class DiagnosticSession(IntEnum):
    DEFAULT = 0x01
    PROGRAMMING = 0x02
    EXTENDED = 0x03


# Calibration DID definitions for BMW i3
CALIBRATION_DIDS = {
    # EME (Motor) Calibration
    0x12: {
        "name": "EME (Electric Motor)",
        "dids": {
            0x2000: {"name": "Calibration Version", "type": "ascii", "writable": False},
            0x2001: {"name": "Max Torque Limit", "type": "uint16", "scale": 10, "unit": "Nm", "writable": True},
            0x2002: {"name": "Max Power Limit", "type": "uint16", "scale": 10, "unit": "kW", "writable": True},
            0x2003: {"name": "Max RPM Limit", "type": "uint16", "scale": 1, "unit": "RPM", "writable": True},
            0x2004: {"name": "Regen Torque Max", "type": "uint16", "scale": 10, "unit": "Nm", "writable": True},
            0x2005: {"name": "Derating Threshold", "type": "uint8", "scale": 1, "unit": "°C", "writable": True},
            0x2010: {"name": "Torque Map Base", "type": "table", "writable": True},
            0x2011: {"name": "Torque Scalar", "type": "uint16", "scale": 100, "unit": "%", "writable": True},
            0x2020: {"name": "Speed Limit", "type": "uint16", "scale": 1, "unit": "km/h", "writable": True},
            0xDE00: {"name": "Motor Torque Setpoint", "type": "int16", "scale": 10, "unit": "Nm", "writable": False},
            0xDE01: {"name": "Motor Power Setpoint", "type": "int16", "scale": 10, "unit": "kW", "writable": False},
            0xDE02: {"name": "Torque Curve Scalar", "type": "uint8", "scale": 1, "unit": "%", "writable": True},
            0xF187: {"name": "Part Number", "type": "ascii", "writable": False},
            0xF189: {"name": "SW Version", "type": "ascii", "writable": False},
            0xF190: {"name": "VIN", "type": "ascii", "writable": False},
        },
        "security_level": 0x11,
        "memory_regions": [
            {"address": 0x00040000, "size": 0x4000, "name": "Torque Map Table"},
            {"address": 0x00050000, "size": 0x2000, "name": "Motor Calibration"},
        ],
    },
    # SME (Battery) Calibration
    0x07: {
        "name": "SME (Battery)",
        "dids": {
            0xDD68: {"name": "Pack Voltage", "type": "uint16", "scale": 100, "unit": "V", "writable": False},
            0xDD69: {"name": "Pack Current", "type": "int32", "scale": 100, "unit": "A", "writable": False},
            0xDDBC: {"name": "SOC", "type": "uint16", "scale": 10, "unit": "%", "writable": False},
            0xDD80: {"name": "SOC Calibration", "type": "uint16", "scale": 10, "unit": "%", "writable": True},
            0xDD81: {"name": "Cell Voltage Limits", "type": "binary", "writable": True},
            0xDD82: {"name": "Current Limits", "type": "binary", "writable": True},
            0xDD90: {"name": "Charge Parameters", "type": "binary", "writable": True},
            0x6335: {"name": "SOH", "type": "uint8", "scale": 1, "unit": "%", "offset": 3, "writable": False},
            0xDDC0: {"name": "Cell Temps", "type": "binary", "writable": False},
            0xDF71: {"name": "Cell Info", "type": "binary", "writable": False},
            0xF187: {"name": "Part Number", "type": "ascii", "writable": False},
            0xF190: {"name": "VIN", "type": "ascii", "writable": False},
        },
        "security_level": 0x11,
        "memory_regions": [
            {"address": 0x00080000, "size": 0x1000, "name": "Battery Calibration"},
        ],
    },
    # KOMBI (Cluster)
    0x60: {
        "name": "KOMBI (Cluster)",
        "dids": {
            0x420C: {"name": "Range", "type": "binary", "writable": False},
            0xD107: {"name": "Vehicle Speed", "type": "uint16", "scale": 10, "unit": "km/h", "writable": False},
            0xD10D: {"name": "Odometer", "type": "uint32", "scale": 1, "unit": "km", "writable": False},
            0xD112: {"name": "Ambient Temp", "type": "uint8", "scale": 2, "offset": -40, "unit": "°C", "writable": False},
            0xF190: {"name": "VIN", "type": "ascii", "writable": False},
        },
        "security_level": 0x01,
        "memory_regions": [],
    },
}


@dataclass
class CalibrationValue:
    """Single calibration value"""
    did: int
    name: str
    raw_data: bytes
    decoded_value: Any
    unit: str = ""
    writable: bool = False
    data_type: str = "unknown"


@dataclass
class CalibrationSet:
    """Complete set of calibration data from an ECU"""
    ecu: int
    ecu_name: str
    timestamp: str
    session: str
    security_level: int = 0
    values: Dict[int, CalibrationValue] = field(default_factory=dict)
    memory_dumps: Dict[int, bytes] = field(default_factory=dict)
    checksum: str = ""


class SRecordGenerator:
    """Generate Motorola S-Record format files"""

    @staticmethod
    def checksum(data: bytes) -> int:
        """Calculate S-record checksum (one's complement of sum)"""
        return (~sum(data) & 0xFF)

    @staticmethod
    def s0_header(module_name: str = "BMW_CAL") -> str:
        """Generate S0 header record"""
        data = module_name.encode('ascii')
        address = 0x0000
        byte_count = len(data) + 3  # data + address (2) + checksum (1)

        record = bytes([byte_count, (address >> 8) & 0xFF, address & 0xFF]) + data
        cs = SRecordGenerator.checksum(record)
        record += bytes([cs])

        return "S0" + record.hex().upper()

    @staticmethod
    def s1_data(address: int, data: bytes) -> str:
        """Generate S1 record (16-bit address)"""
        byte_count = len(data) + 3
        record = bytes([byte_count, (address >> 8) & 0xFF, address & 0xFF]) + data
        cs = SRecordGenerator.checksum(record)
        record += bytes([cs])
        return "S1" + record.hex().upper()

    @staticmethod
    def s2_data(address: int, data: bytes) -> str:
        """Generate S2 record (24-bit address)"""
        byte_count = len(data) + 4
        record = bytes([byte_count,
                        (address >> 16) & 0xFF,
                        (address >> 8) & 0xFF,
                        address & 0xFF]) + data
        cs = SRecordGenerator.checksum(record)
        record += bytes([cs])
        return "S2" + record.hex().upper()

    @staticmethod
    def s3_data(address: int, data: bytes) -> str:
        """Generate S3 record (32-bit address)"""
        byte_count = len(data) + 5
        record = bytes([byte_count,
                        (address >> 24) & 0xFF,
                        (address >> 16) & 0xFF,
                        (address >> 8) & 0xFF,
                        address & 0xFF]) + data
        cs = SRecordGenerator.checksum(record)
        record += bytes([cs])
        return "S3" + record.hex().upper()

    @staticmethod
    def s9_end(start_address: int = 0) -> str:
        """Generate S9 end record (16-bit)"""
        byte_count = 3
        record = bytes([byte_count, (start_address >> 8) & 0xFF, start_address & 0xFF])
        cs = SRecordGenerator.checksum(record)
        record += bytes([cs])
        return "S9" + record.hex().upper()

    @staticmethod
    def generate_file(cal_set: CalibrationSet, address_base: int = 0x2000) -> List[str]:
        """Generate complete S-record file from calibration set"""
        records = []

        # Header
        header = f"BMW_{cal_set.ecu:02X}_{datetime.now().strftime('%Y%m%d')}"
        records.append(SRecordGenerator.s0_header(header))

        # DID values as sequential data
        address = address_base
        for did, value in sorted(cal_set.values.items()):
            if value.raw_data:
                # Each DID gets: [DID_HI] [DID_LO] [LEN] [DATA...]
                did_record = bytes([
                    (did >> 8) & 0xFF,
                    did & 0xFF,
                    len(value.raw_data)
                ]) + value.raw_data

                # Split into 32-byte chunks max for S-records
                for i in range(0, len(did_record), 32):
                    chunk = did_record[i:i+32]
                    if address < 0x10000:
                        records.append(SRecordGenerator.s1_data(address, chunk))
                    elif address < 0x1000000:
                        records.append(SRecordGenerator.s2_data(address, chunk))
                    else:
                        records.append(SRecordGenerator.s3_data(address, chunk))
                    address += len(chunk)

        # Memory dumps at their actual addresses
        for mem_addr, mem_data in cal_set.memory_dumps.items():
            for i in range(0, len(mem_data), 32):
                chunk = mem_data[i:i+32]
                records.append(SRecordGenerator.s3_data(mem_addr + i, chunk))

        # End record
        records.append(SRecordGenerator.s9_end(address_base))

        return records


class HSFZClient:
    """HSFZ client for calibration operations"""

    def __init__(self, ip: str, port: int = HSFZ_PORT, timeout: float = 5.0):
        self.ip = ip
        self.port = port
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self.recv_buffer = b''
        self._connected = False

    def connect(self) -> bool:
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock.settimeout(self.timeout)
            self.sock.connect((self.ip, self.port))
            self._connected = True
            self.recv_buffer = b''
            logger.info(f"Connected to {self.ip}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"Connection failed: {e}")
            return False

    def close(self):
        if self.sock:
            self.sock.close()
        self._connected = False

    def send_uds(self, target: int, uds_data: bytes, timeout: float = None) -> Optional[bytes]:
        if not self._connected:
            return None

        timeout = timeout or self.timeout
        payload = bytes([TESTER_ADDRESS, target]) + uds_data
        frame = struct.pack('>IH', len(payload), 0x01) + payload

        try:
            self.sock.sendall(frame)

            end_time = time.time() + timeout
            while time.time() < end_time:
                self.sock.settimeout(min(1.0, end_time - time.time()))
                try:
                    while len(self.recv_buffer) < 6:
                        chunk = self.sock.recv(1024)
                        if not chunk:
                            return None
                        self.recv_buffer += chunk

                    length, msg_type = struct.unpack('>IH', self.recv_buffer[:6])
                    total_len = 6 + length

                    while len(self.recv_buffer) < total_len:
                        chunk = self.sock.recv(1024)
                        if not chunk:
                            break
                        self.recv_buffer += chunk

                    if len(self.recv_buffer) >= total_len:
                        recv_payload = self.recv_buffer[6:total_len]
                        self.recv_buffer = self.recv_buffer[total_len:]

                        if msg_type == 0x12:
                            alive_resp = struct.pack('>IH', 2, 0x13) + bytes([0x00, TESTER_ADDRESS])
                            self.sock.sendall(alive_resp)
                            continue

                        if msg_type == 0x01 and len(recv_payload) >= 3:
                            uds_resp = recv_payload[2:]
                            if len(uds_resp) >= 3 and uds_resp[0] == 0x7F and uds_resp[2] == 0x78:
                                end_time = time.time() + 10.0
                                continue
                            return uds_resp

                except socket.timeout:
                    continue

            return None
        except Exception as e:
            logger.error(f"Send failed: {e}")
            return None


class CalibrationTool:
    """BMW Calibration Read/Write Tool"""

    def __init__(self, nbt_ip: str = "100.99.99.99"):
        self.nbt_ip = nbt_ip
        self.client: Optional[HSFZClient] = None
        self.security_unlocked = False
        self.current_session = DiagnosticSession.DEFAULT

    def connect(self) -> bool:
        self.client = HSFZClient(self.nbt_ip)
        return self.client.connect()

    def close(self):
        if self.client:
            self.client.close()

    def tester_present(self, ecu: int) -> bool:
        resp = self.client.send_uds(ecu, bytes([UDSService.TESTER_PRESENT, 0x00]))
        return resp is not None and len(resp) > 0 and resp[0] == 0x7E

    def enter_session(self, ecu: int, session: DiagnosticSession) -> bool:
        resp = self.client.send_uds(ecu, bytes([UDSService.DIAGNOSTIC_SESSION, session]))
        if resp and resp[0] == 0x50:
            self.current_session = session
            return True
        return False

    def security_access(self, ecu: int, level: int) -> Tuple[bool, Optional[bytes]]:
        """Request security access and return seed for external key calculation"""
        resp = self.client.send_uds(ecu, bytes([UDSService.SECURITY_ACCESS, level]))

        if resp and resp[0] == 0x67:
            seed = resp[2:]
            logger.info(f"Security level 0x{level:02X} seed: {seed.hex().upper()}")
            return (True, seed)

        return (False, None)

    def send_security_key(self, ecu: int, level: int, key: bytes) -> bool:
        """Send calculated security key"""
        resp = self.client.send_uds(ecu, bytes([UDSService.SECURITY_ACCESS, level + 1]) + key)

        if resp and resp[0] == 0x67:
            self.security_unlocked = True
            logger.info(f"Security level 0x{level:02X} UNLOCKED")
            return True

        if resp and resp[0] == 0x7F and len(resp) >= 3:
            nrc = resp[2]
            if nrc == 0x35:
                logger.error("Invalid key")
            elif nrc == 0x36:
                logger.error("Exceeded attempts - ECU locked")
            else:
                logger.error(f"Security access failed: NRC 0x{nrc:02X}")

        return False

    def read_did(self, ecu: int, did: int) -> Optional[bytes]:
        resp = self.client.send_uds(
            ecu,
            bytes([UDSService.READ_DATA_BY_ID, (did >> 8) & 0xFF, did & 0xFF])
        )
        if resp and resp[0] == 0x62 and len(resp) >= 3:
            return resp[3:]
        return None

    def write_did(self, ecu: int, did: int, data: bytes) -> bool:
        """Write Data By Identifier"""
        if not self.security_unlocked:
            logger.warning("Security access not unlocked - write may fail")

        request = bytes([
            UDSService.WRITE_DATA_BY_ID,
            (did >> 8) & 0xFF,
            did & 0xFF
        ]) + data

        resp = self.client.send_uds(ecu, request)

        if resp and resp[0] == 0x6E:
            logger.info(f"DID 0x{did:04X} written successfully")
            return True

        if resp and resp[0] == 0x7F and len(resp) >= 3:
            nrc = resp[2]
            nrc_names = {
                0x22: "conditionsNotCorrect",
                0x31: "requestOutOfRange",
                0x33: "securityAccessDenied",
                0x72: "generalProgrammingFailure",
            }
            logger.error(f"Write failed: {nrc_names.get(nrc, f'NRC 0x{nrc:02X}')}")

        return False

    def read_memory(self, ecu: int, address: int, size: int) -> Optional[bytes]:
        """Read memory region"""
        # 32-bit address, 16-bit size
        request = bytes([
            UDSService.READ_MEMORY,
            0x44,  # addressAndLengthFormat: 4-byte address, 4-byte size
            (address >> 24) & 0xFF,
            (address >> 16) & 0xFF,
            (address >> 8) & 0xFF,
            address & 0xFF,
            (size >> 24) & 0xFF,
            (size >> 16) & 0xFF,
            (size >> 8) & 0xFF,
            size & 0xFF,
        ])

        resp = self.client.send_uds(ecu, request, timeout=10.0)
        if resp and resp[0] == 0x63:
            return resp[1:]
        return None

    def decode_value(self, raw_data: bytes, did_info: dict) -> Any:
        """Decode raw data based on DID definition"""
        data_type = did_info.get("type", "binary")
        scale = did_info.get("scale", 1)
        offset = did_info.get("offset", 0)

        if data_type == "ascii":
            try:
                return raw_data.decode('ascii', errors='ignore').strip('\x00\xff')
            except:
                return raw_data.hex().upper()

        elif data_type == "uint8":
            if len(raw_data) >= 1:
                byte_offset = did_info.get("offset", 0) if isinstance(did_info.get("offset"), int) and did_info.get("offset", 0) > 0 else 0
                if byte_offset > 0 and len(raw_data) > byte_offset:
                    return raw_data[byte_offset] / scale
                return raw_data[0] / scale
            return None

        elif data_type == "uint16":
            if len(raw_data) >= 2:
                val = struct.unpack('>H', raw_data[:2])[0]
                return val / scale

        elif data_type == "int16":
            if len(raw_data) >= 2:
                val = struct.unpack('>h', raw_data[:2])[0]
                return val / scale

        elif data_type == "uint32":
            if len(raw_data) >= 4:
                val = struct.unpack('>I', raw_data[:4])[0]
                return val / scale

        elif data_type == "int32":
            if len(raw_data) >= 4:
                val = struct.unpack('>i', raw_data[:4])[0]
                return val / scale

        return raw_data.hex().upper()

    def encode_value(self, value: Any, did_info: dict) -> bytes:
        """Encode value to raw bytes based on DID definition"""
        data_type = did_info.get("type", "binary")
        scale = did_info.get("scale", 1)

        if data_type == "uint8":
            return bytes([int(value * scale) & 0xFF])

        elif data_type == "uint16":
            return struct.pack('>H', int(value * scale) & 0xFFFF)

        elif data_type == "int16":
            return struct.pack('>h', int(value * scale))

        elif data_type == "uint32":
            return struct.pack('>I', int(value * scale) & 0xFFFFFFFF)

        elif isinstance(value, str):
            return bytes.fromhex(value)

        return bytes()

    def read_all_calibration(self, ecu: int) -> CalibrationSet:
        """Read all calibration values from an ECU"""
        ecu_def = CALIBRATION_DIDS.get(ecu, {
            "name": f"ECU 0x{ecu:02X}",
            "dids": {},
            "security_level": 0x01,
            "memory_regions": [],
        })

        cal_set = CalibrationSet(
            ecu=ecu,
            ecu_name=ecu_def["name"],
            timestamp=datetime.now().isoformat(),
            session="unknown"
        )

        logger.info(f"\n{'='*60}")
        logger.info(f"  Reading Calibration: {ecu_def['name']}")
        logger.info(f"{'='*60}")

        # Check connectivity
        if not self.tester_present(ecu):
            logger.error("ECU not responding")
            return cal_set

        # Enter extended session
        if self.enter_session(ecu, DiagnosticSession.EXTENDED):
            cal_set.session = "extended"
            logger.info("  Extended session active")

        # Try security access
        sec_level = ecu_def.get("security_level", 0x01)
        success, seed = self.security_access(ecu, sec_level)
        if success:
            cal_set.security_level = sec_level
            # Note: Key calculation would be needed here for full unlock

        # Read all DIDs
        logger.info("\n  Reading DIDs:")
        for did, did_info in ecu_def.get("dids", {}).items():
            raw_data = self.read_did(ecu, did)
            if raw_data:
                decoded = self.decode_value(raw_data, did_info)
                unit = did_info.get("unit", "")

                cal_set.values[did] = CalibrationValue(
                    did=did,
                    name=did_info["name"],
                    raw_data=raw_data,
                    decoded_value=decoded,
                    unit=unit,
                    writable=did_info.get("writable", False),
                    data_type=did_info.get("type", "unknown")
                )

                unit_str = f" {unit}" if unit else ""
                logger.info(f"    0x{did:04X} {did_info['name']}: {decoded}{unit_str}")

            time.sleep(0.05)

        # Try to read memory regions
        logger.info("\n  Reading Memory Regions:")
        for region in ecu_def.get("memory_regions", []):
            addr = region["address"]
            size = region["size"]
            name = region.get("name", f"Region 0x{addr:08X}")

            data = self.read_memory(ecu, addr, min(size, 256))  # Limit read size
            if data:
                cal_set.memory_dumps[addr] = data
                logger.info(f"    {name}: {len(data)} bytes read")
            else:
                logger.info(f"    {name}: not accessible")

        # Calculate checksum
        all_data = b''
        for v in cal_set.values.values():
            all_data += v.raw_data
        cal_set.checksum = hashlib.md5(all_data).hexdigest()

        # Return to default session
        self.enter_session(ecu, DiagnosticSession.DEFAULT)

        return cal_set

    def modify_calibration(self, ecu: int, did: int, value: Any) -> bool:
        """Modify a single calibration value"""
        ecu_def = CALIBRATION_DIDS.get(ecu, {})
        did_info = ecu_def.get("dids", {}).get(did)

        if not did_info:
            logger.error(f"DID 0x{did:04X} not defined for ECU 0x{ecu:02X}")
            return False

        if not did_info.get("writable", False):
            logger.error(f"DID 0x{did:04X} is not writable")
            return False

        logger.info(f"\n{'='*60}")
        logger.info(f"  Modifying: {did_info['name']}")
        logger.info(f"  New Value: {value}")
        logger.info(f"{'='*60}")

        # Check connectivity
        if not self.tester_present(ecu):
            logger.error("ECU not responding")
            return False

        # Enter extended session first
        if not self.enter_session(ecu, DiagnosticSession.EXTENDED):
            logger.error("Cannot enter extended session")
            return False

        # Security access
        sec_level = ecu_def.get("security_level", 0x11)
        success, seed = self.security_access(ecu, sec_level)

        if success:
            logger.info(f"  Security seed received: {seed.hex().upper()}")
            logger.info("  NOTE: Key calculation required to proceed")
            logger.info("  Use --key option to provide calculated key")
            # Without key, we can't proceed with write
            if not self.security_unlocked:
                logger.warning("  Security not unlocked - cannot write")

        # Try programming session
        if not self.enter_session(ecu, DiagnosticSession.PROGRAMMING):
            logger.warning("Programming session not available, trying extended")
            self.enter_session(ecu, DiagnosticSession.EXTENDED)

        # Encode the value
        encoded = self.encode_value(value, did_info)
        logger.info(f"  Encoded data: {encoded.hex().upper()}")

        # Attempt write
        if self.write_did(ecu, did, encoded):
            logger.info("  Write successful!")

            # Verify by reading back
            readback = self.read_did(ecu, did)
            if readback:
                decoded = self.decode_value(readback, did_info)
                logger.info(f"  Verified: {decoded}")

            # Return to default
            self.enter_session(ecu, DiagnosticSession.DEFAULT)
            return True

        self.enter_session(ecu, DiagnosticSession.DEFAULT)
        return False


def export_srecord(cal_set: CalibrationSet, filename: str):
    """Export calibration data to S-record file"""
    records = SRecordGenerator.generate_file(cal_set)

    with open(filename, 'w') as f:
        for record in records:
            f.write(record + '\n')

    logger.info(f"Exported {len(records)} records to {filename}")


def export_json(cal_set: CalibrationSet, filename: str):
    """Export calibration data to JSON"""
    output = {
        "ecu": f"0x{cal_set.ecu:02X}",
        "name": cal_set.ecu_name,
        "timestamp": cal_set.timestamp,
        "session": cal_set.session,
        "checksum": cal_set.checksum,
        "values": {
            f"0x{did:04X}": {
                "name": v.name,
                "raw": v.raw_data.hex().upper(),
                "decoded": v.decoded_value,
                "unit": v.unit,
                "writable": v.writable,
                "type": v.data_type,
            }
            for did, v in cal_set.values.items()
        },
        "memory_regions": {
            f"0x{addr:08X}": data.hex().upper()
            for addr, data in cal_set.memory_dumps.items()
        }
    }

    with open(filename, 'w') as f:
        json.dump(output, f, indent=2, default=str)

    logger.info(f"Exported to {filename}")


def print_calibration(cal_set: CalibrationSet):
    """Print calibration summary"""
    print(f"\n{'='*60}")
    print(f"  Calibration Data: {cal_set.ecu_name}")
    print(f"{'='*60}")
    print(f"  ECU: 0x{cal_set.ecu:02X}")
    print(f"  Session: {cal_set.session}")
    print(f"  Checksum: {cal_set.checksum}")
    print(f"\n  Calibration Values:")
    print(f"  {'-'*50}")

    for did, value in sorted(cal_set.values.items()):
        unit_str = f" {value.unit}" if value.unit else ""
        writable = "[W]" if value.writable else "[R]"
        print(f"  0x{did:04X} {writable} {value.name}: {value.decoded_value}{unit_str}")

    if cal_set.memory_dumps:
        print(f"\n  Memory Regions:")
        print(f"  {'-'*50}")
        for addr, data in cal_set.memory_dumps.items():
            print(f"  0x{addr:08X}: {len(data)} bytes")


def main():
    parser = argparse.ArgumentParser(description='BMW Calibration Tool')
    parser.add_argument('--nbt', default='100.99.99.99', help='NBT IP address')
    parser.add_argument('--ecu', default='0x12', help='ECU address (hex)')

    subparsers = parser.add_subparsers(dest='command')

    # Read command
    read_parser = subparsers.add_parser('read', help='Read all calibration values')
    read_parser.add_argument('-o', '--output', help='Output JSON file')

    # Export command
    export_parser = subparsers.add_parser('export', help='Export to S-record file')
    export_parser.add_argument('-o', '--output', required=True, help='Output .s19 file')

    # Modify command
    modify_parser = subparsers.add_parser('modify', help='Modify calibration value')
    modify_parser.add_argument('--did', required=True, help='DID to modify (hex)')
    modify_parser.add_argument('--value', required=True, help='New value')
    modify_parser.add_argument('--key', help='Security key (hex)')

    # List command
    subparsers.add_parser('list', help='List known calibration DIDs')

    args = parser.parse_args()

    if args.command == 'list':
        print("Known Calibration DIDs:\n")
        for ecu, ecu_def in CALIBRATION_DIDS.items():
            print(f"\n{ecu_def['name']} (0x{ecu:02X}):")
            print(f"  Security Level: 0x{ecu_def['security_level']:02X}")
            print(f"  DIDs:")
            for did, did_info in ecu_def['dids'].items():
                writable = "[W]" if did_info.get('writable') else "[R]"
                print(f"    0x{did:04X} {writable} {did_info['name']}")
        return 0

    ecu = int(args.ecu, 0)

    print("=" * 60)
    print("  BMW Calibration Tool")
    print("=" * 60)
    print(f"Target: {args.nbt}")
    print(f"ECU: 0x{ecu:02X}")

    tool = CalibrationTool(args.nbt)

    if not tool.connect():
        print("Failed to connect!")
        return 1

    try:
        if args.command == 'read':
            cal_set = tool.read_all_calibration(ecu)
            print_calibration(cal_set)

            if args.output:
                export_json(cal_set, args.output)

        elif args.command == 'export':
            cal_set = tool.read_all_calibration(ecu)
            print_calibration(cal_set)
            export_srecord(cal_set, args.output)

        elif args.command == 'modify':
            did = int(args.did, 0)
            try:
                value = float(args.value)
            except ValueError:
                value = args.value

            tool.modify_calibration(ecu, did, value)

        else:
            parser.print_help()

    finally:
        tool.close()

    return 0


if __name__ == '__main__':
    sys.exit(main())
