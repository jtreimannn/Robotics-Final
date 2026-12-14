"""SVA feedforward + PID feedback, written to behave like WPILib's classes.

    volts = feedforward(reference) + PID(reference - measurement)

Feedforward ("SVA" = kS, kV, kA, plus kG for gravity) predicts the voltage the
mechanism should need to follow the motion profile. PID cleans up whatever error
is left. Matching WPILib's formulas means gains tuned here can be pasted straight
into robot code (see export.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from enum import Enum

from .profile import ProfileState


@dataclass(frozen=True)
class Gains:
    """All tunable gains, in WPILib units (volts per SI unit)."""

    kS: float = 0.0  # V
    kV: float = 0.0  # V per (m/s or rad/s)
    kA: float = 0.0  # V per (m/s^2 or rad/s^2)
    kG: float = 0.0  # V
    kP: float = 0.0  # V per (m or rad)  [per (rad/s) for flywheels]
    kI: float = 0.0  # V per (unit * s)
    kD: float = 0.0  # V per (unit / s)

    def validate(self) -> list[str]:
        problems = []
        for f in fields(self):
            value = getattr(self, f.name)
            if not math.isfinite(value):
                problems.append(f"{f.name} must be a real number (got {value})")
            elif value < 0:
                # A negative gain pushes the mechanism the wrong way. That is almost
                # always a sign error in robot code, so we refuse it instead of
                # simulating something nobody should deploy.
                problems.append(f"{f.name} cannot be negative (got {value})")
        return problems


class ControlMode(Enum):
    NORMAL = "normal"
    HOLD_LAST = "holding last correction"
    SAFE = "safe mode (feedforward only)"


@dataclass(frozen=True)
class ControlOutput:
    volts: float  # what actually goes to the motor, after clamping to the battery
    feedforward: float
    feedback: float
    mode: ControlMode
    saturated: bool


class PIDController:
    """Same math as WPILib PIDController.calculate(), plus an integrator clamp.

    - Derivative is taken on the error (WPILib's behavior). With a motion profile the
      setpoint moves smoothly, so there is no big "derivative kick".
    - The integral term is clamped to +/- ``max_integral_volts`` so it can't wind up
      while the output is saturated or the sensor is out.
    """

    def __init__(self, kP: float, kI: float, kD: float, period: float, max_integral_volts: float = 2.0):
        self.kP, self.kI, self.kD = kP, kI, kD
        self.period = period
        self.max_integral_volts = max_integral_volts
        self._integral = 0.0
        self._prev_error: float | None = None

    def calculate(self, measurement: float, setpoint: float, integrate: bool = True) -> float:
        error = setpoint - measurement

        if integrate and self.kI > 0:
            self._integral += error * self.period
            limit = self.max_integral_volts / self.kI
            self._integral = max(-limit, min(limit, self._integral))

        # With no previous error (first call, or right after reset_derivative), skip D.
        derivative = 0.0 if self._prev_error is None else (error - self._prev_error) / self.period
        self._prev_error = error

        return self.kP * error + self.kI * self._integral + self.kD * derivative

    def reset_derivative(self) -> None:
        """Forget the previous error so the next call doesn't compute D across a gap."""
        self._prev_error = None


def feedforward(gains: Gains, kind: str, ref: ProfileState) -> float:
    """WPILib's SimpleMotor/Elevator/Arm feedforward formulas.

    elevator: kS*sgn(v) + kG          + kV*v + kA*a   (ElevatorFeedforward)
    arm:      kS*sgn(v) + kG*cos(pos) + kV*v + kA*a   (ArmFeedforward, pos in rad)
    flywheel: kS*sgn(v)               + kV*v + kA*a   (SimpleMotorFeedforward)
    """
    v, a = ref.velocity, ref.acceleration
    static = gains.kS * (math.copysign(1.0, v) if v != 0 else 0.0)
    volts = static + gains.kV * v + gains.kA * a
    if kind == "elevator":
        volts += gains.kG
    elif kind == "arm":
        volts += gains.kG * math.cos(ref.position)
    return volts


class SVAPIDController:
    """Feedforward + PID, with a plan for when the sensor stops reporting.

    Sensor dropout (measurement is None), e.g. a CAN encoder timing out:
      1. For up to ``dropout_timeout`` seconds, repeat the last feedback correction.
         We do NOT re-run PID on the last good reading: the profile keeps moving, so
         the error against a frozen reading grows every tick and PID pushes harder
         and harder in the wrong situation. (The first version did exactly that; see
         TESTING.md, "Bugs found and fixed".)
      2. After the timeout, stop trusting feedback and run feedforward only ("safe
         mode"). Feedforward alone still follows the profile and holds an
         elevator/arm against gravity, which is safer than cutting power.
      3. When readings come back, PID resumes with its derivative memory cleared,
         so it doesn't compare a fresh reading to one from before the gap.
    """

    def __init__(self, gains: Gains, kind: str, controls_velocity: bool, period: float,
                 supply_voltage: float = 12.0, dropout_timeout: float = 0.1):
        self.gains = gains
        self.kind = kind
        self.controls_velocity = controls_velocity
        self.period = period
        self.supply_voltage = supply_voltage
        self.dropout_timeout = dropout_timeout
        self.pid = PIDController(gains.kP, gains.kI, gains.kD, period)
        self._last_feedback = 0.0
        self._time_without_sensor = 0.0

    def calculate(self, ref: ProfileState, measurement: float | None) -> ControlOutput:
        ff = feedforward(self.gains, self.kind, ref)
        target = ref.velocity if self.controls_velocity else ref.position

        if measurement is not None:
            self._time_without_sensor = 0.0
            fb = self.pid.calculate(measurement, target)
            self._last_feedback = fb
            mode = ControlMode.NORMAL
        else:
            self._time_without_sensor += self.period
            self.pid.reset_derivative()
            if self._time_without_sensor <= self.dropout_timeout:
                fb = self._last_feedback
                mode = ControlMode.HOLD_LAST
            else:
                fb = 0.0
                mode = ControlMode.SAFE

        requested = ff + fb
        volts = max(-self.supply_voltage, min(self.supply_voltage, requested))
        return ControlOutput(volts, ff, fb, mode, saturated=volts != requested)
