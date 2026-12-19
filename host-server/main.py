"""Entry point for iPadPenHost (GUI, --cli, and --self-test modes)."""

from __future__ import annotations

import argparse
import platform
import sys
import time

from backends import create_backend
from display import list_monitors, map_to_monitor
from math_utils import altitude_azimuth_to_tilt
from network import DEFAULT_UDP_PORT, HostController
from protocol import PACKET_SIZE, PenFlags, PenPacket
from usbmux import DEFAULT_DEVICE_PORT


def run_self_test() -> int:
    """Verify protocol serialization, tilt math, display mapping, and backend instantiation."""
    pkt = PenPacket(flags=int(PenFlags.CONTACT), x=0.5, y=0.25, pressure=0.75, tilt_x=15, tilt_y=-20)
    raw = pkt.pack()
    assert len(raw) == PACKET_SIZE == 20, f"Unexpected packet length: {len(raw)}"
    decoded = PenPacket.unpack(raw)
    assert abs(decoded.x - 0.5) < 1e-5 and abs(decoded.pressure - 0.75) < 1e-5
    assert decoded.tilt_x == 15 and decoded.tilt_y == -20

    tx, ty = altitude_azimuth_to_tilt(1.57079632679, 0.0)
    assert tx == 0 and ty == 0, f"Expected (0, 0), got ({tx}, {ty})"

    monitors = list_monitors(include_all_option=True)
    assert len(monitors) >= 1
    px, py = map_to_monitor(0.5, 0.5, monitors[0], lock_aspect=True)
    assert monitors[0].left <= px < monitors[0].right
    assert monitors[0].top <= py < monitors[0].bottom

    backend = create_backend()
    print(f"SELF-TEST OK | OS={platform.system()} | Backend={backend.backend_name} | Monitors={len(monitors)}")
    return 0


def run_cli(mode: str, udp_port: int, usb_port: int) -> int:
    controller = HostController(udp_port=udp_port, usb_port=usb_port)
    controller.start(mode=mode)
    m = controller.get_metrics()
    print(f"iPadPenHost CLI başlatıldı (mod={mode})")
    print(f"  Sürücü     : {m.backend_name} (hazır={m.backend_ok})")
    if m.backend_error:
        print(f"  Uyarı      : {m.backend_error}")
    print(f"  Wi-Fi UDP  : {m.local_ip}:{udp_port} (mDNS={m.bonjour_active})")
    print(f"  USB Port   : {usb_port}")
    print(f"  Monitör    : {controller.selected_monitor.label}")
    print("Çıkmak için Ctrl+C tuşlarına basın.")
    try:
        while True:
            time.sleep(1.0)
            m = controller.get_metrics()
            print(
                f"\r[{m.active_source}] P={int(m.pressure*100):3d}% "
                f"Tilt=({m.tilt_x:3d},{m.tilt_y:3d}) {m.packets_per_sec:3d}Hz   ",
                end="",
                flush=True,
            )
    except KeyboardInterrupt:
        print("\nKapatılıyor...")
    finally:
        controller.stop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="iPadPenHost — Cross-platform graphics tablet server")
    parser.add_argument("--cli", action="store_true", help="Arayüzsüz komut satırı modunda çalıştır")
    parser.add_argument("--mode", choices=("auto", "usb", "wifi"), default="auto", help="Bağlantı modu")
    parser.add_argument("--udp-port", type=int, default=DEFAULT_UDP_PORT, help="Wi-Fi UDP portu (varsayılan: 9876)")
    parser.add_argument("--usb-port", type=int, default=DEFAULT_DEVICE_PORT, help="USB TCP portu (varsayılan: 9877)")
    parser.add_argument("--self-test", action="store_true", help="Bileşen doğrulama testi çalıştırıp çık")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if args.cli:
        return run_cli(args.mode, args.udp_port, args.usb_port)

    from ui import HostStatusUI

    controller = HostController(udp_port=args.udp_port, usb_port=args.usb_port)
    controller.mode = args.mode
    app = HostStatusUI(controller)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
