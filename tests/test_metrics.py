import numpy as np
import pytest

from sva_pid_sim.controller import ControlMode
from sva_pid_sim.metrics import compute_metrics
from sva_pid_sim.sim import SimResult


def fake_result(actual, goal=1.0, start=0.0, tolerance=0.02, dt=0.1):
    actual = np.asarray(actual, dtype=float)
    n = len(actual)
    return SimResult(
        mechanism_kind="elevator", controls_velocity=False, goal=goal, start=start,
        tolerance=tolerance, supply_voltage=12.0, t=np.arange(n) * dt, reference=np.full(n, goal),
        actual=actual, measured=actual, volts=np.zeros(n), feedforward=np.zeros(n),
        feedback=np.zeros(n), current=np.array([0, -50] + [10] * (n - 2), dtype=float),
        mode=[ControlMode.NORMAL] * n, saturated=np.array([True] + [False] * (n - 1)),
        physics_dt=0.001)


def test_known_step_response():
    m = compute_metrics(fake_result([0.0, 0.5, 0.95, 1.1, 1.05, 1.01, 1.0, 1.0, 1.0, 1.0]))
    assert m.overshoot == pytest.approx(0.1) and m.overshoot_pct == pytest.approx(10.0)
    assert m.settling_time == pytest.approx(0.5)  # last outside the band at t=0.4
    assert m.rise_time == pytest.approx(0.1)  # 10% at t=0.1, 90% at t=0.2
    assert m.settled
    assert m.peak_current == 50.0
    assert m.saturated_fraction == pytest.approx(0.1)


def test_never_settles():
    m = compute_metrics(fake_result([0.0, 0.2, 0.4, 0.6, 0.8]))
    assert m.settling_time is None and not m.settled


def test_downward_move_overshoot_is_measured_below_goal():
    m = compute_metrics(fake_result([1.0, 0.5, -0.1, 0.0, 0.0], goal=0.0, start=1.0))
    assert m.overshoot == pytest.approx(0.1)


def test_zero_length_move_has_no_rise_time():
    m = compute_metrics(fake_result([0.5] * 5, goal=0.5, start=0.5))
    assert m.rise_time is None and m.overshoot_pct == 0.0 and m.settling_time == 0.0
