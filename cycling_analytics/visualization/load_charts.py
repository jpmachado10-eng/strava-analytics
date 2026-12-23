from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
from visualization.theme import KIND_COLOR, style

STATUS_COLOR = {"As planned": "#16a34a", "Replaced": "#f59e0b", "Unplanned": "#64748b", "Missed": "#ef4444"}


def weekly_plan_actual(w: pd.DataFrame, metric: str = "load", label: str = "Training load (TSS)"):
    """Actual (indoor / outdoor) against planned per week; the line is how much of the planned load was done once the week is over."""
    planned, unit = ("planned_load", "load") if metric == "load" else ("planned_hours", "hours")
    fig = go.Figure()
    fig.add_bar(x=w["week"], y=w[planned], name="Planned", marker_color="rgba(148,163,184,0.55)", offsetgroup="plan")
    if metric == "load":
        fig.add_bar(x=w["week"], y=w["indoor_load"], name="Actual indoor", marker_color=KIND_COLOR["Indoor"], offsetgroup="act")
        fig.add_bar(x=w["week"], y=w["outdoor_load"], name="Actual outdoor", marker_color=KIND_COLOR["Outdoor"], offsetgroup="act")
    else:
        fig.add_bar(x=w["week"], y=w["hours"], name="Actual", marker_color=KIND_COLOR["Indoor"], offsetgroup="act")
    done = w[w["compliance"].notna()] if metric == "load" else w.iloc[0:0]
    if not done.empty:
        fig.add_scatter(x=done["week"], y=done["compliance"], name="% of plan done", yaxis="y2", mode="lines+markers", line=dict(color="#7c3aed", width=2))
        fig.update_layout(yaxis2=dict(title="% of planned load", overlaying="y", side="right", showgrid=False, rangemode="tozero"))
    fig.update_layout(barmode="relative", yaxis_title=label, xaxis_title=None)
    return style(fig, f"Planned against actual per week ({unit})", 360)


def session_load(rows: list[dict]):
    """Load of each ride (bar, by indoor / outdoor) against the load planned for it (diamond)."""
    fig = go.Figure()
    done = [r for r in rows if r["uid"] and r["load"] is not None]
    for kind in ("Indoor", "Outdoor"):
        d = [r for r in done if r["kind"] == kind]
        if d:
            fig.add_bar(x=[r["date"] for r in d], y=[r["load"] for r in d], name=kind, marker_color=KIND_COLOR[kind], text=[r["name"] for r in d],
                        hovertemplate="%{text}<br>%{x} · load %{y:.0f}<extra></extra>")
    pl = [r for r in rows if r["planned_load"]]
    if pl:
        fig.add_scatter(x=[r["date"] for r in pl], y=[r["planned_load"] for r in pl], mode="markers", name="Planned load", marker=dict(symbol="diamond", size=10, color="#f59e0b", line=dict(width=1, color="white")),
                        text=[r["planned_name"] for r in pl], hovertemplate="Planned: %{text}<br>%{x} · load %{y:.0f}<extra></extra>")
    fig.update_layout(yaxis_title="Training load (TSS)", barmode="group")
    return style(fig, "Load per session", 340)


