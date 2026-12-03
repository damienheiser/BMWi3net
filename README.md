<img src="assets/logo.svg" alt="" width="88" height="88">

# BMW i3 Diagnostics Platform (BMWi3net)

Python tools for BMW i3 diagnostics, coding and ECU programming, with a web dashboard.

## Features

- **Real-time Telemetry**: Live battery, vehicle, and REX status monitoring
- **ECU Management**: Discover, enumerate, and communicate with all vehicle ECUs
- **DID Browser**: Scan, read, and decode Data Identifiers with automatic value parsing
- **Session Control**: Enter Extended, Programming, and Development sessions
- **Security Access**: Collect and manage security seeds for all ECUs
- **Coding Parameters**: E-Sys style coding interface with English translations and descriptions
- **Calibration Tools**: Read/modify performance parameters with S-record export
- **CAN Bus Monitor**: Real-time CAN traffic monitoring and message injection
- **Video Capture**: Capture and inject video to NBT display via APIX
- **Complete Logging**: Every TX/RX logged with read-before-write protection

## Installation

```bash
cd BMWi3net
pip install flask flask-cors
```

## Usage

```bash
# Start the dashboard server
python bmw_dashboard_server.py --nbt 100.99.99.99 --port 8080

# Open in browser
http://localhost:8080
```

## Project Structure

```
BMWi3net/
├── bmw_ecu_lib.py           # Core ECU communication library
├── bmw_i3_coding_params.py  # Coding parameter database
├── bmw_cafd_parser.py       # CAFD/SVT file parser
├── bmw_dashboard_server.py  # Flask web server
├── bmw_hsfz.py              # HSFZ protocol implementation
├── bmw_i3_database.py       # DID database
├── bmw_calibration_tool.py  # Calibration tools
├── nbt_can_bridge.py        # CAN bus access via NBT
├── nbt_video_bridge.py      # Video capture/injection
├── dashboard/
│   ├── index.html           # Main dashboard UI
│   ├── style.css            # Dark theme styling
│   └── app.js               # JavaScript application
└── logs/
    ├── ecu_comms/           # Communication logs
    ├── writes/              # Write operation audit
    └── backups/             # Pre-write backups
```

## Key Libraries

### bmw_ecu_lib.py

Standard library for all ECU communications with:

- **ECULogger**: Logs every TX/RX with timestamps
- **SafeECUClient**: Requires read before write, automatic backups
- **SessionManager**: Tracks sessions and TesterPresent keepalive
- **DataCapture**: Automatic data capture and S-record export

```python
from bmw_ecu_lib import SafeECUClient

async with SafeECUClient("100.99.99.99") as client:
    # Read must happen before write
    value = await client.read_did(0x07, 0xDD80)

    # Now write is allowed (backup created automatically)
    await client.write_did(0x07, 0xDD80, new_value)
```

### bmw_i3_coding_params.py

Complete coding parameter database with:

- Raw German parameter names
- English translations
- Detailed descriptions
- Enumerated values with descriptions
- Factory values and limits
- Safety warnings

Supports ECUs: EME, SME, DME (REX), VCM, KOMBI, BDC, NBT, IHKA, DSC

## ECU Addresses

| Address | Name | Description |
|---------|------|-------------|
| 0x07 | SME | Battery Management System |
| 0x08 | VCM | Vehicle Control Module (REX) |
| 0x10 | ZGW | Central Gateway |
| 0x11 | DME | Range Extender Engine ECU |
| 0x12 | EME | Electric Motor Electronics |
| 0x13 | IHKA | Climate Control |
| 0x15 | REX_GEN | REX Generator Controller |
| 0x1A | OBC | On-Board Charger |
| 0x28 | KOMBI | Instrument Cluster |
| 0x40 | NBT | Head Unit |

## API Endpoints

### Status
- `GET /api/status` - System status
- `POST /api/connect` - Connect to vehicle
- `POST /api/disconnect` - Disconnect

### ECUs
- `GET /api/ecus` - List discovered ECUs
- `POST /api/ecus/enumerate` - Scan for ECUs
- `GET /api/ecus/<addr>/info` - ECU details

### Sessions
- `POST /api/session/<ecu>/extended` - Enter extended session
- `POST /api/session/<ecu>/programming` - Enter programming session

### Security
- `POST /api/security/<ecu>/request_seed` - Get security seed
- `POST /api/security/mass_capture` - Capture all seeds

### DIDs
- `GET /api/did/catalog` - DID catalog
- `GET /api/did/<ecu>/<did>` - Read DID
- `POST /api/did/<ecu>/<did>` - Write DID
- `POST /api/did/scan` - Scan DID range

### Coding
- `GET /api/coding/parameters` - All coding parameters
- `GET /api/coding/<ecu>/parameters` - ECU parameters
- `POST /api/coding/<ecu>/<param>` - Write parameter

### Calibration
- `GET /api/calibration/<ecu>` - Read calibrations
- `POST /api/calibration/export/srecord` - Export S-record
- `POST /api/calibration/backup` - Create backup

### CAN Bus
- `GET /api/can/interfaces` - List interfaces
- `POST /api/can/monitor/start` - Start monitoring
- `POST /api/can/inject` - Inject message

### Video
- `GET /api/video/capture` - Capture screenshot
- `GET /api/video/stream` - Stream URL

## Safety

This tool provides access to safety-critical vehicle parameters. Always:

1. **Backup before modifying** - Use the backup feature
2. **Understand the parameter** - Read descriptions and warnings
3. **Test in safe conditions** - Vehicle stationary, proper ventilation
4. **Have fire extinguisher ready** - When working with HV systems

Parameters marked as `safety_critical: true` can cause vehicle damage if modified incorrectly.

## License

For educational and research purposes only. Use at your own risk.
