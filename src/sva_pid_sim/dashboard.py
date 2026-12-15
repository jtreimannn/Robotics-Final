"""MorTorq SVA-PID tuning dashboard.

Run it with:   uv run streamlit run src/sva_pid_sim/dashboard.py

Streamlit re-runs this whole file top to bottom every time a widget changes. The
order below matters:
  1. load presets and handle uploads (these may overwrite widget values)
  2. draw the input widgets in the sidebar
  3. turn the widget values into a Preset and run the simulation
  4. draw the results
Widget values live in st.session_state under keys like "gain.kP" (see form.py).
"""

from __future__ import annotations

import streamlit as st

from sva_pid_sim.charts import current_chart, response_chart, voltage_chart
from sva_pid_sim.config import ConfigError, builtin_presets, parse_preset, preset_to_toml
from sva_pid_sim.export import phoenix6_java, wpilib_java
from sva_pid_sim.form import (
    FRICTION_UNIT,
    GAIN_NAMES,
    GAIN_STEPS,
    GAIN_UNITS,
    MECH_FIELDS,
    form_to_preset,
    preset_to_form,
)
from sva_pid_sim.metrics import compute_metrics
from sva_pid_sim.motors import MOTORS
from sva_pid_sim.sim import SimulationError, run_simulation
from sva_pid_sim.units import DISPLAY

LOOPS = {0.02: "roboRIO PIDController (20 ms)", 0.001: "TalonFX onboard (1 ms)"}

st.set_page_config(page_title="MorTorq SVA-PID Tuner", page_icon="⚙️", layout="wide")
ss = st.session_state


# ---------------------------------------------------------------- 1. presets & uploads
@st.cache_resource
def _presets():
    return builtin_presets()


PRESETS = _presets()


def load_into_form(preset) -> None:
    """Copy a preset into the widgets. Safe to call only before widgets are drawn
    (or from a callback, which Streamlit runs before the next redraw)."""
    if ss.get("kind") != preset.mechanism.kind:
        ss.pop("baseline", None)  # a baseline in other units would be meaningless
    ss.update(preset_to_form(preset))


def on_preset_change() -> None:
    load_into_form(PRESETS[ss["preset.choice"]])


def fill_physics_feedforward() -> None:
    """Replace kS/kV/kA/kG with the values that exactly invert the physics model."""
    try:
        preset = form_to_preset(ss)
    except ConfigError as exc:
        ss["ff_error"] = str(exc)
        return
    ff = preset.mechanism.ideal_feedforward()
    for name in ("kS", "kV", "kA", "kG"):
        ss[f"gain.{name}"] = round(getattr(ff, name), 5)


def pin_baseline(result, metrics, label) -> None:
    ss["baseline"] = {"result": result, "metrics": metrics, "label": label}


if "kind" not in ss:
    ss["preset.choice"] = "elevator"
    load_into_form(PRESETS["elevator"])

# Streamlit deletes the stored value of any widget that isn't drawn during a run
# (kG and the motion-profile limits are hidden for flywheels), which crashed the
# next run with a KeyError. Re-saving every form value at the top of each run keeps
# them alive; this is the workaround Streamlit's docs recommend.
FORM_KEYS = set().union(*(preset_to_form(p).keys() for p in PRESETS.values()))
for key in FORM_KEYS:
    if key in ss:
        ss[key] = ss[key]

with st.sidebar:
    st.header("Setup")
    st.selectbox("Start from preset", list(PRESETS), key="preset.choice",
                 format_func=lambda key: PRESETS[key].name, on_change=on_preset_change)
    upload = st.file_uploader("…or load a saved preset (.toml)", type=["toml"])
    if upload is not None and ss.get("last_upload") != upload.file_id:
        ss["last_upload"] = upload.file_id
        try:
            load_into_form(parse_preset(upload.getvalue().decode("utf-8", errors="replace")))
            st.success(f"Loaded {upload.name}")
        except ConfigError as exc:
            st.error(f"Couldn't load {upload.name}: {exc}")

kind = ss["kind"]
units = DISPLAY[kind]

