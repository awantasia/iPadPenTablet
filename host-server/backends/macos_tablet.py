"""macOS CoreGraphics (Quartz) tablet event backend."""

from __future__ import annotations

import platform
from typing import Any, Set

from backends.base import TabletBackend
from protocol import ShortcutID

# macOS virtual key codes (HIToolbox Carbon Events.h)
MAC_VK_Z = 6
MAC_VK_LEFT_BRACKET = 33
MAC_VK_RIGHT_BRACKET = 30
MAC_VK_SPACE = 49
MAC_VK_COMMAND = 55
MAC_VK_SHIFT = 56
MAC_VK_OPTION = 58


class MacOSTabletBackend(TabletBackend):
    """Native macOS tablet backend via pyobjc-framework-Quartz (CoreGraphics)."""

    backend_name = "macOS CoreGraphics Tablet (Quartz)"

    def __init__(self, quartz_module: Any | None = None) -> None:
        self._quartz: Any | None = quartz_module
        self._available = False
        self._last_error = ""
        self._prev_in_range = False
        self._prev_in_contact = False
        self._prev_is_eraser = False
        self._held_modifiers: Set[int] = set()
        self._held_mouse: Set[ShortcutID] = set()
        self._last_pos: tuple[float, float] = (0.0, 0.0)
        self._source: Any | None = None

    @property
    def is_available(self) -> bool:
        return self._available

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self) -> bool:
        if self._quartz is None:
            if platform.system() != "Darwin":
                self._last_error = "macOS tablet backend yalnızca macOS işletim sisteminde çalışır."
                self._available = False
                return False
            try:
                import Quartz  # type: ignore[import-not-found]

                self._quartz = Quartz
            except ImportError as exc:
                self._last_error = f"pyobjc-framework-Quartz kurulu değil: {exc}"
                self._available = False
                return False

        try:
            self._source = self._quartz.CGEventSourceCreate(
                self._quartz.kCGEventSourceStateHIDSystemState
            )
        except Exception:
            self._source = None
        self._available = True
        self._last_error = ""
        self._prev_in_range = False
        self._prev_in_contact = False
        self._prev_is_eraser = False
        return True

    def stop(self) -> None:
        if self._quartz is not None:
            for vk in list(self._held_modifiers):
                self._post_key_event(vk, pressed=False, flags=0)
            self._held_modifiers.clear()
            for sid in list(self._held_mouse):
                self._post_mouse_button(sid, pressed=False)
            self._held_mouse.clear()
            if self._prev_in_range:
                self._post_proximity(entering=False, is_eraser=self._prev_is_eraser)
        self._prev_in_range = False
        self._prev_in_contact = False
        self._available = False

    def _active_modifier_flags(self) -> int:
        if self._quartz is None:
            return 0
        flags = 0
        if MAC_VK_SHIFT in self._held_modifiers:
            flags |= self._quartz.kCGEventFlagMaskShift
        if MAC_VK_COMMAND in self._held_modifiers:
            flags |= self._quartz.kCGEventFlagMaskCommand
        if MAC_VK_OPTION in self._held_modifiers:
            flags |= self._quartz.kCGEventFlagMaskAlternate
        return flags

    def _post_proximity(self, entering: bool, is_eraser: bool) -> None:
        q = self._quartz
        if q is None:
            return
        ev = q.CGEventCreate(self._source)
        q.CGEventSetType(ev, q.kCGEventTabletProximity)
        q.CGEventSetIntegerValueField(ev, q.kCGTabletProximityEventEnterProximity, 1 if entering else 0)
        # Pointer type: 1 = Pen, 3 = Eraser
        q.CGEventSetIntegerValueField(ev, q.kCGTabletProximityEventPointerType, 3 if is_eraser else 1)
        q.CGEventSetIntegerValueField(ev, q.kCGTabletProximityEventDeviceID, 1)
        q.CGEventSetIntegerValueField(ev, q.kCGTabletProximityEventPointerID, 1)
        q.CGEventPost(q.kCGHIDEventTap, ev)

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
        q = self._quartz
        if not self._available or q is None:
            return False

        now_in_range = bool(in_range or in_contact)
        now_in_contact = bool(in_contact)
        now_is_eraser = bool(is_eraser)
        fx, fy = float(x), float(y)
        self._last_pos = (fx, fy)

        # Handle proximity enter / exit / tool swap
        if not self._prev_in_range and now_in_range:
            self._post_proximity(entering=True, is_eraser=now_is_eraser)
        elif self._prev_in_range and now_in_range and (now_is_eraser != self._prev_is_eraser):
            self._post_proximity(entering=False, is_eraser=self._prev_is_eraser)
            self._post_proximity(entering=True, is_eraser=now_is_eraser)
        elif self._prev_in_range and not now_in_range:
            if self._prev_in_contact:
                up_ev = q.CGEventCreateMouseEvent(
                    self._source,
                    q.kCGEventLeftMouseUp,
                    (fx, fy),
                    q.kCGMouseButtonLeft,
                )
                q.CGEventSetIntegerValueField(
                    up_ev, q.kCGMouseEventSubtype, q.kCGEventMouseSubtypeTabletPoint
                )
                q.CGEventSetDoubleValueField(up_ev, q.kCGTabletEventPointPressure, 0.0)
                q.CGEventPost(q.kCGHIDEventTap, up_ev)
            self._post_proximity(entering=False, is_eraser=self._prev_is_eraser)
            self._prev_in_range = False
            self._prev_in_contact = False
            self._prev_is_eraser = now_is_eraser
            return True

        if not now_in_range:
            return True

        # Select CoreGraphics mouse event type
        if not self._prev_in_contact and now_in_contact:
            ev_type = q.kCGEventLeftMouseDown
        elif self._prev_in_contact and now_in_contact:
            ev_type = q.kCGEventLeftMouseDragged
        elif self._prev_in_contact and not now_in_contact:
            ev_type = q.kCGEventLeftMouseUp
        else:
            ev_type = q.kCGEventMouseMoved

        ev = q.CGEventCreateMouseEvent(self._source, ev_type, (fx, fy), q.kCGMouseButtonLeft)
        q.CGEventSetIntegerValueField(ev, q.kCGMouseEventSubtype, q.kCGEventMouseSubtypeTabletPoint)

        clamped_p = max(0.0, min(1.0, float(pressure))) if now_in_contact else 0.0
        tx_norm = max(-1.0, min(1.0, float(tilt_x) / 90.0))
        ty_norm = max(-1.0, min(1.0, float(tilt_y) / 90.0))
        q.CGEventSetDoubleValueField(ev, q.kCGTabletEventPointPressure, clamped_p)
        q.CGEventSetDoubleValueField(ev, q.kCGTabletEventTiltX, tx_norm)
        q.CGEventSetDoubleValueField(ev, q.kCGTabletEventTiltY, ty_norm)

        btn_mask = 2 if is_barrel_btn else (1 if now_in_contact else 0)
        q.CGEventSetIntegerValueField(ev, q.kCGTabletEventPointButtons, btn_mask)

        mod_flags = self._active_modifier_flags()
        if mod_flags:
            q.CGEventSetFlags(ev, mod_flags)

        q.CGEventPost(q.kCGHIDEventTap, ev)

        self._prev_in_range = now_in_range
        self._prev_in_contact = now_in_contact
        self._prev_is_eraser = now_is_eraser
        return True

    def _post_key_event(self, vk: int, pressed: bool, flags: int | None = None) -> bool:
        q = self._quartz
        if q is None:
            return False
        ev = q.CGEventCreateKeyboardEvent(self._source, vk, pressed)
        if flags is not None:
            q.CGEventSetFlags(ev, flags)
        q.CGEventPost(q.kCGHIDEventTap, ev)
        return True

    def _post_mouse_button(self, shortcut_id: ShortcutID, pressed: bool) -> bool:
        q = self._quartz
        if q is None:
            return False
        if shortcut_id == ShortcutID.MIDDLE_MOUSE:
            ev_type = q.kCGEventOtherMouseDown if pressed else q.kCGEventOtherMouseUp
            button = q.kCGMouseButtonCenter
        elif shortcut_id == ShortcutID.RIGHT_MOUSE:
            ev_type = q.kCGEventRightMouseDown if pressed else q.kCGEventRightMouseUp
            button = q.kCGMouseButtonRight
        else:
            return False
        ev = q.CGEventCreateMouseEvent(self._source, ev_type, self._last_pos, button)
        mod_flags = self._active_modifier_flags()
        if mod_flags:
            q.CGEventSetFlags(ev, mod_flags)
        q.CGEventPost(q.kCGHIDEventTap, ev)
        return True

    def inject_shortcut(
        self,
        shortcut_id: ShortcutID,
        pressed: bool,
        is_hold: bool = False,
    ) -> bool:
        q = self._quartz
        if not self._available or q is None:
            return False

        if shortcut_id == ShortcutID.UNDO:
            if not pressed:
                return True
            cmd = q.kCGEventFlagMaskCommand
            return self._post_key_event(MAC_VK_Z, True, cmd) and self._post_key_event(MAC_VK_Z, False, cmd)

        if shortcut_id == ShortcutID.REDO:
            if not pressed:
                return True
            cmd_shift = q.kCGEventFlagMaskCommand | q.kCGEventFlagMaskShift
            return self._post_key_event(MAC_VK_Z, True, cmd_shift) and self._post_key_event(
                MAC_VK_Z, False, cmd_shift
            )

        if shortcut_id == ShortcutID.BRUSH_DOWN:
            if not pressed:
                return True
            return self._post_key_event(MAC_VK_LEFT_BRACKET, True, 0) and self._post_key_event(
                MAC_VK_LEFT_BRACKET, False, 0
            )

        if shortcut_id == ShortcutID.BRUSH_UP:
            if not pressed:
                return True
            return self._post_key_event(MAC_VK_RIGHT_BRACKET, True, 0) and self._post_key_event(
                MAC_VK_RIGHT_BRACKET, False, 0
            )

        if shortcut_id == ShortcutID.SPACE and not is_hold:
            if not pressed:
                return True
            return self._post_key_event(MAC_VK_SPACE, True, 0) and self._post_key_event(
                MAC_VK_SPACE, False, 0
            )

        if shortcut_id in (ShortcutID.MIDDLE_MOUSE, ShortcutID.RIGHT_MOUSE):
            if pressed:
                self._held_mouse.add(shortcut_id)
            else:
                self._held_mouse.discard(shortcut_id)
            return self._post_mouse_button(shortcut_id, pressed)

        key_map = {
            ShortcutID.SHIFT: MAC_VK_SHIFT,
            ShortcutID.CTRL_CMD: MAC_VK_COMMAND,
            ShortcutID.ALT_OPT: MAC_VK_OPTION,
            ShortcutID.SPACE: MAC_VK_SPACE,
        }
        vk = key_map.get(shortcut_id)
        if vk is None:
            return False

        if shortcut_id in (ShortcutID.SHIFT, ShortcutID.CTRL_CMD, ShortcutID.ALT_OPT):
            if pressed:
                self._held_modifiers.add(vk)
            else:
                self._held_modifiers.discard(vk)
        return self._post_key_event(vk, pressed, self._active_modifier_flags())
