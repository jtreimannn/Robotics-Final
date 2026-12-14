import numpy as np
import pytest

from sva_pid_sim.profile import TrapezoidProfile


@pytest.mark.parametrize("start,goal", [(0.0, 1.0), (1.2, 0.1), (0.0, 0.05)])
def test_profile_respects_limits_and_ends_at_goal(start, goal):
    p = TrapezoidProfile(start, goal, max_velocity=1.0, max_acceleration=4.0)
    times = np.linspace(0, p.total_time() + 0.5, 2000)
    states = [p.sample(t) for t in times]
    assert max(abs(s.velocity) for s in states) <= 1.0 + 1e-9
    assert max(abs(s.acceleration) for s in states) <= 4.0 + 1e-9
    end = p.sample(p.total_time() + 0.1)
    assert end.position == pytest.approx(goal) and end.velocity == 0.0


def test_short_move_becomes_a_triangle():
    p = TrapezoidProfile(0.0, 0.05, max_velocity=1.0, max_acceleration=4.0)
    peak = max(p.sample(t).velocity for t in np.linspace(0, p.total_time(), 500))
    assert peak < 1.0  # never reached cruise speed
    assert p.total_time() == pytest.approx(2 * (0.05 / 4.0) ** 0.5)


def test_position_is_continuous():
    p = TrapezoidProfile(0.0, 1.0, max_velocity=1.0, max_acceleration=4.0)
    pos = np.array([p.sample(t).position for t in np.linspace(0, 1.5, 3001)])
    assert np.max(np.abs(np.diff(pos))) < 0.001


def test_zero_length_move_stays_put():
    p = TrapezoidProfile(0.5, 0.5, 1.0, 4.0)
    assert p.total_time() == 0.0 and p.sample(1.0).position == 0.5


@pytest.mark.parametrize("v,a", [(0.0, 4.0), (1.0, -1.0)])
def test_invalid_constraints_raise(v, a):
    with pytest.raises(ValueError):
        TrapezoidProfile(0.0, 1.0, v, a)