# ---------------------------------------------------------------- 2. input widgets
with st.sidebar:
    st.text_input("Preset name", key="preset.name")

    with st.expander("Mechanism", expanded=False):
        st.selectbox("Motor", list(MOTORS), key="motor.model")
        st.number_input("Motors", step=1, key="motor.count")
        st.number_input("Gearing (motor turns per output turn)", step=0.5, key="mech.gearing")
        for fld in MECH_FIELDS[kind]:
            st.number_input(f"{fld.label} ({fld.unit})", step=fld.step, format="%.4f", key=f"mech.{fld.name}")
        st.number_input(f"Friction ({FRICTION_UNIT[kind]})", step=0.5, format="%.3f", key="mech.friction",
                        help="Coulomb friction at the output. kS is the voltage that overcomes it.")
        st.toggle("Stator current limit", key="motor.limit_on")
        st.number_input("Current limit (A per motor)", step=5.0, key="motor.limit",
                        disabled=not ss["motor.limit_on"])

    st.subheader("Gains")
    st.button("Fill kS/kV/kA/kG from physics", key="fill_ff", on_click=fill_physics_feedforward, width="stretch",
              help="Sets feedforward to what the physics model says it should be. Tune PID after.")
    if "ff_error" in ss:
        st.error(ss.pop("ff_error"))
    steps, gain_units = GAIN_STEPS[kind], GAIN_UNITS[kind]
    cols = st.columns(2)
    for i, name in enumerate(GAIN_NAMES):
        if kind == "flywheel" and name == "kG":
            continue
        cols[i % 2].number_input(f"{name} ({gain_units[name]})", step=steps[name], format="%.4f",
                                 key=f"gain.{name}")

    st.subheader("Move")
    if kind == "flywheel":
        st.number_input(f"Start speed ({units.unit})", step=100.0, key="scn.start")
        st.number_input(f"Target speed ({units.unit})", step=100.0, key="scn.goal")
    else:
        st.number_input(f"Start ({units.unit})", step=0.1 if kind == "elevator" else 5.0, key="scn.start")
        st.number_input(f"Goal ({units.unit})", step=0.1 if kind == "elevator" else 5.0, key="scn.goal")
        st.number_input(f"Max velocity ({units.rate_unit})", step=0.1 if kind == "elevator" else 10.0,
                        key="scn.max_velocity")
        st.number_input(f"Max acceleration ({units.accel_unit})", step=0.5 if kind == "elevator" else 25.0,
                        key="scn.max_acceleration")
    st.number_input(f"At-setpoint tolerance (± {units.error_unit})", step=0.5 if kind != "flywheel" else 10.0,
                    format="%.2f", key="scn.tolerance")
    st.number_input("Run length (s)", step=0.5, key="scn.duration")
    st.selectbox("Control loop", list(LOOPS), format_func=LOOPS.get, key="scn.control_period")

    st.subheader("Competition problems")
    st.number_input("Battery voltage (V)", step=0.25, key="flt.supply_voltage",
              help="A tired battery late in a match sags to 10-11 V under load.")
    st.number_input(f"Sensor noise (std dev, {units.error_unit})",
                    step=0.1 if kind != "flywheel" else 5.0, format="%.2f", key="flt.sensor_noise")
    st.toggle("Sensor dropout", key="flt.dropout_on",
              help="The encoder stops reporting (e.g. a loose CAN wire).")
    dropout_off = not ss["flt.dropout_on"]
    c1, c2 = st.columns(2)
    c1.number_input("Starts at (s)", step=0.1, key="flt.dropout_start", disabled=dropout_off)
    c2.number_input("Lasts (s)", step=0.05, key="flt.dropout_duration", disabled=dropout_off)
    st.number_input("Trust last correction for (s)", step=0.05, key="flt.dropout_timeout",
                    disabled=dropout_off,
                    help="After this long without a reading, the controller drops to feedforward only.")
    st.number_input("Noise seed", step=1, key="flt.seed", help="Same seed = same noise = repeatable run.")

# ---------------------------------------------------------------- 3. simulate
st.title("MorTorq SVA-PID Tuner")
st.caption("Tune feedforward + PID for an elevator, arm or flywheel before you get robot time. "
           "Everything runs on this laptop, with no internet needed.")

with st.expander("How to tune with this"):
    st.markdown(
        "1. Pick the preset closest to your mechanism and set its real mass, gearing and motor.\n"
        "2. Press **Fill kS/kV/kA/kG from physics**. With good feedforward the *Actual* line "
        "should already hug the *Reference* line.\n"
        "3. Raise **kP** until the remaining error is gone, add a little **kD** if it overshoots. "
        "Use **kI** only for leftover error that friction causes.\n"
        "4. **Pin as baseline**, change one thing, and compare.\n"
        "5. Turn on the competition problems (tired battery, noise, dropout) and make sure it "
        "still behaves before you trust the gains.\n"
        "6. Copy the code from the **Export** tab into the robot project."
    )

try:
    preset = form_to_preset(ss)
    result = run_simulation(preset.mechanism, preset.gains, preset.scenario, preset.faults)
except (ConfigError, SimulationError) as exc:
    st.error(f"Fix these inputs to run the simulation: {exc}", icon="🛑")
    st.stop()

metrics = compute_metrics(result)
baseline = ss.get("baseline")
base_metrics = baseline["metrics"] if baseline else None
k = units.scale  # SI -> display units for positions/speeds
ke = units.error_scale  # SI -> display units for small errors
eu = units.error_unit

# ---------------------------------------------------------------- 4. results
tol_text = f"± {preset.scenario.tolerance * ke:.3g} {eu}"
if result.diverged:
    st.error("The simulation ran away. Check the warnings below.", icon="🛑")
elif metrics.settled:
    st.success(f"At setpoint after {metrics.settling_time:.2f} s (within {tol_text}).", icon="✅")