def fitness_form(fit: pd.DataFrame, proj: pd.DataFrame | None = None, races: list[dict] | None = None):
    fig = go.Figure()
    fig.add_bar(x=fit["date"], y=fit["load"], name="Daily load", marker_color="rgba(148,163,184,0.45)")
    fig.add_scatter(x=fit["date"], y=fit["ctl"], name="Fitness (CTL)", line=dict(color="#2563eb", width=3))
    fig.add_scatter(x=fit["date"], y=fit["atl"], name="Fatigue (ATL)", line=dict(color="#ec4899", width=2))
    fig.add_scatter(x=fit["date"], y=fit["tsb"], name="Form (TSB)", line=dict(color="#16a34a", width=2, dash="dot"))
    if proj is not None and not proj.empty:
        for col, colr, name in (("ctl", "#2563eb", "Fitness if the plan is followed"), ("atl", "#ec4899", "Fatigue if the plan is followed"), ("tsb", "#16a34a", "Form if the plan is followed")):
            fig.add_scatter(x=proj["date"], y=proj[col], name=name, line=dict(color=colr, width=2, dash="dash"), opacity=0.7)
        fig.add_vrect(x0=proj["date"].iloc[0].isoformat(), x1=proj["date"].iloc[-1].isoformat(), fillcolor="rgba(245,158,11,0.07)", line_width=0)
    for r in races or []:
        day = r["start_local"][:10]
        fig.add_shape(type="line", x0=day, x1=day, y0=0, y1=1, yref="paper", line=dict(color="#dc2626", width=1, dash="dot"))
        fig.add_annotation(x=day, y=1, yref="paper", text=f"🏁 {r.get('name') or 'Race'}", showarrow=False, yanchor="bottom", font=dict(size=10, color="#dc2626"))
    return style(fig, "Fitness, fatigue and form" + (" (dashed: projection from the plan)" if proj is not None and not proj.empty else ""), 400)


def ramp_chart(w: pd.DataFrame):
    d = w[w["ramp"].notna()]
    fig = go.Figure(go.Bar(x=d["week"], y=d["ramp"], marker_color=["#ef4444" if v > 8 else "#16a34a" if v >= 0 else "#64748b" for v in d["ramp"]],
                           text=[f"{v:+.1f}" for v in d["ramp"]], textposition="outside"))
    fig.add_hline(y=8, line_dash="dot", line_color="#ef4444", annotation_text="+8 / week: aggressive for most riders (rule of thumb)", annotation_position="top left")
    fig.update_layout(yaxis_title="CTL change in the week")
    return style(fig, "Fitness ramp rate (CTL change per week)", 320, legend=False)


def monotony_strain(w: pd.DataFrame):
    d = w[w["monotony"].notna()]
    fig = go.Figure()
    fig.add_bar(x=d["week"], y=d["strain"], name="Strain (load × monotony)", marker_color="rgba(244,114,182,0.55)")
    fig.add_scatter(x=d["week"], y=d["monotony"], name="Monotony (mean / SD of daily load)", yaxis="y2", mode="lines+markers", line=dict(color="#7c3aed", width=2))
    fig.add_hline(y=2, line_dash="dot", line_color="#ef4444", yref="y2")
    fig.update_layout(yaxis_title="Strain", yaxis2=dict(title="Monotony", overlaying="y", side="right", showgrid=False, rangemode="tozero"))
    return style(fig, "Monotony and strain (above 2: little variation between hard and easy days)", 320)


def zone_distribution(z: pd.DataFrame):
    fig = go.Figure()
    for col, name, colour in (("low", "Low (Z1–Z2)", "#3b82f6"), ("moderate", "Moderate (Z3)", "#22c55e"), ("high", "High (Z4+)", "#ef4444")):
        fig.add_bar(x=z["week"], y=z[col], name=name, marker_color=colour)
    fig.update_layout(barmode="stack", yaxis_title="% of time", yaxis_range=[0, 100])
    return style(fig, "Intensity distribution per week (indoor rides with power)", 320)


def eftp_trend(pts: list[dict], ef: pd.DataFrame | None = None):
    """Estimated FTP (95% of the best 20 minutes over the trailing 42 days), with the efficiency factor of steady indoor rides."""
    fig = go.Figure()
    if pts:
        fig.add_scatter(x=[p["date"] for p in pts], y=[p["power"] * 0.95 for p in pts], mode="lines+markers", name="Estimated FTP (95% of best 20 min, 42 days)", line=dict(color="#2563eb", width=3, shape="hv"))
    if ef is not None and not ef.empty:
        fig.add_scatter(x=ef["date"], y=ef["ef"], mode="markers", name="Efficiency factor (NP / HR)", yaxis="y2", marker=dict(color="#7c3aed", size=7, opacity=0.7))
        fig.update_layout(yaxis2=dict(title="W per bpm", overlaying="y", side="right", showgrid=False))
    fig.update_layout(yaxis_title="Watts")
    return style(fig, "Fitness markers: estimated FTP and aerobic efficiency", 340)
