"""DC motor models.

Each motor is described by the same five numbers WPILib uses in its ``DCMotor``
class (nominal voltage, stall torque, stall current, free current, free speed).
From those we derive the three constants of the standard brushed/brushless DC
motor model:

    R  = V_nominal / I_stall                      winding resistance (ohm)
    Kv = w_free / (V_nominal - R * I_free)        speed per volt (rad/s per V)
    Kt = T_stall / I_stall                        torque per amp (N*m per A)

Then, for one motor spinning at ``w`` rad/s with ``V`` volts applied:

    I = (V - w / Kv) / R       (back-EMF eats into the applied voltage)
    T = Kt * I

The constants below were copied from WPILib's DCMotor.java (main branch,
checked 2026-12-13) so this simulator and the team's robot-code simulation
agree on motor behavior.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class DCMotor:
    """Datasheet numbers for ONE motor. Multiple motors are handled by the mechanism."""

    name: str
    nominal_voltage: float  # V
    stall_torque: float  # N*m
    stall_current: float  # A
    free_current: float  # A
    free_speed_rpm: float  # RPM

    @property
    def free_speed(self) -> float:
        """Free speed in rad/s."""
        return self.free_speed_rpm * 2.0 * math.pi / 60.0

    @property
    def resistance(self) -> float:
        """Winding resistance R in ohms."""
        return self.nominal_voltage / self.stall_current

    @property
    def kv(self) -> float:
        """Velocity constant Kv in (rad/s) per volt."""
        return self.free_speed / (self.nominal_voltage - self.resistance * self.free_current)

    @property
    def kt(self) -> float:
        """Torque constant Kt in N*m per amp."""
        return self.stall_torque / self.stall_current

    def current(self, speed: float, voltage: float) -> float:
        """Current (A) drawn by one motor spinning at ``speed`` rad/s with ``voltage`` applied."""
        return (voltage - speed / self.kv) / self.resistance


# Values from WPILib DCMotor.java (getKrakenX60, getFalcon500, ...).
MOTORS: dict[str, DCMotor] = {
    m.name: m
    for m in (
        DCMotor("Kraken X60", 12.0, 7.157, 374.4, 2.0, 6065.0),
        DCMotor("Kraken X60 (FOC)", 12.0, 9.362, 476.1, 2.0, 5785.0),
        DCMotor("Kraken X44", 12.0, 4.113, 279.1, 2.0, 7758.0),
        DCMotor("Falcon 500", 12.0, 4.69, 257.0, 1.5, 6380.0),
        DCMotor("NEO", 12.0, 2.6, 105.0, 1.8, 5676.0),
        DCMotor("NEO Vortex", 12.0, 3.60, 211.0, 3.6, 6784.0),
    )
}


def get_motor(name: str) -> DCMotor:
    """Look up a motor by name, with an error message that lists the valid choices."""
    try:
        return MOTORS[name]
    except KeyError:
        choices = ", ".join(MOTORS)
        raise KeyError(f"Unknown motor '{name}'. Choose one of: {choices}") from None
