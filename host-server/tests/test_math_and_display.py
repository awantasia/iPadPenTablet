"""Unit tests for tilt math, pressure curves, and monitor mapping."""

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from display import MonitorInfo, build_combined_monitor, map_to_monitor
from math_utils import altitude_azimuth_to_tilt, apply_pressure_curve


def test_tilt_perpendicular_is_zero():
    tx, ty = altitude_azimuth_to_tilt(math.pi / 2.0, 0.0)
    assert tx == 0 and ty == 0


def test_tilt_cardinal_directions():
    # Tilted 45° along +X axis
    tx, ty = altitude_azimuth_to_tilt(math.pi / 4.0, 0.0)
    assert tx == 45 and ty == 0

    # Tilted 45° along -X axis
    tx, ty = altitude_azimuth_to_tilt(math.pi / 4.0, math.pi)
    assert tx == -45 and ty == 0

    # Tilted 45° along +Y axis
    tx, ty = altitude_azimuth_to_tilt(math.pi / 4.0, math.pi / 2.0)
    assert tx == 0 and ty == 45

    # Flat on screen (altitude=0) along +X
    tx, ty = altitude_azimuth_to_tilt(0.0, 0.0)
    assert tx == 90 and ty == 0


def test_pressure_curves():
    assert apply_pressure_curve(0.0, "soft") == 0.0
    assert apply_pressure_curve(1.0, "hard") == 1.0
    mid = 0.5
    assert apply_pressure_curve(mid, "soft") > apply_pressure_curve(mid, "linear")
    assert apply_pressure_curve(mid, "hard") < apply_pressure_curve(mid, "linear")


def test_monitor_mapping_and_aspect_lock():
    mon = MonitorInfo(index=1, name="Ekran 1", left=0, top=0, width=1920, height=1080, is_primary=True)

    # Full stretch mapping
    assert map_to_monitor(0.0, 0.0, mon, lock_aspect=False) == (0, 0)
    assert map_to_monitor(1.0, 1.0, mon, lock_aspect=False) == (1919, 1079)

    # Aspect-locked (4:3 tablet onto 16:9 monitor crops top/bottom margins of 12.5% each)
    px, py = map_to_monitor(0.5, 0.125, mon, lock_aspect=True, tablet_aspect=4.0 / 3.0)
    assert px == round(0.5 * 1919)
    assert py == 0

    px2, py2 = map_to_monitor(0.5, 0.875, mon, lock_aspect=True, tablet_aspect=4.0 / 3.0)
    assert px2 == round(0.5 * 1919)
    assert py2 == 1079


def test_combined_monitor_bounds():
    m1 = MonitorInfo(index=1, name="Sol", left=-1920, top=0, width=1920, height=1080)
    m2 = MonitorInfo(index=2, name="Sağ", left=0, top=0, width=2560, height=1440, is_primary=True)
    combined = build_combined_monitor([m1, m2])
    assert combined.left == -1920
    assert combined.top == 0
    assert combined.width == 4480
    assert combined.height == 1440
