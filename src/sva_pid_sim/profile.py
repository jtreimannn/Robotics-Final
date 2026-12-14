"""Trapezoidal motion profile (same idea as WPILib's TrapezoidProfile).

Instead of asking PID to jump straight to a far-away goal, we plan a path:
accelerate at ``max_acceleration``, cruise at ``max_velocity``, then decelerate
to stop exactly at the goal. If the move is too short to reach cruise speed the
"trapezoid" becomes a triangle.

    velocity
       ^      ___________
       |     /           \\
       |    /             \\
       +---+---------------+----> time
         accel   cruise   decel
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ProfileState:
    position: float
    velocity: float
    acceleration: float


@dataclass(frozen=True)
class TrapezoidProfile:
    start: float
    goal: float
    max_velocity: float
    max_acceleration: float

    def __post_init__(self) -> None:
        if not (self.max_velocity > 0 and self.max_acceleration > 0):
            raise ValueError("max velocity and max acceleration must both be greater than 0")

    @property
    def _distance(self) -> float:
        return abs(self.goal - self.start)

    @property
    def _direction(self) -> float:
        return 1.0 if self.goal >= self.start else -1.0

    def _phases(self) -> tuple[float, float, float]:
        """(accel time, cruise time, peak velocity)."""
        a, d = self.max_acceleration, self._distance
        t_accel = self.max_velocity / a
        if a * t_accel**2 > d:  # can't reach max velocity: triangle profile
            t_accel = math.sqrt(d / a)
            return t_accel, 0.0, a * t_accel
        cruise_distance = d - a * t_accel**2
        return t_accel, cruise_distance / self.max_velocity, self.max_velocity

    def total_time(self) -> float:
        t_accel, t_cruise, _ = self._phases()
        return 2 * t_accel + t_cruise

    def sample(self, t: float) -> ProfileState:
        """Where the profile says we should be ``t`` seconds after starting."""
        a = self.max_acceleration
        t_accel, t_cruise, v_peak = self._phases()
        t_decel_start = t_accel + t_cruise
        t_end = t_decel_start + t_accel

        if t <= 0:
            pos, vel, acc = 0.0, 0.0, 0.0
        elif t < t_accel:
            pos, vel, acc = 0.5 * a * t**2, a * t, a
        elif t < t_decel_start:
            dt = t - t_accel
            pos, vel, acc = 0.5 * a * t_accel**2 + v_peak * dt, v_peak, 0.0
        elif t < t_end:
            remaining = t_end - t
            pos, vel, acc = self._distance - 0.5 * a * remaining**2, a * remaining, -a
        else:
            pos, vel, acc = self._distance, 0.0, 0.0

        s = self._direction
        return ProfileState(self.start + s * pos, s * vel, s * acc)
