#!/usr/bin/env python3
"""
BMW HSFZ Protocol Library

Reusable HSFZ (High Speed Fielded Zero) client for BMW E-Net diagnostics.
Implements EDIABAS-compliant protocol as per EdInterfaceEnet.cs.

Protocol:
- TCP port 6801 for diagnostics
- Frame format: [length:4BE][type:2BE][payload]
- Diagnostic: [tester][target][uds_data]
"""

import socket
import struct
import time
import logging
from typing import Optional, Tuple, List, Dict, Any
from dataclasses import dataclass
from enum import IntEnum

# Configure logging
logger = logging.getLogger(__name__)

# HSFZ Constants
DIAG_PORT = 6801
CONTROL_PORT = 6811
TESTER_ADDRESS = 0xF4


class HSFZMessageType(IntEnum):
    """HSFZ message types from EDIABAS"""
    DIAG_DATA = 0x01        # Diagnostic data request/response
    ACK = 0x02              # ACK from gateway
    NACK = 0xFF             # NACK
    ALIVE_CHECK = 0x12      # Server alive check
    ALIVE_RESP = 0x13       # Client alive response
    CHANNEL_OK = 0x43       # BMW-specific channel OK
    CHANNEL_NAK = 0x41      # Channel NAK
    CHANNEL_CLOSED = 0x42   # Channel closed


class UDSService(IntEnum):
    """Common UDS service IDs"""
    DIAGNOSTIC_SESSION = 0x10
    ECU_RESET = 0x11
    READ_DATA_BY_ID = 0x22
    READ_MEMORY = 0x23
    SECURITY_ACCESS = 0x27
    WRITE_DATA_BY_ID = 0x2E
    ROUTINE_CONTROL = 0x31
    TESTER_PRESENT = 0x3E
    NEGATIVE_RESPONSE = 0x7F


@dataclass
class ECUAddress:
    """Known BMW i3 ECU addresses"""
    GATEWAY = 0x10       # ZGW - Central Gateway
    SME = 0x12           # SME - Battery Management
    EME = 0x07           # EME - Electric Motor Electronics
    BDC = 0x00           # BDC - Body Domain Controller
    ICM = 0x63           # ICM - Instrument Cluster
    NBT = 0x40           # NBT - Head Unit
    KOMBI = 0x60         # Kombi - Instrument Panel
    DSC = 0x02           # DSC - Dynamic Stability Control
    SAS = 0x45           # SAS - Steering Angle Sensor


# ECU address dictionary for scanning (BMW i3 from OVMS signalset)
ECU_ADDRESSES = {
    "ZGW": 0x10,         # Central Gateway
    "SME": 0x07,         # Battery Management (confirmed from signalset)
    "HVPM": 0x1A,        # High Voltage Power Module
    "DSC": 0x29,         # Dynamic Stability Control
    "BDC": 0x56,         # Body Domain Controller
    "KOMBI": 0x60,       # Instrument Cluster
    "ICM": 0x63,         # Infotainment/Connectivity
    "NBT": 0x40,         # Head Unit
    "IHKA": 0x3B,        # Climate Control
    "SAS": 0x45,         # Steering Angle Sensor
    "EPS": 0x42,         # Electric Power Steering
    "ACSM": 0x08,        # Airbag Control Module
}


# Common DID definitions for BMW i3 (from OVMS signalset)
class DIDS:
    """Data Identifier definitions - BMW i3 specific"""
    # Standard UDS
    VIN = 0xF190
    ECU_IDENT = 0xF191

    # SME Battery DIDs (ECU 0x07)
    BATTERY_SOH = 0x6335          # SOH: byte at offset 3, max 100%
    BATTERY_VOLTAGE = 0xDD68      # 16-bit, /100 for volts
    BATTERY_CURRENT = 0xDD69      # 32-bit signed, /100 for amps
    BATTERY_SOC = 0xDDBC          # 16-bit /10 for SOC%, also has max/min SOC
    BATTERY_CELL_TEMP = 0xDDC0    # Cell temp min (16-bit) and max (16-bit), signed /100
    BATTERY_CELL_INFO = 0xDF71    # Cell count, cells per module, module count
    BATTERY_CELL_STATS = 0xDFA0   # Full cell statistics (large response)

    # HVPM DIDs (ECU 0x1A)
    HVPM_SOC = 0xDE00             # SOC, min SOC, charger connected, is charging

    # KOMBI Instrument Cluster DIDs (ECU 0x60)
    RANGE = 0x420C                # Range eco/comfort/total (3x 16-bit km)
    VEHICLE_SPEED = 0xD107        # 16-bit, /10 for km/h
    ODOMETER = 0xD10D             # Two 32-bit odometer values (km)
    RANGE_DETAIL = 0xD111         # Electric/fuel range, consumption
    AMBIENT_TEMP = 0xD112         # 8-bit, /2 - 40 for celsius

    # BDC Body Domain Controller DIDs (ECU 0x56)
    DOOR_STATUS = 0xDCDD          # Door states, hood, trunk, lock

    # DSC DIDs (ECU 0x29)
    WHEEL_SPEEDS = 0xDBE4         # 4x 16-bit signed /100 for km/h

    # ICM DIDs (ECU 0x63)
    GEAR = 0xD031                 # Current gear


