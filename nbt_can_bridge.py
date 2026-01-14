#!/usr/bin/env python3
"""
NBT CAN Bus Bridge

Connects to BMW NBT head unit via SSH to access CAN bus interfaces.
The NBT has access to vehicle CAN buses through its internal connections.

Based on NBT device structure:
- /dev/shmem/NVpci-* - PCI shared memory interfaces
- /dev/shmem/NVshm-* - Shared memory regions
- Various internal buses accessible through QNX drivers

This tool:
1. Connects to NBT via SSH
2. Discovers available CAN interfaces
3. Provides real-time CAN message streaming
4. Allows CAN message injection
5. Logs all traffic for analysis

Usage:
    python3 nbt_can_bridge.py --host nbt discover
    python3 nbt_can_bridge.py --host nbt monitor --bus can0
    python3 nbt_can_bridge.py --host nbt inject --id 0x123 --data "01020304"
"""

import sys
import json
import time
import argparse
import threading
import socket
import subprocess
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from collections import defaultdict
import struct

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class CANMessage:
    """CAN message structure"""
    timestamp: float
    bus: str
    arb_id: int
    data: bytes
    dlc: int
    is_extended: bool = False
    is_remote: bool = False

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "bus": self.bus,
            "id": f"0x{self.arb_id:03X}",
            "data": self.data.hex().upper(),
            "dlc": self.dlc,
        }

    def __str__(self):
        return f"{self.bus} {self.arb_id:03X}#{self.data.hex().upper()}"


