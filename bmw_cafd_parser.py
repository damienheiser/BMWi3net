#!/usr/bin/env python3
"""
BMW CAFD/SVT File Parser

Parses BMW coding application files (CAFD, NCD, SVT) to extract
complete parameter definitions for E-Sys style coding interface.

CAFD = Coding Application File Data
NCD = Non-Coded Data
SVT = Steuergerät Varianten Tabelle (ECU Variant Table)

Usage:
    from bmw_cafd_parser import CAFDParser

    parser = CAFDParser()
    params = parser.parse_cafd("path/to/file.caf")
    merged = parser.merge_with_curated(params, CODING_PARAMETERS)
"""

import json
import os
import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("CAFDParser")


# ============================================================================
# Data Structures
# ============================================================================

@dataclass
class CAFDParameter:
    """Parameter extracted from CAFD file"""
    name: str                      # Raw parameter name (usually German)
    function_name: str            # Parent function/group name
    byte_offset: int              # Offset in coding data block
    bit_offset: int = 0           # Bit position within byte
    bit_length: int = 8           # Number of bits
    default_value: Optional[int] = None
    min_value: Optional[int] = None
    max_value: Optional[int] = None
    values: Optional[Dict[int, str]] = None  # Enumerated values
    description: Optional[str] = None
    ecu_id: Optional[str] = None


@dataclass
class CAFDFunction:
    """Function/group of parameters"""
    name: str
    description: str
    parameters: List[CAFDParameter] = field(default_factory=list)


@dataclass
class CAFDFile:
    """Parsed CAFD file structure"""
    filename: str
    ecu_id: str
    ecu_variant: str
    version: str
    functions: List[CAFDFunction] = field(default_factory=list)
    raw_parameters: List[CAFDParameter] = field(default_factory=list)


# ============================================================================
# CAFD Parser
# ============================================================================