# Updated ECU addresses from signalset
class ECUAddress:
    """Known BMW i3 ECU addresses (from OVMS signalset)"""
    GATEWAY = 0x10       # ZGW - Central Gateway
    SME = 0x07           # SME - Battery Management (not 0x12!)
    HVPM = 0x1A          # High Voltage Power Module
    DSC = 0x29           # Dynamic Stability Control
    BDC = 0x56           # Body Domain Controller
    KOMBI = 0x60         # Instrument Cluster
    ICM = 0x63           # Infotainment/Connectivity


class HSFZFrame:
    """HSFZ frame builder/parser"""

    @staticmethod
    def build(msg_type: int, payload: bytes) -> bytes:
        """Build HSFZ frame: [len:4BE][type:2BE][payload]"""
        length = len(payload)
        return struct.pack('>IH', length, msg_type) + payload

    @staticmethod
    def build_diagnostic(source: int, target: int, uds_data: bytes) -> bytes:
        """Build diagnostic request frame"""
        payload = bytes([source, target]) + uds_data
        return HSFZFrame.build(HSFZMessageType.DIAG_DATA, payload)

    @staticmethod
    def parse_header(data: bytes) -> Optional[Tuple[int, int]]:
        """Parse header, returns (length, type) or None"""
        if len(data) < 6:
            return None
        length, msg_type = struct.unpack('>IH', data[:6])
        return (length, msg_type)

    @staticmethod
    def parse(data: bytes) -> Optional[Tuple[int, bytes]]:
        """Parse complete frame, returns (type, payload) or None"""
        if len(data) < 6:
            return None
        length, msg_type = struct.unpack('>IH', data[:6])
        if len(data) < 6 + length:
            return None
        return (msg_type, data[6:6+length])


