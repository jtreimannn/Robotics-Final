import math

import pytest

from sva_pid_sim.export import phoenix6_java, units_per_rotation, wpilib_java


def test_wpilib_snippet_uses_the_tuned_gains(presets):
    code = wpilib_java(presets["elevator"])
    assert "new ElevatorFeedforward(0.03, 0.16, 8.9, 0.016)" in code
    assert "new ProfiledPIDController(\n    40, 0, 0.5," in code


def test_phoenix_converts_to_mechanism_rotations(presets):
    p = presets["elevator"]
    k = units_per_rotation(p)
    assert k == pytest.approx(2 * math.pi * 0.0254)
    code = phoenix6_java(p)
    assert f".withKV({p.gains.kV * k:.6g})" in code
    assert ".withKS(0.03)" in code and ".withKG(0.16)" in code  # volts don't convert
    assert "Elevator_Static" in code


def test_arm_uses_cosine_gravity(presets):
    assert "Arm_Cosine" in phoenix6_java(presets["arm"])
    assert "new ArmFeedforward(" in wpilib_java(presets["arm"])


def test_flywheel_has_no_gravity_or_motion_magic(presets):
    code = phoenix6_java(presets["flywheel"])
    assert "withKG" not in code and "MotionMagic" not in code
    assert code.rstrip().endswith(";")
    assert "new SimpleMotorFeedforward(" in wpilib_java(presets["flywheel"])
