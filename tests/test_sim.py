"""End-to-end simulation checks, including the competition-failure scenarios."""
import dataclasses
import math

import numpy as np
import pytest

from sva_pid_sim import sim as sim_module
from sva_pid_sim.controller import Gains
from sva_pid_sim.mechanisms import Flywheel
from sva_pid_sim.metrics import compute_metrics
from sva_pid_sim.motors import get_motor
from sva_pid_sim.sim import Scenario, SimulationError, choose_physics_dt, run_simulation


def run(preset, **changes):
    faults = dataclasses.replace(preset.faults, **changes.pop("faults", {}))
    scenario = dataclasses.replace(preset.scenario, **changes.pop("scenario", {}))
    gains = changes.pop("gains", preset.gains)
    return run_simulation(preset.mechanism, gains, scenario, faults)


@pytest.mark.parametrize("name", ["elevator", "arm", "flywheel"])
def test_every_builtin_preset_settles(presets, name):
    result = run(presets[name])
    assert compute_metrics(result).settled, result.warnings


@pytest.mark.parametrize("name", ["elevator", "arm"])
def test_ideal_feedforward_alone_tracks_the_profile(presets, name, request):
    """If the physics and the feedforward math agree, FF with zero PID should follow the profile."""
    mech = request.getfixturevalue(f"frictionless_{name}")
    ff = mech.ideal_feedforward()
    gains = Gains(kS=ff.kS, kV=ff.kV, kA=ff.kA, kG=ff.kG)
    result = run_simulation(mech, gains, dataclasses.replace(presets[name].scenario, control_period=0.001))
    tol = presets[name].scenario.tolerance
    assert compute_metrics(result).max_tracking_error < tol


def test_feedforward_beats_pid_alone(presets):
    p = presets["elevator"]
    with_ff = compute_metrics(run(p))
    pid_only = compute_metrics(run(p, gains=dataclasses.replace(p.gains, kS=0, kV=0, kA=0, kG=0)))
    assert pid_only.max_tracking_error > 10 * with_ff.max_tracking_error


def test_noisy_runs_are_repeatable_with_the_same_seed(presets):
    a = run(presets["elevator"], faults={"sensor_noise": 0.003, "seed": 7})
    b = run(presets["elevator"], faults={"sensor_noise": 0.003, "seed": 7})
    c = run(presets["elevator"], faults={"sensor_noise": 0.003, "seed": 8})
    assert np.array_equal(a.actual, b.actual)
    assert not np.array_equal(a.actual, c.actual)


def test_sensor_dropout_does_not_cause_a_current_spike(presets):
    """Regression test: the first version chased a frozen reading during dropout,
    pushed feedback to ~4.6 V and slammed the 80 A current limit on recovery."""
    p = presets["elevator"]
    result = run(p, faults={"dropout_start": 0.5, "dropout_duration": 0.4})
    m = compute_metrics(result)
    assert m.settled
    assert m.peak_current < 0.6 * p.mechanism.current_limit
    assert m.max_tracking_error < p.scenario.tolerance
    assert any("safe mode" in w for w in result.warnings)
    assert np.isnan(result.measured[30])  # t = 0.6 s: controller saw nothing


def test_tired_battery_saturates_an_aggressive_profile(presets):
    p = presets["elevator"]
    fast = {"goal": 1.2, "max_velocity": 1.3, "max_acceleration": 6.0}
    fresh = compute_metrics(run(p, scenario=fast, faults={"supply_voltage": 12.5}))
    tired = compute_metrics(run(p, scenario=fast, faults={"supply_voltage": 9.0}))
    assert tired.saturated_fraction > fresh.saturated_fraction
    assert tired.max_tracking_error > fresh.max_tracking_error


def test_fast_onboard_loop_tames_high_kp_flywheel(presets):
    p = presets["flywheel"]
    hot = dataclasses.replace(p.gains, kP=0.5)
    assert not compute_metrics(run(p, gains=hot)).settled  # 20 ms roboRIO loop oscillates
    assert compute_metrics(run(p, gains=hot, scenario={"control_period": 0.001})).settled


def test_out_of_range_goal_is_clamped_with_a_warning(presets):
    result = run(presets["elevator"], scenario={"goal": 3.0})
    assert result.goal == pytest.approx(1.4)
    assert any("clamped" in w for w in result.warnings)


def test_profile_longer_than_run_warns(presets):
    result = run(presets["elevator"], scenario={"duration": 0.5})
    assert any("can't finish" in w for w in result.warnings)


@pytest.mark.parametrize("changes,message", [
    ({"scenario": {"duration": 0.0}}, "duration"),
    ({"scenario": {"goal": math.nan}}, "goal"),
    ({"faults": {"supply_voltage": -1.0}}, "supply voltage"),
    ({"faults": {"sensor_noise": -0.1}}, "noise"),
])
def test_bad_inputs_raise_clear_errors(presets, changes, message):
    with pytest.raises(SimulationError, match=message):
        run(presets["elevator"], **changes)


def test_physics_step_is_small_relative_to_time_constant(presets):
    mech = presets["elevator"].mechanism
    assert choose_physics_dt(mech, 0.001) <= mech.time_constant() / 10


def test_runaway_is_detected_instead_of_crashing(monkeypatch):
    """Without the tau/10 step rule, Euler blows up on a very light flywheel. The sim must
    notice and stop cleanly (this is why choose_physics_dt exists)."""
    monkeypatch.setattr(sim_module, "choose_physics_dt", lambda mech, requested: requested)
    tiny = Flywheel(motor=get_motor("Kraken X60"), num_motors=2, gearing=1.0, friction=0.0,
                    current_limit=None, moi=1e-5)
    result = run_simulation(tiny, Gains(kV=0.0188), Scenario(start=0.0, goal=300.0, duration=0.5,
                                                             tolerance=5.0, physics_dt=0.001))
    assert result.diverged
    assert any("ran away" in w for w in result.warnings)
