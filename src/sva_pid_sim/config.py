"""Load and save presets: one TOML file = one mechanism + gains + scenario + faults.

TOML was picked over JSON because presets are edited by hand and TOML allows
comments (so units can sit right next to each number). Python 3.11+ can read TOML
with the standard library; writing it uses the small ``tomli-w`` package.

Bad files fail loudly with a message that says what to fix, e.g.
    [gains] has an unknown key 'kp' (did you mean 'kP'?)
because a silently-ignored typo is how a robot ends up with kP = 0.
"""

from __future__ import annotations

import difflib
import tomllib
from dataclasses import dataclass, fields
from importlib import resources
from pathlib import Path
from typing import Any

import tomli_w

from .controller import Gains
from .mechanisms import MECHANISM_TYPES, Mechanism
from .motors import MOTORS, get_motor
from .sim import Faults, Scenario


class ConfigError(ValueError):
    """A preset is malformed or describes something that can't be simulated."""


@dataclass(frozen=True)
class Preset:
    name: str
    mechanism: Mechanism
    gains: Gains
    scenario: Scenario
    faults: Faults = Faults()


# Fields that live in [motor] rather than [mechanism].
_MOTOR_FIELDS = {"motor", "num_motors", "current_limit"}


def _check_table(table: Any, section: str, allowed: dict[str, type]) -> dict[str, Any]:
    """Check one TOML table: no unknown keys, and every value has the right type."""
    if not isinstance(table, dict):
        raise ConfigError(f"[{section}] must be a table")
    problems = []
    clean: dict[str, Any] = {}
    for key, value in table.items():
        if key not in allowed:
            # Case mistakes (kp vs kP) are the most common typo, so check those first;
            # difflib alone misses them because it compares case-sensitively.
            same_letters = [a for a in allowed if a.lower() == key.lower()]
            close = same_letters or difflib.get_close_matches(key, allowed, n=1)
            hint = f" (did you mean '{close[0]}'?)" if close else ""
            problems.append(f"[{section}] has an unknown key '{key}'{hint}")
            continue
        expected = allowed[key]
        # bool is a subclass of int in Python, so rule it out explicitly.
        if expected is float and isinstance(value, (int, float)) and not isinstance(value, bool):
            clean[key] = float(value)
        elif expected is int and isinstance(value, int) and not isinstance(value, bool):
            clean[key] = value
        elif expected is str and isinstance(value, str):
            clean[key] = value
        else:
            problems.append(f"[{section}] {key} should be a {expected.__name__}, got {value!r}")
    if problems:
        raise ConfigError("; ".join(problems))
    return clean


def _numeric_fields(cls: type, skip: set[str] = frozenset()) -> dict[str, type]:
    out = {}
    for f in fields(cls):
        if f.name in skip:
            continue
        out[f.name] = int if f.name in ("seed", "num_motors") else float
    return out


def preset_from_dict(data: dict[str, Any]) -> Preset:
    if not isinstance(data, dict):
        raise ConfigError("A preset must be a TOML document with tables")
    unknown_sections = set(data) - {"name", "motor", "mechanism", "gains", "scenario", "faults"}
    if unknown_sections:
        raise ConfigError(f"Unknown section(s): {', '.join(sorted(unknown_sections))}")
    for required in ("motor", "mechanism", "gains", "scenario"):
        if required not in data:
            raise ConfigError(f"The preset is missing its [{required}] section")

    # [mechanism] needs its type before we know which keys are allowed.
    mech_table = dict(data["mechanism"]) if isinstance(data["mechanism"], dict) else None
    if mech_table is None:
        raise ConfigError("[mechanism] must be a table")
    kind = mech_table.pop("type", None)
    if kind not in MECHANISM_TYPES:
        raise ConfigError(f"[mechanism] type must be one of {', '.join(MECHANISM_TYPES)} (got {kind!r})")
    mech_cls = MECHANISM_TYPES[kind]

    motor_table = _check_table(data["motor"], "motor",
                               {"model": str, "count": int, "current_limit": float})
    model = motor_table.get("model", "Kraken X60")
    if model not in MOTORS:
        raise ConfigError(f"[motor] model '{model}' is unknown. Choose one of: {', '.join(MOTORS)}")
    current_limit = motor_table.get("current_limit", 0.0)

    mech_values = _check_table(mech_table, "mechanism", _numeric_fields(mech_cls, _MOTOR_FIELDS))
    mechanism = mech_cls(
        motor=get_motor(model),
        num_motors=motor_table.get("count", 1),
        current_limit=current_limit if current_limit > 0 else None,  # 0 means "off"
        **{"gearing": 1.0, "friction": 0.0, **mech_values},
    )

    gains = Gains(**_check_table(data["gains"], "gains", _numeric_fields(Gains)))

    scenario_values = _check_table(data["scenario"], "scenario", _numeric_fields(Scenario))
    for required in ("start", "goal"):
        if required not in scenario_values:
            raise ConfigError(f"[scenario] needs a '{required}' value")
    scenario = Scenario(**scenario_values)

    faults = Faults(**_check_table(data.get("faults", {}), "faults", _numeric_fields(Faults)))

    name = data.get("name", f"Untitled {kind}")
    if not isinstance(name, str):
        raise ConfigError("name must be text")

    preset = Preset(name, mechanism, gains, scenario, faults)
    problems = (mechanism.validate() + gains.validate() + scenario.validate() + faults.validate())
    if problems:
        raise ConfigError("; ".join(problems))
    return preset


def parse_preset(text: str) -> Preset:
    """Build a preset from TOML text (e.g. a file uploaded to the dashboard)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"This isn't valid TOML: {exc}") from None
    return preset_from_dict(data)


def load_preset(path: str | Path) -> Preset:
    """Build a preset from a .toml file on disk."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"No preset file at {path}")
    return parse_preset(path.read_text(encoding="utf-8"))


def preset_to_dict(preset: Preset) -> dict[str, Any]:
    m = preset.mechanism
    mech = {"type": m.kind}
    for f in fields(m):
        if f.name not in _MOTOR_FIELDS:
            mech[f.name] = getattr(m, f.name)
    faults = {f.name: getattr(preset.faults, f.name) for f in fields(preset.faults)
              if getattr(preset.faults, f.name) is not None}
    return {
        "name": preset.name,
        "motor": {"model": m.motor.name, "count": m.num_motors,
                  "current_limit": m.current_limit or 0.0},
        "mechanism": mech,
        "gains": {f.name: getattr(preset.gains, f.name) for f in fields(preset.gains)},
        "scenario": {f.name: getattr(preset.scenario, f.name) for f in fields(preset.scenario)},
        "faults": faults,
    }


def preset_to_toml(preset: Preset) -> str:
    header = ("# Exported from the SVA-PID tuning dashboard.\n"
              "# Units are SI: meters, radians, rad/s, seconds, volts. Gains use WPILib units.\n")
    return header + tomli_w.dumps(preset_to_dict(preset))


def builtin_presets() -> dict[str, Preset]:
    """The presets shipped in src/sva_pid_sim/presets/, keyed by file name (e.g. 'elevator')."""
    folder = resources.files("sva_pid_sim") / "presets"
    out = {}
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".toml"):
            out[entry.name.removesuffix(".toml")] = parse_preset(entry.read_text(encoding="utf-8"))
    return out
