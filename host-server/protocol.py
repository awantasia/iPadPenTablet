"""Shared 20-byte little-endian binary packet protocol for iPadPenTablet."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, IntFlag
import math
import struct
from typing import List

MAGIC: bytes = b"IP"
STRUCT_FORMAT: str = "<2sBBfffhh"
PACKET_STRUCT = struct.Struct(STRUCT_FORMAT)
PACKET_SIZE: int = PACKET_STRUCT.size  # 20 bytes

assert PACKET_SIZE == 20, f"Expected 20-byte packet, got {PACKET_SIZE}"


class MsgType(IntEnum):
    PEN = 0
    SHORTCUT = 1
    PING_PONG = 2


class PenFlags(IntFlag):
    NONE = 0
    CONTACT = 1 << 0
    HOVER = 1 << 1
    ERASER = 1 << 2
    BARREL_BTN = 1 << 3
    DOUBLE_TAP = 1 << 4


class ShortcutFlags(IntFlag):
    NONE = 0
    PRESSED = 1 << 0
    IS_HOLD = 1 << 1


class PingFlags(IntEnum):
    PING = 0
    PONG = 1


class ShortcutID(IntEnum):
    UNDO = 1
    REDO = 2
    SHIFT = 3
    CTRL_CMD = 4
    ALT_OPT = 5
    MIDDLE_MOUSE = 6
    SPACE = 7
    BRUSH_DOWN = 8
    BRUSH_UP = 9
    RIGHT_MOUSE = 10


def _clamp_unit(value: float) -> float:
    if math.isnan(value) or math.isinf(value):
        return 0.0
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return float(value)


def _clamp_tilt(value: int) -> int:
    ival = int(round(value))
    if ival < -90:
        return -90
    if ival > 90:
        return 90
    return ival


@dataclass(frozen=True, slots=True)
class PenPacket:
    """Fixed 20-byte packet shared between iPad app and desktop host.

    For `MsgType.SHORTCUT`, the shortcut identifier is carried in `tilt_x`
    while `flags` carries `ShortcutFlags`.
    For `MsgType.PING_PONG`, `flags` carries `PingFlags` (0=PING, 1=PONG) and
    `x` may carry a monotonic sequence/timestamp float for RTT estimation.
    """

    msg_type: MsgType = MsgType.PEN
    flags: int = 0
    x: float = 0.0
    y: float = 0.0
    pressure: float = 0.0
    tilt_x: int = 0
    tilt_y: int = 0

    def pack(self) -> bytes:
        msg_type_val = int(self.msg_type) & 0xFF
        flags_val = int(self.flags) & 0xFF
        if msg_type_val == MsgType.PEN:
            px = _clamp_unit(self.x)
            py = _clamp_unit(self.y)
            pp = _clamp_unit(self.pressure)
            tx = _clamp_tilt(self.tilt_x)
            ty = _clamp_tilt(self.tilt_y)
        elif msg_type_val == MsgType.SHORTCUT:
            px = float(self.x) if math.isfinite(self.x) else 0.0
            py = float(self.y) if math.isfinite(self.y) else 0.0
            pp = float(self.pressure) if math.isfinite(self.pressure) else 0.0
            tx = max(-32768, min(32767, int(self.tilt_x)))
            ty = max(-32768, min(32767, int(self.tilt_y)))
        else:
            px = float(self.x) if math.isfinite(self.x) else 0.0
            py = float(self.y) if math.isfinite(self.y) else 0.0
            pp = float(self.pressure) if math.isfinite(self.pressure) else 0.0
            tx = max(-32768, min(32767, int(self.tilt_x)))
            ty = max(-32768, min(32767, int(self.tilt_y)))

        return PACKET_STRUCT.pack(MAGIC, msg_type_val, flags_val, px, py, pp, tx, ty)

    @classmethod
    def unpack(cls, data: bytes) -> "PenPacket":
        if len(data) != PACKET_SIZE:
            raise ValueError(f"Invalid packet size: expected {PACKET_SIZE}, got {len(data)}")
        magic, raw_type, flags, x, y, pressure, tilt_x, tilt_y = PACKET_STRUCT.unpack(data)
        if magic != MAGIC:
            raise ValueError(f"Invalid packet magic: {magic!r}")
        try:
            msg_type = MsgType(raw_type)
        except ValueError as exc:
            raise ValueError(f"Unknown msg_type: {raw_type}") from exc

        if msg_type == MsgType.PEN:
            return cls(
                msg_type=msg_type,
                flags=flags,
                x=_clamp_unit(x),
                y=_clamp_unit(y),
                pressure=_clamp_unit(pressure),
                tilt_x=_clamp_tilt(tilt_x),
                tilt_y=_clamp_tilt(tilt_y),
            )
        return cls(
            msg_type=msg_type,
            flags=flags,
            x=x,
            y=y,
            pressure=pressure,
            tilt_x=tilt_x,
            tilt_y=tilt_y,
        )

    @property
    def is_contact(self) -> bool:
        return bool(self.flags & PenFlags.CONTACT)

    @property
    def is_hover(self) -> bool:
        return bool(self.flags & PenFlags.HOVER)

    @property
    def is_eraser(self) -> bool:
        return bool(self.flags & PenFlags.ERASER)

    @property
    def is_barrel_btn(self) -> bool:
        return bool(self.flags & PenFlags.BARREL_BTN)

    @property
    def is_double_tap(self) -> bool:
        return bool(self.flags & PenFlags.DOUBLE_TAP)

    @property
    def shortcut_id(self) -> ShortcutID | None:
        if self.msg_type != MsgType.SHORTCUT:
            return None
        try:
            return ShortcutID(self.tilt_x)
        except ValueError:
            return None

    @classmethod
    def make_shortcut(cls, shortcut_id: ShortcutID, pressed: bool, is_hold: bool = False) -> "PenPacket":
        flags = ShortcutFlags.NONE
        if pressed:
            flags |= ShortcutFlags.PRESSED
        if is_hold:
            flags |= ShortcutFlags.IS_HOLD
        return cls(msg_type=MsgType.SHORTCUT, flags=int(flags), tilt_x=int(shortcut_id))

    @classmethod
    def make_ping(cls, timestamp_ms: float = 0.0, seq: int = 0) -> "PenPacket":
        return cls(msg_type=MsgType.PING_PONG, flags=int(PingFlags.PING), x=float(timestamp_ms), tilt_x=seq & 0x7FFF)

    @classmethod
    def make_pong(cls, timestamp_ms: float = 0.0, seq: int = 0) -> "PenPacket":
        return cls(msg_type=MsgType.PING_PONG, flags=int(PingFlags.PONG), x=float(timestamp_ms), tilt_x=seq & 0x7FFF)


class PacketStreamDecoder:
    """Streaming decoder for TCP connections that re-syncs on magic bytes."""

    def __init__(self, max_buffer_bytes: int = 65536) -> None:
        self._buf = bytearray()
        self._max_buffer_bytes = max_buffer_bytes
        self.dropped_bytes = 0
        self.decode_errors = 0

    def feed(self, chunk: bytes) -> List[PenPacket]:
        if chunk:
            self._buf.extend(chunk)
        if len(self._buf) > self._max_buffer_bytes:
            overflow = len(self._buf) - self._max_buffer_bytes
            del self._buf[:overflow]
            self.dropped_bytes += overflow

        packets: List[PenPacket] = []
        while len(self._buf) >= PACKET_SIZE:
            idx = self._buf.find(MAGIC)
            if idx == -1:
                # Keep the last byte in case it is the first byte of MAGIC
                if len(self._buf) > 1:
                    if self._buf[-1:] == MAGIC[:1]:
                        self.dropped_bytes += len(self._buf) - 1
                        del self._buf[:-1]
                    else:
                        self.dropped_bytes += len(self._buf)
                        self._buf.clear()
                break
            if idx > 0:
                self.dropped_bytes += idx
                del self._buf[:idx]
            if len(self._buf) < PACKET_SIZE:
                break

            raw = bytes(self._buf[:PACKET_SIZE])
            try:
                pkt = PenPacket.unpack(raw)
            except ValueError:
                self.decode_errors += 1
                self.dropped_bytes += 1
                del self._buf[:1]
                continue

            del self._buf[:PACKET_SIZE]
            packets.append(pkt)
        return packets

    def reset(self) -> None:
        self._buf.clear()
