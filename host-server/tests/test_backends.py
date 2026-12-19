"""Unit tests for platform backend factory, Windows Ink flags/structs, and macOS Quartz mock."""

import ctypes
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backends import DummyBackend, MacOSTabletBackend, WindowsInkBackend, create_backend
from backends.windows_ink import (
    INPUT,
    PEN_FLAG_BARREL,
    PEN_FLAG_ERASER,
    PEN_FLAG_INVERTED,
    PEN_MASK_PRESSURE,
    PEN_MASK_TILT_X,
    PEN_MASK_TILT_Y,
    POINTER_FLAG_DOWN,
    POINTER_FLAG_INCONTACT,
    POINTER_FLAG_INRANGE,
    POINTER_FLAG_NEW,
    POINTER_FLAG_PRIMARY,
    POINTER_FLAG_SECONDBUTTON,
    POINTER_FLAG_UP,
    POINTER_FLAG_UPDATE,
    POINTER_TYPE_INFO,
    PT_PEN,
    compute_pointer_flags,
    pressure_to_win_ink,
)
from protocol import ShortcutID


def test_backend_factory_selection():
    assert isinstance(create_backend("Windows"), WindowsInkBackend)
    assert isinstance(create_backend("Darwin"), MacOSTabletBackend)
    assert isinstance(create_backend("Linux"), DummyBackend)


def test_windows_ink_flag_transitions():
    # Out -> Hover
    f1 = compute_pointer_flags(False, False, True, False)
    assert f1 & POINTER_FLAG_NEW
    assert f1 & POINTER_FLAG_INRANGE
    assert f1 & POINTER_FLAG_UPDATE
    assert not (f1 & POINTER_FLAG_INCONTACT)

    # Hover -> Contact down
    f2 = compute_pointer_flags(True, False, True, True, barrel_btn=True)
    assert f2 & POINTER_FLAG_DOWN
    assert f2 & POINTER_FLAG_INCONTACT
    assert f2 & POINTER_FLAG_PRIMARY
    assert f2 & POINTER_FLAG_SECONDBUTTON

    # Contact drag
    f3 = compute_pointer_flags(True, True, True, True)
    assert f3 & POINTER_FLAG_UPDATE
    assert f3 & POINTER_FLAG_INCONTACT

    # Contact -> Hover (pen up)
    f4 = compute_pointer_flags(True, True, True, False)
    assert f4 & POINTER_FLAG_UP
    assert f4 & POINTER_FLAG_INRANGE
    assert not (f4 & POINTER_FLAG_INCONTACT)


def test_windows_ink_struct_and_pressure_scaling():
    assert pressure_to_win_ink(0.0) == 0
    assert pressure_to_win_ink(0.5) == 512
    assert pressure_to_win_ink(1.0) == 1024
    assert pressure_to_win_ink(2.5) == 1024

    # On 64-bit Windows SDK, POINTER_TYPE_INFO is 152 bytes and INPUT is 40 bytes.
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(POINTER_TYPE_INFO) == 152
        assert ctypes.sizeof(INPUT) == 40

    backend = WindowsInkBackend()
    pti = backend.build_pointer_type_info(
        x=640,
        y=360,
        pressure=0.75,
        tilt_x=25,
        tilt_y=-15,
        pointer_flags=POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_DOWN,
        is_eraser=True,
        is_barrel_btn=True,
    )
    assert pti.type == PT_PEN
    assert pti.penInfo.pressure == 768
    assert pti.penInfo.tiltX == 25
    assert pti.penInfo.tiltY == -15
    assert pti.penInfo.penFlags & PEN_FLAG_ERASER
    assert pti.penInfo.penFlags & PEN_FLAG_INVERTED
    assert pti.penInfo.penFlags & PEN_FLAG_BARREL
    assert pti.penInfo.penMask == (PEN_MASK_PRESSURE | PEN_MASK_TILT_X | PEN_MASK_TILT_Y)