class CAFDParser:
    """
    Parser for BMW CAFD, NCD, and SVT coding files.

    Supports:
    - XML-based CAFD files (newer format)
    - Binary CAFD files (older format)
    - NCD (Non-Coded Data) files
    - SVT variant definition files
    """

    def __init__(self):
        self.parsed_files: Dict[str, CAFDFile] = {}

    def parse(self, filepath: str) -> Optional[CAFDFile]:
        """
        Parse a CAFD/NCD/SVT file.

        Auto-detects format based on file extension and content.
        """
        path = Path(filepath)

        if not path.exists():
            logger.error(f"File not found: {filepath}")
            return None

        ext = path.suffix.lower()

        # Try to detect format
        with open(filepath, 'rb') as f:
            header = f.read(100)

        if header.startswith(b'<?xml') or header.startswith(b'<'):
            return self._parse_xml_cafd(filepath)
        elif ext in ['.caf', '.cafd', '.ncd']:
            return self._parse_binary_cafd(filepath)
        elif ext == '.svt':
            return self._parse_svt(filepath)
        else:
            # Try XML first, then binary
            try:
                return self._parse_xml_cafd(filepath)
            except:
                return self._parse_binary_cafd(filepath)

    def parse_cafd(self, filepath: str) -> Optional[CAFDFile]:
        """Alias for parse()"""
        return self.parse(filepath)

    def _parse_xml_cafd(self, filepath: str) -> Optional[CAFDFile]:
        """Parse XML-format CAFD file"""
        try:
            tree = ET.parse(filepath)
            root = tree.getroot()

            # Extract ECU info
            ecu_id = root.get('ecu', root.get('ecuId', 'UNKNOWN'))
            variant = root.get('variant', root.get('ecuVariant', ''))
            version = root.get('version', '1.0')

            cafd = CAFDFile(
                filename=os.path.basename(filepath),
                ecu_id=ecu_id,
                ecu_variant=variant,
                version=version
            )

            # Parse functions/groups
            for func_elem in root.findall('.//function') + root.findall('.//Function'):
                func = self._parse_xml_function(func_elem, ecu_id)
                cafd.functions.append(func)
                cafd.raw_parameters.extend(func.parameters)

            # Parse standalone parameters
            for param_elem in root.findall('.//parameter') + root.findall('.//Parameter'):
                if param_elem.getparent() is root:  # Only root-level params
                    param = self._parse_xml_parameter(param_elem, ecu_id)
                    if param:
                        cafd.raw_parameters.append(param)

            self.parsed_files[filepath] = cafd
            logger.info(f"Parsed {len(cafd.raw_parameters)} parameters from {filepath}")
            return cafd

        except ET.ParseError as e:
            logger.error(f"XML parse error in {filepath}: {e}")
            return None

    def _parse_xml_function(self, elem: ET.Element, ecu_id: str) -> CAFDFunction:
        """Parse a function element and its parameters"""
        name = elem.get('name', elem.get('id', 'UNKNOWN'))
        desc = elem.get('description', elem.findtext('description', ''))

        func = CAFDFunction(name=name, description=desc)

        for param_elem in elem.findall('.//parameter') + elem.findall('.//Parameter'):
            param = self._parse_xml_parameter(param_elem, ecu_id, name)
            if param:
                func.parameters.append(param)

        return func

    def _parse_xml_parameter(self, elem: ET.Element, ecu_id: str,
                            func_name: str = "") -> Optional[CAFDParameter]:
        """Parse a parameter element"""
        try:
            name = elem.get('name', elem.get('id', ''))
            if not name:
                return None

            # Extract offset/bit info
            byte_offset = int(elem.get('byteOffset', elem.get('offset', '0')))
            bit_offset = int(elem.get('bitOffset', elem.get('bit', '0')))
            bit_length = int(elem.get('bitLength', elem.get('length', '8')))

            # Extract values
            default_val = elem.get('default', elem.get('defaultValue'))
            if default_val:
                default_val = int(default_val, 0) if default_val.startswith('0x') else int(default_val)

            min_val = elem.get('min', elem.get('minValue'))
            max_val = elem.get('max', elem.get('maxValue'))
            if min_val:
                min_val = int(min_val, 0) if min_val.startswith('0x') else int(min_val)
            if max_val:
                max_val = int(max_val, 0) if max_val.startswith('0x') else int(max_val)

            # Parse enumerated values
            values = {}
            for val_elem in elem.findall('.//value') + elem.findall('.//Value'):
                val_id = val_elem.get('id', val_elem.get('value'))
                val_name = val_elem.get('name', val_elem.text or '')
                if val_id is not None:
                    val_int = int(val_id, 0) if str(val_id).startswith('0x') else int(val_id)
                    values[val_int] = val_name

            param = CAFDParameter(
                name=name,
                function_name=func_name,
                byte_offset=byte_offset,
                bit_offset=bit_offset,
                bit_length=bit_length,
                default_value=default_val,
                min_value=min_val,
                max_value=max_val,
                values=values if values else None,
                description=elem.get('description', elem.findtext('description', '')),
                ecu_id=ecu_id
            )

            return param

        except (ValueError, AttributeError) as e:
            logger.warning(f"Failed to parse parameter: {e}")
            return None

    def _parse_binary_cafd(self, filepath: str) -> Optional[CAFDFile]:
        """Parse binary format CAFD file"""
        try:
            with open(filepath, 'rb') as f:
                data = f.read()

            cafd = CAFDFile(
                filename=os.path.basename(filepath),
                ecu_id="UNKNOWN",
                ecu_variant="",
                version="1.0"
            )

            # Binary CAFD format varies, but common structure:
            # Header: magic, version, ecu_id, variant_id
            # Function table: offset to functions
            # Parameter table: offset to parameters
            # String table: parameter names

            # Try to extract what we can
            pos = 0

            # Look for common patterns
            # BMW often uses null-terminated strings
            strings = self._extract_strings(data)

            # Look for parameter-like structures
            # (offset, bit_offset, bit_length, default)
            params = self._extract_binary_parameters(data, strings)

            cafd.raw_parameters = params

            self.parsed_files[filepath] = cafd
            logger.info(f"Parsed {len(params)} parameters from binary {filepath}")
            return cafd

        except Exception as e:
            logger.error(f"Binary parse error in {filepath}: {e}")
            return None

    def _extract_strings(self, data: bytes) -> List[str]:
        """Extract null-terminated strings from binary data"""
        strings = []
        current = b""

        for byte in data:
            if byte == 0:
                if len(current) >= 3:  # Minimum string length
                    try:
                        s = current.decode('utf-8')
                        if s.isprintable() and not s.isspace():
                            strings.append(s)
                    except:
                        try:
                            s = current.decode('latin-1')
                            if s.isprintable() and not s.isspace():
                                strings.append(s)
                        except:
                            pass
                current = b""
            elif 0x20 <= byte < 0x7F or byte in [0xC4, 0xD6, 0xDC, 0xE4, 0xF6, 0xFC, 0xDF]:
                # Printable ASCII or German umlauts
                current += bytes([byte])
            else:
                current = b""

        return strings

    def _extract_binary_parameters(self, data: bytes,
                                   strings: List[str]) -> List[CAFDParameter]:
        """Try to extract parameters from binary data"""
        params = []

        # Look for BMW-style parameter names
        # Usually follow pattern: FN_PARAM_NAME or ECU_PARAM_NAME
        param_names = [s for s in strings if '_' in s and len(s) > 5]

        # Create basic parameters from names
        for i, name in enumerate(param_names):
            params.append(CAFDParameter(
                name=name,
                function_name=name.split('_')[0] if '_' in name else "",
                byte_offset=i,  # Unknown, use index
                bit_offset=0,
                bit_length=8,
                ecu_id="UNKNOWN"
            ))

        return params

    def _parse_svt(self, filepath: str) -> Optional[CAFDFile]:
        """Parse SVT (variant table) file"""
        # SVT files define which variant/options are available
        # Usually XML format
        try:
            tree = ET.parse(filepath)
            root = tree.getroot()

            cafd = CAFDFile(
                filename=os.path.basename(filepath),
                ecu_id=root.get('ecu', 'UNKNOWN'),
                ecu_variant="SVT",
                version=root.get('version', '1.0')
            )

            # SVT typically lists variants/options
            for variant in root.findall('.//variant') + root.findall('.//Variant'):
                # Each variant can have coding parameters
                for param in variant.findall('.//parameter') + variant.findall('.//Parameter'):
                    p = self._parse_xml_parameter(param, cafd.ecu_id)
                    if p:
                        cafd.raw_parameters.append(p)

            self.parsed_files[filepath] = cafd
            return cafd

        except ET.ParseError as e:
            logger.error(f"SVT parse error: {e}")
            return None

    def parse_directory(self, directory: str,
                       extensions: List[str] = ['.caf', '.cafd', '.ncd', '.svt']
                       ) -> Dict[str, CAFDFile]:
        """Parse all CAFD files in a directory"""
        results = {}

        path = Path(directory)
        for ext in extensions:
            for filepath in path.glob(f'**/*{ext}'):
                result = self.parse(str(filepath))
                if result:
                    results[str(filepath)] = result

        return results

    def merge_with_curated(self, cafd_params: List[CAFDParameter],
                          curated_params: Dict) -> Dict[str, Any]:
        """
        Merge CAFD parameters with curated parameter database.

        CAFD provides complete parameter list, curated provides
        English translations and descriptions.

        Returns merged dictionary with both sources.
        """
        merged = {}

        # Index curated params by raw name for matching
        curated_index = {}
        for ecu_name, params in curated_params.items():
            for param_id, param in params.items():
                curated_index[param.raw_name.upper()] = {
                    'ecu': ecu_name,
                    'param_id': param_id,
                    'param': param
                }

        # Process each CAFD parameter
        for cafd_param in cafd_params:
            key = cafd_param.name.upper()

            if key in curated_index:
                # Found in curated - use curated info with CAFD offsets
                curated = curated_index[key]
                merged[cafd_param.name] = {
                    'source': 'curated+cafd',
                    'raw_name': cafd_param.name,
                    'english_name': curated['param'].english_name,
                    'description': curated['param'].description,
                    'ecu': curated['ecu'],
                    'byte_offset': cafd_param.byte_offset,
                    'bit_offset': cafd_param.bit_offset,
                    'bit_length': cafd_param.bit_length,
                    'default_value': cafd_param.default_value or curated['param'].factory_value,
                    'values': cafd_param.values,
                    'warning': curated['param'].warning,
                    'safety_critical': curated['param'].safety_critical
                }
            else:
                # Only in CAFD - use German name
                merged[cafd_param.name] = {
                    'source': 'cafd',
                    'raw_name': cafd_param.name,
                    'english_name': self._translate_name(cafd_param.name),
                    'description': cafd_param.description or f"Parameter: {cafd_param.name}",
                    'ecu': cafd_param.ecu_id,
                    'byte_offset': cafd_param.byte_offset,
                    'bit_offset': cafd_param.bit_offset,
                    'bit_length': cafd_param.bit_length,
                    'default_value': cafd_param.default_value,
                    'values': cafd_param.values,
                    'warning': None,
                    'safety_critical': False
                }

        return merged

    def _translate_name(self, german_name: str) -> str:
        """
        Basic German to English translation for common BMW terms.

        This is a simple lookup - actual translation should be reviewed.
        """
        translations = {
            'AKTIV': 'Active',
            'DEAKTIV': 'Inactive',
            'AKTIVIERT': 'Enabled',
            'DEAKTIVIERT': 'Disabled',
            'GESCHWINDIGKEIT': 'Speed',
            'DREHZAHL': 'RPM',
            'TEMPERATUR': 'Temperature',
            'TEMP': 'Temp',
            'SPANNUNG': 'Voltage',
            'STROM': 'Current',
            'LEISTUNG': 'Power',
            'DREHMOMENT': 'Torque',
            'BREMSE': 'Brake',
            'LENKUNG': 'Steering',
            'MOTOR': 'Motor',
            'BATTERIE': 'Battery',
            'LADUNG': 'Charge',
            'ANZEIGE': 'Display',
            'WARNUNG': 'Warning',
            'FEHLER': 'Error',
            'STATUS': 'Status',
            'MODUS': 'Mode',
            'STUFE': 'Level',
            'WERT': 'Value',
            'MAX': 'Maximum',
            'MIN': 'Minimum',
            'EIN': 'On',
            'AUS': 'Off',
            'JA': 'Yes',
            'NEIN': 'No',
            'LICHT': 'Light',
            'BLINKER': 'Indicator',
            'HUPE': 'Horn',
            'SPIEGEL': 'Mirror',
            'FENSTER': 'Window',
            'TÜR': 'Door',
            'TUER': 'Door',
            'SITZ': 'Seat',
            'KLIMA': 'Climate',
            'HEIZUNG': 'Heating',
            'KÜHLUNG': 'Cooling',
            'KUEHLUNG': 'Cooling',
            'NAVIGATION': 'Navigation',
            'NAVI': 'Navigation',
            'RADIO': 'Radio',
            'TELEFON': 'Phone',
            'BLUETOOTH': 'Bluetooth',
            'USB': 'USB',
            'KAMERA': 'Camera',
            'SENSOR': 'Sensor',
            'RADAR': 'Radar',
            'ULTRASCHALL': 'Ultrasonic',
            'PARKEN': 'Parking',
            'FAHREN': 'Driving',
            'FAHRT': 'Driving',
            'REKUPERATION': 'Regeneration',
            'KRIECHEN': 'Creep',
            'SCHWELLE': 'Threshold',
            'GRENZE': 'Limit',
            'ZEIT': 'Time',
            'DAUER': 'Duration',
            'VERZÖGERUNG': 'Delay',
            'VERZOEGERUNG': 'Delay'
        }

        result = german_name
        for de, en in translations.items():
            result = result.replace(de, en)
            result = result.replace(de.lower(), en.lower())

        # Clean up underscores to spaces for display
        display_name = result.replace('_', ' ').title()
        return display_name

    def export_to_json(self, output_path: str = "cafd_export.json"):
        """Export all parsed files to JSON"""
        export_data = {}

        for filepath, cafd in self.parsed_files.items():
            export_data[filepath] = {
                'filename': cafd.filename,
                'ecu_id': cafd.ecu_id,
                'ecu_variant': cafd.ecu_variant,
                'version': cafd.version,
                'functions': [
                    {
                        'name': f.name,
                        'description': f.description,
                        'parameter_count': len(f.parameters)
                    }
                    for f in cafd.functions
                ],
                'parameters': [
                    {
                        'name': p.name,
                        'function': p.function_name,
                        'byte_offset': p.byte_offset,
                        'bit_offset': p.bit_offset,
                        'bit_length': p.bit_length,
                        'default': p.default_value,
                        'min': p.min_value,
                        'max': p.max_value,
                        'values': p.values,
                        'description': p.description
                    }
                    for p in cafd.raw_parameters
                ]
            }

        with open(output_path, 'w') as f:
            json.dump(export_data, f, indent=2)

        logger.info(f"Exported to {output_path}")
        return output_path


