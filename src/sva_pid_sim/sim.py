"""The simulation loop: profile -> controller -> motor -> physics, every tick.

Two clocks run at once, like on a real robot:

* the CONTROL loop runs every ``control_period`` (20 ms on the roboRIO, 1 ms when
  the TalonFX runs closed loop onboard). It reads the sensor, computes volts, and
  holds that voltage until the next tick.
* the PHYSICS runs many small steps inside each control tick, because the real
  mechanism keeps moving between controller updates.

Faults (sensor noise, sensor dropout, a sagging battery) are injected here so the
controller sees exactly what it would see on a bad day at competition.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .controller import ControlMode, Gains, SVAPIDController
from .mechanisms import Mechanism, State
from .profile import ProfileState, TrapezoidProfile


@dataclass(frozen=True)
class Scenario:
    """What we're asking the mechanism to do. Units are SI (m, rad, rad/s)."""

    start: float  # starting position (elevator/arm) or starting speed (flywheel)
    goal: float  # goal position, or target speed for a flywheel
    duration: float = 3.0  # s
    max_velocity: float = 1.0  # profile cruise speed (ignored by flywheels)
    max_acceleration: float = 4.0  # profile acceleration (ignored by flywheels)
    tolerance: float = 0.01  # "at setpoint" band, same units as goal
    control_period: float = 0.02  # s
    physics_dt: float = 0.001  # s, upper bound; sim.py may pick something smaller

    def validate(self) -> list[str]:
        problems = []
        for name in ("duration", "max_velocity", "max_acceleration", "tolerance",
                     "control_period", "physics_dt"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0):
                problems.append(f"{name.replace('_', ' ')} must be greater than 0")
        for name in ("start", "goal"):
            if not math.isfinite(getattr(self, name)):
                problems.append(f"{name} must be a real number")
        if self.duration > 0 and self.control_period > 0 and self.duration / self.control_period > 200_000:
            problems.append("duration is too long for this control period (over 200,000 ticks)")
        return problems


@dataclass(frozen=True)
class Faults:
    """Things that go wrong at competition. Defaults = a perfect day."""

    supply_voltage: float = 12.0  # V; drop to ~10 to model a tired battery
    sensor_noise: float = 0.0  # standard deviation, same units as the measurement
    dropout_start: float | None = None  # s; when the sensor stops reporting
    dropout_duration: float = 0.0  # s
    dropout_timeout: float = 0.1  # s the controller trusts its last reading
    seed: int = 0  # random seed, so noisy runs are repeatable

    def validate(self) -> list[str]:
        problems = []
        if not (math.isfinite(self.supply_voltage) and 0 < self.supply_voltage <= 16):
            problems.append("supply voltage must be between 0 and 16 V")
        if not (math.isfinite(self.sensor_noise) and self.sensor_noise >= 0):
            problems.append("sensor noise cannot be negative")
        if self.dropout_start is not None and not (math.isfinite(self.dropout_start) and self.dropout_start >= 0):
            problems.append("dropout start cannot be negative")
        if not (math.isfinite(self.dropout_duration) and self.dropout_duration >= 0):
            problems.append("dropout duration cannot be negative")
        if not (math.isfinite(self.dropout_timeout) and self.dropout_timeout >= 0):
            problems.append("dropout timeout cannot be negative")
        return problems

    def sensor_is_out(self, t: float) -> bool:
        if self.dropout_start is None or self.dropout_duration <= 0:
            return False
        return self.dropout_start <= t < self.dropout_start + self.dropout_duration


@dataclass
class SimResult:
    """Everything recorded once per control tick, plus anything worth warning about."""

    mechanism_kind: str
    controls_velocity: bool
    goal: float
    start: float
    tolerance: float
    supply_voltage: float
    t: np.ndarray
    reference: np.ndarray  # where the profile wanted us
    actual: np.ndarray  # ground truth (what really happened)
    measured: np.ndarray  # what the controller saw (NaN while the sensor is out)
    volts: np.ndarray
    feedforward: np.ndarray
    feedback: np.ndarray
    current: np.ndarray  # A per motor, peak within each tick
    mode: list[ControlMode]
    saturated: np.ndarray  # bool per tick
    physics_dt: float
    diverged: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame({
            "t": self.t,
            "reference": self.reference,
            "actual": self.actual,
            "measured": self.measured,
            "volts": self.volts,
            "feedforward": self.feedforward,
            "feedback": self.feedback,
            "current": self.current,
            "mode": [m.value for m in self.mode],
            "saturated": self.saturated,
        })


class SimulationError(ValueError):
    """Raised when the inputs can't be simulated. The message says what to fix."""


def choose_physics_dt(mechanism: Mechanism, requested: float) -> float:
    """Pick a physics step small enough for Euler integration to stay stable.

    Forward Euler blows up when the step is bigger than about 2x the system's time
    constant tau = kA/kV. A light, high-ratio elevator can have tau around 2 ms, so a
    fixed 1 ms step would be cutting it close. We use dt <= tau / 10 for margin.
    """
    return min(requested, mechanism.time_constant() / 10.0)