else:
    final_err = abs(result.actual[-1] - result.goal) * ke
    st.error(f"Did not settle within {tol_text} by {preset.scenario.duration:g} s. "
             f"Final error: {final_err:.3g} {eu}.", icon="❌")
for warning in result.warnings:
    st.warning(warning, icon="⚠️")


def _delta(now, before, fmt):
    """Change vs the pinned baseline, or None (no arrow) if there's no baseline or no change."""
    if before is None or now is None:
        return None
    text = fmt.format(now - before)
    if float(text.split()[0].replace("%", "")) == 0:  # "+0.00 s" is not a change
        return None
    return text


bm = base_metrics
tiles = st.columns(5 if kind == "flywheel" else 6)
tiles[0].metric(
    "Settling time",
    f"{metrics.settling_time:.2f} s" if metrics.settling_time is not None else "never",
    _delta(metrics.settling_time, bm.settling_time if bm else None, "{:+.2f} s"),
    delta_color="inverse", border=True)
tiles[1].metric(
    "Overshoot", f"{metrics.overshoot_pct:.1f} %",
    _delta(metrics.overshoot_pct, bm.overshoot_pct if bm else None, "{:+.1f} %"),
    delta_color="inverse", border=True,
    help=f"{metrics.overshoot * ke:.3g} {eu} past the goal")
tiles[2].metric(
    "Final error", f"{metrics.steady_state_error * ke:.2g} {eu}",
    _delta(metrics.steady_state_error * ke, bm.steady_state_error * ke if bm else None, "{:+.2g} " + eu),
    delta_color="inverse", border=True,
    help="Steady-state error: average distance from the goal over the last 10% of the run.")
tiles[3].metric(
    "Peak current", f"{metrics.peak_current:.0f} A",
    _delta(metrics.peak_current, bm.peak_current if bm else None, "{:+.0f} A"),
    delta_color="inverse", border=True,
    help="Per motor. Sustained current above your breaker rating (often 40 A) will trip it.")
tiles[4].metric(
    "Saturated", f"{metrics.saturated_fraction * 100:.0f} %",
    _delta(metrics.saturated_fraction * 100, bm.saturated_fraction * 100 if bm else None, "{:+.0f} %"),
    delta_color="inverse", border=True,
    help="Share of loop cycles asking for more volts than the battery has. "
         "High = profile too aggressive or gains too high.")
if kind != "flywheel":
    tiles[5].metric(
        "Tracking error", f"{metrics.max_tracking_error * ke:.2g} {eu}",
        _delta(metrics.max_tracking_error * ke, bm.max_tracking_error * ke if bm else None, "{:+.2g} " + eu),
        delta_color="inverse", border=True,
        help="Worst gap between Actual and the motion profile during the move.")

b1, b2, _ = st.columns([1, 1, 4])
b1.button("📌 Pin as baseline", key="pin", on_click=pin_baseline, args=(result, metrics, preset.name), width="stretch")
if baseline:
    b2.button("Clear baseline", key="clear_baseline", on_click=lambda: ss.pop("baseline", None), width="stretch")
    st.caption(f"Deltas compare against the pinned baseline: {baseline['label']}.")

tab_resp, tab_volts, tab_amps, tab_data, tab_export = st.tabs(
    ["Response", "Voltage", "Current", "Data", "Export"])

with tab_resp:
    st.altair_chart(response_chart(result, units, baseline["result"] if baseline else None,
                                   show_measured=preset.faults.sensor_noise > 0), width="stretch")
    st.caption("Gray band = at-setpoint tolerance. Shaded span = sensor out. "
               "Dashed = where the motion profile wanted the mechanism to be.")
with tab_volts:
    st.altair_chart(voltage_chart(result), width="stretch")
    st.caption("If Feedback is doing most of the work, the feedforward gains are off.")
with tab_amps:
    st.altair_chart(current_chart(result, preset.mechanism.current_limit), width="stretch")

with tab_data:
    frame = result.to_frame()
    for col in ("reference", "actual", "measured"):
        frame[col] = frame[col] * k
    frame = frame.rename(columns={"reference": f"reference ({units.unit})",
                                  "actual": f"actual ({units.unit})",
                                  "measured": f"measured ({units.unit})",
                                  "current": "current (A/motor)"})
    st.dataframe(frame, hide_index=True, height=360)
    st.download_button("Download CSV", frame.to_csv(index=False), file_name="sva_pid_run.csv",
                       mime="text/csv")

with tab_export:
    st.download_button("Download preset (.toml)", preset_to_toml(preset),
                       file_name=f"{kind}_tuned.toml", mime="application/toml",
                       help="Load it back here later, or run it with: uv run sva-sim FILE --check")
    st.markdown("**WPILib (roboRIO)**: gains in SI units, as tuned here")
    st.code(wpilib_java(preset), language="java")
    st.markdown("**Phoenix 6 (TalonFX onboard)**: same gains converted to mechanism rotations")
    st.code(phoenix6_java(preset), language="java")
