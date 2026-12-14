import math

import pytest

from sva_pid_sim.mechanisms import Arm, Elevator, Flywheel
from sva_pid_sim.motors import get_motor

KRAKEN = get_motor("Kraken X60")


@pytest.fixture(scope="session")
def presets():
    # Imported here, not at the top, so the physics tests can run before config.py exists.
    from sva_pid_sim.config import builtin_presets
    return builtin_presets()


@pytest.fixture
def frictionless_elevator():
    return Elevator(motor=KRAKEN, num_motors=2, gearing=12.0, friction=0.0, current_limit=None,
                    mass=9.0, drum_radius=0.0254, min_height=0.0, max_height=1.4)


@pytest.fixture
def frictionless_arm():
    return Arm(motor=KRAKEN, num_motors=1, gearing=60.0, friction=0.0, current_limit=None,
               mass=4.0, length=0.6, min_angle=math.radians(-20), max_angle=math.radians(110))


@pytest.fixture
def frictionless_flywheel():
    return Flywheel(motor=KRAKEN, num_motors=2, gearing=1.0, friction=0.0, current_limit=None, moi=0.004)