def run_simulation(mechanism: Mechanism, gains: Gains, scenario: Scenario,
                   faults: Faults | None = None) -> SimResult:
    faults = faults or Faults()  # no faults given = a perfect day
    problems = mechanism.validate() + gains.validate() + scenario.validate() + faults.validate()
    if problems:
        raise SimulationError("; ".join(problems))

    warnings: list[str] = []
    start, goal = scenario.start, scenario.goal

    # Out-of-range goals get clamped (with a warning) instead of crashing the dashboard.
    if mechanism.limits is not None:
        lo, hi = mechanism.limits
        if not lo <= goal <= hi:
            goal = min(hi, max(lo, goal))
            warnings.append(f"Goal was outside the mechanism's range, so it was clamped to {goal:.3f}.")
        if not lo <= start <= hi:
            start = min(hi, max(lo, start))
            warnings.append(f"Start was outside the mechanism's range, so it was clamped to {start:.3f}.")

    if mechanism.controls_velocity:
        # Flywheels get a step command (like setting a target RPM in robot code).
        def reference_at(t: float) -> ProfileState:
            return ProfileState(0.0, goal, 0.0)
        state = State(position=0.0, velocity=start)
    else:
        profile = TrapezoidProfile(start, goal, scenario.max_velocity, scenario.max_acceleration)
        reference_at = profile.sample
        state = State(position=start, velocity=0.0)
        if profile.total_time() > scenario.duration:
            warnings.append(
                f"The motion profile needs {profile.total_time():.2f} s but the run is only "
                f"{scenario.duration:.2f} s long, so it can't finish."
            )

    controller = SVAPIDController(
        gains, mechanism.kind, mechanism.controls_velocity, scenario.control_period,
        supply_voltage=faults.supply_voltage, dropout_timeout=faults.dropout_timeout,
    )

    physics_dt = choose_physics_dt(mechanism, scenario.physics_dt)
    substeps = max(1, math.ceil(scenario.control_period / physics_dt))
    physics_dt = scenario.control_period / substeps  # divide each tick evenly

    rng = np.random.default_rng(faults.seed)
    n_ticks = int(round(scenario.duration / scenario.control_period)) + 1
    # A speed no real mechanism could reach; anything past it means the math broke.
    runaway_speed = 10.0 * mechanism.motor.free_speed / mechanism.ratio

    rec: dict[str, list] = {k: [] for k in (
        "t", "reference", "actual", "measured", "volts", "feedforward", "feedback",
        "current", "mode", "saturated")}
    diverged = False

    for k in range(n_ticks):
        t = k * scenario.control_period
        ref = reference_at(t)
        truth = state.velocity if mechanism.controls_velocity else state.position

        if faults.sensor_is_out(t):
            measured = None
        else:
            noise = rng.normal(0.0, faults.sensor_noise) if faults.sensor_noise > 0 else 0.0
            measured = truth + noise

        out = controller.calculate(ref, measured)

        peak_current = 0.0
        for _ in range(substeps):
            step = mechanism.step(state, out.volts, physics_dt)
            state = step.state
            if abs(step.current) > abs(peak_current):
                peak_current = step.current

        rec["t"].append(t)
        rec["reference"].append(ref.velocity if mechanism.controls_velocity else ref.position)
        rec["actual"].append(truth)
        rec["measured"].append(math.nan if measured is None else measured)
        rec["volts"].append(out.volts)
        rec["feedforward"].append(out.feedforward)
        rec["feedback"].append(out.feedback)
        rec["current"].append(peak_current)
        rec["mode"].append(out.mode)
        rec["saturated"].append(out.saturated)

        if not (math.isfinite(state.position) and math.isfinite(state.velocity)) \
                or abs(state.velocity) > runaway_speed:
            diverged = True
            warnings.append(f"Simulation stopped at t = {t:.2f} s because the mechanism ran away "
                            "(numbers became unrealistic). Check gains and inputs.")
            break

    if any(m is ControlMode.SAFE for m in rec["mode"]):
        warnings.append("The sensor was out longer than the timeout, so the controller ran "
                        "feedforward only (safe mode) for part of the run.")

    return SimResult(
        mechanism_kind=mechanism.kind,
        controls_velocity=mechanism.controls_velocity,
        goal=goal,
        start=start,
        tolerance=scenario.tolerance,
        supply_voltage=faults.supply_voltage,
        t=np.array(rec["t"]),
        reference=np.array(rec["reference"]),
        actual=np.array(rec["actual"]),
        measured=np.array(rec["measured"]),
        volts=np.array(rec["volts"]),
        feedforward=np.array(rec["feedforward"]),
        feedback=np.array(rec["feedback"]),
        current=np.array(rec["current"]),
        mode=rec["mode"],
        saturated=np.array(rec["saturated"], dtype=bool),
        physics_dt=physics_dt,
        diverged=diverged,
        warnings=warnings,
    )