class HSFZClient:
    """HSFZ diagnostic client"""

    def __init__(self, ip: str, port: int = DIAG_PORT, timeout: float = 5.0):
        self.ip = ip
        self.port = port
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self.recv_buffer = b''
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected and self.sock is not None

    def connect(self) -> bool:
        """Connect to BMW gateway (no handshake per EDIABAS)"""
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
            self._connected = False
            return False

    def disconnect(self):
        """Close connection"""
        if self.sock:
            try:
                self.sock.close()
            except:
                pass
            self.sock = None
        self._connected = False
        self.recv_buffer = b''

    def close(self):
        """Alias for disconnect"""
        self.disconnect()

    def _recv_frame(self, timeout: float = None) -> Optional[Tuple[int, bytes, bytes]]:
        """
        Receive one HSFZ frame.
        Returns (msg_type, payload, raw_frame) or None on timeout/error.
        """
        if not self.sock:
            return None

        timeout = timeout or self.timeout
        self.sock.settimeout(timeout)

        try:
            # Read header (6 bytes minimum)
            while len(self.recv_buffer) < 6:
                chunk = self.sock.recv(1024)
                if not chunk:
                    return None
                self.recv_buffer += chunk

            # Parse header
            length, msg_type = struct.unpack('>IH', self.recv_buffer[:6])
            total_len = 6 + length

            # Read remaining payload
            while len(self.recv_buffer) < total_len:
                chunk = self.sock.recv(1024)
                if not chunk:
                    break
                self.recv_buffer += chunk

            if len(self.recv_buffer) >= total_len:
                raw = self.recv_buffer[:total_len]
                payload = self.recv_buffer[6:total_len]
                self.recv_buffer = self.recv_buffer[total_len:]
                return (msg_type, payload, raw)

            return None

        except socket.timeout:
            return None
        except Exception as e:
            logger.error(f"Receive error: {e}")
            self._connected = False
            return None

    def _handle_alive_check(self):
        """Respond to alive check from gateway"""
        resp = HSFZFrame.build(HSFZMessageType.ALIVE_RESP, bytes([0x00, TESTER_ADDRESS]))
        try:
            self.sock.sendall(resp)
            logger.debug("Responded to alive check")
        except:
            pass

    def send_uds(self, target: int, uds_data: bytes, timeout: float = 3.0, quiet: bool = False) -> Optional[bytes]:
        """
        Send UDS request and get response.

        Protocol flow:
        1. Send type 0x01 with [tester][target][uds]
        2. Wait for type 0x02 ACK (gateway echoes)
        3. Wait for type 0x01 response (ECU response)

        Args:
            target: ECU address
            uds_data: UDS request bytes
            timeout: Response timeout
            quiet: Suppress logging

        Returns UDS response bytes or None on failure.
        """
        if not self.connected:
            if not self.connect():
                return None

        # Build and send request
        frame = HSFZFrame.build_diagnostic(TESTER_ADDRESS, target, uds_data)
        if not quiet:
            logger.debug(f"TX -> ECU 0x{target:02X}: {uds_data.hex().upper()}")

        try:
            self.sock.sendall(frame)
        except Exception as e:
            logger.error(f"Send failed: {e}")
            self._connected = False
            return None

        # Wait for response
        ack_received = False
        end_time = time.time() + timeout

        while time.time() < end_time:
            remaining = max(0.1, end_time - time.time())
            result = self._recv_frame(timeout=remaining)

            if not result:
                continue

            msg_type, payload, raw = result

            if msg_type == HSFZMessageType.ACK or msg_type == HSFZMessageType.CHANNEL_OK:
                ack_received = True
                logger.debug(f"ACK received (type 0x{msg_type:02X})")

            elif msg_type == HSFZMessageType.DIAG_DATA:
                if len(payload) >= 2:
                    src, dst = payload[0], payload[1]
                    uds_resp = payload[2:]
                    if not quiet:
                        logger.debug(f"RX <- ECU 0x{src:02X}: {uds_resp.hex().upper()}")

                    # Check for NRC 0x78 (responsePending) - wait for real response
                    if len(uds_resp) >= 3 and uds_resp[0] == 0x7F and uds_resp[2] == 0x78:
                        if not quiet:
                            logger.debug("Response pending, waiting...")
                        # Extend timeout and continue waiting
                        end_time = time.time() + 5.0
                        continue

                    return uds_resp

            elif msg_type == HSFZMessageType.ALIVE_CHECK:
                self._handle_alive_check()

            elif msg_type == HSFZMessageType.NACK:
                logger.warning("NACK received")
                return None

        if not ack_received and not quiet:
            logger.warning("No ACK received")

        return None

    def send_diagnostic(self, target: int, uds_data: bytes, timeout: float = 3.0, quiet: bool = False) -> Optional[bytes]:
        """Alias for send_uds for compatibility"""
        return self.send_uds(target, uds_data, timeout, quiet)

    def tester_present(self, target: int) -> bool:
        """Send Tester Present to keep ECU awake"""
        resp = self.send_uds(target, bytes([UDSService.TESTER_PRESENT, 0x00]), timeout=2.0)
        return resp is not None and len(resp) > 0 and resp[0] == 0x7E

    def read_did(self, target: int, did: int, quiet: bool = False) -> Optional[bytes]:
        """
        Read Data by Identifier (service 0x22).
        Returns DID value bytes (without header) or None.
        """
        uds_req = bytes([UDSService.READ_DATA_BY_ID, (did >> 8) & 0xFF, did & 0xFF])
        resp = self.send_uds(target, uds_req, quiet=quiet)

        if resp and len(resp) >= 3:
            if resp[0] == 0x62:  # Positive response
                # Check DID matches
                resp_did = (resp[1] << 8) | resp[2]
                if resp_did == did:
                    return resp[3:]
            elif resp[0] == UDSService.NEGATIVE_RESPONSE:
                nrc = resp[2] if len(resp) > 2 else 0
                if not quiet:
                    logger.warning(f"DID 0x{did:04X} negative response NRC: 0x{nrc:02X}")

        return None

    def read_vin(self) -> Optional[str]:
        """Read Vehicle Identification Number from Gateway"""
        data = self.read_did(ECUAddress.GATEWAY, DIDS.VIN)
        if data:
            return data.decode('ascii', errors='ignore').strip('\x00')
        return None

    def scan_ecus(self, addresses: List[int] = None) -> Dict[int, bool]:
        """
        Scan for responding ECUs using Tester Present.
        Returns dict of {address: responding}
        """
        if addresses is None:
            # Default ECU list based on OVMS signalset
            addresses = [
                ECUAddress.GATEWAY,  # 0x10
                ECUAddress.SME,      # 0x07
                ECUAddress.HVPM,     # 0x1A
                ECUAddress.DSC,      # 0x29
                ECUAddress.BDC,      # 0x56
                ECUAddress.KOMBI,    # 0x60
                ECUAddress.ICM,      # 0x63
            ]

        results = {}
        for addr in addresses:
            results[addr] = self.tester_present(addr)
            time.sleep(0.1)  # Small delay between scans

        return results