# ============================================================================
# Import/Export Utilities
# ============================================================================

class CAFDImporter:
    """Import CAFD files and convert to coding parameters"""

    def __init__(self, parser: Optional[CAFDParser] = None):
        self.parser = parser or CAFDParser()

    def import_from_esys_export(self, filepath: str) -> Dict:
        """
        Import from E-Sys CSV/XML export.

        E-Sys can export coding data in various formats.
        """
        ext = Path(filepath).suffix.lower()

        if ext == '.csv':
            return self._import_csv(filepath)
        elif ext in ['.xml', '.ncd']:
            cafd = self.parser.parse(filepath)
            if cafd:
                return {'parameters': cafd.raw_parameters}
        else:
            raise ValueError(f"Unsupported format: {ext}")

    def _import_csv(self, filepath: str) -> Dict:
        """Import from CSV export"""
        import csv

        params = []
        with open(filepath, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                param = CAFDParameter(
                    name=row.get('Parameter', row.get('Name', '')),
                    function_name=row.get('Function', row.get('Group', '')),
                    byte_offset=int(row.get('Offset', row.get('ByteOffset', 0))),
                    bit_offset=int(row.get('BitOffset', 0)),
                    bit_length=int(row.get('BitLength', row.get('Length', 8))),
                    default_value=self._parse_value(row.get('Default', row.get('Value', ''))),
                    description=row.get('Description', '')
                )
                params.append(param)

        return {'parameters': params}

    def _parse_value(self, value_str: str) -> Optional[int]:
        """Parse value string to int"""
        if not value_str:
            return None
        try:
            if value_str.startswith('0x'):
                return int(value_str, 16)
            return int(value_str)
        except ValueError:
            return None


# ============================================================================
# Main
# ============================================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="BMW CAFD File Parser")
    parser.add_argument("path", help="CAFD file or directory to parse")
    parser.add_argument("--output", "-o", default="cafd_export.json",
                       help="Output JSON file")
    parser.add_argument("--merge", "-m", action="store_true",
                       help="Merge with curated parameters")
    args = parser.parse_args()

    cafd_parser = CAFDParser()

    if os.path.isdir(args.path):
        results = cafd_parser.parse_directory(args.path)
        print(f"Parsed {len(results)} files")
    else:
        result = cafd_parser.parse(args.path)
        if result:
            print(f"Parsed {len(result.raw_parameters)} parameters")

            for param in result.raw_parameters[:20]:  # Show first 20
                print(f"  {param.name}: offset={param.byte_offset}, "
                      f"bits={param.bit_length}")

            if len(result.raw_parameters) > 20:
                print(f"  ... and {len(result.raw_parameters) - 20} more")

    # Export
    cafd_parser.export_to_json(args.output)
    print(f"\nExported to {args.output}")

    if args.merge:
        # Import curated params
        from bmw_i3_coding_params import CODING_PARAMETERS

        for filepath, cafd in cafd_parser.parsed_files.items():
            merged = cafd_parser.merge_with_curated(
                cafd.raw_parameters, CODING_PARAMETERS
            )
            print(f"\nMerged {len(merged)} parameters for {filepath}")

            # Show sample
            for name, data in list(merged.items())[:5]:
                source = data['source']
                english = data['english_name']
                print(f"  [{source}] {name} -> {english}")
