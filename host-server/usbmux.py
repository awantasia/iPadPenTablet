"""Pure-Python usbmuxd tunnel client for USB connection to the iPad app."""

from __future__ import annotations

from dataclasses import dataclass
import platform
import plistlib
import socket
import struct
import threading
import time
from typing import Callable, List

from protocol import MsgType, PacketStreamDecoder, PenPacket, PingFlags

USBMUX_HEADER = struct.Struct("<IIII")
USBMUX_VERSION_PLIST = 1
USBMUX_MSG_PLIST = 8
USBMUX_WIN_HOST = "127.0.0.1"
USBMUX_WIN_PORT = 27015
USBMUX_MAC_SOCKET = "/var/run/usbmuxd"
DEFAULT_DEVICE_PORT = 9877


class USBMuxError(RuntimeError):
    """Raised when communicating with usbmuxd fails."""


@dataclass(frozen=True, slots=True)
class USBDeviceInfo:
    device_id: int
    serial: str
    connection_type: str = "USB"


def encode_plist_message(payload: dict, tag: int = 1) -> bytes:
    """Encode an usbmuxd version-1 plist request message."""
    body = plistlib.dumps(payload, fmt=plistlib.FMT_XML)
    header = USBMUX_HEADER.pack(USBMUX_HEADER.size + len(body), USBMUX_VERSION_PLIST, USBMUX_MSG_PLIST, tag)
    return header + body


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise USBMuxError("usbmuxd bağlantısı beklenmedik şekilde kapandı.")
        buf.extend(chunk)
    return bytes(buf)


def read_plist_message(sock: socket.socket) -> tuple[int, dict]:
    """Read a single usbmuxd plist message from a socket."""
    raw_hdr = _recv_exact(sock, USBMUX_HEADER.size)
    length, version, msg_type, tag = USBMUX_HEADER.unpack(raw_hdr)
    body_len = length - USBMUX_HEADER.size
    if body_len < 0 or body_len > 1_048_576:
        raise USBMuxError(f"Geçersiz usbmuxd mesaj uzunluğu: {length}")
    if version != USBMUX_VERSION_PLIST or msg_type != USBMUX_MSG_PLIST:
        _recv_exact(sock, body_len)
        raise USBMuxError(f"Beklenmeyen usbmuxd sürümü/tipi: v={version}, msg={msg_type}")
    raw_body = _recv_exact(sock, body_len)
    payload = plistlib.loads(raw_body)
    if not isinstance(payload, dict):
        raise USBMuxError("usbmuxd plist yanıtı dict değil.")
    return tag, payload


def parse_device_list(payload: dict, usb_only: bool = True) -> List[USBDeviceInfo]:
    """Parse a usbmuxd ListDevices response dictionary."""
    devices: List[USBDeviceInfo] = []
    for entry in payload.get("DeviceList", []):
        props = entry.get("Properties", {})
        conn_type = str(props.get("ConnectionType", ""))
        if usb_only and conn_type and conn_type.upper() != "USB":
            continue
        device_id = entry.get("DeviceID", props.get("DeviceID"))
        if device_id is None:
            continue
        serial = str(props.get("SerialNumber", ""))
        devices.append(USBDeviceInfo(device_id=int(device_id), serial=serial, connection_type=conn_type or "USB"))
    return devices


def open_usbmux_socket(timeout: float = 3.0) -> socket.socket:
    """Open a socket to the OS usbmuxd daemon (Windows TCP 27015 / macOS Unix socket)."""
    system = platform.system()
    if system == "Windows":
        sock = socket.create_connection((USBMUX_WIN_HOST, USBMUX_WIN_PORT), timeout=timeout)
        sock.settimeout(timeout)
        return sock
    if hasattr(socket, "AF_UNIX"):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect(USBMUX_MAC_SOCKET)
        return sock
    raise USBMuxError(f"Bu platformda usbmuxd desteklenmiyor: {system}")


def list_usb_devices(timeout: float = 2.0) -> List[USBDeviceInfo]:
    """Query usbmuxd and return currently attached USB iOS/iPadOS devices."""
    sock = open_usbmux_socket(timeout=timeout)
    try:
        req = {
            "MessageType": "ListDevices",
            "ClientVersionString": "iPadPenHost/1.0",
            "ProgName": "iPadPenHost",
        }
        sock.sendall(encode_plist_message(req, tag=1))
        _, resp = read_plist_message(sock)
        return parse_device_list(resp, usb_only=True)
    finally:
        sock.close()


def connect_device(device_id: int, port: int = DEFAULT_DEVICE_PORT, timeout: float = 3.0) -> socket.socket:
    """Establish a direct TCP tunnel via usbmuxd to `port` on the given iPad."""
    sock = open_usbmux_socket(timeout=timeout)
    try:
        req = {
            "MessageType": "Connect",
            "ClientVersionString": "iPadPenHost/1.0",
            "ProgName": "iPadPenHost",
            "DeviceID": int(device_id),
            "PortNumber": socket.htons(int(port)),
        }
        sock.sendall(encode_plist_message(req, tag=2))
        _, resp = read_plist_message(sock)
        result_code = int(resp.get("Number", -1))
        if result_code != 0:
            raise USBMuxError(f"usbmuxd Connect reddedildi (kod: {result_code}).")
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        sock.settimeout(1.0)
        return sock
    except Exception:
        sock.close()
        raise


class USBMuxBridge:
    """Background worker that auto-connects to an iPad over USB via usbmuxd."""

    def __init__(
        self,
        on_packet: Callable[[PenPacket, str], None],
        on_status: Callable[[bool, str], None] | None = None,
        device_port: int = DEFAULT_DEVICE_PORT,
    ) -> None:
        self._on_packet = on_packet
        self._on_status = on_status
        self._device_port = device_port
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_sock: socket.socket | None = None
        self._connected = False
        self._status_text = "USB bekleniyor"

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def status_text(self) -> str:
        return self._status_text

    def _set_status(self, connected: bool, text: str) -> None:
        if connected != self._connected or text != self._status_text:
            self._connected = connected
            self._status_text = text
            if self._on_status:
                self._on_status(connected, text)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="USBMuxBridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._active_sock
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._set_status(False, "USB durduruldu")

    def _run(self) -> None:
        decoder = PacketStreamDecoder()
        while not self._stop_event.is_set():
            sock: socket.socket | None = None
            try:
                devices = list_usb_devices(timeout=1.5)
                if not devices:
                    self._set_status(False, "USB: iPad aranıyor...")
                    self._stop_event.wait(1.0)
                    continue

                target = devices[0]
                sock = connect_device(target.device_id, port=self._device_port, timeout=2.0)
                self._active_sock = sock
                decoder.reset()
                short_serial = target.serial[:8] if target.serial else f"#{target.device_id}"
                self._set_status(True, f"USB Bağlı ({short_serial})")

                while not self._stop_event.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    for pkt in decoder.feed(chunk):
                        if pkt.msg_type == MsgType.PING_PONG and pkt.flags == PingFlags.PING:
                            pong = PenPacket.make_pong(timestamp_ms=pkt.x, seq=pkt.tilt_x)
                            sock.sendall(pong.pack())
                        self._on_packet(pkt, "USB")
            except OSError:
                self._set_status(False, "USB: usbmuxd bekleniyor (Apple Devices/iTunes)")
            except USBMuxError:
                self._set_status(False, "USB: iPad uygulaması bekleniyor (port 9877)")
            finally:
                self._active_sock = None
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                if self._connected:
                    self._set_status(False, "USB bağlantısı koptu")
            if not self._stop_event.is_set():
                self._stop_event.wait(1.0)
