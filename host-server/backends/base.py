"""Abstract base class and DummyBackend for tablet input injection."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Deque

from protocol import ShortcutID


@dataclass(frozen=True, slots=True)
class RecordedPenEvent:
    x: int
    y: int
    pressure: float
    tilt_x: int
    tilt_y: int
    in_contact: bool
    in_range: bool
    is_eraser: bool
    is_barrel_btn: bool


@dataclass(frozen=True, slots=True)
class RecordedShortcutEvent:
    shortcut_id: ShortcutID
    pressed: bool
    is_hold: bool


class TabletBackend(ABC):
    """Cross-platform interface for native stylus and shortcut injection."""

    backend_name: str = "Base"

    @property
    def is_available(self) -> bool:
        return True

    @property
    def last_error(self) -> str:
        return ""

    @abstractmethod
    def start(self) -> bool:
        """Initialize the native pointer/tablet device. Returns True on success."""

    @abstractmethod
    def stop(self) -> None:
        """Release native resources and any held modifier keys."""

    @abstractmethod
    def inject_pen(
        self,
        x: int,
        y: int,
        pressure: float,
        tilt_x: int,
        tilt_y: int,
        in_contact: bool,
        in_range: bool,
        is_eraser: bool = False,
        is_barrel_btn: bool = False,
    ) -> bool:
        """Inject a single pen/stylus state sample at absolute screen coordinates (x, y)."""

    @abstractmethod
    def inject_shortcut(
        self,
        shortcut_id: ShortcutID,
        pressed: bool,
        is_hold: bool = False,
    ) -> bool:
        """Inject a keyboard shortcut or mouse button event."""


class DummyBackend(TabletBackend):
    """In-memory backend used for testing or unsupported platforms."""

    backend_name = "Dummy (Test)"

    def __init__(self, max_history: int = 128) -> None:
        self.started = False
        self.pen_events: Deque[RecordedPenEvent] = deque(maxlen=max_history)
        self.shortcut_events: Deque[RecordedShortcutEvent] = deque(maxlen=max_history)
        self._last_error = ""

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self) -> bool:
        self.started = True
        return True

    def stop(self) -> None:
        self.started = False

    def inject_pen(
        self,
        x: int,
        y: int,
        pressure: float,
        tilt_x: int,
        tilt_y: int,
        in_contact: bool,
        in_range: bool,
        is_eraser: bool = False,
        is_barrel_btn: bool = False,
    ) -> bool:
        self.pen_events.append(
            RecordedPenEvent(
                x=int(x),
                y=int(y),
                pressure=float(pressure),
                tilt_x=int(tilt_x),
                tilt_y=int(tilt_y),
                in_contact=bool(in_contact),
                in_range=bool(in_range),
                is_eraser=bool(is_eraser),
                is_barrel_btn=bool(is_barrel_btn),
            )
        )
        return True

    def inject_shortcut(
        self,
        shortcut_id: ShortcutID,
        pressed: bool,
        is_hold: bool = False,
    ) -> bool:
        self.shortcut_events.append(
            RecordedShortcutEvent(
                shortcut_id=shortcut_id,
                pressed=bool(pressed),
                is_hold=bool(is_hold),
            )
        )
        return True
