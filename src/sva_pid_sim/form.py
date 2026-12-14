"""Translate between a Preset (SI units) and the dashboard's form fields (friendly units).

This lives outside dashboard.py on purpose: it's plain Python, so the unit
conversions (degrees, RPM) can be unit-tested without starting Streamlit, and a
conversion bug can't hide inside UI code.

All validation happens in the core classes (Mechanism.validate, Gains.validate, ...),
so the dashboard, the CLI and preset files reject exactly the same bad input.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .config import ConfigError, Preset
from .controller import Gains
from .mechanisms import MECHANISM_TYPES
from .motors import get_motor
from .sim import Faults, Scenario
from .units import DISPLAY

DEG = 180.0 / math.pi
GAIN_NAMES = ("kS", "kG", "kV", "kA", "kP", "kI", "kD")


@dataclass(frozen=True)
class Field:
    name: str  # attribute on the mechanism dataclass
    label: str
    unit: str
    scale: float = 1.0  # SI value * scale = value shown in the form
    step: float = 0.01


MECH_FIELDS: dict[str, list[Field]] = {
    "elevator": [
        Field("mass", "Carriage mass", "kg", step=0.5),
        Field("drum_radius", "Drum radius", "m", step=0.001),
        Field("min_height", "Min height", "m", step=0.05),
        Field("max_height", "Max height", "m", step=0.05),
    ],
    "arm": [
        Field("mass", "Arm mass", "kg", step=0.25),
        Field("length", "Arm length (pivot to tip)", "m", step=0.05),
        Field("min_angle", "Min angle", "deg", DEG, step=5.0),
        Field("max_angle", "Max angle", "deg", DEG, step=5.0),
    ],
    "flywheel": [
        Field("moi", "Moment of inertia", "kg·m²", step=0.0005),
    ],
}

# Step sizes for the +/- buttons, sized to each mechanism's typical gain values.
GAIN_STEPS = {
    "elevator": {"kS": 0.01, "kG": 0.01, "kV": 0.1, "kA": 0.001, "kP": 1.0, "kI": 0.1, "kD": 0.05},
    "arm": {"kS": 0.01, "kG": 0.01, "kV": 0.01, "kA": 0.001, "kP": 1.0, "kI": 0.1, "kD": 0.01},
    "flywheel": {"kS": 0.01, "kG": 0.01, "kV": 0.0005, "kA": 0.0005, "kP": 0.01, "kI": 0.01, "kD": 0.001},
}

GAIN_UNITS = {
    "elevator": {"kS": "V", "kG": "V", "kV": "V/(m/s)", "kA": "V/(m/s²)", "kP": "V/m",
                 "kI": "V/(m·s)", "kD": "V/(m/s)"},
    "arm": {"kS": "V", "kG": "V", "kV": "V/(rad/s)", "kA": "V/(rad/s²)", "kP": "V/rad",
            "kI": "V/(rad·s)", "kD": "V/(rad/s)"},
    "flywheel": {"kS": "V", "kG": "unused", "kV": "V/(rad/s)", "kA": "V/(rad/s²)",
                 "kP": "V/(rad/s)", "kI": "V/rad", "kD": "V/(rad/s²)"},
}

FRICTION_UNIT = {"elevator": "N", "arm": "N·m", "flywheel": "N·m"}


def preset_to_form(preset: Preset) -> dict[str, Any]:
    m, s, f = preset.mechanism, preset.scenario, preset.faults
    k = DISPLAY[m.kind].scale
    ke = DISPLAY[m.kind].error_scale
    form: dict[str, Any] = {
        "kind": m.kind,
        "preset.name": preset.name,
        "motor.model": m.motor.name,
        "motor.count": m.num_motors,
        "motor.limit_on": m.current_limit is not None,
        "motor.limit": m.current_limit if m.current_limit is not None else 80.0,
        "mech.gearing": m.gearing,
        "mech.friction": m.friction,
        "scn.start": s.start * k,
        "scn.goal": s.goal * k,
        "scn.duration": s.duration,
        "scn.max_velocity": s.max_velocity * k,
        "scn.max_acceleration": s.max_acceleration * k,
        "scn.tolerance": s.tolerance * ke,
        "scn.control_period": s.control_period,
        "flt.supply_voltage": f.supply_voltage,
        "flt.sensor_noise": f.sensor_noise * ke,
        "flt.dropout_on": f.dropout_start is not None and f.dropout_duration > 0,
        "flt.dropout_start": f.dropout_start if f.dropout_start is not None else 0.5,
        "flt.dropout_duration": f.dropout_duration if f.dropout_duration > 0 else 0.25,
        "flt.dropout_timeout": f.dropout_timeout,
        "flt.seed": f.seed,
    }
    for field in MECH_FIELDS[m.kind]:
        form[f"mech.{field.name}"] = getattr(m, field.name) * field.scale
    for name in GAIN_NAMES:
        form[f"gain.{name}"] = getattr(preset.gains, name)
    return form


def form_to_preset(form: Mapping[str, Any]) -> Preset:
    """Build a Preset from form values. Raises ConfigError listing every problem found."""
    kind = form["kind"]
    k = DISPLAY[kind].scale
    ke = DISPLAY[kind].error_scale
    mech_cls = MECHANISM_TYPES[kind]
    try:
        motor = get_motor(form["motor.model"])
    except KeyError as exc:
        raise ConfigError(str(exc.args[0])) from None

    mechanism = mech_cls(
        motor=motor,
        num_motors=int(form["motor.count"]),
        current_limit=float(form["motor.limit"]) if form["motor.limit_on"] else None,
        gearing=float(form["mech.gearing"]),
        friction=float(form["mech.friction"]),
        **{fld.name: float(form[f"mech.{fld.name}"]) / fld.scale for fld in MECH_FIELDS[kind]},
    )
    gains = Gains(**{name: float(form[f"gain.{name}"]) for name in GAIN_NAMES})
    scenario = Scenario(
        start=form["scn.start"] / k,
        goal=form["scn.goal"] / k,
        duration=float(form["scn.duration"]),
        max_velocity=form["scn.max_velocity"] / k,
        max_acceleration=form["scn.max_acceleration"] / k,
        tolerance=form["scn.tolerance"] / ke,
        control_period=float(form["scn.control_period"]),
    )
    dropout_on = bool(form["flt.dropout_on"])
    faults = Faults(
        supply_voltage=float(form["flt.supply_voltage"]),
        sensor_noise=form["flt.sensor_noise"] / ke,
        dropout_start=float(form["flt.dropout_start"]) if dropout_on else None,
        dropout_duration=float(form["flt.dropout_duration"]) if dropout_on else 0.0,
        dropout_timeout=float(form["flt.dropout_timeout"]),
        seed=int(form["flt.seed"]),
    )
    problems = mechanism.validate() + gains.validate() + scenario.validate() + faults.validate()
    if problems:
        raise ConfigError("; ".join(problems))
    name = str(form.get("preset.name") or f"Untitled {kind}")
    return Preset(name, mechanism, gains, scenario, faults)
