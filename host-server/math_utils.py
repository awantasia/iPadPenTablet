"""Tilt trigonometry and pressure curve helpers."""

from __future__ import annotations

import math


def altitude_azimuth_to_tilt(altitude_rad: float, azimuth_rad: float) -> tuple[int, int]:
    """Convert Apple Pencil altitude & azimuth angles (radians) to tiltX/tiltY degrees.

    - altitude_rad: 0 (flat against screen) to pi/2 (perpendicular to screen).
    - azimuth_rad: angle in the screen XY plane (0 along +X, pi/2 along +Y).
    Returns (tilt_x, tilt_y) clamped to [-90, 90].
    """
    alt = max(0.0, min(math.pi / 2.0, float(altitude_rad)))
    az = float(azimuth_rad)

    cos_alt = math.cos(alt)
    vx = cos_alt * math.cos(az)
    vy = cos_alt * math.sin(az)
    vz = math.sin(alt)

    # Avoid degenerate 0/0 when completely flat, though atan2 handles vz == 0 cleanly.
    tilt_x_deg = math.degrees(math.atan2(vx, vz))
    tilt_y_deg = math.degrees(math.atan2(vy, vz))

    tx = max(-90, min(90, int(round(tilt_x_deg))))
    ty = max(-90, min(90, int(round(tilt_y_deg))))
    return tx, ty


PRESSURE_CURVE_EXPONENTS: dict[str, float] = {
    "soft": 0.65,
    "linear": 1.0,
    "hard": 1.6,
}


def apply_pressure_curve(pressure: float, curve: str = "linear") -> float:
    """Map normalized [0, 1] pressure through the chosen response curve."""
    if math.isnan(pressure) or math.isinf(pressure):
        return 0.0
    p = max(0.0, min(1.0, float(pressure)))
    exp = PRESSURE_CURVE_EXPONENTS.get(curve.lower(), 1.0)
    if p == 0.0:
        return 0.0
    if p == 1.0:
        return 1.0
    return float(p ** exp)
