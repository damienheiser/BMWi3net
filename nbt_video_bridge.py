#!/usr/bin/env python3
"""
NBT Video Bridge

Captures and injects video to/from BMW NBT head unit display via SSH.

NBT Device Structure (QNX-based):
- /dev/apix0, apix1, apix2 - APIX video interfaces (apix2 = main display)
- /dev/videocapture - Video capture device
- /dev/nvideocapture - Native video capture
- /dev/screen - Screen compositor
- /dev/msvdx - Video decoder

Capabilities:
1. Screen capture from NBT display
2. Video streaming over network (MJPEG/H264)
3. Video injection (AirPlay-style mirroring)
4. Framebuffer manipulation

NBT Display: 1280x480 @ 30fps (typical for CID display)

Usage:
    python3 nbt_video_bridge.py --host nbt capture --output screen.raw
    python3 nbt_video_bridge.py --host nbt stream --port 8080
    python3 nbt_video_bridge.py --host nbt inject --input video.mp4
    python3 nbt_video_bridge.py --host nbt airplay --port 7000
"""

import sys
import os
import json
import time
import socket
import struct
import argparse
import threading
import subprocess
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from http.server import HTTPServer, BaseHTTPRequestHandler
import socketserver

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# NBT Display specifications
NBT_WIDTH = 1280
NBT_HEIGHT = 480
NBT_FPS = 30
NBT_PIXEL_FORMAT = "rgb565"  # 16-bit RGB


@dataclass
class DisplayConfig:
    """NBT display configuration"""
    width: int = NBT_WIDTH
    height: int = NBT_HEIGHT
    fps: int = NBT_FPS
    pixel_format: str = NBT_PIXEL_FORMAT
    bits_per_pixel: int = 16


