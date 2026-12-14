import dataclasses

import pytest

from sva_pid_sim.config import ConfigError, load_preset, parse_preset, preset_to_toml

GOOD = """
name = "test elevator"
[motor]
model = "NEO"
count = 2
current_limit = 0
[mechanism]
type = "elevator"
gearing = 10
mass = 6.5
[gains]
kP = 30
[scenario]
start = 0.0
goal = 0.8
"""


def test_minimal_preset_fills_in_defaults():
    p = parse_preset(GOOD)
    assert p.mechanism.motor.name == "NEO" and p.mechanism.num_motors == 2
    assert p.mechanism.current_limit is None  # 0 means "off"
    assert p.mechanism.gearing == 10.0 and p.gains.kP == 30.0 and p.gains.kV == 0.0
    assert p.faults.supply_voltage == 12.0


@pytest.mark.parametrize("name", ["elevator", "arm", "flywheel"])
def test_presets_survive_a_round_trip_through_toml(presets, name):
    p = presets[name]
    assert parse_preset(preset_to_toml(p)) == p


def test_dropout_round_trips(presets):
    p = presets["elevator"]
    p = dataclasses.replace(p, faults=dataclasses.replace(p.faults, dropout_start=0.4, dropout_duration=0.2))
    assert parse_preset(preset_to_toml(p)).faults == p.faults


def test_typo_in_a_key_suggests_the_right_one():
    with pytest.raises(ConfigError, match="unknown key 'kp'.*did you mean 'kP'"):
        parse_preset(GOOD.replace("kP = 30", "kp = 30"))


@pytest.mark.parametrize("bad,match", [
    ('kP = "thirty"', r"kP should be a float"),
    ("kP = true", r"kP should be a float"),
])
def test_wrong_value_types_are_rejected(bad, match):
    with pytest.raises(ConfigError, match=match):
        parse_preset(GOOD.replace("kP = 30", bad))


def test_broken_toml_gives_a_readable_error():
    with pytest.raises(ConfigError, match="isn't valid TOML"):
        parse_preset("[motor\nmodel = ")


def test_missing_section():
    with pytest.raises(ConfigError, match=r"missing its \[gains\]"):
        parse_preset(GOOD.replace("[gains]\nkP = 30\n", ""))


def test_unknown_motor_lists_choices():
    with pytest.raises(ConfigError, match="Kraken X60"):
        parse_preset(GOOD.replace('"NEO"', '"NEO 9000"'))


def test_unknown_mechanism_type():
    with pytest.raises(ConfigError, match="type must be one of"):
        parse_preset(GOOD.replace('"elevator"', '"turret"'))


def test_impossible_values_are_rejected():
    with pytest.raises(ConfigError, match="mass must be greater than 0"):
        parse_preset(GOOD.replace("mass = 6.5", "mass = -6.5"))


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="No preset file"):
        load_preset(tmp_path / "nope.toml")
