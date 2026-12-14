"""Drive the real dashboard headlessly with Streamlit's AppTest."""
import socket
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "src" / "sva_pid_sim" / "dashboard.py")


@pytest.fixture
def app():
    return AppTest.from_file(APP, default_timeout=60).run()


def no_errors(at):
    return not at.exception


def test_loads_with_the_elevator_preset(app):
    assert no_errors(app)
    assert app.success[0].value.startswith("At setpoint after")
    assert [m.label for m in app.metric][:2] == ["Settling time", "Overshoot"]


@pytest.mark.parametrize("name", ["arm", "flywheel"])
def test_switching_presets(app, name):
    app.selectbox(key="preset.choice").set_value(name).run()
    assert no_errors(app) and app.success


def test_flywheel_survives_a_second_interaction(app):
    """Regression: hidden widgets (kG for flywheels) lost their values -> KeyError."""
    app.selectbox(key="preset.choice").set_value("flywheel").run()
    app.button(key="fill_ff").click().run()
    app.number_input(key="gain.kP").set_value(0.2).run()
    assert no_errors(app) and app.success


def test_physics_button_fills_feedforward(app):
    app.number_input(key="gain.kV").set_value(0.0).run()
    app.button(key="fill_ff").click().run()
    assert app.number_input(key="gain.kV").value == pytest.approx(8.87857, abs=1e-4)


def test_bad_input_shows_a_message_instead_of_crashing(app):
    app.number_input(key="gain.kP").set_value(-1.0).run()
    assert no_errors(app)
    assert "kP cannot be negative" in app.error[0].value


def test_sensor_dropout_warns_about_safe_mode(app):
    app.toggle(key="flt.dropout_on").set_value(True).run()
    assert no_errors(app)
    assert any("safe mode" in w.value for w in app.warning)


def test_pinning_a_baseline_shows_deltas(app):
    app.button(key="pin").click().run()
    assert not any(m.delta for m in app.metric)  # nothing changed yet, so no arrows
    app.number_input(key="gain.kP").set_value(5.0).run()
    final_error = next(m for m in app.metric if m.label == "Final error")
    assert final_error.delta.startswith("+")  # weaker kP -> bigger final error
    assert no_errors(app)


def test_runs_with_no_network(monkeypatch):
    """Venue wifi is unreliable, so the app must never need the internet.

    Only connections that leave this computer are blocked. On Windows, Python's event
    loop connects to 127.0.0.1 (this same laptop) to talk to itself, so blocking every
    connection broke this test there (see TESTING.md, bug 4).
    """
    local_hosts = {"127.0.0.1", "::1", "localhost"}
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address, *args, **kwargs):
        # Tuple addresses are (host, port); anything else (a Unix socket path) is local.
        if isinstance(address, tuple) and address[0] not in local_hosts:
            raise OSError(f"network disabled for this test (tried to reach {address[0]})")
        return real_connect(self, address, *args, **kwargs)

    def getaddrinfo(host, *args, **kwargs):
        if host is not None and host not in local_hosts:
            raise OSError(f"network disabled for this test (tried to look up {host})")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)

    # Prove the block really works before trusting the result.
    with pytest.raises(OSError, match="network disabled"):
        socket.create_connection(("example.com", 443), timeout=1)

    at = AppTest.from_file(APP, default_timeout=60).run()
    assert no_errors(at) and at.success
