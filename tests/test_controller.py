import math

import pytest

from sva_pid_sim.controller import ControlMode, Gains, PIDController, SVAPIDController, feedforward
from sva_pid_sim.profile import ProfileState

G = Gains(kS=0.1, kV=2.0, kA=0.5, kG=0.3, kP=10.0, kI=0.0, kD=0.0)


def test_elevator_feedforward_formula():
    ref = ProfileState(0.5, 1.0, 2.0)
    assert feedforward(G, "elevator", ref) == pytest.approx(0.1 + 0.3 + 2.0 * 1.0 + 0.5 * 2.0)


def test_arm_feedforward_uses_cosine_of_angle():
    ref = ProfileState(math.pi / 3, 0.0, 0.0)
    assert feedforward(G, "arm", ref) == pytest.approx(0.3 * 0.5)


def test_flywheel_feedforward_ignores_kg():
    ref = ProfileState(0.0, -100.0, 0.0)
    assert feedforward(G, "flywheel", ref) == pytest.approx(-0.1 + 2.0 * -100.0)


def test_p_only_output():
    pid = PIDController(kP=10.0, kI=0.0, kD=0.0, period=0.02)
    assert pid.calculate(measurement=0.2, setpoint=0.5) == pytest.approx(3.0)


def test_no_derivative_kick_on_first_call():
    pid = PIDController(kP=0.0, kI=0.0, kD=5.0, period=0.02)
    assert pid.calculate(0.0, 1.0) == 0.0


def test_integrator_is_clamped():
    pid = PIDController(kP=0.0, kI=1.0, kD=0.0, period=0.02, max_integral_volts=2.0)
    for _ in range(10_000):
        out = pid.calculate(0.0, 1.0)
    assert out == pytest.approx(2.0)


def test_output_saturates_at_battery_voltage():
    ctrl = SVAPIDController(Gains(kP=1000.0), "elevator", False, 0.02, supply_voltage=11.0)
    out = ctrl.calculate(ProfileState(1.0, 0.0, 0.0), 0.0)
    assert out.volts == 11.0 and out.saturated


def test_dropout_holds_last_correction_then_goes_safe():
    ctrl = SVAPIDController(Gains(kP=10.0, kG=0.2), "elevator", False, 0.02, dropout_timeout=0.05)
    ref = ProfileState(1.0, 0.0, 0.0)
    first = ctrl.calculate(ref, 0.9)
    assert first.feedback == pytest.approx(1.0)
    # The reference keeps moving during the dropout, but the correction must not grow.
    held = [ctrl.calculate(ProfileState(1.0 + 0.1 * i, 0.0, 0.0), None) for i in range(1, 4)]
    assert [o.mode for o in held] == [ControlMode.HOLD_LAST, ControlMode.HOLD_LAST, ControlMode.SAFE]
    assert held[0].feedback == pytest.approx(1.0) and held[1].feedback == pytest.approx(1.0)
    assert held[2].feedback == 0.0 and held[2].volts == pytest.approx(0.2)  # feedforward only


def test_no_derivative_kick_when_sensor_returns():
    """Regression test for the dropout bug in TESTING.md."""
    ctrl = SVAPIDController(Gains(kP=0.0, kD=1.0), "elevator", False, 0.02, dropout_timeout=0.02)
    ref = ProfileState(0.0, 0.0, 0.0)
    ctrl.calculate(ref, 0.0)
    for _ in range(10):
        ctrl.calculate(ref, None)
    back = ctrl.calculate(ref, 0.5)  # big jump in reading after the gap
    assert back.feedback == 0.0


@pytest.mark.parametrize("gains,message", [
    (Gains(kP=-1.0), "kP cannot be negative"),
    (Gains(kV=math.nan), "kV must be a real number"),
    (Gains(kD=math.inf), "kD must be a real number"),
])
def test_bad_gains_are_rejected(gains, message):
    assert any(message in p for p in gains.validate())
