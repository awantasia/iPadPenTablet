"""Windows Ink synthetic pen backend using Win32 user32.dll via ctypes."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import platform
import time
from typing import Set

from backends.base import TabletBackend
from protocol import ShortcutID

# Pointer input types
PT_POINTER = 1
PT_TOUCH = 2
PT_PEN = 3

POINTER_FEEDBACK_DEFAULT = 1
POINTER_FEEDBACK_INDIRECT = 2
POINTER_FEEDBACK_NONE = 3

# POINTER_FLAGS
POINTER_FLAG_NONE = 0x00000000
POINTER_FLAG_NEW = 0x00000001
POINTER_FLAG_INRANGE = 0x00000002
POINTER_FLAG_INCONTACT = 0x00000004
POINTER_FLAG_FIRSTBUTTON = 0x00000010
POINTER_FLAG_SECONDBUTTON = 0x00000020
POINTER_FLAG_PRIMARY = 0x00002000
POINTER_FLAG_DOWN = 0x00010000
POINTER_FLAG_UPDATE = 0x00020000
POINTER_FLAG_UP = 0x00040000

# PEN_FLAGS
PEN_FLAG_NONE = 0x00000000
PEN_FLAG_BARREL = 0x00000001
PEN_FLAG_INVERTED = 0x00000002
PEN_FLAG_ERASER = 0x00000004

# PEN_MASK
PEN_MASK_NONE = 0x00000000
PEN_MASK_PRESSURE = 0x00000001
PEN_MASK_ROTATION = 0x00000002
PEN_MASK_TILT_X = 0x00000004
PEN_MASK_TILT_Y = 0x00000008

# SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040

# Virtual key codes
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_SPACE = 0x20
VK_Z = 0x5A
VK_OEM_4 = 0xDB  # '['
VK_OEM_6 = 0xDD  # ']'

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINTER_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerType", wintypes.DWORD),
        ("pointerId", ctypes.c_uint32),
        ("frameId", ctypes.c_uint32),
        ("pointerFlags", ctypes.c_uint32),
        ("sourceDevice", wintypes.HANDLE),
        ("hwndTarget", wintypes.HWND),
        ("ptPixelLocation", POINT),
        ("ptHimetricLocation", POINT),
        ("ptPixelLocationRaw", POINT),
        ("ptHimetricLocationRaw", POINT),
        ("dwTime", wintypes.DWORD),
        ("historyCount", ctypes.c_uint32),
        ("InputData", ctypes.c_int32),
        ("dwKeyStates", wintypes.DWORD),
        ("PerformanceCount", ctypes.c_uint64),
        ("ButtonChangeType", ctypes.c_int32),
    ]


class POINTER_PEN_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerInfo", POINTER_INFO),
        ("penFlags", ctypes.c_uint32),
        ("penMask", ctypes.c_uint32),
        ("pressure", ctypes.c_uint32),
        ("rotation", ctypes.c_uint32),
        ("tiltX", ctypes.c_int32),
        ("tiltY", ctypes.c_int32),
    ]


class POINTER_TOUCH_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerInfo", POINTER_INFO),
        ("touchFlags", ctypes.c_uint32),
        ("touchMask", ctypes.c_uint32),
        ("rcContact", RECT),
        ("rcContactRaw", RECT),
        ("orientation", ctypes.c_uint32),
        ("pressure", ctypes.c_uint32),
    ]


class _POINTER_TYPE_INFO_UNION(ctypes.Union):
    _fields_ = [
        ("touchInfo", POINTER_TOUCH_INFO),
        ("penInfo", POINTER_PEN_INFO),
    ]


class POINTER_TYPE_INFO(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_u", _POINTER_TYPE_INFO_UNION),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_u", _INPUT_UNION),
    ]


def pressure_to_win_ink(pressure: float) -> int:
    """Convert normalized [0.0, 1.0] pressure to Windows Ink [0, 1024] integer."""
    p = max(0.0, min(1.0, float(pressure)))
    return int(round(p * 1024.0))


def compute_pointer_flags(
    prev_in_range: bool,
    prev_in_contact: bool,
    now_in_range: bool,
    now_in_contact: bool,
    barrel_btn: bool = False,
) -> int:
    """Compute valid Windows Ink POINTER_FLAGS transitions between samples."""
    if now_in_contact:
        now_in_range = True

    flags = POINTER_FLAG_PRIMARY

    if not prev_in_range and now_in_range:
        # Newly entering hover or contact
        flags |= POINTER_FLAG_NEW | POINTER_FLAG_INRANGE
        if now_in_contact:
            flags |= POINTER_FLAG_INCONTACT | POINTER_FLAG_DOWN | POINTER_FLAG_FIRSTBUTTON
        else:
            flags |= POINTER_FLAG_UPDATE
    elif prev_in_range and not prev_in_contact and now_in_contact:
        # Hover -> Contact down
        flags |= POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_DOWN | POINTER_FLAG_FIRSTBUTTON
    elif prev_in_contact and now_in_contact:
        # Contact drag update
        flags |= POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_UPDATE | POINTER_FLAG_FIRSTBUTTON
    elif prev_in_contact and not now_in_contact:
        # Contact -> Up (either back to hover or completely out of range)
        flags |= POINTER_FLAG_UP
        if now_in_range:
            flags |= POINTER_FLAG_INRANGE
    elif prev_in_range and now_in_range and not now_in_contact:
        # Hover move
        flags |= POINTER_FLAG_INRANGE | POINTER_FLAG_UPDATE
    elif prev_in_range and not now_in_range:
        # Leaving hover range
        flags |= POINTER_FLAG_UPDATE
    else:
        return POINTER_FLAG_NONE

    if barrel_btn and (now_in_contact or now_in_range):
        flags |= POINTER_FLAG_SECONDBUTTON

    return flags


def enable_per_monitor_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness on Windows safely."""
    if platform.system() != "Windows":
        return
    try:
        user32 = ctypes.windll.user32
        DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


