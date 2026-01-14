#!/usr/bin/env python3
"""
BMW i3 ECU Database
Known ECU addresses, DIDs, and routines for BMW i3 (I01) platform
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable
from enum import IntEnum


@dataclass
class ECUInfo:
    """ECU information container"""
    name: str
    address: int
    description: str = ""
    supports_extended_session: bool = True
    known_dids: List[int] = field(default_factory=list)


@dataclass
class DIDInfo:
    """Data Identifier information"""
    did: int
    name: str
    description: str = ""
    data_length: Optional[int] = None  # None = variable
    parser: Optional[Callable[[bytes], str]] = None
    read_session: int = 0x01  # Minimum session required
    write_session: int = 0x03  # Minimum session for write


# ==================== BMW i3 ECU Addresses ====================
# These are logical addresses used in DoIP/UDS communication

class BMWI3ECU(IntEnum):
    """BMW i3 ECU logical addresses"""
    # Gateway
    ZGW = 0x10       # Central Gateway

    # Body Electronics
    BDC = 0x00       # Body Domain Controller (main body control)
    FEM = 0x21       # Front Electronic Module
    REM = 0x22       # Rear Electronic Module
    FZD = 0x35       # Roof Function Center

    # Powertrain / High Voltage
    EME = 0x07       # Electric Motor Electronics (inverter)
    SME = 0x12       # HV Battery Management (storage management)
    EDM = 0x18       # Electric Drive Module
    KLE = 0x3E       # Convenience Charging Electronics
    EDME = 0x08      # Electric Drive Module Extended

    # Range Extender (REX models only)
    DME = 0x03       # Digital Motor Electronics (ICE control)
    EGS = 0x04       # Electronic Transmission Control

    # Thermal Management
    IHR = 0x2A       # Integrated Heating Regulator
    IHKA = 0x13      # Integrated HVAC Control

    # Driver Assistance / ADAS
    ICM = 0x60       # Integrated Chassis Management
    DSC = 0x03       # Dynamic Stability Control
    EPS = 0x32       # Electric Power Steering

    # Infotainment
    NBT = 0x63       # Navigation/Business Terminal (head unit)
    KAFAS = 0x20     # Camera-based ADAS
    RSE = 0x70       # Rear Seat Entertainment

    # Instrumentation
    KOMBI = 0x28     # Instrument Cluster
    HUD = 0x65       # Head Up Display

    # Charging
    OBC = 0x1A       # On-Board Charger (AC)
    DCDC = 0x1B      # DC-DC Converter
    LEAR = 0x40      # Charging module (some markets)

    # Airbags
    ACSM = 0x06      # Advanced Crash Safety Module

    # Doors/Access
    CAS = 0x01       # Car Access System
    TPMS = 0x36      # Tire Pressure Monitor


# All ECUs to scan
BMW_I3_ECUS: Dict[int, ECUInfo] = {
    BMWI3ECU.ZGW: ECUInfo(
        name="ZGW",
        address=BMWI3ECU.ZGW,
        description="Central Gateway - Main diagnostic router",
        known_dids=[0xF190, 0xF191, 0xF192, 0x2504]
    ),
    BMWI3ECU.BDC: ECUInfo(
        name="BDC",
        address=BMWI3ECU.BDC,
        description="Body Domain Controller - Lights, locks, windows, comfort",
        known_dids=[0xF190, 0xF191, 0xF192, 0x3003, 0x3004, 0x3007]
    ),
    BMWI3ECU.EME: ECUInfo(
        name="EME",
        address=BMWI3ECU.EME,
        description="Electric Motor Electronics - Inverter, motor control",
        known_dids=[0xF190, 0x4800, 0x4801, 0x4810, 0x4830]
    ),
    BMWI3ECU.SME: ECUInfo(
        name="SME",
        address=BMWI3ECU.SME,
        description="Storage Management Electronics - HV Battery BMS",
        known_dids=[0xF190, 0xDD00, 0xDD01, 0xDD02, 0xDD03, 0xDD04, 0xDD05,
                   0xD100, 0xD10C, 0xD10D]
    ),
    BMWI3ECU.KOMBI: ECUInfo(
        name="KOMBI",
        address=BMWI3ECU.KOMBI,
        description="Instrument Cluster - Display, odometer",
        known_dids=[0xF190, 0x2540, 0x2541]
    ),
    BMWI3ECU.NBT: ECUInfo(
        name="NBT",
        address=BMWI3ECU.NBT,
        description="Navigation Business Terminal - Head unit",
        known_dids=[0xF190, 0xF191]
    ),
    BMWI3ECU.IHKA: ECUInfo(
        name="IHKA",
        address=BMWI3ECU.IHKA,
        description="Integrated HVAC Control - Climate",
        known_dids=[0xF190, 0x1000, 0x1003]
    ),
    BMWI3ECU.DSC: ECUInfo(
        name="DSC",
        address=BMWI3ECU.DSC,
        description="Dynamic Stability Control - ABS, traction",
        known_dids=[0xF190, 0xF191]
    ),
    BMWI3ECU.CAS: ECUInfo(
        name="CAS",
        address=BMWI3ECU.CAS,
        description="Car Access System - Keys, immobilizer",
        known_dids=[0xF190, 0x3104]
    ),
    BMWI3ECU.OBC: ECUInfo(
        name="OBC",
        address=BMWI3ECU.OBC,
        description="On-Board Charger - AC charging",
        known_dids=[0xF190, 0x4400, 0x4401]
    ),
    BMWI3ECU.DCDC: ECUInfo(
        name="DCDC",
        address=BMWI3ECU.DCDC,
        description="DC-DC Converter - 12V system power",
        known_dids=[0xF190]
    ),
    BMWI3ECU.ACSM: ECUInfo(
        name="ACSM",
        address=BMWI3ECU.ACSM,
        description="Advanced Crash Safety Module - Airbags",
        known_dids=[0xF190]
    ),
    BMWI3ECU.FEM: ECUInfo(
        name="FEM",
        address=BMWI3ECU.FEM,
        description="Front Electronic Module",
        known_dids=[0xF190]
    ),
    BMWI3ECU.REM: ECUInfo(
        name="REM",
        address=BMWI3ECU.REM,
        description="Rear Electronic Module",
        known_dids=[0xF190]
    ),
}


# ==================== Common BMW DIDs ====================

class CommonDID(IntEnum):
    """Common BMW Data Identifiers"""
    # UDS Standard DIDs
    VIN = 0xF190                    # Vehicle Identification Number
    PART_NUMBER = 0xF187            # ECU Part Number
    HW_VERSION = 0xF191             # Hardware Version
    SW_VERSION = 0xF192             # Software Version
    BOOT_SW_ID = 0xF180             # Boot Software ID
    APP_SW_ID = 0xF181              # Application Software ID
    DATA_SW_ID = 0xF182             # Application Data SW ID
    ECU_SERIAL = 0xF18C             # ECU Serial Number
    ECU_SUPPLIER = 0xF18A           # ECU Supplier
    FINGERPRINT = 0xF184            # Programming Fingerprint


# ==================== SME (Battery) DIDs ====================

class SMEDID(IntEnum):
    """Storage Management Electronics DIDs - HV Battery data"""
    # State of Charge
    SOC_HV = 0xDD00                 # HV Battery State of Charge (%)
    SOC_USER = 0xDD05               # User-visible SOC (%)

    # Voltage/Current
    PACK_VOLTAGE = 0xDD01           # HV Pack Voltage
    PACK_CURRENT = 0xDD02           # HV Pack Current
    CELL_VOLTAGE_MIN = 0xDD03       # Minimum Cell Voltage
    CELL_VOLTAGE_MAX = 0xDD04       # Maximum Cell Voltage

    # Temperature
    TEMP_MAX = 0xD10C               # Maximum Cell Temperature
    TEMP_MIN = 0xD10D               # Minimum Cell Temperature

    # Capacity/Health
    ENERGY_CAPACITY = 0xD100        # Available Energy Capacity
    REMAINING_RANGE = 0xDD10        # Estimated Remaining Range

    # Cell balancing
    CELL_VOLTAGES = 0xDE00          # All cell voltages (large data)


# ==================== EME (Motor) DIDs ====================

class EMEDID(IntEnum):
    """Electric Motor Electronics DIDs"""
    MOTOR_TEMP = 0x4800             # Motor Temperature
    INVERTER_TEMP = 0x4801          # Inverter Temperature
    MOTOR_RPM = 0x4810              # Motor Speed RPM
    MOTOR_TORQUE = 0x4820           # Motor Torque
    POWER_OUTPUT = 0x4830           # Power Output


# ==================== KOMBI (Cluster) DIDs ====================

class KOMBIDID(IntEnum):
    """Instrument Cluster DIDs"""
    ODOMETER = 0x2540               # Total mileage
    TRIP_A = 0x2541                 # Trip A distance
    TRIP_B = 0x2542                 # Trip B distance
    SPEED = 0x2504                  # Current speed


# ==================== BDC (Body) DIDs ====================

class BDCDID(IntEnum):
    """Body Domain Controller DIDs"""
    DOOR_STATUS = 0x3003            # Door open/close status
    WINDOW_STATUS = 0x3004          # Window positions
    LOCK_STATUS = 0x3007            # Lock state
    LIGHT_STATUS = 0x3010           # Exterior lighting


# ==================== Routine IDs ====================

class BMWRoutineID(IntEnum):
    """BMW Routine Control IDs (0x31 service)"""
    # Lights
    FLASH_LIGHTS = 0x3000           # Flash exterior lights
    HIGH_BEAM_FLASH = 0x3001        # Flash high beams

    # Horn
    HORN_BRIEF = 0x3010             # Brief horn activation

    # Locks
    LOCK_DOORS = 0x3020             # Lock all doors
    UNLOCK_DOORS = 0x3021           # Unlock all doors

    # Windows
    WINDOW_DRIVER_UP = 0x3030       # Close driver window
    WINDOW_DRIVER_DOWN = 0x3031     # Open driver window
    WINDOW_ALL_UP = 0x3040          # Close all windows
    WINDOW_ALL_DOWN = 0x3041        # Open all windows

    # Climate
    PRECONDITION_START = 0x4000     # Start preconditioning
    PRECONDITION_STOP = 0x4001      # Stop preconditioning

    # Diagnostics
    CHECKSUM_CALC = 0xFF00          # Calculate checksum
    CLEAR_ADAPTATION = 0xFF01       # Clear adaptation values


# ==================== Data Parsers ====================

def parse_vin(data: bytes) -> str:
    """Parse VIN from raw bytes"""
    return data.decode('ascii', errors='ignore').strip('\x00')


def parse_soc(data: bytes) -> str:
    """Parse SOC percentage"""
    if len(data) >= 1:
        return f"{data[0]}%"
    return "N/A"


def parse_voltage(data: bytes) -> str:
    """Parse voltage (usually 2 bytes, 0.1V resolution)"""
    if len(data) >= 2:
        value = int.from_bytes(data[:2], 'big') / 10.0
        return f"{value:.1f}V"
    return "N/A"


def parse_current(data: bytes) -> str:
    """Parse current (signed, 0.1A resolution)"""
    if len(data) >= 2:
        value = int.from_bytes(data[:2], 'big', signed=True) / 10.0
        return f"{value:.1f}A"
    return "N/A"


def parse_temperature(data: bytes) -> str:
    """Parse temperature (offset by 40, degC)"""
    if len(data) >= 1:
        value = data[0] - 40
        return f"{value}°C"
    return "N/A"


def parse_rpm(data: bytes) -> str:
    """Parse motor RPM"""
    if len(data) >= 2:
        value = int.from_bytes(data[:2], 'big')
        return f"{value} RPM"
    return "N/A"


def parse_odometer(data: bytes) -> str:
    """Parse odometer (3 bytes, km or miles)"""
    if len(data) >= 3:
        value = int.from_bytes(data[:3], 'big')
        return f"{value} km"
    return "N/A"


# DID information database with parsers
DID_DATABASE: Dict[int, DIDInfo] = {
    # Standard IDs
    CommonDID.VIN: DIDInfo(
        did=CommonDID.VIN,
        name="VIN",
        description="Vehicle Identification Number",
        data_length=17,
        parser=parse_vin
    ),
    CommonDID.PART_NUMBER: DIDInfo(
        did=CommonDID.PART_NUMBER,
        name="Part Number",
        description="ECU Part Number"
    ),
    CommonDID.HW_VERSION: DIDInfo(
        did=CommonDID.HW_VERSION,
        name="Hardware Version",
        description="ECU Hardware Version"
    ),
    CommonDID.SW_VERSION: DIDInfo(
        did=CommonDID.SW_VERSION,
        name="Software Version",
        description="ECU Software Version"
    ),

    # Battery DIDs
    SMEDID.SOC_HV: DIDInfo(
        did=SMEDID.SOC_HV,
        name="HV Battery SOC",
        description="High Voltage Battery State of Charge",
        parser=parse_soc
    ),
    SMEDID.PACK_VOLTAGE: DIDInfo(
        did=SMEDID.PACK_VOLTAGE,
        name="Pack Voltage",
        description="HV Battery Pack Voltage",
        parser=parse_voltage
    ),
    SMEDID.PACK_CURRENT: DIDInfo(
        did=SMEDID.PACK_CURRENT,
        name="Pack Current",
        description="HV Battery Pack Current",
        parser=parse_current
    ),
    SMEDID.CELL_VOLTAGE_MIN: DIDInfo(
        did=SMEDID.CELL_VOLTAGE_MIN,
        name="Min Cell Voltage",
        description="Lowest Cell Voltage",
        parser=parse_voltage
    ),
    SMEDID.CELL_VOLTAGE_MAX: DIDInfo(
        did=SMEDID.CELL_VOLTAGE_MAX,
        name="Max Cell Voltage",
        description="Highest Cell Voltage",
        parser=parse_voltage
    ),
    SMEDID.TEMP_MAX: DIDInfo(
        did=SMEDID.TEMP_MAX,
        name="Max Battery Temp",
        description="Maximum Cell Temperature",
        parser=parse_temperature
    ),
    SMEDID.TEMP_MIN: DIDInfo(
        did=SMEDID.TEMP_MIN,
        name="Min Battery Temp",
        description="Minimum Cell Temperature",
        parser=parse_temperature
    ),

    # Motor DIDs
    EMEDID.MOTOR_TEMP: DIDInfo(
        did=EMEDID.MOTOR_TEMP,
        name="Motor Temp",
        description="Electric Motor Temperature",
        parser=parse_temperature
    ),
    EMEDID.INVERTER_TEMP: DIDInfo(
        did=EMEDID.INVERTER_TEMP,
        name="Inverter Temp",
        description="Inverter Temperature",
        parser=parse_temperature
    ),
    EMEDID.MOTOR_RPM: DIDInfo(
        did=EMEDID.MOTOR_RPM,
        name="Motor RPM",
        description="Motor Speed",
        parser=parse_rpm
    ),

    # Cluster DIDs
    KOMBIDID.ODOMETER: DIDInfo(
        did=KOMBIDID.ODOMETER,
        name="Odometer",
        description="Total Distance",
        parser=parse_odometer
    ),
}


# ==================== Security Access Algorithms ====================

def bmw_security_algo_basic(seed: bytes, level: int = 0x01) -> bytes:
    """
    Basic BMW security algorithm (older ECUs)
    This is a placeholder - actual algorithm varies by ECU

    For real implementation, you may need to reverse engineer
    the specific ECU's algorithm or use known algorithms from
    tools like E-Sys or ISTA.
    """
    if len(seed) == 2:
        # 16-bit seed
        seed_val = int.from_bytes(seed, 'big')
        # Simple XOR with level-dependent key (example only)
        key_val = seed_val ^ (0x9876 + level * 0x1111)
        return key_val.to_bytes(2, 'big')
    elif len(seed) == 4:
        # 32-bit seed
        seed_val = int.from_bytes(seed, 'big')
        key_val = seed_val ^ 0xDEADBEEF
        return key_val.to_bytes(4, 'big')
    return seed  # Return unchanged if unknown format


def bmw_security_algo_xor_rotate(seed: bytes) -> bytes:
    """
    XOR + Rotate algorithm used by some BMW ECUs
    """
    if len(seed) != 4:
        return seed

    key = bytearray(4)
    for i in range(4):
        key[i] = seed[i] ^ 0xAA

    # Rotate left by 1
    carry = (key[0] >> 7) & 0x01
    for i in range(3):
        key[i] = ((key[i] << 1) | (key[i+1] >> 7)) & 0xFF
    key[3] = ((key[3] << 1) | carry) & 0xFF

    return bytes(key)


# ECU address scan range
ECU_SCAN_RANGE = list(range(0x00, 0x80))  # Common ECU address range


# ==================== I3 Specific Configuration ====================

BMW_I3_CONFIG = {
    "model": "BMW i3 (I01)",
    "platform": "I01",
    "years": "2014-2022",
    "gateway_address": 0x10,
    "enet_ip_range": "169.254.0.0/16",
    "default_gateway_ip": "169.254.10.10",
    "diagnostic_port": 13400,

    # Known good ECUs for initial connection test
    "test_ecus": [
        BMWI3ECU.ZGW,   # Gateway should always respond
        BMWI3ECU.BDC,   # Body controller
        BMWI3ECU.SME,   # Battery (should be online if ignition on)
    ],

    # DIDs that are safe to read in default session
    "safe_dids": [
        CommonDID.VIN,
        CommonDID.PART_NUMBER,
        CommonDID.HW_VERSION,
        CommonDID.SW_VERSION,
    ],

    # DIDs that require extended session
    "extended_session_dids": [
        SMEDID.SOC_HV,
        SMEDID.PACK_VOLTAGE,
        SMEDID.PACK_CURRENT,
        EMEDID.MOTOR_TEMP,
    ],
}
