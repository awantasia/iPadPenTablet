"""Unit tests for pure-Python usbmuxd plist framing and device parsing."""

import io
from pathlib import Path
import plistlib
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from usbmux import (
    USBMUX_HEADER,
    USBMUX_MSG_PLIST,
    USBMUX_VERSION_PLIST,
    encode_plist_message,
    parse_device_list,
    read_plist_message,
)


class _FakeSocket:
    def __init__(self, data: bytes):
        self._stream = io.BytesIO(data)

    def recv(self, n: int) -> bytes:
        return self._stream.read(n)


def test_encode_and_read_plist_message():
    payload = {"MessageType": "ListDevices", "ClientVersionString": "iPadPenHost/1.0"}
    raw = encode_plist_message(payload, tag=42)
    length, version, msg_type, tag = struct.unpack("<IIII", raw[: USBMUX_HEADER.size])
    assert length == len(raw)
    assert version == USBMUX_VERSION_PLIST
    assert msg_type == USBMUX_MSG_PLIST
    assert tag == 42

    r_tag, r_payload = read_plist_message(_FakeSocket(raw))
    assert r_tag == 42
    assert r_payload == payload


def test_parse_device_list_filters_usb_only():
    resp = {
        "DeviceList": [
            {
                "DeviceID": 1,
                "Properties": {
                    "ConnectionType": "USB",
                    "SerialNumber": "00008110-ABCD1234",
                },
            },
            {
                "DeviceID": 2,
                "Properties": {
                    "ConnectionType": "Network",
                    "SerialNumber": "00008110-WIFI9999",
                },
            },
        ]
    }
    usb_only = parse_device_list(resp, usb_only=True)
    assert len(usb_only) == 1
    assert usb_only[0].device_id == 1
    assert usb_only[0].serial == "00008110-ABCD1234"

    all_devs = parse_device_list(resp, usb_only=False)
    assert len(all_devs) == 2