class NBTSSHConnection:
    """SSH connection to NBT"""

    def __init__(self, host: str = "nbt", user: str = "root"):
        self.host = host
        self.user = user
        self._connected = False

    def connect(self) -> bool:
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

    def execute_binary(self, command: str, timeout: int = 30) -> Tuple[int, bytes, str]:
        """Execute command and get binary output"""
        try:
            result = subprocess.run(
                ["ssh", f"{self.user}@{self.host}", command],
                capture_output=True,
                timeout=timeout
            )
            return (result.returncode, result.stdout, result.stderr.decode() if result.stderr else "")
        except Exception as e:
            return (-1, b"", str(e))

    def stream_command(self, command: str) -> subprocess.Popen:
        """Stream command output"""
        return subprocess.Popen(
            ["ssh", f"{self.user}@{self.host}", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )


class NBTVideoCapture:
    """Capture video from NBT display"""

    def __init__(self, ssh: NBTSSHConnection, config: DisplayConfig = None):
        self.ssh = ssh
        self.config = config or DisplayConfig()
        self._running = False

    def discover_devices(self) -> Dict[str, Any]:
        """Discover video-related devices on NBT"""
        devices = {}

        # Check for APIX devices
        rc, out, err = self.ssh.execute("ls -la /dev/apix* 2>/dev/null")
        if rc == 0 and out:
            devices["apix"] = out.strip().split('\n')
            logger.info(f"APIX devices: {devices['apix']}")

        # Check for video capture
        rc, out, err = self.ssh.execute("ls -la /dev/*video* /dev/*capture* 2>/dev/null")
        if rc == 0 and out:
            devices["video"] = out.strip().split('\n')
            logger.info(f"Video devices: {devices['video']}")

        # Check screen device
        rc, out, err = self.ssh.execute("ls -la /dev/screen* 2>/dev/null")
        if rc == 0 and out:
            devices["screen"] = out.strip().split('\n')

        # Check framebuffer if available
        rc, out, err = self.ssh.execute("ls -la /dev/fb* 2>/dev/null")
        if rc == 0 and out:
            devices["framebuffer"] = out.strip().split('\n')

        return devices

    def get_screen_info(self) -> dict:
        """Get screen/display information"""
        info = {
            "width": self.config.width,
            "height": self.config.height,
            "format": self.config.pixel_format,
        }

        # Try to get actual display info from QNX
        rc, out, err = self.ssh.execute("screencmd info 2>/dev/null || echo 'no screencmd'")
        if rc == 0 and "no screencmd" not in out:
            logger.info(f"Screen info: {out}")

        # Check video driver info
        rc, out, err = self.ssh.execute("cat /proc/video 2>/dev/null || sloginfo 2>&1 | grep -i video | head -5")
        if rc == 0 and out:
            logger.info(f"Video driver: {out[:200]}")

        return info

    def capture_screenshot(self) -> Optional[bytes]:
        """Capture single screenshot from NBT"""
        # Method 1: Try screencap if available
        rc, data, err = self.ssh.execute_binary("screencap /tmp/screenshot.raw && cat /tmp/screenshot.raw")
        if rc == 0 and data:
            return data

        # Method 2: Try reading from video capture device
        frame_size = self.config.width * self.config.height * (self.config.bits_per_pixel // 8)
        rc, data, err = self.ssh.execute_binary(f"head -c {frame_size} /dev/videocapture 2>/dev/null")
        if rc == 0 and len(data) == frame_size:
            return data

        # Method 3: Read from framebuffer if available
        rc, data, err = self.ssh.execute_binary(f"head -c {frame_size} /dev/fb0 2>/dev/null")
        if rc == 0 and len(data) == frame_size:
            return data

        # Method 4: Try APIX interface
        rc, data, err = self.ssh.execute_binary(f"head -c {frame_size} /dev/apix2 2>/dev/null")
        if rc == 0 and len(data) > 0:
            return data

        logger.warning("No capture method available")
        return None

    def capture_stream(self, output_callback: callable, duration: float = 0):
        """Capture video stream"""
        self._running = True
        start_time = time.time()

        frame_size = self.config.width * self.config.height * (self.config.bits_per_pixel // 8)
        interval = 1.0 / self.config.fps

        # Try to use continuous capture
        command = f"while true; do head -c {frame_size} /dev/videocapture; sleep {interval:.3f}; done"
        process = self.ssh.stream_command(command)

        frame_count = 0
        buffer = b''

        try:
            while self._running:
                chunk = process.stdout.read(8192)
                if chunk:
                    buffer += chunk

                    while len(buffer) >= frame_size:
                        frame = buffer[:frame_size]
                        buffer = buffer[frame_size:]
                        frame_count += 1
                        output_callback(frame, frame_count)

                if duration > 0 and (time.time() - start_time) >= duration:
                    break

        except Exception as e:
            logger.error(f"Capture error: {e}")
        finally:
            process.terminate()
            self._running = False

        return frame_count

    def stop(self):
        self._running = False


class NBTVideoInjector:
    """Inject video into NBT display"""

    def __init__(self, ssh: NBTSSHConnection, config: DisplayConfig = None):
        self.ssh = ssh
        self.config = config or DisplayConfig()
        self._running = False

    def inject_frame(self, frame_data: bytes) -> bool:
        """Inject a single frame"""
        # Write to framebuffer or APIX device
        # This typically requires the frame in correct format (RGB565)

        # Try framebuffer first
        command = f"cat > /dev/fb0"
        try:
            process = subprocess.Popen(
                ["ssh", f"{self.ssh.user}@{self.ssh.host}", command],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            process.stdin.write(frame_data)
            process.stdin.close()
            process.wait(timeout=1)
            return process.returncode == 0
        except:
            return False

    def inject_video_file(self, file_path: str) -> bool:
        """Inject video file using ffmpeg on NBT"""
        # Transfer file to NBT and play with ffmpeg
        width = self.config.width
        height = self.config.height
        fps = self.config.fps

        # Copy file to NBT
        rc = subprocess.run(
            ["scp", file_path, f"{self.ssh.user}@{self.ssh.host}:/tmp/inject_video.mp4"],
            capture_output=True
        ).returncode

        if rc != 0:
            logger.error("Failed to copy video to NBT")
            return False

        # Play with ffmpeg to framebuffer
        command = f'''
        ffmpeg -i /tmp/inject_video.mp4 \
            -vf "scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2" \
            -r {fps} \
            -pix_fmt rgb565le \
            -f fbdev /dev/fb0
        '''

        rc, out, err = self.ssh.execute(command, timeout=300)
        return rc == 0

    def start_network_receiver(self, port: int = 5000):
        """Start a network video receiver on NBT"""
        # Start ffmpeg receiver on NBT listening for network stream
        command = f'''
        ffmpeg -f mpegts -i "udp://0.0.0.0:{port}" \
            -vf "scale={self.config.width}:{self.config.height}" \
            -r {self.config.fps} \
            -pix_fmt rgb565le \
            -f fbdev /dev/fb0 &
        '''

        rc, out, err = self.ssh.execute(command)
        if rc == 0:
            logger.info(f"Network receiver started on port {port}")
            logger.info(f"Stream with: ffmpeg -i input.mp4 -f mpegts udp://{self.ssh.host}:{port}")
        return rc == 0


class MJPEGStreamHandler(BaseHTTPRequestHandler):
    """HTTP handler for MJPEG streaming"""

    capture = None
    config = None

    def log_message(self, format, *args):
        logger.debug(f"{self.address_string()} - {format % args}")

    def do_GET(self):
        if self.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            html = f'''
            <html>
            <head><title>NBT Screen Stream</title></head>
            <body style="margin:0; background:#000;">
                <img src="/stream" style="width:100%; height:auto;" />
            </body>
            </html>
            '''
            self.wfile.write(html.encode())

        elif self.path == '/stream':
            self.send_response(200)
            self.send_header('Content-type', 'multipart/x-mixed-replace; boundary=frame')
            self.end_headers()

            try:
                while True:
                    frame = self.capture.capture_screenshot()
                    if frame:
                        # Convert RGB565 to JPEG
                        jpeg_data = self._rgb565_to_jpeg(frame)
                        if jpeg_data:
                            self.wfile.write(b'--frame\r\n')
                            self.wfile.write(b'Content-Type: image/jpeg\r\n\r\n')
                            self.wfile.write(jpeg_data)
                            self.wfile.write(b'\r\n')
                    time.sleep(1.0 / self.config.fps)
            except Exception as e:
                logger.error(f"Stream error: {e}")

        elif self.path == '/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            status = {
                "width": self.config.width,
                "height": self.config.height,
                "fps": self.config.fps,
                "format": self.config.pixel_format,
            }
            self.wfile.write(json.dumps(status).encode())

        else:
            self.send_error(404)

    def _rgb565_to_jpeg(self, rgb565_data: bytes) -> Optional[bytes]:
        """Convert RGB565 frame to JPEG"""
        try:
            # Use ffmpeg for conversion
            cmd = [
                'ffmpeg', '-y',
                '-f', 'rawvideo',
                '-pix_fmt', 'rgb565le',
                '-s', f'{self.config.width}x{self.config.height}',
                '-i', 'pipe:0',
                '-f', 'mjpeg',
                '-q:v', '5',
                'pipe:1'
            ]

            proc = subprocess.run(
                cmd,
                input=rgb565_data,
                capture_output=True,
                timeout=5
            )

            if proc.returncode == 0:
                return proc.stdout
        except Exception as e:
            logger.error(f"Conversion error: {e}")

        return None


class VideoStreamServer:
    """HTTP server for video streaming"""

    def __init__(self, capture: NBTVideoCapture, port: int = 8080):
        self.capture = capture
        self.port = port
        self.server = None

    def start(self):
        """Start HTTP server"""
        MJPEGStreamHandler.capture = self.capture
        MJPEGStreamHandler.config = self.capture.config

        self.server = HTTPServer(('0.0.0.0', self.port), MJPEGStreamHandler)
        logger.info(f"Video stream server started at http://0.0.0.0:{self.port}")

        try:
            self.server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self.server.shutdown()

    def stop(self):
        if self.server:
            self.server.shutdown()


def discover_command(args):
    """Discover video devices"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    capture = NBTVideoCapture(ssh)
    devices = capture.discover_devices()
    info = capture.get_screen_info()

    print("\n" + "="*60)
    print("  NBT Video Device Discovery")
    print("="*60)

    for category, device_list in devices.items():
        print(f"\n  {category}:")
        for dev in device_list:
            print(f"    {dev}")

    print(f"\n  Display Config:")
    print(f"    Resolution: {info['width']}x{info['height']}")
    print(f"    Format: {info['format']}")

    return 0


def capture_command(args):
    """Capture screenshot"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    capture = NBTVideoCapture(ssh)

    print("\n  Capturing NBT screen...")
    data = capture.capture_screenshot()

    if data:
        with open(args.output, 'wb') as f:
            f.write(data)
        print(f"  Saved {len(data)} bytes to {args.output}")
        print(f"  Format: {capture.config.width}x{capture.config.height} {capture.config.pixel_format}")
    else:
        print("  Capture failed - try different device")
        return 1

    return 0


def stream_command(args):
    """Start video stream server"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    capture = NBTVideoCapture(ssh)
    server = VideoStreamServer(capture, args.port)

    print("\n" + "="*60)
    print("  NBT Video Stream Server")
    print("="*60)
    print(f"  Stream URL: http://localhost:{args.port}/stream")
    print(f"  Web UI: http://localhost:{args.port}/")
    print(f"  Resolution: {capture.config.width}x{capture.config.height}")
    print("  Press Ctrl+C to stop\n")

    server.start()
    return 0


def inject_command(args):
    """Inject video to NBT"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    injector = NBTVideoInjector(ssh)

    print(f"\n  Injecting video: {args.input}")
    if injector.inject_video_file(args.input):
        print("  Injection complete")
        return 0
    else:
        print("  Injection failed")
        return 1


def airplay_command(args):
    """Start AirPlay-style receiver"""
    ssh = NBTSSHConnection(args.host, args.user)
    if not ssh.connect():
        return 1

    injector = NBTVideoInjector(ssh)

    print("\n" + "="*60)
    print("  NBT AirPlay-Style Receiver")
    print("="*60)

    if injector.start_network_receiver(args.port):
        print(f"  Receiver active on UDP port {args.port}")
        print(f"\n  To stream from your Mac:")
        print(f"    ffmpeg -f avfoundation -i \"1:\" -f mpegts udp://{args.host}:{args.port}")
        print(f"\n  To stream a file:")
        print(f"    ffmpeg -i video.mp4 -f mpegts udp://{args.host}:{args.port}")
        return 0
    else:
        print("  Failed to start receiver")
        return 1


def main():
    parser = argparse.ArgumentParser(description='NBT Video Bridge')
    parser.add_argument('--host', default='nbt', help='NBT hostname')
    parser.add_argument('--user', default='root', help='SSH user')

    subparsers = parser.add_subparsers(dest='command')

    # Discover
    subparsers.add_parser('discover', help='Discover video devices')

    # Capture
    cap_parser = subparsers.add_parser('capture', help='Capture screenshot')
    cap_parser.add_argument('-o', '--output', default='nbt_screen.raw', help='Output file')

    # Stream
    stream_parser = subparsers.add_parser('stream', help='Start video stream server')
    stream_parser.add_argument('--port', type=int, default=8080, help='HTTP port')

    # Inject
    inject_parser = subparsers.add_parser('inject', help='Inject video')
    inject_parser.add_argument('-i', '--input', required=True, help='Input video file')

    # AirPlay
    airplay_parser = subparsers.add_parser('airplay', help='Start AirPlay-style receiver')
    airplay_parser.add_argument('--port', type=int, default=5000, help='UDP port')

    args = parser.parse_args()

    if args.command == 'discover':
        return discover_command(args)
    elif args.command == 'capture':
        return capture_command(args)
    elif args.command == 'stream':
        return stream_command(args)
    elif args.command == 'inject':
        return inject_command(args)
    elif args.command == 'airplay':
        return airplay_command(args)
    else:
        parser.print_help()
        return 0


if __name__ == '__main__':
    sys.exit(main())