class TelemetryReader:
    """High-level telemetry reader for BMW i3 (using OVMS signalset DIDs)"""

    def __init__(self, client: HSFZClient):
        self.client = client
        self._cache: Dict[str, Any] = {}
        self._last_update = 0

    def read_battery_soc(self) -> Optional[float]:
        """Read battery state of charge (%) from SME DID 0xDDBC"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_SOC)
        if data and len(data) >= 2:
            # 16-bit value, divide by 10 for percentage
            raw = (data[0] << 8) | data[1]
            return raw / 10.0
        return None

    def read_battery_soc_minmax(self) -> Optional[Dict[str, float]]:
        """Read SOC, SOC max, SOC min from SME DID 0xDDBC"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_SOC)
        if data and len(data) >= 6:
            soc = ((data[0] << 8) | data[1]) / 10.0
            soc_max = ((data[2] << 8) | data[3]) / 10.0
            soc_min = ((data[4] << 8) | data[5]) / 10.0
            return {'soc': soc, 'soc_max': soc_max, 'soc_min': soc_min}
        return None

    def read_battery_voltage(self) -> Optional[float]:
        """Read battery pack voltage (V) from SME DID 0xDD68"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_VOLTAGE)
        if data and len(data) >= 2:
            # 16-bit value, divide by 100 for volts
            raw = (data[0] << 8) | data[1]
            return raw / 100.0
        return None

    def read_battery_current(self) -> Optional[float]:
        """Read battery current (A) from SME DID 0xDD69"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_CURRENT)
        if data and len(data) >= 4:
            # 32-bit signed value, divide by 100 for amps
            raw = (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]
            if raw > 0x7FFFFFFF:
                raw -= 0x100000000
            return raw / 100.0
        return None

    def read_battery_cell_temps(self) -> Optional[Dict[str, float]]:
        """Read cell temp min/max (C) from SME DID 0xDDC0"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_CELL_TEMP)
        if data and len(data) >= 4:
            # Two 16-bit signed values, /100 for celsius
            raw_min = (data[0] << 8) | data[1]
            raw_max = (data[2] << 8) | data[3]
            if raw_min > 32767:
                raw_min -= 65536
            if raw_max > 32767:
                raw_max -= 65536
            return {'temp_min': raw_min / 100.0, 'temp_max': raw_max / 100.0}
        return None

    def read_battery_soh(self) -> Optional[float]:
        """Read battery state of health (%) from SME DID 0x6335"""
        data = self.client.read_did(ECUAddress.SME, DIDS.BATTERY_SOH)
        if data and len(data) >= 4:
            # SOH at byte offset 3 (bix: 24)
            return float(data[3])
        return None

    def read_charging_status(self) -> Optional[Dict[str, Any]]:
        """Read charging info from HVPM DID 0xDE00"""
        data = self.client.read_did(ECUAddress.HVPM, DIDS.HVPM_SOC)
        if data and len(data) >= 5:
            soc = ((data[0] << 8) | data[1]) / 10.0
            min_soc = data[2] / 2.0
            charger_connected = data[3] == 1
            is_charging = data[4] == 1
            return {
                'soc': soc,
                'min_soc': min_soc,
                'charger_connected': charger_connected,
                'is_charging': is_charging,
            }
        return None

    def read_odometer(self) -> Optional[int]:
        """Read odometer (km) from KOMBI DID 0xD10D"""
        data = self.client.read_did(ECUAddress.KOMBI, DIDS.ODOMETER)
        if data and len(data) >= 4:
            # First 32-bit value is primary odometer
            return (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]
        return None

    def read_vehicle_speed(self) -> Optional[float]:
        """Read vehicle speed (km/h) from KOMBI DID 0xD107"""
        data = self.client.read_did(ECUAddress.KOMBI, DIDS.VEHICLE_SPEED)
        if data and len(data) >= 2:
            raw = (data[0] << 8) | data[1]
            return raw / 10.0
        return None

    def read_range(self) -> Optional[Dict[str, int]]:
        """Read estimated range from KOMBI DID 0x420C"""
        data = self.client.read_did(ECUAddress.KOMBI, DIDS.RANGE)
        if data and len(data) >= 6:
            range_eco = (data[0] << 8) | data[1]
            range_comfort = (data[2] << 8) | data[3]
            range_total = (data[4] << 8) | data[5]
            return {'eco': range_eco, 'comfort': range_comfort, 'total': range_total}
        return None

    def read_ambient_temp(self) -> Optional[float]:
        """Read ambient temperature (C) from KOMBI DID 0xD112"""
        data = self.client.read_did(ECUAddress.KOMBI, DIDS.AMBIENT_TEMP)
        if data and len(data) >= 1:
            # /2 - 40 for celsius
            return (data[0] / 2.0) - 40.0
        return None

    def read_door_status(self) -> Optional[Dict[str, bool]]:
        """Read door/lock status from BDC DID 0xDCDD"""
        data = self.client.read_did(ECUAddress.BDC, DIDS.DOOR_STATUS)
        if data and len(data) >= 8:
            return {
                'driver_door': data[0] != 0,
                'passenger_door': data[1] != 0,
                'rear_driver_door': data[2] != 0,
                'rear_passenger_door': data[3] != 0,
                'hood': data[4] != 0,
                'trunk': data[5] != 0,
                'rear_window': data[6] != 0,
                'locked': data[7] != 0,
            }
        return None

    def read_all(self) -> Dict[str, Any]:
        """Read all telemetry values - uses working sources first"""
        # HVPM (0x1A) works for SOC in default session
        charging_data = self.read_charging_status()
        range_data = self.read_range()
        door_data = self.read_door_status()

        # Try SME battery DIDs (may need extended session)
        soc_data = self.read_battery_soc_minmax()
        temp_data = self.read_battery_cell_temps()
        voltage = self.read_battery_voltage()
        current = self.read_battery_current()
        soh = self.read_battery_soh()

        # Use HVPM SOC as fallback if SME fails
        battery_soc = soc_data.get('soc') if soc_data else None
        if battery_soc is None and charging_data:
            battery_soc = charging_data.get('soc')

        telemetry = {
            'timestamp': time.time(),
            'battery': {
                'soc': battery_soc,
                'soc_max': soc_data.get('soc_max') if soc_data else None,
                'soc_min': soc_data.get('soc_min') if soc_data else None,
                'voltage': voltage,
                'current': current,
                'temp_min': temp_data.get('temp_min') if temp_data else None,
                'temp_max': temp_data.get('temp_max') if temp_data else None,
                'soh': soh,
            },
            'charging': charging_data,
            'vehicle': {
                'odometer': self.read_odometer(),
                'speed': self.read_vehicle_speed(),
                'ambient_temp': self.read_ambient_temp(),
                'range_eco': range_data.get('eco') if range_data else None,
                'range_comfort': range_data.get('comfort') if range_data else None,
                'range_total': range_data.get('total') if range_data else None,
            },
            'doors': door_data,
        }
        self._cache = telemetry
        self._last_update = time.time()
        return telemetry

    @property
    def cached(self) -> Dict[str, Any]:
        """Get cached telemetry"""
        return self._cache


# Convenience function
def create_client(ip: str = "169.254.199.99") -> HSFZClient:
    """Create HSFZ client with default settings"""
    return HSFZClient(ip)


if __name__ == '__main__':
    # Simple test
    import sys
    logging.basicConfig(level=logging.DEBUG)

    ip = sys.argv[1] if len(sys.argv) > 1 else "169.254.199.99"

    client = create_client(ip)
    if client.connect():
        print(f"Connected to {ip}")

        # Read VIN
        vin = client.read_vin()
        if vin:
            print(f"VIN: {vin}")

        # Scan ECUs
        print("\nScanning ECUs...")
        ecus = client.scan_ecus()
        for addr, responding in ecus.items():
            status = "OK" if responding else "No response"
            print(f"  ECU 0x{addr:02X}: {status}")

        client.disconnect()