class WindowsInkBackend(TabletBackend):
    """Native Windows Ink synthetic pointer backend."""

    backend_name = "Windows Ink (Synthetic Pointer)"

    def __init__(self, feedback: int = POINTER_FEEDBACK_DEFAULT) -> None:
        self._feedback = feedback
        self._user32 = None
        self._device: int | None = None
        self._available = False
        self._last_error = ""
        self._prev_in_range = False
        self._prev_in_contact = False
        self._held_keys: Set[int] = set()
        self._held_mouse: Set[ShortcutID] = set()
        self._frame_id = 0

    @property
    def is_available(self) -> bool:
        return self._available

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self) -> bool:
        if platform.system() != "Windows":
            self._last_error = "Windows Ink backend yalnızca Windows işletim sisteminde çalışır."
            self._available = False
            return False

        enable_per_monitor_dpi_awareness()
        try:
            user32 = ctypes.windll.user32
            user32.CreateSyntheticPointerDevice.argtypes = [
                wintypes.DWORD,
                ctypes.c_ulong,
                wintypes.DWORD,
            ]
            user32.CreateSyntheticPointerDevice.restype = wintypes.HANDLE

            user32.InjectSyntheticPointerInput.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(POINTER_TYPE_INFO),
                ctypes.c_uint32,
            ]
            user32.InjectSyntheticPointerInput.restype = wintypes.BOOL

            user32.DestroySyntheticPointerDevice.argtypes = [wintypes.HANDLE]
            user32.DestroySyntheticPointerDevice.restype = None

            user32.SendInput.argtypes = [
                ctypes.c_uint,
                ctypes.POINTER(INPUT),
                ctypes.c_int,
            ]
            user32.SendInput.restype = ctypes.c_uint

            self._user32 = user32
            handle = user32.CreateSyntheticPointerDevice(PT_PEN, 1, self._feedback)
            if not handle:
                err = ctypes.GetLastError()
                self._last_error = (
                    f"CreateSyntheticPointerDevice başarısız oldu (Win32 hata: {err}). "
                    "Windows 10 1809+ / Windows 11 ve masaüstü oturumu gerekir."
                )
                self._available = False
                return False

            self._device = handle
            self._available = True
            self._last_error = ""
            self._prev_in_range = False
            self._prev_in_contact = False
            return True
        except Exception as exc:
            self._last_error = f"Windows Ink başlatma hatası: {exc}"
            self._available = False
            return False

    def stop(self) -> None:
        # Release any held keys/mouse buttons so the OS never stays stuck
        for vk in list(self._held_keys):
            self._send_key_vk(vk, pressed=False)
        self._held_keys.clear()
        for sid in list(self._held_mouse):
            self._send_mouse_shortcut(sid, pressed=False)
        self._held_mouse.clear()

        if self._prev_in_contact or self._prev_in_range:
            try:
                self.inject_pen(0, 0, 0.0, 0, 0, in_contact=False, in_range=False)
            except Exception:
                pass

        if self._user32 and self._device:
            try:
                self._user32.DestroySyntheticPointerDevice(self._device)
            except Exception:
                pass
        self._device = None
        self._available = False

    def build_pointer_type_info(
        self,
        x: int,
        y: int,
        pressure: float,
        tilt_x: int,
        tilt_y: int,
        pointer_flags: int,
        is_eraser: bool = False,
        is_barrel_btn: bool = False,
    ) -> POINTER_TYPE_INFO:
        pti = POINTER_TYPE_INFO()
        pti.type = PT_PEN

        pen_flags = PEN_FLAG_NONE
        if is_eraser:
            pen_flags |= PEN_FLAG_ERASER | PEN_FLAG_INVERTED
        if is_barrel_btn:
            pen_flags |= PEN_FLAG_BARREL

        tx = max(-90, min(90, int(tilt_x)))
        ty = max(-90, min(90, int(tilt_y)))
        ink_pressure = pressure_to_win_ink(pressure)

        pi = pti.penInfo.pointerInfo
        pi.pointerType = PT_PEN
        pi.pointerId = 0
        pi.frameId = self._frame_id & 0xFFFFFFFF
        pi.pointerFlags = pointer_flags
        pi.ptPixelLocation = POINT(int(x), int(y))
        pi.ptPixelLocationRaw = POINT(int(x), int(y))
        pi.dwTime = 0
        pi.historyCount = 1
        pi.PerformanceCount = time.perf_counter_ns() // 100

        pti.penInfo.penFlags = pen_flags
        pti.penInfo.penMask = PEN_MASK_PRESSURE | PEN_MASK_TILT_X | PEN_MASK_TILT_Y
        pti.penInfo.pressure = ink_pressure
        pti.penInfo.rotation = 0
        pti.penInfo.tiltX = tx
        pti.penInfo.tiltY = ty
        return pti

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
        if not self._available or not self._device or not self._user32:
            return False

        now_in_range = bool(in_range or in_contact)
        now_in_contact = bool(in_contact)
        pflags = compute_pointer_flags(
            self._prev_in_range,
            self._prev_in_contact,
            now_in_range,
            now_in_contact,
            barrel_btn=is_barrel_btn,
        )
        if pflags == POINTER_FLAG_NONE:
            return True

        self._frame_id += 1
        pti = self.build_pointer_type_info(
            x=x,
            y=y,
            pressure=pressure if now_in_contact else 0.0,
            tilt_x=tilt_x,
            tilt_y=tilt_y,
            pointer_flags=pflags,
            is_eraser=is_eraser,
            is_barrel_btn=is_barrel_btn,
        )
        ok = bool(self._user32.InjectSyntheticPointerInput(self._device, ctypes.byref(pti), 1))
        if ok:
            self._prev_in_range = now_in_range
            self._prev_in_contact = now_in_contact
        else:
            err = ctypes.GetLastError()
            self._last_error = f"InjectSyntheticPointerInput hata kodu: {err}"
        return ok

    def _send_inputs(self, inputs: list[INPUT]) -> bool:
        if not self._user32 or not inputs:
            return False
        arr = (INPUT * len(inputs))(*inputs)
        sent = self._user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        return sent == len(inputs)

    @staticmethod
    def _make_key_input(vk: int, pressed: bool) -> INPUT:
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki.wVk = vk
        inp.ki.wScan = 0
        inp.ki.dwFlags = 0 if pressed else KEYEVENTF_KEYUP
        inp.ki.time = 0
        inp.ki.dwExtraInfo = 0
        return inp

    def _send_key_vk(self, vk: int, pressed: bool) -> bool:
        return self._send_inputs([self._make_key_input(vk, pressed)])

    def _send_combo(self, vks: list[int]) -> bool:
        seq = [self._make_key_input(vk, True) for vk in vks]
        seq.extend(self._make_key_input(vk, False) for vk in reversed(vks))
        return self._send_inputs(seq)

    def _send_mouse_shortcut(self, shortcut_id: ShortcutID, pressed: bool) -> bool:
        inp = INPUT()
        inp.type = INPUT_MOUSE
        if shortcut_id == ShortcutID.MIDDLE_MOUSE:
            inp.mi.dwFlags = MOUSEEVENTF_MIDDLEDOWN if pressed else MOUSEEVENTF_MIDDLEUP
        elif shortcut_id == ShortcutID.RIGHT_MOUSE:
            inp.mi.dwFlags = MOUSEEVENTF_RIGHTDOWN if pressed else MOUSEEVENTF_RIGHTUP
        else:
            return False
        return self._send_inputs([inp])

    def inject_shortcut(
        self,
        shortcut_id: ShortcutID,
        pressed: bool,
        is_hold: bool = False,
    ) -> bool:
        if not self._user32:
            return False

        # One-shot shortcuts execute on press
        if shortcut_id == ShortcutID.UNDO:
            return self._send_combo([VK_CONTROL, VK_Z]) if pressed else True
        if shortcut_id == ShortcutID.REDO:
            return self._send_combo([VK_CONTROL, VK_SHIFT, VK_Z]) if pressed else True
        if shortcut_id == ShortcutID.BRUSH_DOWN:
            return self._send_combo([VK_OEM_4]) if pressed else True
        if shortcut_id == ShortcutID.BRUSH_UP:
            return self._send_combo([VK_OEM_6]) if pressed else True
        if shortcut_id == ShortcutID.SPACE and not is_hold:
            return self._send_combo([VK_SPACE]) if pressed else True

        # Mouse button shortcuts
        if shortcut_id in (ShortcutID.MIDDLE_MOUSE, ShortcutID.RIGHT_MOUSE):
            if pressed:
                self._held_mouse.add(shortcut_id)
            else:
                self._held_mouse.discard(shortcut_id)
            return self._send_mouse_shortcut(shortcut_id, pressed)

        # Holdable modifier/space keys
        key_map = {
            ShortcutID.SHIFT: VK_SHIFT,
            ShortcutID.CTRL_CMD: VK_CONTROL,
            ShortcutID.ALT_OPT: VK_MENU,
            ShortcutID.SPACE: VK_SPACE,
        }
        vk = key_map.get(shortcut_id)
        if vk is None:
            return False
        if pressed:
            self._held_keys.add(vk)
        else:
            self._held_keys.discard(vk)
        return self._send_key_vk(vk, pressed)
