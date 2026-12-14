"""The dashboard's unit conversions (degrees, RPM, cm) must not change the physics."""

import pytest

from sva_pid_sim.config import ConfigError
from sva_pid_sim.form import form_to_preset, preset_to_form


@pytest.mark.parametrize("name", ["elevator", "arm", "flywheel"])
def test_form_round_trip_keeps_the_preset(presets, name):
    p = presets[name]
    back = form_to_preset(preset_to_form(p))
    assert back.gains == p.gains and back.mechanism.motor == p.mechanism.motor
    for a, b in ((back.scenario, p.scenario), (back.faults, p.faults)):
        for field in a.__dataclass_fields__:
            va, vb = getattr(a, field), getattr(b, field)
            assert va == pytest.approx(vb, rel=1e-12, abs=1e-12) if vb is not None else va is None


def test_friendly_units(presets):
    assert preset_to_form(presets["arm"])["scn.goal"] == pytest.approx(90.0, abs=1e-3)
    assert preset_to_form(presets["flywheel"])["scn.goal"] == pytest.approx(4000.0, abs=0.01)
    assert preset_to_form(presets["elevator"])["scn.tolerance"] == pytest.approx(1.0)  # cm


def test_form_reports_every_problem(presets):
    form = preset_to_form(presets["elevator"])
    form.update({"gain.kP": -5.0, "mech.mass": 0.0})
    with pytest.raises(ConfigError) as err:
        form_to_preset(form)
    assert "kP cannot be negative" in str(err.value) and "mass must be greater" in str(err.value)


def test_dropout_toggle_off_means_no_dropout(presets):
    form = preset_to_form(presets["elevator"])
    form["flt.dropout_on"] = False
    assert form_to_preset(form).faults.dropout_start is None
