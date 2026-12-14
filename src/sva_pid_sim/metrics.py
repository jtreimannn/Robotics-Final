"""Turn a simulation run into the handful of numbers people actually tune against.

All metrics use the ground-truth signal (``actual``), not the noisy measurement,
because we want to know what the mechanism really did.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .sim import SimResult


@dataclass(frozen=True)
class Metrics:
    settled: bool  # inside the tolerance band at the end and stayed there
    settling_time: float | None  # s; time after which it never left the band
    rise_time: float | None  # s; 10% -> 90% of the move
    overshoot: float  # how far past the goal it went (same units as goal), >= 0
    overshoot_pct: float  # overshoot as a % of the move size
    steady_state_error: float  # mean |error| over the last 10% of the run
    max_tracking_error: float  # worst |actual - reference| during the run
    peak_current: float  # A per motor
    saturated_fraction: float  # share of ticks where we asked for more volts than the battery has


def _first_time(t: np.ndarray, mask: np.ndarray) -> float | None:
    hits = np.flatnonzero(mask)
    return float(t[hits[0]]) if hits.size else None


def compute_metrics(result: SimResult) -> Metrics:
    t, actual, goal = result.t, result.actual, result.goal
    error = actual - goal
    move = goal - result.start
    direction = 1.0 if move >= 0 else -1.0

    # Settling: the last time we were OUTSIDE the band; we settled on the next tick.
    outside = np.abs(error) > result.tolerance
    if not outside.any():
        settling_time: float | None = 0.0
    elif outside[-1]:
        settling_time = None
    else:
        last_outside = np.flatnonzero(outside)[-1]
        settling_time = float(t[last_outside + 1])

    # Rise time: 10% -> 90% of the move (undefined for a zero-length move).
    rise_time = None
    if abs(move) > 0:
        progress = (actual - result.start) * direction / abs(move)
        t10 = _first_time(t, progress >= 0.1)
        t90 = _first_time(t, progress >= 0.9)
        if t10 is not None and t90 is not None:
            rise_time = t90 - t10

    overshoot = max(0.0, float(np.max((actual - goal) * direction)))
    overshoot_pct = 100.0 * overshoot / abs(move) if abs(move) > 0 else 0.0

    tail = max(1, len(t) // 10)
    steady_state_error = float(np.mean(np.abs(error[-tail:])))

    return Metrics(
        settled=settling_time is not None and not result.diverged,
        settling_time=settling_time,
        rise_time=rise_time,
        overshoot=overshoot,
        overshoot_pct=overshoot_pct,
        steady_state_error=steady_state_error,
        max_tracking_error=float(np.max(np.abs(actual - result.reference))),
        peak_current=float(np.max(np.abs(result.current))),
        saturated_fraction=float(np.mean(result.saturated)),
    )
