"""Physics model checks against hand-calculated / analytic answers."""
import dataclasses
import math

import pytest

from sva_pid_sim.mechanisms import GRAVITY, State
from sva_pid_sim.motors import MOTORS, get_motor


def test_motor_constants_match_wpilib_formulas():
    kraken = get_motor("Kraken X60")
    assert kraken.resistance == pytest.approx(12.0 / 374.4)
    assert kraken.kt == pytest.approx(7.157 / 374.4)
    expected_kv = (6065 * 2 * math.pi / 60) / (12.0 - (12.0 / 374.4) * 2.0)
    assert kraken.kv == pytest.approx(expected_kv)


def test_unknown_motor_lists_choices():
    with pytest.raises(KeyError, match="Kraken X60"):
        get_motor("Kraken X99")


@pytest.mark.parametrize("name", list(MOTORS))
def test_free_speed_draws_free_current(name):
    m = MOTORS[name]
    # At 12 V and free speed, the model should draw the datasheet free current.
    assert m.current(m.free_speed, 12.0) == pytest.approx(m.free_current, rel=1e-6)


def test_flywheel_spin_up_matches_analytic_exponential(frictionless_flywheel):
    """With no friction and no current limit, speed(t) = w_ss * (1 - exp(-t / tau))."""
    fw = frictionless_flywheel
    ff = fw.ideal_feedforward()
    w_ss = 12.0 / ff.kV
    tau = fw.time_constant()
    dt = tau / 1000
    state = State(0.0, 0.0)
    t = 0.0
    while t < tau:
        state = fw.step(state, 12.0, dt).state
        t += dt
    assert state.velocity == pytest.approx(w_ss * (1 - math.exp(-t / tau)), rel=0.01)


def test_elevator_falls_at_g_with_no_power(frictionless_elevator):
    el = frictionless_elevator
    dt = 1e-5
    step = el.step(State(0.7, 0.0), 0.0, dt)
    assert step.state.velocity / dt == pytest.approx(-GRAVITY, rel=1e-3)


def test_elevator_holds_still_at_ideal_kg(frictionless_elevator):
    el = frictionless_elevator
    state = State(0.7, 0.0)
    for _ in range(5000):
        state = el.step(state, el.ideal_feedforward().kG, 1e-4).state
    assert state.position == pytest.approx(0.7, abs=1e-6)


def test_stiction_holds_when_load_is_within_friction(frictionless_elevator):
    el = dataclasses.replace(frictionless_elevator, friction=20.0)
    # Slightly under the gravity-hold voltage: net force is smaller than friction.
    volts = el.ideal_feedforward().kG * 0.95
    state = State(0.7, 0.0)
    for _ in range(1000):
        state = el.step(state, volts, 1e-4).state
    assert state.velocity == 0.0 and state.position == 0.7


def test_hard_stops_are_never_exceeded(frictionless_elevator, frictionless_arm):
    for mech, volts in ((frictionless_elevator, 12.0), (frictionless_elevator, -12.0),
                        (frictionless_arm, 12.0), (frictionless_arm, -12.0)):
        lo, hi = mech.limits
        state = State((lo + hi) / 2, 0.0)
        for _ in range(20000):
            state = mech.step(state, volts, 1e-4).state
            assert lo <= state.position <= hi


def test_arm_gravity_is_zero_straight_up(frictionless_arm):
    assert frictionless_arm.gravity_load(math.pi / 2) == pytest.approx(0.0, abs=1e-12)
    assert frictionless_arm.gravity_load(0.0) == pytest.approx(4.0 * GRAVITY * 0.3)


def test_current_limit_caps_current(frictionless_flywheel):
    fw = dataclasses.replace(frictionless_flywheel, current_limit=40.0)
    step = fw.step(State(0.0, 0.0), 12.0, 1e-4)
    assert step.current == pytest.approx(40.0)


@pytest.mark.parametrize("field,value,message", [
    ("mass", -1.0, "mass"),
    ("drum_radius", 0.0, "drum radius"),
    ("gearing", 0.0, "gearing"),
    ("num_motors", 0, "motor count"),
    ("max_height", -1.0, "max height"),
])
def test_bad_mechanism_values_are_reported(frictionless_elevator, field, value, message):
    bad = dataclasses.replace(frictionless_elevator, **{field: value})
    assert any(message in p for p in bad.validate())