class NBTSSHConnection:
    """SSH connection to NBT head unit"""

    def __init__(self, host: str = "nbt", user: str = "root", port: int = 22):
        self.host = host
        self.user = user
        self.port = port
        self._connected = False

    def connect(self) -> bool:
        """Test SSH connection"""
        try:
            result = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=5", f"{self.user}@{self.host}", "echo ok"],
                capture_output=True,
                text=True,
                timeout=10
            )
            self._connected = result.returncode == 0
            if self._connected:
                logger.info(f"Connected to NBT ({self.host})")
            return self._connected
        except Exception as e:
            logger.error(f"SSH connection failed: {e}")
            return False

    def execute(self, command: str, timeout: int = 30) -> Tuple[int, str, str]:
        """Execute command on NBT"""
        try:
            result = subprocess.run(
                ["ssh", f"{self.user}@{self.host}", command],
                capture_output=True,
                text=True,
                timeout=timeout
            )
            return (result.returncode, result.stdout, result.stderr)
        except subprocess.TimeoutExpired:
            return (-1, "", "Command timed out")
        except Exception as e:
            return (-1, "", str(e))

    def execute_stream(self, command: str) -> subprocess.Popen:
        """Execute command with streaming output"""
        return subprocess.Popen(
            ["ssh", f"{self.user}@{self.host}", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )


class NBTCANInterface:
    """CAN bus interface on NBT"""

    # Known NBT CAN bus names (QNX based)
    KNOWN_BUSES = {
        "can0": "MOST/Media Bus",
        "can1": "Diagnostic Bus (to ZGW)",
        "can2": "Body Bus",
        "can3": "Powertrain Bus",
    }

    def __init__(self, ssh: NBTSSHConnection):
        self.ssh = ssh
        self.discovered_buses: Dict[str, dict] = {}

    def discover_interfaces(self) -> Dict[str, dict]:
        """Discover available CAN interfaces on NBT"""
        logger.info("Discovering CAN interfaces on NBT...")

        # List /dev for CAN devices
        rc, out, err = self.ssh.execute("ls -la /dev/ 2>/dev/null | grep -i can")
        if rc == 0 and out:
            for line in out.strip().split('\n'):
                if 'can' in line.lower():
                    parts = line.split()
                    if parts:
                        name = parts[-1]
                        self.discovered_buses[name] = {
                            "device": f"/dev/{name}",
                            "description": self.KNOWN_BUSES.get(name, "Unknown"),
                            "status": "found"
                        }

        # Check for MOST/CAN gateway
        rc, out, err = self.ssh.execute("ls -la /dev/io-net/ 2>/dev/null")
        if rc == 0:
            logger.info(f"Network interfaces: {out[:200]}")

        # Check shared memory for CAN-related regions
        rc, out, err = self.ssh.execute("ls /dev/shmem/ 2>/dev/null | head -20")
        if rc == 0:
            logger.info(f"Shared memory regions available")

        # Check for existing CAN tools
        rc, out, err = self.ssh.execute("which canconfig candump cansend 2>/dev/null")
        if rc == 0:
            logger.info(f"CAN tools found: {out.strip()}")

        return self.discovered_buses

    def get_bus_statistics(self, bus: str) -> dict:
        """Get CAN bus statistics"""
        # Try canconfig if available
        rc, out, err = self.ssh.execute(f"canconfig {bus} 2>/dev/null || true")

        stats = {
            "bus": bus,
            "status": "unknown",
            "bitrate": 0,
            "tx_count": 0,
            "rx_count": 0,
            "errors": 0,
        }

        if rc == 0 and out:
            # Parse canconfig output
            for line in out.split('\n'):
                if 'bitrate' in line.lower():
                    try:
                        stats["bitrate"] = int(line.split()[-1])
                    except:
                        pass

        return stats


class CANMonitor:
    """Monitor CAN bus traffic"""

    def __init__(self, ssh: NBTSSHConnection, bus: str = "can0"):
        self.ssh = ssh
        self.bus = bus
        self._running = False
        self._messages: List[CANMessage] = []
        self._stats: Dict[int, int] = defaultdict(int)  # id -> count
        self._callbacks: List[callable] = []

    def add_callback(self, callback: callable):
        """Add callback for received messages"""
        self._callbacks.append(callback)

    def start(self):
        """Start monitoring"""
        self._running = True

        # Use candump if available, otherwise use custom reader
        command = f"candump {self.bus} 2>/dev/null || cat /dev/{self.bus}"

        logger.info(f"Starting CAN monitor on {self.bus}...")

        process = self.ssh.execute_stream(command)

        def read_output():
            while self._running:
                line = process.stdout.readline()
                if line:
                    msg = self._parse_candump_line(line)
                    if msg:
                        self._messages.append(msg)
                        self._stats[msg.arb_id] += 1
                        for cb in self._callbacks:
                            try:
                                cb(msg)
                            except:
                                pass
                else:
                    time.sleep(0.01)

        self._thread = threading.Thread(target=read_output, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop monitoring"""
        self._running = False

    def _parse_candump_line(self, line: str) -> Optional[CANMessage]:
        """Parse candump output format: can0  123   [8]  01 02 03 04 05 06 07 08"""
        try:
            parts = line.strip().split()
            if len(parts) >= 4:
                bus = parts[0]
                arb_id = int(parts[1], 16)
                dlc = int(parts[2].strip('[]'))
                data = bytes([int(x, 16) for x in parts[3:3+dlc]])

                return CANMessage(
                    timestamp=time.time(),
                    bus=bus,
                    arb_id=arb_id,
                    data=data,
                    dlc=dlc
                )
        except:
            pass
        return None

    def get_statistics(self) -> dict:
        return {
            "total_messages": len(self._messages),
            "unique_ids": len(self._stats),
            "top_ids": sorted(self._stats.items(), key=lambda x: -x[1])[:20],
        }


class CANInjector:
    """Inject CAN messages"""

    def __init__(self, ssh: NBTSSHConnection, bus: str = "can0"):
        self.ssh = ssh
        self.bus = bus

    def send_message(self, arb_id: int, data: bytes) -> bool:
        """Send a single CAN message"""
        # Format: cansend can0 123#0102030405060708
        data_hex = ''.join(f'{b:02X}' for b in data)
        command = f"cansend {self.bus} {arb_id:03X}#{data_hex}"

        rc, out, err = self.ssh.execute(command)

        if rc == 0:
            logger.info(f"Sent: {self.bus} {arb_id:03X}#{data_hex}")
            return True
        else:
            logger.error(f"Send failed: {err}")
            return False

    def send_periodic(self, arb_id: int, data: bytes, interval_ms: int, count: int = 0):
        """Send periodic CAN messages"""
        # Use cangen if available
        data_hex = ''.join(f'{b:02X}' for b in data)

        if count > 0:
            command = f"cangen {self.bus} -g {interval_ms} -n {count} -I {arb_id:03X} -D {data_hex}"
        else:
            command = f"cangen {self.bus} -g {interval_ms} -I {arb_id:03X} -D {data_hex}"

        rc, out, err = self.ssh.execute(command)
        return rc == 0


class UDSOverCAN:
    """Send UDS requests over CAN"""

    def __init__(self, injector: CANInjector, monitor: CANMonitor,
                 tx_id: int = 0x7DF, rx_id: int = 0x7E8):
        self.injector = injector
        self.monitor = monitor
        self.tx_id = tx_id
        self.rx_id = rx_id
        self._response = None
        self._response_event = threading.Event()

    def _handle_response(self, msg: CANMessage):
        """Handle CAN response messages"""
        if msg.arb_id == self.rx_id:
            self._response = msg
            self._response_event.set()

    def send_uds(self, data: bytes, timeout: float = 2.0) -> Optional[bytes]:
        """Send UDS request and wait for response"""
        self._response = None
        self._response_event.clear()

        # Add response callback
        self.monitor.add_callback(self._handle_response)

        # Build ISO-TP single frame (for data <= 7 bytes)
        if len(data) <= 7:
            frame = bytes([len(data)]) + data + bytes(7 - len(data))
            self.injector.send_message(self.tx_id, frame)
        else:
            # Multi-frame not implemented yet
            logger.error("Multi-frame messages not yet supported")
            return None

        # Wait for response
        if self._response_event.wait(timeout):
            if self._response and len(self._response.data) > 1:
                pci = self._response.data[0]
                if pci <= 0x07:  # Single frame
                    length = pci
                    return self._response.data[1:1+length]

        return None


def discover_command(args):
    """Discover NBT CAN interfaces"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    can = NBTCANInterface(ssh)
    buses = can.discover_interfaces()

    print("\n" + "="*60)
    print("  NBT CAN Bus Discovery")
    print("="*60)

    if buses:
        for name, info in buses.items():
            print(f"\n  {name}: {info['description']}")
            print(f"    Device: {info['device']}")
            print(f"    Status: {info['status']}")
    else:
        print("\n  No CAN interfaces found via standard methods")
        print("  Checking alternative interfaces...")

        # Check for internal diagnostic interface
        rc, out, err = ssh.execute("ls /dev/io-* 2>/dev/null | head -10")
        if out:
            print(f"\n  IO interfaces: {out}")

    # List available tools
    rc, out, err = ssh.execute("ls /fs/sda0/bin/ 2>/dev/null | grep -i can || echo 'No CAN tools in path'")
    print(f"\n  Available tools:\n{out}")

    return 0


def monitor_command(args):
    """Monitor CAN bus traffic"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    monitor = CANMonitor(ssh, args.bus)

    def print_message(msg: CANMessage):
        print(f"  {msg.timestamp:.3f} | {msg}")

    monitor.add_callback(print_message)

    print("\n" + "="*60)
    print(f"  Monitoring CAN Bus: {args.bus}")
    print("="*60)
    print("  Press Ctrl+C to stop\n")

    monitor.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        monitor.stop()
        stats = monitor.get_statistics()
        print(f"\n\n  Total messages: {stats['total_messages']}")
        print(f"  Unique IDs: {stats['unique_ids']}")
        if stats['top_ids']:
            print("  Top IDs:")
            for arb_id, count in stats['top_ids'][:10]:
                print(f"    0x{arb_id:03X}: {count}")

    return 0


def inject_command(args):
    """Inject CAN message"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    injector = CANInjector(ssh, args.bus)

    arb_id = int(args.id, 0)
    data = bytes.fromhex(args.data)

    print(f"\nInjecting: {args.bus} {arb_id:03X}#{data.hex().upper()}")

    if args.repeat > 1:
        for i in range(args.repeat):
            injector.send_message(arb_id, data)
            time.sleep(args.interval / 1000.0)
    else:
        injector.send_message(arb_id, data)

    return 0


def log_command(args):
    """Log CAN traffic to file"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    monitor = CANMonitor(ssh, args.bus)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = args.output or f"can_log_{args.bus}_{timestamp}.json"

    messages = []

    def collect_message(msg: CANMessage):
        messages.append(msg.to_dict())
        if len(messages) % 100 == 0:
            print(f"  Captured: {len(messages)} messages", end='\r')

    monitor.add_callback(collect_message)

    print("\n" + "="*60)
    print(f"  Logging CAN Bus: {args.bus}")
    print(f"  Output: {filename}")
    print("="*60)
    print("  Press Ctrl+C to stop\n")

    monitor.start()
    start_time = time.time()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        monitor.stop()

    elapsed = time.time() - start_time

    # Save log
    output = {
        "log_info": {
            "timestamp": datetime.now().isoformat(),
            "bus": args.bus,
            "duration_seconds": elapsed,
            "message_count": len(messages),
        },
        "messages": messages
    }

    with open(filename, 'w') as f:
        json.dump(output, f, indent=2)

    print(f"\n\n  Saved {len(messages)} messages to {filename}")
    print(f"  Duration: {elapsed:.1f}s")
    print(f"  Rate: {len(messages)/elapsed:.1f} msg/s")

    return 0


def main():
    parser = argparse.ArgumentParser(description='NBT CAN Bus Bridge')
    parser.add_argument('--host', default='nbt', help='NBT hostname (default: nbt)')
    parser.add_argument('--user', default='root', help='SSH user (default: root)')

    subparsers = parser.add_subparsers(dest='command')

    # Discover
    subparsers.add_parser('discover', help='Discover CAN interfaces')

    # Monitor
    mon_parser = subparsers.add_parser('monitor', help='Monitor CAN traffic')
    mon_parser.add_argument('--bus', default='can0', help='CAN bus to monitor')

    # Inject
    inj_parser = subparsers.add_parser('inject', help='Inject CAN message')
    inj_parser.add_argument('--bus', default='can0', help='CAN bus')
    inj_parser.add_argument('--id', required=True, help='Arbitration ID (hex)')
    inj_parser.add_argument('--data', required=True, help='Data bytes (hex)')
    inj_parser.add_argument('--repeat', type=int, default=1, help='Repeat count')
    inj_parser.add_argument('--interval', type=int, default=100, help='Interval (ms)')

    # Log
    log_parser = subparsers.add_parser('log', help='Log CAN traffic')
    log_parser.add_argument('--bus', default='can0', help='CAN bus to log')
    log_parser.add_argument('-o', '--output', help='Output file')

    args = parser.parse_args()

    if args.command == 'discover':
        return discover_command(args)
    elif args.command == 'monitor':
        return monitor_command(args)
    elif args.command == 'inject':
        return inject_command(args)
    elif args.command == 'log':
        return log_command(args)
    else:
        parser.print_help()
        return 0


if __name__ == '__main__':
    sys.exit(main())
