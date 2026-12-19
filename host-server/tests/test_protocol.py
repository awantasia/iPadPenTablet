"""Unit tests for the 20-byte binary packet protocol."""

from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from protocol import (
    MAGIC,
    PACKET_SIZE,
    MsgType,
    PacketStreamDecoder,
    PenFlags,
    PenPacket,
    PingFlags,
    ShortcutFlags,
    ShortcutID,
)


def test_packet_size_is_20_bytes():
    pkt = PenPacket()
    raw = pkt.pack()
    assert PACKET_SIZE == 20
    assert len(raw) == 20
    assert raw[:2] == MAGIC


def test_pen_packet_roundtrip_and_flags():
    flags = int(PenFlags.CONTACT | PenFlags.HOVER | PenFlags.ERASER | PenFlags.BARREL_BTN)
    pkt = PenPacket(
        msg_type=MsgType.PEN,
        flags=flags,
        x=0.1234,
        y=0.8765,
        pressure=0.642,
        tilt_x=-42,
        tilt_y=37,
    )
    decoded = PenPacket.unpack(pkt.pack())
    assert decoded.msg_type == MsgType.PEN
    assert decoded.flags == flags
    assert decoded.is_contact is True
    assert decoded.is_hover is True
    assert decoded.is_eraser is True
    assert decoded.is_barrel_btn is True
    assert decoded.is_double_tap is False
    assert abs(decoded.x - 0.1234) < 1e-5
    assert abs(decoded.y - 0.8765) < 1e-5
    assert abs(decoded.pressure - 0.642) < 1e-5
    assert decoded.tilt_x == -42
    assert decoded.tilt_y == 37


def test_pen_packet_clamping():
    pkt = PenPacket(
        msg_type=MsgType.PEN,
        flags=int(PenFlags.CONTACT),
        x=-0.5,
        y=1.9,
        pressure=5.0,
        tilt_x=-150,
        tilt_y=200,
    )
    decoded = PenPacket.unpack(pkt.pack())
    assert decoded.x == 0.0
    assert decoded.y == 1.0
    assert decoded.pressure == 1.0
    assert decoded.tilt_x == -90
    assert decoded.tilt_y == 90


def test_shortcut_and_ping_pong_roundtrip():
    sc = PenPacket.make_shortcut(ShortcutID.MIDDLE_MOUSE, pressed=True, is_hold=True)
    decoded_sc = PenPacket.unpack(sc.pack())
    assert decoded_sc.msg_type == MsgType.SHORTCUT
    assert decoded_sc.shortcut_id == ShortcutID.MIDDLE_MOUSE
    assert decoded_sc.flags & ShortcutFlags.PRESSED
    assert decoded_sc.flags & ShortcutFlags.IS_HOLD

    ping = PenPacket.make_ping(timestamp_ms=1234.5, seq=77)
    decoded_ping = PenPacket.unpack(ping.pack())
    assert decoded_ping.msg_type == MsgType.PING_PONG
    assert decoded_ping.flags == PingFlags.PING
    assert abs(decoded_ping.x - 1234.5) < 1e-2
    assert decoded_ping.tilt_x == 77

    pong = PenPacket.make_pong(timestamp_ms=1234.5, seq=77)
    decoded_pong = PenPacket.unpack(pong.pack())
    assert decoded_pong.flags == PingFlags.PONG


def test_invalid_magic_and_length_raise():
    with pytest.raises(ValueError):
        PenPacket.unpack(b"short")
    bad = b"XX" + bytes(18)
    with pytest.raises(ValueError):
        PenPacket.unpack(bad)


def test_stream_decoder_handles_fragmentation_and_garbage():
    p1 = PenPacket(flags=int(PenFlags.CONTACT), x=0.2, y=0.3, pressure=0.5, tilt_x=10, tilt_y=-5).pack()
    p2 = PenPacket(flags=int(PenFlags.HOVER), x=0.8, y=0.9, pressure=0.0, tilt_x=0, tilt_y=0).pack()
    stream = b"\x00\xffNOISE" + p1 + b"I" + b"Z" + p2

    decoder = PacketStreamDecoder()
    received = []
    # Feed byte-by-byte to stress framing logic
    for i in range(0, len(stream), 3):
        received.extend(decoder.feed(stream[i : i + 3]))

    assert len(received) == 2
    assert abs(received[0].x - 0.2) < 1e-5
    assert abs(received[1].x - 0.8) < 1e-5
    assert decoder.dropped_bytes > 0
