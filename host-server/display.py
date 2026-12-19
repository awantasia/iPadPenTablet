"""Multi-monitor enumeration and aspect-ratio-locked coordinate mapping."""

from __future__ import annotations

from dataclasses import dataclass
import platform
from typing import List


@dataclass(frozen=True, slots=True)
class MonitorInfo:
    index: int
    name: str
    left: int
    top: int
    width: int
    height: int
    is_primary: bool = False

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height if self.height > 0 else 16.0 / 9.0

    @property
    def label(self) -> str:
        primary_tag = " [Birincil]" if self.is_primary else ""
        return f"{self.name} ({self.width}x{self.height}){primary_tag}"


def _list_monitors_windows() -> List[MonitorInfo]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    monitors: List[MonitorInfo] = []

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    MONITORINFOF_PRIMARY = 0x00000001

    def _callback(hmon, _hdc, _lprect, _lparam):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            idx = len(monitors) + 1
            is_primary = bool(info.dwFlags & MONITORINFOF_PRIMARY)
            monitors.append(
                MonitorInfo(
                    index=idx,
                    name=f"Ekran {idx}",
                    left=int(r.left),
                    top=int(r.top),
                    width=max(1, int(r.right - r.left)),
                    height=max(1, int(r.bottom - r.top)),
                    is_primary=is_primary,
                )
            )
        return True

    cb = MONITORENUMPROC(_callback)
    user32.EnumDisplayMonitors(None, None, cb, 0)
    return monitors


def _list_monitors_macos() -> List[MonitorInfo]:
    import Quartz

    err, display_ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    if err != 0 or not count:
        return []
    main_id = Quartz.CGMainDisplayID()
    monitors: List[MonitorInfo] = []
    for idx, did in enumerate(display_ids[:count], start=1):
        bounds = Quartz.CGDisplayBounds(did)
        monitors.append(
            MonitorInfo(
                index=idx,
                name=f"Ekran {idx}",
                left=int(round(bounds.origin.x)),
                top=int(round(bounds.origin.y)),
                width=max(1, int(round(bounds.size.width))),
                height=max(1, int(round(bounds.size.height))),
                is_primary=(did == main_id),
            )
        )
    return monitors


def build_combined_monitor(monitors: List[MonitorInfo]) -> MonitorInfo:
    left = min(m.left for m in monitors)
    top = min(m.top for m in monitors)
    right = max(m.right for m in monitors)
    bottom = max(m.bottom for m in monitors)
    return MonitorInfo(
        index=0,
        name="Tüm Monitörler",
        left=left,
        top=top,
        width=max(1, right - left),
        height=max(1, bottom - top),
        is_primary=False,
    )


def list_monitors(include_all_option: bool = True) -> List[MonitorInfo]:
    """Enumerate available displays for the active OS with a safe fallback."""
    system = platform.system()
    monitors: List[MonitorInfo] = []
    try:
        if system == "Windows":
            monitors = _list_monitors_windows()
        elif system == "Darwin":
            monitors = _list_monitors_macos()
    except Exception:
        monitors = []

    if not monitors:
        monitors = [
            MonitorInfo(
                index=1,
                name="Ekran 1",
                left=0,
                top=0,
                width=1920,
                height=1080,
                is_primary=True,
            )
        ]

    if include_all_option and len(monitors) > 1:
        return [*monitors, build_combined_monitor(monitors)]
    return monitors


def get_primary_monitor(monitors: List[MonitorInfo]) -> MonitorInfo:
    for m in monitors:
        if m.is_primary:
            return m
    return monitors[0]


def map_to_monitor(
    nx: float,
    ny: float,
    monitor: MonitorInfo,
    lock_aspect: bool = False,
    tablet_aspect: float = 4.0 / 3.0,
) -> tuple[int, int]:
    """Map normalized [0, 1] tablet coordinates to absolute screen pixels.

    When `lock_aspect` is True, the active tablet region is center-cropped
    (Force Proportions, like Wacom drivers) so circles drawn on the iPad
    remain true circles on the target monitor.
    """
    x = max(0.0, min(1.0, float(nx)))
    y = max(0.0, min(1.0, float(ny)))

    if lock_aspect and tablet_aspect > 0.0 and monitor.height > 0:
        mon_aspect = monitor.aspect_ratio
        if mon_aspect > tablet_aspect:
            # Monitor is wider than tablet -> crop tablet vertically
            active_h = tablet_aspect / mon_aspect
            margin = (1.0 - active_h) * 0.5
            y = (y - margin) / active_h
        elif mon_aspect < tablet_aspect:
            # Monitor is taller than tablet -> crop tablet horizontally
            active_w = mon_aspect / tablet_aspect
            margin = (1.0 - active_w) * 0.5
            x = (x - margin) / active_w
        x = max(0.0, min(1.0, x))
        y = max(0.0, min(1.0, y))

    max_x = max(0, monitor.width - 1)
    max_y = max(0, monitor.height - 1)
    px = monitor.left + int(round(x * max_x))
    py = monitor.top + int(round(y * max_y))
    return px, py
