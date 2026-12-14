"""Turn a tuned preset into code the robot programmers can paste.

Two targets, because gains mean different things in each:

* WPILib (roboRIO): gains in SI units (meters or radians), exactly as tuned here.
* Phoenix 6 (TalonFX onboard closed loop): gains are per MECHANISM ROTATION,
  assuming SensorToMechanismRatio = gearing. Converting is one multiply:
      gain_per_rotation = gain_per_SI_unit * (SI units in one rotation)
  e.g. an elevator with a 1 in drum moves 2*pi*0.0254 m per drum rotation.
  kS and kG are plain volts, so they don't change.
"""

from __future__ import annotations

import math

from .config import Preset


def units_per_rotation(preset: Preset) -> float:
    """SI units (m or rad) that one mechanism rotation corresponds to."""
    m = preset.mechanism
    if m.kind == "elevator":
        return 2.0 * math.pi * m.drum_radius
    return 2.0 * math.pi  # arm and flywheel: radians per rotation


def _fmt(x: float) -> str:
    return f"{x:.6g}"


def wpilib_java(preset: Preset) -> str:
    g, m, s = preset.gains, preset.mechanism, preset.scenario
    header = (f"// {preset.name} - tuned in the SVA-PID simulator with a "
              f"{s.control_period * 1000:g} ms loop.\n"
              "// The roboRIO loop is 20 ms; re-check the response if those differ.\n")
    if m.kind == "flywheel":
        return header + (
            "// Units: rad/s, seconds, volts.\n"
            f"SimpleMotorFeedforward feedforward = new SimpleMotorFeedforward("
            f"{_fmt(g.kS)}, {_fmt(g.kV)}, {_fmt(g.kA)});\n"
            f"PIDController pid = new PIDController({_fmt(g.kP)}, {_fmt(g.kI)}, {_fmt(g.kD)});\n"
        )
    ff_class = "ElevatorFeedforward" if m.kind == "elevator" else "ArmFeedforward"
    unit = "meters" if m.kind == "elevator" else "radians (0 = horizontal)"
    return header + (
        f"// Units: {unit}, seconds, volts.\n"
        f"{ff_class} feedforward = new {ff_class}("
        f"{_fmt(g.kS)}, {_fmt(g.kG)}, {_fmt(g.kV)}, {_fmt(g.kA)});\n"
        f"ProfiledPIDController pid = new ProfiledPIDController(\n"
        f"    {_fmt(g.kP)}, {_fmt(g.kI)}, {_fmt(g.kD)},\n"
        f"    new TrapezoidProfile.Constraints({_fmt(s.max_velocity)}, {_fmt(s.max_acceleration)}));\n"
    )


def phoenix6_java(preset: Preset) -> str:
    g, m, s = preset.gains, preset.mechanism, preset.scenario
    k = units_per_rotation(preset)
    lines = [
        f"// {preset.name} - converted for TalonFX onboard control (Phoenix 6).",
        f"// Assumes SensorToMechanismRatio = {_fmt(m.gearing)}, so units are mechanism rotations.",
        "// Check on the real robot before competition: friction and kG are estimates.",
        "var slot0 = new Slot0Configs()",
        f"    .withKS({_fmt(g.kS)})",
        f"    .withKV({_fmt(g.kV * k)})   // V per rps",
        f"    .withKA({_fmt(g.kA * k)})   // V per rps^2",
    ]
    if m.kind != "flywheel":
        lines.append(f"    .withKG({_fmt(g.kG)})")
    lines += [
        f"    .withKP({_fmt(g.kP * k)})",
        f"    .withKI({_fmt(g.kI * k)})",
        f"    .withKD({_fmt(g.kD * k)})",
    ]
    if m.kind == "elevator":
        lines.append("    .withGravityType(GravityTypeValue.Elevator_Static);")
    elif m.kind == "arm":
        lines.append("    .withGravityType(GravityTypeValue.Arm_Cosine);  // 0 rotations must be horizontal")
    else:
        lines[-1] += ";"
    if m.kind != "flywheel":
        lines += [
            "var motionMagic = new MotionMagicConfigs()",
            f"    .withMotionMagicCruiseVelocity({_fmt(s.max_velocity / k)})   // rps",
            f"    .withMotionMagicAcceleration({_fmt(s.max_acceleration / k)});  // rps^2",
        ]
    return "\n".join(lines) + "\n"
