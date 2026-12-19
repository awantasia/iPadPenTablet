"""UDP server, mDNS/Bonjour advertiser, and unified HostController."""

from __future__ import annotations

from dataclasses import dataclass
import platform
import socket
import threading
import time
from typing import Callable, List

from backends import TabletBackend, create_backend
from display import MonitorInfo, get_primary_monitor, list_monitors, map_to_monitor
from protocol import MsgType, PACKET_SIZE, PenPacket, PingFlags, ShortcutFlags
from usbmux import DEFAULT_DEVICE_PORT, USBMuxBridge

SERVICE_TYPE = "_ipadpen._udp.local."
DEFAULT_UDP_PORT = 9876


def get_local_ip() -> str:
    """Best-effort detection of the active LAN IPv4 address."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


class BonjourAdvertiser:
    """Advertises `_ipadpen._udp.local.` on the LAN via zeroconf."""

    def __init__(self, port: int = DEFAULT_UDP_PORT) -> None:
        self._port = port
        self._zeroconf = None
        self._info = None
        self._active = False
        self._error = ""

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def last_error(self) -> str:
        return self._error

    def start(self) -> bool:
        if self._active:
            return True
        try:
            from zeroconf import ServiceInfo, Zeroconf

            ip_str = get_local_ip()
            hostname = socket.gethostname().split(".")[0] or "Desktop"
            safe_host = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in hostname)
            service_name = f"iPadPen-{safe_host}.{SERVICE_TYPE}"

            self._info = ServiceInfo(
                SERVICE_TYPE,
                service_name,
                addresses=[socket.inet_aton(ip_str)],
                port=self._port,
                properties={
                    b"ver": b"1",
                    b"os": platform.system().encode("utf-8"),
                    b"host": hostname.encode("utf-8"),
                },
                server=f"{safe_host}.local.",
            )
            self._zeroconf = Zeroconf()
            self._zeroconf.register_service(self._info)
            self._active = True
            self._error = ""
            return True
        except Exception as exc:
            self._error = str(exc)
            self._active = False
            return False

    def stop(self) -> None:
        if self._zeroconf is not None:
            try:
                if self._info is not None:
                    self._zeroconf.unregister_service(self._info)
                self._zeroconf.close()
            except Exception:
                pass
        self._zeroconf = None
        self._info = None
        self._active = False


class UDPTabletServer:
    """Low-latency UDP packet listener on port 9876."""

    def __init__(
        self,
        on_packet: Callable[[PenPacket, str], None],
        port: int = DEFAULT_UDP_PORT,
        bind_ip: str = "0.0.0.0",
    ) -> None:
        self._on_packet = on_packet
        self._port = port
        self._bind_ip = bind_ip
        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_client_addr: tuple[str, int] | None = None
        self.last_packet_time: float = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
        except OSError:
            pass
        sock.bind((self._bind_ip, self._port))
        sock.settimeout(0.25)
        self._sock = sock
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="UDPTabletServer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _run(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) != PACKET_SIZE:
                continue
            try:
                pkt = PenPacket.unpack(data)
            except ValueError:
                continue
            self.last_client_addr = addr
            self.last_packet_time = time.monotonic()
            if pkt.msg_type == MsgType.PING_PONG and pkt.flags == PingFlags.PING:
                try:
                    pong = PenPacket.make_pong(timestamp_ms=pkt.x, seq=pkt.tilt_x)
                    sock.sendto(pong.pack(), addr)
                except OSError:
                    pass
            self._on_packet(pkt, f"Wi-Fi ({addr[0]})")


@dataclass(slots=True)
class HostMetrics:
    running: bool = False
    mode: str = "auto"
    active_source: str = "Bağlı değil"
    backend_name: str = ""
    backend_ok: bool = False
    backend_error: str = ""
    usb_connected: bool = False
    usb_status: str = "USB bekleniyor"
    wifi_active: bool = False
    bonjour_active: bool = False
    local_ip: str = "127.0.0.1"
    pressure: float = 0.0
    tilt_x: int = 0
    tilt_y: int = 0
    in_contact: bool = False
    in_hover: bool = False
    packets_per_sec: int = 0
    total_packets: int = 0
    latency_ms: float = 0.0


class HostController:
    """Coordinates backend injection, monitor mapping, UDP/Bonjour, and USB bridge."""

    def __init__(
        self,
        backend: TabletBackend | None = None,
        udp_port: int = DEFAULT_UDP_PORT,
        usb_port: int = DEFAULT_DEVICE_PORT,
    ) -> None:
        self._backend = backend or create_backend()
        self._udp_port = udp_port
        self._usb_port = usb_port
        self._lock = threading.Lock()

        self.monitors: List[MonitorInfo] = list_monitors(include_all_option=True)
        self.selected_monitor: MonitorInfo = get_primary_monitor(self.monitors)
        self.lock_aspect: bool = True
        self.tablet_aspect: float = 4.0 / 3.0
        self.mode: str = "auto"  # "auto" | "usb" | "wifi"

        self._udp = UDPTabletServer(on_packet=self._handle_packet, port=self._udp_port)
        self._bonjour = BonjourAdvertiser(port=self._udp_port)
        self._usb = USBMuxBridge(
            on_packet=self._handle_packet,
            on_status=self._handle_usb_status,
            device_port=self._usb_port,
        )

        self._running = False
        self._local_ip = get_local_ip()
        self._active_source = "Bağlı değil"
        self._last_source_time = 0.0
        self._usb_connected = False
        self._usb_status = "USB bekleniyor"
        self._pressure = 0.0
        self._tilt_x = 0
        self._tilt_y = 0
        self._in_contact = False
        self._in_hover = False
        self._latency_ms = 0.0
        self._total_packets = 0
        self._window_packets = 0
        self._window_start = time.monotonic()
        self._packets_per_sec = 0

    def refresh_monitors(self) -> List[MonitorInfo]:
        self.monitors = list_monitors(include_all_option=True)
        if not any(m.index == self.selected_monitor.index for m in self.monitors):
            self.selected_monitor = get_primary_monitor(self.monitors)
        return self.monitors

    def set_monitor(self, monitor: MonitorInfo) -> None:
        with self._lock:
            self.selected_monitor = monitor

    def set_lock_aspect(self, enabled: bool) -> None:
        with self._lock:
            self.lock_aspect = bool(enabled)

    def set_mode(self, mode: str) -> None:
        mode = mode.lower()
        if mode not in ("auto", "usb", "wifi"):
            return
        self.mode = mode
        if self._running:
            self.stop()
            self.start(mode=mode)

    def start(self, mode: str | None = None) -> None:
        if mode in ("auto", "usb", "wifi"):
            self.mode = mode
        if self._running:
            return
        self._local_ip = get_local_ip()
        self._backend.start()
        self._running = True

        if self.mode in ("auto", "wifi"):
            self._udp.start()
            self._bonjour.start()
        if self.mode in ("auto", "usb"):
            self._usb.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._usb.stop()
        self._bonjour.stop()
        self._udp.stop()
        self._backend.stop()
        with self._lock:
            self._active_source = "Durduruldu"
            self._pressure = 0.0
            self._in_contact = False
            self._in_hover = False
            self._packets_per_sec = 0

    def _handle_usb_status(self, connected: bool, text: str) -> None:
        with self._lock:
            self._usb_connected = connected
            self._usb_status = text

    def _handle_packet(self, pkt: PenPacket, source: str) -> None:
        now = time.monotonic()

        # Prioritize USB when both USB and Wi-Fi are active
        if self._usb_connected and source != "USB" and self.mode == "auto":
            return

        if pkt.msg_type == MsgType.PING_PONG:
            if pkt.flags == PingFlags.PONG and pkt.x > 0.0:
                now_ms = (time.time() % 100000.0) * 1000.0
                rtt = now_ms - pkt.x
                if 0.0 <= rtt < 5000.0:
                    with self._lock:
                        self._latency_ms = rtt
            with self._lock:
                self._active_source = source
                self._last_source_time = now
            return

        if pkt.msg_type == MsgType.SHORTCUT:
            sid = pkt.shortcut_id
            if sid is not None:
                pressed = bool(pkt.flags & ShortcutFlags.PRESSED)
                is_hold = bool(pkt.flags & ShortcutFlags.IS_HOLD)
                self._backend.inject_shortcut(sid, pressed=pressed, is_hold=is_hold)
            with self._lock:
                self._active_source = source
                self._last_source_time = now
                self._total_packets += 1
            return

        if pkt.msg_type == MsgType.PEN:
            with self._lock:
                monitor = self.selected_monitor
                lock_aspect = self.lock_aspect
                tablet_aspect = self.tablet_aspect

            px, py = map_to_monitor(
                pkt.x,
                pkt.y,
                monitor,
                lock_aspect=lock_aspect,
                tablet_aspect=tablet_aspect,
            )
            self._backend.inject_pen(
                x=px,
                y=py,
                pressure=pkt.pressure,
                tilt_x=pkt.tilt_x,
                tilt_y=pkt.tilt_y,
                in_contact=pkt.is_contact,
                in_range=pkt.is_hover or pkt.is_contact,
                is_eraser=pkt.is_eraser,
                is_barrel_btn=pkt.is_barrel_btn,
            )

            with self._lock:
                self._active_source = source
                self._last_source_time = now
                self._pressure = pkt.pressure if pkt.is_contact else 0.0
                self._tilt_x = pkt.tilt_x
                self._tilt_y = pkt.tilt_y
                self._in_contact = pkt.is_contact
                self._in_hover = pkt.is_hover
                self._total_packets += 1
                self._window_packets += 1
                elapsed = now - self._window_start
                if elapsed >= 0.5:
                    self._packets_per_sec = int(round(self._window_packets / elapsed))
                    self._window_packets = 0
                    self._window_start = now

    def get_metrics(self) -> HostMetrics:
        now = time.monotonic()
        with self._lock:
            active_src = self._active_source
            if self._running and now - self._last_source_time > 3.0 and not self._usb_connected:
                active_src = "iPad bekleniyor..."
            pps = self._packets_per_sec if (now - self._window_start) < 1.5 else 0
            return HostMetrics(
                running=self._running,
                mode=self.mode,
                active_source=active_src,
                backend_name=self._backend.backend_name,
                backend_ok=self._backend.is_available,
                backend_error=self._backend.last_error,
                usb_connected=self._usb_connected,
                usb_status=self._usb_status,
                wifi_active=self._running and self.mode in ("auto", "wifi"),
                bonjour_active=self._bonjour.is_active,
                local_ip=self._local_ip,
                pressure=self._pressure,
                tilt_x=self._tilt_x,
                tilt_y=self._tilt_y,
                in_contact=self._in_contact,
                in_hover=self._in_hover,
                packets_per_sec=pps,
                total_packets=self._total_packets,
                latency_ms=self._latency_ms,
            )
