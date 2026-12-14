"""One-degree-of-freedom FRC mechanisms: elevator, arm and flywheel.

All three obey the same equation, just with different numbers plugged in:

    inertia * accel = ratio * (total motor torque) - gravity_load(position) - friction

where ``ratio`` converts mechanism units into motor radians:

    elevator: ratio = gearing / drum_radius   (motor rad per meter of travel)
    arm:      ratio = gearing                 (motor rad per arm radian)
    flywheel: ratio = gearing                 (motor rad per wheel radian)

Internal units are always SI: meters, radians, seconds, volts, amps.
Anything friendlier (degrees, RPM) is converted at the edges (dashboard, presets).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from .motors import DCMotor

GRAVITY = 9.81  # m/s^2

# Below this speed we treat the mechanism as "stopped" for friction purposes.
_STOPPED_SPEED = 1e-6


@dataclass(frozen=True)
class State:
    position: float  # m (elevator) or rad (arm, flywheel)
    velocity: float  # m/s or rad/s


@dataclass(frozen=True)
class StepResult:
    state: State
    current: float  # A, per motor (stator current)


@dataclass(frozen=True)
class FeedforwardGains:
    """Physics-derived kS/kV/kA/kG for a mechanism (WPILib units: volts per SI unit)."""

    kS: float
    kV: float
    kA: float
    kG: float


@dataclass(frozen=True)
class Mechanism(ABC):
    """Shared physics for every 1-DOF mechanism. Subclasses only describe geometry."""

    kind: ClassVar[str]
    controls_velocity: ClassVar[bool] = False  # True for flywheels (PID on velocity)

    motor: DCMotor
    num_motors: int
    gearing: float  # motor rotations per output rotation (12.0 means 12:1 reduction)
    friction: float  # Coulomb friction at the output: N (elevator) or N*m (arm, flywheel)
    current_limit: float | None  # per-motor stator current limit in A, None = off

    def validate(self) -> list[str]:
        """Return a list of human-readable problems. Empty list means the config is usable."""
        problems = []
        if self.num_motors < 1:
            problems.append("motor count must be at least 1")
        if not self.gearing > 0:
            problems.append("gearing must be greater than 0")
        if not self.friction >= 0:
            problems.append("friction cannot be negative")
        if self.current_limit is not None and not self.current_limit > 0:
            problems.append("current limit must be greater than 0 (or turned off)")
        return problems

    # --- geometry each subclass must describe -----------------------------------------
    @property
    @abstractmethod
    def inertia(self) -> float:
        """Mass (kg) for linear mechanisms, moment of inertia (kg*m^2) for rotary ones."""

    @property
    @abstractmethod
    def ratio(self) -> float:
        """Motor radians per unit of mechanism travel."""

    @abstractmethod
    def gravity_load(self, position: float) -> float:
        """Force/torque gravity applies against positive motion at ``position``."""

    @property
    def limits(self) -> tuple[float, float] | None:
        """Hard stops (min, max) in mechanism units, or None if it spins freely."""
        return None

    # --- physics -----------------------------------------------------------------------
    def volts_per_load(self) -> float:
        """Volts needed (at zero speed) to hold one unit of force/torque at the output."""
        return self.motor.resistance / (self.num_motors * self.motor.kt * self.ratio)

    def time_constant(self) -> float:
        """Electro-mechanical time constant tau = kA / kV, in seconds.

        This is how fast the mechanism responds to a voltage change. The simulator
        uses it to pick a physics step small enough for Euler integration to stay
        stable (see sim.py).
        """
        ff = self.ideal_feedforward()
        return ff.kA / ff.kV

    def ideal_feedforward(self) -> FeedforwardGains:
        """Feedforward gains that exactly invert this model (a good starting point to tune from).

        kS: voltage to overcome friction      = friction * volts_per_load
        kG: voltage to hold against gravity   = worst-case gravity load * volts_per_load
        kV: voltage per unit/s (back-EMF)     = ratio / Kv
        kA: voltage per unit/s^2              = inertia * volts_per_load
        """
        c = self.volts_per_load()
        return FeedforwardGains(
            kS=self.friction * c,
            kV=self.ratio / self.motor.kv,
            kA=self.inertia * c,
            kG=self.max_gravity_load() * c,
        )

    def max_gravity_load(self) -> float:
        return 0.0

    def step(self, state: State, voltage: float, dt: float) -> StepResult:
        """Advance the physics by ``dt`` seconds with ``voltage`` applied to every motor.

        Uses semi-implicit Euler: update velocity first, then position with the NEW
        velocity. It is simple enough to explain line by line and, with a small enough
        dt (chosen in sim.py), matches the analytic answer within 1% (see tests).
        """
        x, v = state.position, state.velocity

        # 1) Motor current, including back-EMF from the current speed.
        current = self.motor.current(v * self.ratio, voltage)
        if self.current_limit is not None:
            current = max(-self.current_limit, min(self.current_limit, current))

        # 2) Net force/torque from the motors and gravity (friction handled next).
        drive = self.num_motors * self.motor.kt * current * self.ratio
        net = drive - self.gravity_load(x)

        # 3) Coulomb friction. It always opposes motion, and when the mechanism is
        #    stopped it can hold up to `friction` worth of load without moving.
        if abs(v) > _STOPPED_SPEED:
            accel = (net - math.copysign(self.friction, v)) / self.inertia
            v_new = v + accel * dt
            if v_new * v < 0 and abs(net) <= self.friction:
                v_new = 0.0  # friction stopped it this step; don't let it flip direction
        elif abs(net) <= self.friction:
            v_new = 0.0  # stiction: not enough force to break it free
        else:
            accel = (net - math.copysign(self.friction, net)) / self.inertia
            v_new = v + accel * dt

        x_new = x + v_new * dt

        # 4) Hard stops: clamp position and kill velocity into the stop.
        if self.limits is not None:
            lo, hi = self.limits
            if x_new <= lo:
                x_new, v_new = lo, max(v_new, 0.0)
            elif x_new >= hi:
                x_new, v_new = hi, min(v_new, 0.0)

        return StepResult(State(x_new, v_new), current)


@dataclass(frozen=True)
class Elevator(Mechanism):
    kind: ClassVar[str] = "elevator"

    mass: float = 8.0  # kg, carriage plus whatever it carries
    drum_radius: float = 0.0254  # m, spool or sprocket pitch radius
    min_height: float = 0.0  # m
    max_height: float = 1.4  # m

    def validate(self) -> list[str]:
        problems = super().validate()
        if not self.mass > 0:
            problems.append("mass must be greater than 0")
        if not self.drum_radius > 0:
            problems.append("drum radius must be greater than 0")
        if not self.max_height > self.min_height:
            problems.append("max height must be above min height")
        return problems

    @property
    def inertia(self) -> float:
        return self.mass

    @property
    def ratio(self) -> float:
        return self.gearing / self.drum_radius

    def gravity_load(self, position: float) -> float:
        return self.mass * GRAVITY  # same everywhere on an elevator

    def max_gravity_load(self) -> float:
        return self.mass * GRAVITY

    @property
    def limits(self) -> tuple[float, float]:
        return (self.min_height, self.max_height)


@dataclass(frozen=True)
class Arm(Mechanism):
    """Single-jointed arm modeled as a uniform rod pivoting at one end.

    Same assumptions as WPILib's SingleJointedArmSim: moment of inertia m*L^2/3 and
    center of mass at L/2. Angle 0 is horizontal, positive is up.
    """

    kind: ClassVar[str] = "arm"

    mass: float = 4.0  # kg
    length: float = 0.6  # m, pivot to tip
    min_angle: float = math.radians(-20.0)  # rad
    max_angle: float = math.radians(110.0)  # rad

    def validate(self) -> list[str]:
        problems = super().validate()
        if not self.mass > 0:
            problems.append("mass must be greater than 0")
        if not self.length > 0:
            problems.append("arm length must be greater than 0")
        if not self.max_angle > self.min_angle:
            problems.append("max angle must be above min angle")
        return problems

    @property
    def inertia(self) -> float:
        return self.mass * self.length**2 / 3.0

    @property
    def ratio(self) -> float:
        return self.gearing

    def gravity_load(self, position: float) -> float:
        return self.max_gravity_load() * math.cos(position)

    def max_gravity_load(self) -> float:
        return self.mass * GRAVITY * self.length / 2.0

    @property
    def limits(self) -> tuple[float, float]:
        return (self.min_angle, self.max_angle)


@dataclass(frozen=True)
class Flywheel(Mechanism):
    """Shooter flywheel. Controlled on velocity, not position."""

    kind: ClassVar[str] = "flywheel"
    controls_velocity: ClassVar[bool] = True

    moi: float = 0.004  # kg*m^2, moment of inertia of everything that spins with the wheel

    def validate(self) -> list[str]:
        problems = super().validate()
        if not self.moi > 0:
            problems.append("moment of inertia must be greater than 0")
        return problems

    @property
    def inertia(self) -> float:
        return self.moi

    @property
    def ratio(self) -> float:
        return self.gearing

    def gravity_load(self, position: float) -> float:
        return 0.0


MECHANISM_TYPES: dict[str, type[Mechanism]] = {
    cls.kind: cls for cls in (Elevator, Arm, Flywheel)
}
