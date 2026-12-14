"""Altair charts for the dashboard. Pure functions: SimResult in, chart out.

Kept separate from dashboard.py so the charts can be built (and tested) without
running Streamlit. Altair ships with Streamlit, so it adds no extra dependency,
and Streamlit bundles the chart library, so charts render with no internet.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from .controller import ControlMode
from .sim import SimResult
from .units import DisplayUnits

# Colors follow the entity, never its position in a list (validated palette slots).
COLORS = {
    "Actual": "#257de0",       # slot 1 blue
    "Baseline": "#f47230",     # slot 2 orange
    "Measured": "#00b894",     # slot 3 aqua
    "Reference": "#666666",    # neutral: the plan, not a result
    "Total": "#257de0",
    "Feedforward": "#f47230",
    "Feedback": "#00b894",
    "Current": "#257de0",
}
_NEUTRAL = "#999999"


def _sensor_out_windows(result: SimResult) -> pd.DataFrame:
    """Contiguous time spans where the controller had no sensor reading."""
    spans, start = [], None
    period = result.t[1] - result.t[0] if len(result.t) > 1 else 0.02
    for t, mode in zip(result.t, result.mode, strict=True):
        out = mode is not ControlMode.NORMAL
        if out and start is None:
            start = t
        elif not out and start is not None:
            spans.append((start, t))
            start = None
    if start is not None:
        spans.append((start, result.t[-1] + period))
    return pd.DataFrame(spans, columns=["start", "end"])


def _color(order: list[str], legend: alt.Legend | None) -> alt.Color:
    return alt.Color("series:N", title=None, sort=order, legend=legend,
                     scale=alt.Scale(domain=order, range=[COLORS[s] for s in order]))


def _hover_layers(wide: pd.DataFrame, long: pd.DataFrame, y_title: str, tooltip: list,
                  order: list[str]) -> list:
    """Crosshair + tooltip that snaps to the nearest time sample."""
    hover = alt.selection_point(fields=["t"], nearest=True, on="pointermove",
                                empty=False, clear="pointerout")
    catcher = alt.Chart(wide).mark_rule(opacity=0, strokeWidth=12).encode(
        x="t:Q", tooltip=tooltip).add_params(hover)
    rule = alt.Chart(wide).mark_rule(color=_NEUTRAL, strokeWidth=1).encode(x="t:Q").transform_filter(hover)
    dots = alt.Chart(long).mark_point(filled=True, size=64, stroke="white", strokeWidth=2).encode(
        x="t:Q", y=alt.Y("value:Q", title=y_title), color=_color(order, None)).transform_filter(hover)
    return [catcher, rule, dots]


def _lines(long: pd.DataFrame, y_title: str, order: list[str], zero: bool) -> alt.Chart:
    return alt.Chart(long).mark_line(strokeWidth=2).encode(
        x=alt.X("t:Q", title="Time (s)"),
        y=alt.Y("value:Q", title=y_title, scale=alt.Scale(zero=zero)),
        color=_color(order, alt.Legend(orient="top", direction="horizontal")),
        strokeDash=alt.StrokeDash("series:N", sort=order, legend=None,
                                  scale=alt.Scale(domain=order,
                                                  range=[[6, 4] if s == "Reference" else [1, 0] for s in order])),
    )


def response_chart(result: SimResult, units: DisplayUnits, baseline: SimResult | None = None,
                   show_measured: bool = False) -> alt.LayerChart:
    k = units.scale
    wide = pd.DataFrame({"t": result.t, "Reference": result.reference * k, "Actual": result.actual * k})
    order = ["Reference", "Actual"]
    if show_measured:
        wide["Measured"] = result.measured * k
        order.append("Measured")
    if baseline is not None and len(baseline.t) == len(result.t):
        wide["Baseline"] = baseline.actual * k
        order.append("Baseline")
    long = wide.melt("t", var_name="series", value_name="value").dropna()

    y_title = f"{units.quantity} ({units.unit})"
    goal, tol = result.goal * k, result.tolerance * k
    band = alt.Chart(pd.DataFrame({"lo": [goal - tol], "hi": [goal + tol]})).mark_rect(
        color=_NEUTRAL, opacity=0.18).encode(y="lo:Q", y2="hi:Q")

    layers = [band]
    windows = _sensor_out_windows(result)
    if not windows.empty:
        layers.append(alt.Chart(windows).mark_rect(color=COLORS["Baseline"], opacity=0.12).encode(
            x="start:Q", x2="end:Q"))
        layers.append(alt.Chart(windows.head(1)).mark_text(
            align="left", baseline="top", dx=4, dy=4, fontSize=11, color="#666666").encode(
            x="start:Q", y=alt.value(0), text=alt.value("sensor out")))

    tooltip = [alt.Tooltip("t:Q", title="t (s)", format=".3f")] + [
        alt.Tooltip(f"{s}:Q", format=".4~f") for s in order]
    layers.append(_lines(long, y_title, order, zero=False))
    layers += _hover_layers(wide, long, y_title, tooltip, order)
    return alt.layer(*layers).properties(height=320)


def voltage_chart(result: SimResult) -> alt.LayerChart:
    wide = pd.DataFrame({"t": result.t, "Total": result.volts,
                         "Feedforward": result.feedforward, "Feedback": result.feedback})
    order = ["Feedforward", "Feedback", "Total"]  # Total last so it draws on top
    long = wide.melt("t", var_name="series", value_name="value")
    limits = pd.DataFrame({"v": [result.supply_voltage, -result.supply_voltage]})
    limit_rules = alt.Chart(limits).mark_rule(color=_NEUTRAL, strokeDash=[4, 4]).encode(y="v:Q")
    limit_label = alt.Chart(limits.head(1)).mark_text(
        align="left", dx=4, dy=-6, fontSize=11, color="#666666").encode(
        x=alt.value(0), y="v:Q", text=alt.value("battery limit"))
    tooltip = [alt.Tooltip("t:Q", title="t (s)", format=".3f")] + [
        alt.Tooltip(f"{s}:Q", title=f"{s} (V)", format=".3f") for s in order]
    return alt.layer(limit_rules, limit_label, _lines(long, "Volts", order, zero=True),
                     *_hover_layers(wide, long, "Volts", tooltip, order)).properties(height=280)


def current_chart(result: SimResult, current_limit: float | None) -> alt.LayerChart:
    wide = pd.DataFrame({"t": result.t, "Current": result.current})
    long = wide.melt("t", var_name="series", value_name="value")
    line = alt.Chart(long).mark_line(strokeWidth=2, color=COLORS["Current"]).encode(
        x=alt.X("t:Q", title="Time (s)"), y=alt.Y("value:Q", title="Current per motor (A)"))
    layers = [line]
    if current_limit is not None:
        lim = pd.DataFrame({"a": [current_limit, -current_limit]})
        layers.append(alt.Chart(lim).mark_rule(color=_NEUTRAL, strokeDash=[4, 4]).encode(y="a:Q"))
        layers.append(alt.Chart(lim.head(1)).mark_text(
            align="left", dx=4, dy=-6, fontSize=11, color="#666666").encode(
            x=alt.value(0), y="a:Q", text=alt.value("current limit")))
    tooltip = [alt.Tooltip("t:Q", title="t (s)", format=".3f"),
               alt.Tooltip("Current:Q", title="Current (A)", format=".1f")]
    return alt.layer(*layers, *_hover_layers(wide, long, "Current per motor (A)", tooltip,
                                             ["Current"])).properties(height=280)
