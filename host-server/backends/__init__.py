"""Platform-aware tablet backend factory."""

from __future__ import annotations

import platform

from backends.base import DummyBackend, TabletBackend
from backends.macos_tablet import MacOSTabletBackend
from backends.windows_ink import WindowsInkBackend


def create_backend(os_name: str | None = None) -> TabletBackend:
    """Select and instantiate the native tablet backend for the given OS."""
    target = (os_name or platform.system()).strip().lower()
    if target == "windows":
        return WindowsInkBackend()
    if target in ("darwin", "macos", "mac"):
        return MacOSTabletBackend()
    return DummyBackend()


__all__ = [
    "TabletBackend",
    "DummyBackend",
    "WindowsInkBackend",
    "MacOSTabletBackend",
    "create_backend",
]
