#!/usr/bin/env python3
"""
BMW i3 Coding Parameters Database

Comprehensive database of BMW i3 coding parameters with:
- Raw German parameter names
- English translations
- Descriptions of what each parameter does
- Enumerated values with descriptions
- Data types, scales, and units

Usage:
    from bmw_i3_coding_params import CODING_PARAMETERS, get_parameter, get_ecu_parameters

    # Get all parameters for an ECU
    eme_params = get_ecu_parameters("EME")

    # Get specific parameter
    torque_limit = get_parameter("EME", "MOTOR_TORQUE_LIMIT")
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Union
from enum import IntEnum


# ============================================================================
# ECU Identifiers
# ============================================================================

class ECU(IntEnum):
    """BMW i3 ECU addresses"""
    BDC = 0x00      # Body Domain Controller
    CAS = 0x01      # Car Access System
    DSC = 0x03      # Dynamic Stability Control
    ACSM = 0x06     # Airbag Control Module
    SME = 0x07      # Battery Management (Speicher Management Elektronik)
    VCM = 0x08      # Vehicle Control Module (REX control logic)
    EKP = 0x0A      # Electric Fuel Pump (Range Extender)
    ZGW = 0x10      # Central Gateway (Zentrales Gateway)
    DME = 0x11      # Digital Motor Electronics (REX Engine ECU)
    EME = 0x12      # Electric Motor Electronics
    IHKA = 0x13     # Climate Control (Integrierte Heizung Klima Automatik)
    REMS = 0x14     # Range Extender Motor Control
    REX_GEN = 0x15  # REX Generator Controller
    OBC = 0x1A      # On-Board Charger
    DCDC = 0x1B     # DC-DC Converter
    HVPM = 0x1C     # High Voltage Power Module
    KOMBI = 0x28    # Instrument Cluster (Kombiinstrument)
    FRM = 0x2A      # Footwell Module
    EPS = 0x32      # Electric Power Steering
    NBT = 0x40      # Navigation Business Terminal (Head Unit)
    ICM = 0x60      # Integrated Chassis Management
    TCB = 0x63      # Telematics Communication Box


# ============================================================================
# Parameter Data Types
# ============================================================================

@dataclass
class EnumValue:
    """Single enumerated value option"""
    value: int
    name: str
    description: str


@dataclass
class CodingParameter:
    """Complete coding parameter definition"""
    # Identification
    raw_name: str           # Original German name (e.g., "EME_Torque_Max")
    english_name: str       # English translation
    param_id: str          # Unique parameter ID

    # Description
    description: str        # What this parameter does
    category: str          # Grouping category

    # Technical details
    ecu: int               # ECU address
    did: int               # Data Identifier
    byte_offset: int = 0   # Byte offset within DID response
    bit_offset: int = 0    # Bit offset within byte
    bit_length: int = 8    # Number of bits

    # Data format
    data_type: str = "uint8"  # uint8, uint16, uint32, int16, int32, ascii
    scale: float = 1.0     # Divide raw value by this
    offset: float = 0.0    # Add this after scaling
    unit: str = ""         # Physical unit

    # Value constraints
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    factory_value: Optional[Any] = None

    # Enumerated values (if applicable)
    enum_values: Optional[List[EnumValue]] = None

    # Writability
    writable: bool = True
    requires_session: int = 0x03  # Extended by default
    requires_security: Optional[int] = None

    # Safety
    warning: Optional[str] = None
    safety_critical: bool = False


# ============================================================================
# Coding Parameters Database
# ============================================================================

CODING_PARAMETERS: Dict[str, Dict[str, CodingParameter]] = {

    # ========================================================================
    # EME - Electric Motor Electronics
    # ========================================================================
    "EME": {
        "MOTOR_TORQUE_LIMIT": CodingParameter(
            raw_name="EME_Torque_Max",
            english_name="Maximum Motor Torque",
            param_id="EME_TORQUE_MAX",
            description="Maximum torque the electric motor can deliver. Factory limit protects motor and inverter from thermal damage.",
            category="Performance",
            ecu=ECU.EME,
            did=0x2001,
            data_type="uint16",
            scale=10.0,
            unit="Nm",
            min_value=0,
            max_value=350,
            factory_value=250,
            writable=True,
            requires_security=0x11,
            warning="Values above factory limit may damage motor windings or inverter. Monitor temperatures closely.",
            safety_critical=True
        ),

        "MOTOR_POWER_LIMIT": CodingParameter(
            raw_name="EME_Power_Max",
            english_name="Maximum Motor Power",
            param_id="EME_POWER_MAX",
            description="Maximum power output from the electric motor. Limited by battery discharge rate and inverter capacity.",
            category="Performance",
            ecu=ECU.EME,
            did=0x2002,
            data_type="uint16",
            scale=10.0,
            unit="kW",
            min_value=0,
            max_value=150,
            factory_value=125,
            writable=True,
            requires_security=0x11,
            warning="Higher values increase thermal stress on all HV components.",
            safety_critical=True
        ),

        "MOTOR_RPM_LIMIT": CodingParameter(
            raw_name="EME_Drehzahl_Max",
            english_name="Maximum Motor RPM",
            param_id="EME_RPM_MAX",
            description="Maximum rotational speed of the electric motor. Affects top speed.",
            category="Performance",
            ecu=ECU.EME,
            did=0x2003,
            data_type="uint16",
            scale=1.0,
            unit="RPM",
            min_value=0,
            max_value=12000,
            factory_value=11400,
            writable=True,
            requires_security=0x11,
            warning="Exceeding design limits may cause mechanical failure.",
            safety_critical=True
        ),

        "REGEN_TORQUE_MAX": CodingParameter(
            raw_name="EME_Rekuperation_Torque_Max",
            english_name="Maximum Regeneration Torque",
            param_id="EME_REGEN_TORQUE",
            description="Maximum braking torque during regenerative braking. Higher values provide stronger one-pedal driving feel.",
            category="Performance",
            ecu=ECU.EME,
            did=0x2004,
            data_type="uint16",
            scale=10.0,
            unit="Nm",
            min_value=0,
            max_value=150,
            factory_value=70,
            writable=True,
            requires_security=0x11
        ),

        "REGEN_BRAKE_MODE": CodingParameter(
            raw_name="EME_Rekuperation_Stufe",
            english_name="Regenerative Braking Level",
            param_id="EME_REGEN_MODE",
            description="Default regenerative braking intensity when driving mode is not overriding.",
            category="Driving Dynamics",
            ecu=ECU.EME,
            did=0x2050,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Low", "Minimal regeneration, coasting feel like conventional car"),
                EnumValue(1, "Medium", "Moderate regeneration, balanced driving feel"),
                EnumValue(2, "High", "Strong regeneration, aggressive one-pedal driving")
            ]
        ),

        "CREEP_MODE": CodingParameter(
            raw_name="EME_Kriechen_Aktiv",
            english_name="Creep Mode",
            param_id="EME_CREEP",
            description="Vehicle creeps forward when brake is released, like automatic transmission.",
            category="Driving Dynamics",
            ecu=ECU.EME,
            did=0x2051,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No creep - vehicle stays stationary"),
                EnumValue(1, "Enabled", "Creep when brake released")
            ]
        ),

        "MOTOR_DERATING_TEMP": CodingParameter(
            raw_name="EME_Derating_Temp",
            english_name="Motor Derating Temperature",
            param_id="EME_DERATE_TEMP",
            description="Motor temperature at which power derating begins. Lower values provide more thermal protection.",
            category="Thermal Management",
            ecu=ECU.EME,
            did=0x2005,
            data_type="uint8",
            unit="C",
            min_value=80,
            max_value=150,
            factory_value=120,
            writable=True,
            requires_security=0x11,
            warning="Increasing may cause permanent motor damage.",
            safety_critical=True
        ),

        "INVERTER_DERATING_TEMP": CodingParameter(
            raw_name="EME_Inverter_Derating_Temp",
            english_name="Inverter Derating Temperature",
            param_id="EME_INV_DERATE_TEMP",
            description="Inverter temperature at which power derating begins.",
            category="Thermal Management",
            ecu=ECU.EME,
            did=0x2006,
            data_type="uint8",
            unit="C",
            min_value=60,
            max_value=120,
            factory_value=85,
            writable=True,
            requires_security=0x11,
            warning="Increasing may cause inverter IGBT failure.",
            safety_critical=True
        ),

        "LAUNCH_CONTROL": CodingParameter(
            raw_name="EME_Launch_Control_Aktiv",
            english_name="Launch Control",
            param_id="EME_LAUNCH",
            description="Enable launch control functionality for maximum acceleration from standstill.",
            category="Performance",
            ecu=ECU.EME,
            did=0x2060,
            data_type="uint8",
            factory_value=0,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Disabled", "Normal launch behavior"),
                EnumValue(1, "Enabled", "Launch control available")
            ]
        ),
    },

    # ========================================================================
    # SME - Battery Management System
    # ========================================================================
    "SME": {
        "REX_SOC_THRESHOLD": CodingParameter(
            raw_name="SME_REX_SOC_Schwelle",
            english_name="Range Extender Activation SOC",
            param_id="SME_REX_THRESHOLD",
            description="Battery state of charge at which Range Extender automatically starts. The BREX hack sets this to 75% for hold mode.",
            category="Range Extender",
            ecu=ECU.SME,
            did=0xDD80,
            data_type="uint16",
            scale=10.0,
            unit="%",
            min_value=5.0,
            max_value=75.0,
            factory_value=6.5,
            writable=True,
            requires_security=0x11,
            warning="Setting above 75% not recommended. High values may affect battery longevity."
        ),

        "CHARGE_CURRENT_AC_MAX": CodingParameter(
            raw_name="SME_Ladestrom_AC_Max",
            english_name="Maximum AC Charging Current",
            param_id="SME_AC_CURRENT",
            description="Maximum current draw during AC charging. Limited by on-board charger capacity.",
            category="Charging",
            ecu=ECU.SME,
            did=0xDD90,
            byte_offset=0,
            data_type="uint16",
            scale=10.0,
            unit="A",
            min_value=6,
            max_value=32,
            factory_value=16,
            writable=True,
            requires_security=0x11
        ),

        "CHARGE_CURRENT_DC_MAX": CodingParameter(
            raw_name="SME_Ladestrom_DC_Max",
            english_name="Maximum DC Charging Current",
            param_id="SME_DC_CURRENT",
            description="Maximum current during DC fast charging. Limited by battery thermal management.",
            category="Charging",
            ecu=ECU.SME,
            did=0xDD90,
            byte_offset=2,
            data_type="uint16",
            scale=10.0,
            unit="A",
            min_value=0,
            max_value=200,
            factory_value=125,
            writable=True,
            requires_security=0x11,
            warning="High values may cause battery degradation over time.",
            safety_critical=True
        ),

        "CELL_VOLTAGE_MIN": CodingParameter(
            raw_name="SME_Zelle_Spannung_Min",
            english_name="Minimum Cell Voltage Limit",
            param_id="SME_CELL_MIN",
            description="Minimum allowed cell voltage before low voltage cutoff. Protects cells from over-discharge damage.",
            category="Battery Protection",
            ecu=ECU.SME,
            did=0xDD81,
            byte_offset=0,
            data_type="uint16",
            scale=1000.0,
            unit="V",
            min_value=2.5,
            max_value=3.2,
            factory_value=2.8,
            writable=True,
            requires_security=0x11,
            warning="Values below 2.7V may cause permanent cell damage.",
            safety_critical=True
        ),

        "CELL_VOLTAGE_MAX": CodingParameter(
            raw_name="SME_Zelle_Spannung_Max",
            english_name="Maximum Cell Voltage Limit",
            param_id="SME_CELL_MAX",
            description="Maximum allowed cell voltage during charging. Protects cells from overcharge damage.",
            category="Battery Protection",
            ecu=ECU.SME,
            did=0xDD81,
            byte_offset=2,
            data_type="uint16",
            scale=1000.0,
            unit="V",
            min_value=4.0,
            max_value=4.25,
            factory_value=4.15,
            writable=True,
            requires_security=0x11,
            warning="Values above 4.2V may cause thermal runaway risk.",
            safety_critical=True
        ),

        "DISCHARGE_CURRENT_MAX": CodingParameter(
            raw_name="SME_Entladestrom_Max",
            english_name="Maximum Discharge Current",
            param_id="SME_DISCHARGE_MAX",
            description="Maximum battery discharge current. Limits motor power draw.",
            category="Battery Protection",
            ecu=ECU.SME,
            did=0xDD82,
            data_type="uint16",
            scale=10.0,
            unit="A",
            min_value=100,
            max_value=400,
            factory_value=300,
            writable=True,
            requires_security=0x11,
            safety_critical=True
        ),

        "SOC_DISPLAY_OFFSET": CodingParameter(
            raw_name="SME_SOC_Anzeige_Offset",
            english_name="SOC Display Offset",
            param_id="SME_SOC_OFFSET",
            description="Offset between real SOC and displayed SOC. Buffer prevents showing 0% before cutoff.",
            category="Display",
            ecu=ECU.SME,
            did=0xDD83,
            data_type="int8",
            unit="%",
            min_value=-10,
            max_value=10,
            factory_value=3,
            writable=True,
            requires_security=0x11
        ),

        "PRECONDITIONING_ENABLED": CodingParameter(
            raw_name="SME_Vorkonditionierung_Aktiv",
            english_name="Battery Preconditioning",
            param_id="SME_PRECONDITION",
            description="Enable battery preconditioning before DC fast charging for optimal charging speed.",
            category="Charging",
            ecu=ECU.SME,
            did=0xDD91,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No preconditioning"),
                EnumValue(1, "Enabled", "Precondition when navigating to charger")
            ]
        ),
    },

    # ========================================================================
    # KOMBI - Instrument Cluster
    # ========================================================================
    "KOMBI": {
        "SPEED_LIMIT": CodingParameter(
            raw_name="KOMBI_Geschwindigkeit_Max",
            english_name="Vehicle Speed Limit",
            param_id="KOMBI_SPEED_LIMIT",
            description="Maximum vehicle speed limiter. Factory limit varies by market.",
            category="Speed",
            ecu=ECU.KOMBI,
            did=0x2020,
            data_type="uint16",
            unit="km/h",
            min_value=0,
            max_value=200,
            factory_value=150,
            writable=True,
            requires_security=0x11
        ),

        "SPEED_WARNING": CodingParameter(
            raw_name="KOMBI_Geschwindigkeit_Warnung",
            english_name="Speed Warning Threshold",
            param_id="KOMBI_SPEED_WARN",
            description="Speed at which audible warning chime sounds.",
            category="Speed",
            ecu=ECU.KOMBI,
            did=0x2021,
            data_type="uint16",
            unit="km/h",
            min_value=0,
            max_value=200,
            factory_value=120,
            writable=True
        ),

        "UNIT_SYSTEM": CodingParameter(
            raw_name="KOMBI_Einheiten",
            english_name="Display Unit System",
            param_id="KOMBI_UNITS",
            description="Unit system shown on instrument cluster and infotainment.",
            category="Display",
            ecu=ECU.KOMBI,
            did=0x2030,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Metric", "Kilometers, Celsius, liters"),
                EnumValue(1, "Imperial", "Miles, Fahrenheit, gallons")
            ]
        ),

        "DATE_FORMAT": CodingParameter(
            raw_name="KOMBI_Datum_Format",
            english_name="Date Format",
            param_id="KOMBI_DATE_FMT",
            description="Date display format on cluster and infotainment.",
            category="Display",
            ecu=ECU.KOMBI,
            did=0x2031,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "DD.MM.YYYY", "European format"),
                EnumValue(1, "MM/DD/YYYY", "US format"),
                EnumValue(2, "YYYY-MM-DD", "ISO format")
            ]
        ),

        "TIME_FORMAT": CodingParameter(
            raw_name="KOMBI_Zeit_Format",
            english_name="Time Format",
            param_id="KOMBI_TIME_FMT",
            description="Time display format.",
            category="Display",
            ecu=ECU.KOMBI,
            did=0x2032,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "24-hour", "24-hour clock"),
                EnumValue(1, "12-hour", "12-hour with AM/PM")
            ]
        ),

        "EFFICIENCY_DISPLAY": CodingParameter(
            raw_name="KOMBI_Effizienz_Anzeige",
            english_name="Efficiency Display Mode",
            param_id="KOMBI_EFFICIENCY",
            description="How efficiency information is displayed.",
            category="Display",
            ecu=ECU.KOMBI,
            did=0x2040,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "kWh/100km", "Energy per distance"),
                EnumValue(1, "km/kWh", "Distance per energy"),
                EnumValue(2, "Wh/km", "Watt-hours per kilometer")
            ]
        ),

        "NEEDLE_SWEEP": CodingParameter(
            raw_name="KOMBI_Zeiger_Sweep",
            english_name="Startup Needle Sweep",
            param_id="KOMBI_SWEEP",
            description="Gauge needles sweep on startup for visual effect.",
            category="Display",
            ecu=ECU.KOMBI,
            did=0x2041,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No sweep animation"),
                EnumValue(1, "Enabled", "Needles sweep on startup")
            ]
        ),
    },

    # ========================================================================
    # BDC - Body Domain Controller
    # ========================================================================
    "BDC": {
        "DAYTIME_RUNNING_LIGHTS": CodingParameter(
            raw_name="BDC_TFL_Aktiv",
            english_name="Daytime Running Lights",
            param_id="BDC_DRL",
            description="Automatic daytime running lights when vehicle is running.",
            category="Lighting",
            ecu=ECU.BDC,
            did=0x3100,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "DRL off"),
                EnumValue(1, "Enabled", "DRL on during daytime")
            ]
        ),

        "WELCOME_LIGHTS": CodingParameter(
            raw_name="BDC_Willkommenslicht",
            english_name="Welcome Lights",
            param_id="BDC_WELCOME",
            description="Exterior lights illuminate briefly when approaching with key.",
            category="Lighting",
            ecu=ECU.BDC,
            did=0x3101,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No welcome lights"),
                EnumValue(1, "Enabled", "Welcome lights on approach")
            ]
        ),

        "LEAVING_HOME_LIGHTS": CodingParameter(
            raw_name="BDC_Leavinghome_Zeit",
            english_name="Leaving Home Light Duration",
            param_id="BDC_LEAVING_HOME",
            description="Duration headlights stay on after locking vehicle.",
            category="Lighting",
            ecu=ECU.BDC,
            did=0x3102,
            data_type="uint8",
            unit="s",
            min_value=0,
            max_value=120,
            factory_value=30,
            writable=True
        ),

        "COMING_HOME_LIGHTS": CodingParameter(
            raw_name="BDC_Cominghome_Zeit",
            english_name="Coming Home Light Duration",
            param_id="BDC_COMING_HOME",
            description="Duration interior lights stay on after parking.",
            category="Lighting",
            ecu=ECU.BDC,
            did=0x3103,
            data_type="uint8",
            unit="s",
            min_value=0,
            max_value=120,
            factory_value=60,
            writable=True
        ),

        "FOLD_MIRRORS_ON_LOCK": CodingParameter(
            raw_name="BDC_Spiegel_Anklappen",
            english_name="Fold Mirrors on Lock",
            param_id="BDC_MIRROR_FOLD",
            description="Automatically fold mirrors when vehicle is locked.",
            category="Mirrors",
            ecu=ECU.BDC,
            did=0x3110,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Mirrors stay extended"),
                EnumValue(1, "Enabled", "Mirrors fold when locked")
            ]
        ),

        "UNFOLD_MIRRORS_ON_UNLOCK": CodingParameter(
            raw_name="BDC_Spiegel_Ausklappen",
            english_name="Unfold Mirrors on Unlock",
            param_id="BDC_MIRROR_UNFOLD",
            description="Automatically unfold mirrors when vehicle is unlocked.",
            category="Mirrors",
            ecu=ECU.BDC,
            did=0x3111,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Manual unfold required"),
                EnumValue(1, "Enabled", "Mirrors unfold when unlocked")
            ]
        ),

        "COMFORT_ENTRY": CodingParameter(
            raw_name="BDC_Komfortzugang",
            english_name="Comfort Access",
            param_id="BDC_COMFORT_ACCESS",
            description="Keyless entry and start functionality.",
            category="Access",
            ecu=ECU.BDC,
            did=0x3120,
            data_type="uint8",
            factory_value=2,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Keyless disabled"),
                EnumValue(1, "Entry Only", "Keyless unlock only"),
                EnumValue(2, "Full", "Keyless entry and start")
            ]
        ),

        "LOCK_HORN_CONFIRM": CodingParameter(
            raw_name="BDC_Hupe_Quittierung",
            english_name="Horn Lock Confirmation",
            param_id="BDC_LOCK_HORN",
            description="Short horn beep when locking vehicle.",
            category="Sound",
            ecu=ECU.BDC,
            did=0x3130,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No horn on lock"),
                EnumValue(1, "Enabled", "Horn beeps on lock")
            ]
        ),

        "LOCK_FLASH_CONFIRM": CodingParameter(
            raw_name="BDC_Blinker_Quittierung",
            english_name="Indicator Lock Confirmation",
            param_id="BDC_LOCK_FLASH",
            description="Indicators flash when locking vehicle.",
            category="Lighting",
            ecu=ECU.BDC,
            did=0x3131,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No flash on lock"),
                EnumValue(1, "Single", "One flash"),
                EnumValue(2, "Double", "Two flashes"),
                EnumValue(3, "Triple", "Three flashes")
            ]
        ),

        "WINDOW_CLOSE_ON_LOCK": CodingParameter(
            raw_name="BDC_Fenster_Schliessen_Lock",
            english_name="Close Windows on Lock",
            param_id="BDC_WINDOW_LOCK",
            description="Automatically close windows when locking with key hold.",
            category="Windows",
            ecu=ECU.BDC,
            did=0x3140,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Windows stay open"),
                EnumValue(1, "Enabled", "Close windows on key hold")
            ]
        ),

        "ONE_TOUCH_LANE_CHANGE": CodingParameter(
            raw_name="BDC_Blinker_Antippen",
            english_name="One-Touch Turn Signal",
            param_id="BDC_LANE_CHANGE",
            description="Number of indicator flashes for lane change tap.",
            category="Indicators",
            ecu=ECU.BDC,
            did=0x3150,
            data_type="uint8",
            min_value=1,
            max_value=7,
            factory_value=3,
            writable=True
        ),

        "SEAT_BELT_WARNING": CodingParameter(
            raw_name="BDC_Gurtwarnung",
            english_name="Seat Belt Warning",
            param_id="BDC_SEATBELT",
            description="Seat belt reminder chime behavior.",
            category="Safety",
            ecu=ECU.BDC,
            did=0x3160,
            data_type="uint8",
            factory_value=2,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No warning (not recommended)"),
                EnumValue(1, "Visual Only", "Dash indicator only"),
                EnumValue(2, "Full", "Visual and audible warning")
            ]
        ),

        "ELECTRIC_SEAT_MEMORY": CodingParameter(
            raw_name="BDC_Sitzspeicher",
            english_name="Seat Position Memory",
            param_id="BDC_SEAT_MEMORY",
            description="Remember seat position for each key fob.",
            category="Comfort",
            ecu=ECU.BDC,
            did=0x3170,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No memory"),
                EnumValue(1, "Enabled", "Remember position per key")
            ]
        ),
    },

    # ========================================================================
    # NBT - Navigation Business Terminal (Head Unit)
    # ========================================================================
    "NBT": {
        "LEGAL_DISCLAIMER": CodingParameter(
            raw_name="NBT_Rechtshinweis",
            english_name="Startup Legal Disclaimer",
            param_id="NBT_DISCLAIMER",
            description="Legal disclaimer screen shown on every startup.",
            category="Startup",
            ecu=ECU.NBT,
            did=0x4000,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No disclaimer"),
                EnumValue(1, "Enabled", "Show disclaimer")
            ]
        ),

        "VIDEO_IN_MOTION": CodingParameter(
            raw_name="NBT_Video_Fahrt",
            english_name="Video Playback While Driving",
            param_id="NBT_VIM",
            description="Allow video playback on screen while vehicle is moving.",
            category="Media",
            ecu=ECU.NBT,
            did=0x4010,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Video blocked while driving"),
                EnumValue(1, "Enabled", "Video allowed while driving")
            ],
            warning="For passenger use only. Driver distraction is dangerous."
        ),

        "NAVIGATION_SPEED_CAMERA": CodingParameter(
            raw_name="NBT_Blitzer_Warnung",
            english_name="Speed Camera Alerts",
            param_id="NBT_SPEED_CAM",
            description="Show speed camera warnings in navigation.",
            category="Navigation",
            ecu=ECU.NBT,
            did=0x4020,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No camera alerts"),
                EnumValue(1, "Enabled", "Show camera locations")
            ]
        ),

        "NAVIGATION_VOICE_VOLUME": CodingParameter(
            raw_name="NBT_Navi_Stimme_Laut",
            english_name="Navigation Voice Volume",
            param_id="NBT_NAV_VOL",
            description="Navigation voice guidance volume level.",
            category="Navigation",
            ecu=ECU.NBT,
            did=0x4021,
            data_type="uint8",
            min_value=0,
            max_value=100,
            factory_value=50,
            writable=True
        ),

        "STARTUP_ANIMATION": CodingParameter(
            raw_name="NBT_Start_Animation",
            english_name="Startup Animation",
            param_id="NBT_STARTUP_ANIM",
            description="BMW startup animation on iDrive screen.",
            category="Startup",
            ecu=ECU.NBT,
            did=0x4001,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Skip animation"),
                EnumValue(1, "Enabled", "Show BMW animation")
            ]
        ),

        "SPORT_DISPLAYS": CodingParameter(
            raw_name="NBT_Sport_Anzeigen",
            english_name="Sport Displays",
            param_id="NBT_SPORT_DISPLAY",
            description="Enable sport mode specific displays (power/torque meters).",
            category="Display",
            ecu=ECU.NBT,
            did=0x4030,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No sport displays"),
                EnumValue(1, "Enabled", "Show sport gauges")
            ]
        ),

        "DEVELOPER_MENU": CodingParameter(
            raw_name="NBT_Entwickler_Menu",
            english_name="Developer Menu",
            param_id="NBT_DEV_MENU",
            description="Access to hidden developer/engineering menu.",
            category="System",
            ecu=ECU.NBT,
            did=0x4040,
            data_type="uint8",
            factory_value=0,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Disabled", "Hidden"),
                EnumValue(1, "Enabled", "Accessible via iDrive")
            ]
        ),
    },

    # ========================================================================
    # IHKA - Climate Control
    # ========================================================================
    "IHKA": {
        "PRECONDITIONING": CodingParameter(
            raw_name="IHKA_Vorkonditionierung",
            english_name="Climate Preconditioning",
            param_id="IHKA_PRECOND",
            description="Allow cabin preconditioning while plugged in.",
            category="Climate",
            ecu=ECU.IHKA,
            did=0x5000,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No preconditioning"),
                EnumValue(1, "Enabled", "Precondition from app/timer")
            ]
        ),

        "MAX_PRECONDITION_TIME": CodingParameter(
            raw_name="IHKA_Vorkond_Zeit_Max",
            english_name="Maximum Preconditioning Time",
            param_id="IHKA_PRECOND_MAX",
            description="Maximum duration for cabin preconditioning.",
            category="Climate",
            ecu=ECU.IHKA,
            did=0x5001,
            data_type="uint8",
            unit="min",
            min_value=5,
            max_value=60,
            factory_value=30,
            writable=True
        ),

        "REST_HEAT": CodingParameter(
            raw_name="IHKA_Restwärme",
            english_name="Rest Heat",
            param_id="IHKA_REST_HEAT",
            description="Use residual motor/battery heat after parking.",
            category="Climate",
            ecu=ECU.IHKA,
            did=0x5010,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "No rest heat"),
                EnumValue(1, "Enabled", "Use residual heat")
            ]
        ),

        "AUTO_RECIRCULATION": CodingParameter(
            raw_name="IHKA_Auto_Umluft",
            english_name="Automatic Recirculation",
            param_id="IHKA_AUTO_RECIRC",
            description="Automatically activate recirculation in tunnels or bad air.",
            category="Climate",
            ecu=ECU.IHKA,
            did=0x5020,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Manual only"),
                EnumValue(1, "Enabled", "Auto recirculation")
            ]
        ),
    },

    # ========================================================================
    # DSC - Dynamic Stability Control
    # ========================================================================
    "DSC": {
        "TRACTION_CONTROL_MODE": CodingParameter(
            raw_name="DSC_ASC_Modus",
            english_name="Traction Control Mode",
            param_id="DSC_TC_MODE",
            description="Default traction control behavior.",
            category="Dynamics",
            ecu=ECU.DSC,
            did=0x6000,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Normal", "Full traction and stability control"),
                EnumValue(1, "Sport", "Relaxed intervention thresholds"),
                EnumValue(2, "Off", "Traction control disabled (stability on)")
            ],
            warning="Disabling traction control increases skid risk."
        ),

        "ABS_SPORT_MODE": CodingParameter(
            raw_name="DSC_ABS_Sport",
            english_name="ABS Sport Mode",
            param_id="DSC_ABS_SPORT",
            description="ABS calibration for sporty driving.",
            category="Dynamics",
            ecu=ECU.DSC,
            did=0x6010,
            data_type="uint8",
            factory_value=0,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Normal", "Standard ABS calibration"),
                EnumValue(1, "Sport", "Later intervention, shorter stops on dry")
            ],
            safety_critical=True
        ),
    },

    # ========================================================================
    # DME - Range Extender Engine ECU (Digital Motor Electronics)
    # ========================================================================
    "DME": {
        "REX_ENGINE_STATUS": CodingParameter(
            raw_name="DME_Motor_Status",
            english_name="REX Engine Running Status",
            param_id="DME_ENGINE_STATUS",
            description="Current running state of the range extender engine.",
            category="Status",
            ecu=ECU.DME,
            did=0xD100,
            data_type="uint8",
            writable=False,
            enum_values=[
                EnumValue(0, "Off", "Engine stopped"),
                EnumValue(1, "Starting", "Engine cranking"),
                EnumValue(2, "Running", "Engine running normally"),
                EnumValue(3, "Stopping", "Engine shutting down"),
                EnumValue(4, "Error", "Engine fault")
            ]
        ),

        "REX_ENGINE_RPM": CodingParameter(
            raw_name="DME_Drehzahl",
            english_name="REX Engine RPM",
            param_id="DME_RPM",
            description="Current engine rotational speed.",
            category="Status",
            ecu=ECU.DME,
            did=0xD101,
            data_type="uint16",
            unit="RPM",
            writable=False
        ),

        "REX_COOLANT_TEMP": CodingParameter(
            raw_name="DME_Kuehlmittel_Temp",
            english_name="REX Coolant Temperature",
            param_id="DME_COOLANT",
            description="Engine coolant temperature.",
            category="Status",
            ecu=ECU.DME,
            did=0xD102,
            data_type="int8",
            offset=-40,
            unit="C",
            writable=False
        ),

        "REX_FUEL_LEVEL": CodingParameter(
            raw_name="DME_Tank_Fuellstand",
            english_name="REX Fuel Tank Level",
            param_id="DME_FUEL",
            description="Fuel tank fill level percentage.",
            category="Status",
            ecu=ECU.DME,
            did=0xD104,
            data_type="uint8",
            unit="%",
            writable=False
        ),

        "REX_IDLE_RPM": CodingParameter(
            raw_name="DME_Leerlauf_Drehzahl",
            english_name="REX Idle RPM",
            param_id="DME_IDLE_RPM",
            description="Target engine idle speed. Higher values for faster charging.",
            category="Performance",
            ecu=ECU.DME,
            did=0xD110,
            data_type="uint16",
            unit="RPM",
            min_value=1200,
            max_value=3500,
            factory_value=1800,
            writable=True,
            requires_security=0x11,
            warning="Higher idle increases fuel consumption and noise."
        ),

        "REX_MAX_RPM": CodingParameter(
            raw_name="DME_Max_Drehzahl",
            english_name="REX Maximum RPM",
            param_id="DME_MAX_RPM",
            description="Maximum engine speed for power generation.",
            category="Performance",
            ecu=ECU.DME,
            did=0xD111,
            data_type="uint16",
            unit="RPM",
            min_value=2000,
            max_value=5000,
            factory_value=4500,
            writable=True,
            requires_security=0x11,
            warning="Values above 4500 RPM may exceed design limits."
        ),

        "REX_POWER_OUTPUT": CodingParameter(
            raw_name="DME_Leistung_Aktuell",
            english_name="REX Current Power Output",
            param_id="DME_POWER",
            description="Current electrical power being generated by REX.",
            category="Status",
            ecu=ECU.DME,
            did=0xD120,
            data_type="uint16",
            scale=10.0,
            unit="kW",
            writable=False
        ),

        "REX_MAX_POWER": CodingParameter(
            raw_name="DME_Max_Leistung",
            english_name="REX Maximum Power",
            param_id="DME_MAX_POWER",
            description="Maximum generator power output limit.",
            category="Performance",
            ecu=ECU.DME,
            did=0xD121,
            data_type="uint16",
            scale=10.0,
            unit="kW",
            min_value=20,
            max_value=40,
            factory_value=28,
            writable=True,
            requires_security=0x11,
            warning="Exceeding 28kW may overheat generator."
        ),

        "REX_START_DELAY": CodingParameter(
            raw_name="DME_Start_Verzoegerung",
            english_name="REX Start Delay",
            param_id="DME_START_DELAY",
            description="Delay before REX starts after activation request.",
            category="Operation",
            ecu=ECU.DME,
            did=0xD130,
            data_type="uint8",
            unit="s",
            min_value=0,
            max_value=30,
            factory_value=5,
            writable=True
        ),

        "REX_WARMUP_TIME": CodingParameter(
            raw_name="DME_Warmlauf_Zeit",
            english_name="REX Warmup Duration",
            param_id="DME_WARMUP",
            description="Minimum warmup time before full power available.",
            category="Operation",
            ecu=ECU.DME,
            did=0xD131,
            data_type="uint8",
            unit="s",
            min_value=30,
            max_value=300,
            factory_value=120,
            writable=True
        ),

        "REX_AUTO_STOP_ENABLED": CodingParameter(
            raw_name="DME_Auto_Stop_Aktiv",
            english_name="REX Automatic Stop",
            param_id="DME_AUTO_STOP",
            description="Automatically stop REX when battery reaches target SOC.",
            category="Operation",
            ecu=ECU.DME,
            did=0xD140,
            data_type="uint8",
            factory_value=1,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "REX runs until manually stopped"),
                EnumValue(1, "Enabled", "REX stops at target SOC")
            ]
        ),
    },

    # ========================================================================
    # VCM - Vehicle Control Module (REX Control Logic)
    # ========================================================================
    "VCM": {
        "REX_MODE": CodingParameter(
            raw_name="VCM_REX_Modus",
            english_name="Range Extender Operating Mode",
            param_id="VCM_REX_MODE",
            description="Current REX operating mode. Controls when and how REX activates.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD110,
            data_type="uint8",
            factory_value=1,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Off", "REX completely disabled"),
                EnumValue(1, "Auto", "Normal automatic mode - starts at low SOC"),
                EnumValue(2, "Hold", "Maintain current SOC level"),
                EnumValue(3, "Charge", "Actively charge battery while driving"),
                EnumValue(4, "Max", "Maximum power output for sustained high speed")
            ]
        ),

        "REX_HOLD_SOC_TARGET": CodingParameter(
            raw_name="VCM_REX_SOC_Ziel",
            english_name="REX Hold Mode Target SOC",
            param_id="VCM_HOLD_TARGET",
            description="Target battery SOC for hold mode operation.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD111,
            data_type="uint16",
            scale=10.0,
            unit="%",
            min_value=20,
            max_value=80,
            factory_value=75,
            writable=True,
            requires_security=0x11
        ),

        "REX_CHARGE_SOC_TARGET": CodingParameter(
            raw_name="VCM_REX_Laden_Ziel",
            english_name="REX Charge Mode Target SOC",
            param_id="VCM_CHARGE_TARGET",
            description="Target battery SOC for charge mode operation.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD112,
            data_type="uint16",
            scale=10.0,
            unit="%",
            min_value=50,
            max_value=100,
            factory_value=80,
            writable=True,
            requires_security=0x11
        ),

        "REX_FORCE_START": CodingParameter(
            raw_name="VCM_REX_Zwangsstart",
            english_name="Force REX Start",
            param_id="VCM_FORCE_START",
            description="Routine to force-start the range extender regardless of SOC.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xDF80,
            data_type="uint8",
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Off", "Normal operation"),
                EnumValue(1, "Start", "Force immediate start")
            ],
            warning="Only use when vehicle is properly ventilated."
        ),

        "REX_FORCE_STOP": CodingParameter(
            raw_name="VCM_REX_Zwangsstop",
            english_name="Force REX Stop",
            param_id="VCM_FORCE_STOP",
            description="Routine to force-stop the range extender.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xDF81,
            data_type="uint8",
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Off", "Normal operation"),
                EnumValue(1, "Stop", "Force immediate stop")
            ]
        ),

        "REX_PRIORITY_POWER": CodingParameter(
            raw_name="VCM_REX_Prioritaet_Leistung",
            english_name="REX Power Priority",
            param_id="VCM_POWER_PRIORITY",
            description="How to prioritize REX power vs battery power.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD120,
            data_type="uint8",
            factory_value=0,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Battery First", "Use battery, REX supplements"),
                EnumValue(1, "REX First", "Use REX, battery supplements"),
                EnumValue(2, "Balanced", "50/50 power split")
            ]
        ),

        "REX_MOUNTAIN_MODE": CodingParameter(
            raw_name="VCM_REX_Berg_Modus",
            english_name="REX Mountain Mode",
            param_id="VCM_MOUNTAIN",
            description="Higher SOC threshold for mountain driving with REX.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD130,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Normal flat terrain mode"),
                EnumValue(1, "Enabled", "Higher SOC buffer for climbs")
            ]
        ),

        "REX_HIGHWAY_MODE": CodingParameter(
            raw_name="VCM_REX_Autobahn_Modus",
            english_name="REX Highway Mode",
            param_id="VCM_HIGHWAY",
            description="Optimized REX operation for sustained highway speeds.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD131,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Normal operation"),
                EnumValue(1, "Enabled", "Higher RPM, more power available")
            ]
        ),

        "REX_ECO_MODE": CodingParameter(
            raw_name="VCM_REX_Eco_Modus",
            english_name="REX Eco Mode",
            param_id="VCM_ECO",
            description="Fuel-efficient REX operation with lower power output.",
            category="REX Control",
            ecu=ECU.VCM,
            did=0xD132,
            data_type="uint8",
            factory_value=0,
            writable=True,
            enum_values=[
                EnumValue(0, "Disabled", "Normal power output"),
                EnumValue(1, "Enabled", "Reduced power, better fuel economy")
            ]
        ),

        "REX_FUEL_RESERVE_WARNING": CodingParameter(
            raw_name="VCM_Tank_Reserve_Warnung",
            english_name="Fuel Reserve Warning Level",
            param_id="VCM_FUEL_WARN",
            description="Fuel level at which low fuel warning activates.",
            category="Warnings",
            ecu=ECU.VCM,
            did=0xD140,
            data_type="uint8",
            unit="%",
            min_value=5,
            max_value=30,
            factory_value=15,
            writable=True
        ),
    },

    # ========================================================================
    # REX_GEN - Range Extender Generator Controller
    # ========================================================================
    "REX_GEN": {
        "GENERATOR_EFFICIENCY_MODE": CodingParameter(
            raw_name="REX_GEN_Effizienz_Modus",
            english_name="Generator Efficiency Mode",
            param_id="GEN_EFFICIENCY",
            description="Generator operating efficiency optimization.",
            category="Performance",
            ecu=ECU.REX_GEN,
            did=0xD200,
            data_type="uint8",
            factory_value=0,
            writable=True,
            requires_security=0x11,
            enum_values=[
                EnumValue(0, "Normal", "Balanced efficiency"),
                EnumValue(1, "Economy", "Maximum fuel efficiency"),
                EnumValue(2, "Power", "Maximum power output")
            ]
        ),

        "GENERATOR_TEMP": CodingParameter(
            raw_name="REX_GEN_Temperatur",
            english_name="Generator Temperature",
            param_id="GEN_TEMP",
            description="Current generator winding temperature.",
            category="Status",
            ecu=ECU.REX_GEN,
            did=0xD201,
            data_type="int16",
            scale=10.0,
            unit="C",
            writable=False
        ),

        "GENERATOR_VOLTAGE": CodingParameter(
            raw_name="REX_GEN_Spannung",
            english_name="Generator Output Voltage",
            param_id="GEN_VOLTAGE",
            description="High voltage output from generator.",
            category="Status",
            ecu=ECU.REX_GEN,
            did=0xD202,
            data_type="uint16",
            scale=10.0,
            unit="V",
            writable=False
        ),

        "GENERATOR_CURRENT": CodingParameter(
            raw_name="REX_GEN_Strom",
            english_name="Generator Output Current",
            param_id="GEN_CURRENT",
            description="Current being delivered by generator.",
            category="Status",
            ecu=ECU.REX_GEN,
            did=0xD203,
            data_type="int16",
            scale=10.0,
            unit="A",
            writable=False
        ),

        "GENERATOR_POWER_LIMIT": CodingParameter(
            raw_name="REX_GEN_Leistung_Max",
            english_name="Generator Power Limit",
            param_id="GEN_POWER_MAX",
            description="Maximum continuous generator power.",
            category="Performance",
            ecu=ECU.REX_GEN,
            did=0xD210,
            data_type="uint16",
            scale=10.0,
            unit="kW",
            min_value=20,
            max_value=38,
            factory_value=28,
            writable=True,
            requires_security=0x11,
            warning="Higher values increase thermal stress.",
            safety_critical=True
        ),

        "GENERATOR_DERATING_TEMP": CodingParameter(
            raw_name="REX_GEN_Derating_Temp",
            english_name="Generator Derating Temperature",
            param_id="GEN_DERATE_TEMP",
            description="Temperature at which generator power begins to derate.",
            category="Thermal",
            ecu=ECU.REX_GEN,
            did=0xD211,
            data_type="uint8",
            unit="C",
            min_value=80,
            max_value=150,
            factory_value=110,
            writable=True,
            requires_security=0x11,
            warning="Increasing may cause generator damage.",
            safety_critical=True
        ),
    },
}


# ============================================================================
# Helper Functions
# ============================================================================

def get_ecu_parameters(ecu_name: str) -> Dict[str, CodingParameter]:
    """Get all coding parameters for an ECU"""
    return CODING_PARAMETERS.get(ecu_name.upper(), {})


def get_parameter(ecu_name: str, param_id: str) -> Optional[CodingParameter]:
    """Get specific coding parameter"""
    ecu_params = get_ecu_parameters(ecu_name)
    return ecu_params.get(param_id.upper())


def get_all_parameters() -> Dict[str, Dict[str, CodingParameter]]:
    """Get complete coding parameters database"""
    return CODING_PARAMETERS


def search_parameters(query: str) -> List[CodingParameter]:
    """Search parameters by name or description"""
    query = query.lower()
    results = []

    for ecu_name, params in CODING_PARAMETERS.items():
        for param_id, param in params.items():
            if (query in param.raw_name.lower() or
                query in param.english_name.lower() or
                query in param.description.lower() or
                query in param.category.lower()):
                results.append(param)

    return results


def get_parameters_by_category(category: str) -> List[CodingParameter]:
    """Get all parameters in a category"""
    category = category.lower()
    results = []

    for ecu_name, params in CODING_PARAMETERS.items():
        for param_id, param in params.items():
            if param.category.lower() == category:
                results.append(param)

    return results


def get_writable_parameters() -> List[CodingParameter]:
    """Get all writable parameters"""
    results = []

    for ecu_name, params in CODING_PARAMETERS.items():
        for param_id, param in params.items():
            if param.writable:
                results.append(param)

    return results


def get_safety_critical_parameters() -> List[CodingParameter]:
    """Get all safety-critical parameters"""
    results = []

    for ecu_name, params in CODING_PARAMETERS.items():
        for param_id, param in params.items():
            if param.safety_critical:
                results.append(param)

    return results


def export_to_json() -> dict:
    """Export entire database to JSON-serializable dict"""
    result = {}

    for ecu_name, params in CODING_PARAMETERS.items():
        result[ecu_name] = {}
        for param_id, param in params.items():
            param_dict = {
                "raw_name": param.raw_name,
                "english_name": param.english_name,
                "param_id": param.param_id,
                "description": param.description,
                "category": param.category,
                "ecu": param.ecu,
                "did": f"0x{param.did:04X}",
                "byte_offset": param.byte_offset,
                "bit_offset": param.bit_offset,
                "bit_length": param.bit_length,
                "data_type": param.data_type,
                "scale": param.scale,
                "offset": param.offset,
                "unit": param.unit,
                "min_value": param.min_value,
                "max_value": param.max_value,
                "factory_value": param.factory_value,
                "writable": param.writable,
                "requires_session": param.requires_session,
                "requires_security": param.requires_security,
                "warning": param.warning,
                "safety_critical": param.safety_critical,
            }

            if param.enum_values:
                param_dict["enum_values"] = [
                    {"value": ev.value, "name": ev.name, "description": ev.description}
                    for ev in param.enum_values
                ]

            result[ecu_name][param_id] = param_dict

    return result


# ============================================================================
# Main
# ============================================================================

if __name__ == "__main__":
    import json

    # Print summary
    print("BMW i3 Coding Parameters Database")
    print("=" * 50)

    total_params = 0
    for ecu_name, params in CODING_PARAMETERS.items():
        print(f"\n{ecu_name}: {len(params)} parameters")
        total_params += len(params)

        for param_id, param in params.items():
            print(f"  {param_id}: {param.english_name}")
            if param.enum_values:
                for ev in param.enum_values:
                    print(f"    [{ev.value}] {ev.name}")

    print(f"\n{'=' * 50}")
    print(f"Total: {total_params} coding parameters")

    # Export to JSON
    print(f"\nExporting to JSON...")
    data = export_to_json()
    with open("bmw_i3_coding_params.json", "w") as f:
        json.dump(data, f, indent=2)
    print("Saved to bmw_i3_coding_params.json")