class _FakeQuartz:
    kCGEventSourceStateHIDSystemState = 1
    kCGEventTabletProximity = 22
    kCGTabletProximityEventEnterProximity = 1
    kCGTabletProximityEventPointerType = 2
    kCGTabletProximityEventDeviceID = 3
    kCGTabletProximityEventPointerID = 4
    kCGEventLeftMouseDown = 1
    kCGEventLeftMouseDragged = 6
    kCGEventLeftMouseUp = 2
    kCGEventMouseMoved = 5
    kCGEventOtherMouseDown = 25
    kCGEventOtherMouseUp = 26
    kCGEventRightMouseDown = 3
    kCGEventRightMouseUp = 4
    kCGMouseButtonLeft = 0
    kCGMouseButtonRight = 1
    kCGMouseButtonCenter = 2
    kCGMouseEventSubtype = 99
    kCGEventMouseSubtypeTabletPoint = 1
    kCGTabletEventPointPressure = 100
    kCGTabletEventTiltX = 101
    kCGTabletEventTiltY = 102
    kCGTabletEventPointButtons = 103
    kCGEventFlagMaskShift = 1 << 17
    kCGEventFlagMaskCommand = 1 << 20
    kCGEventFlagMaskAlternate = 1 << 19
    kCGHIDEventTap = 0

    def __init__(self):
        self.posted = []

    def CGEventSourceCreate(self, _state):
        return {"src": True}

    def CGEventCreate(self, _src):
        return {"type": None, "int": {}, "double": {}, "flags": 0}

    def CGEventCreateMouseEvent(self, _src, ev_type, pos, button):
        return {"type": ev_type, "pos": pos, "button": button, "int": {}, "double": {}, "flags": 0}

    def CGEventCreateKeyboardEvent(self, _src, vk, pressed):
        return {"type": "key", "vk": vk, "pressed": pressed, "int": {}, "double": {}, "flags": 0}

    def CGEventSetType(self, ev, ev_type):
        ev["type"] = ev_type

    def CGEventSetIntegerValueField(self, ev, field, val):
        ev["int"][field] = val

    def CGEventSetDoubleValueField(self, ev, field, val):
        ev["double"][field] = val

    def CGEventSetFlags(self, ev, flags):
        ev["flags"] = flags

    def CGEventPost(self, _tap, ev):
        self.posted.append(ev)


def test_macos_backend_with_mock_quartz():
    q = _FakeQuartz()
    backend = MacOSTabletBackend(quartz_module=q)
    assert backend.start() is True

    # Hover enter triggers proximity + mouse moved
    assert backend.inject_pen(100, 200, 0.0, 45, -45, in_contact=False, in_range=True) is True
    assert q.posted[0]["type"] == q.kCGEventTabletProximity
    assert q.posted[0]["int"][q.kCGTabletProximityEventEnterProximity] == 1
    assert q.posted[1]["type"] == q.kCGEventMouseMoved
    assert abs(q.posted[1]["double"][q.kCGTabletEventTiltX] - 0.5) < 1e-5
    assert abs(q.posted[1]["double"][q.kCGTabletEventTiltY] + 0.5) < 1e-5

    # Contact down sends pressure and tablet subtype
    assert backend.inject_pen(102, 205, 0.8, 0, 0, in_contact=True, in_range=True) is True
    ev_down = q.posted[2]
    assert ev_down["type"] == q.kCGEventLeftMouseDown
    assert ev_down["int"][q.kCGMouseEventSubtype] == q.kCGEventMouseSubtypeTabletPoint
    assert abs(ev_down["double"][q.kCGTabletEventPointPressure] - 0.8) < 1e-5

    # Undo shortcut emits Cmd+Z down and up
    q.posted.clear()
    assert backend.inject_shortcut(ShortcutID.UNDO, pressed=True, is_hold=False) is True
    assert len(q.posted) == 2
    assert q.posted[0]["flags"] == q.kCGEventFlagMaskCommand
    assert q.posted[0]["pressed"] is True
    assert q.posted[1]["pressed"] is False

    backend.stop()
