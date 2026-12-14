"""How each mechanism's SI values are shown to people (meters, degrees, RPM)."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class DisplayUnits:
    """How to show a mechanism's SI values to a human."""

    quantity: str  # "Height", "Angle", "Speed"
    unit: str  # "m", "deg", "RPM"
    scale: float  # multiply an SI value by this to get display units
    rate_unit: str  # unit of the profile's velocity limit
    accel_unit: str
    error_unit: str  # small quantities (errors, tolerance, noise) read better in finer units
    error_scale: float


DISPLAY = {
    "elevator": DisplayUnits("Height", "m", 1.0, "m/s", "m/s²", "cm", 100.0),
    "arm": DisplayUnits("Angle", "deg", 180.0 / math.pi, "deg/s", "deg/s²", "deg", 180.0 / math.pi),
    "flywheel": DisplayUnits("Speed", "RPM", 60.0 / (2.0 * math.pi), "RPM/s", "RPM/s²",
                             "RPM", 60.0 / (2.0 * math.pi)),
}
