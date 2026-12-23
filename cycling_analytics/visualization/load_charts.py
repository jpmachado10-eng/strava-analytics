from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from visualization.theme import AXIS, BAD, GOOD, KIND_COLOR, rgba, style

BLUE = "#2563eb"
STATUS_COLOR = {"As planned": "#16a34a", "Replaced": "#f59e0b", "Unplanned": "#64748b", "Missed": "#ef4444"}


def weekly_plan_actual(w: pd.DataFrame, metric: str = "load", label: str = "Training load (TSS)"):
    """Actual (indoor / outdoor) against planned per week; the line is how much of the planned load was done once the week is over."""
    planned, unit = ("planned_load", "load") if metric == "load" else ("planned_hours", "hours")
    fig = go.Figure()
    fig.add_bar(x=w["week"], y=w[planned], name="Planned", marker=dict(color="rgba(148,163,184,0.15)", line=dict(color="#94a3b8", width=1.5)), offsetgroup="plan")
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
    """Top panel: daily load (bars), fitness (CTL, filled) and fatigue (ATL). Bottom panel: form (TSB) filled green when fresh and red when fatigued,
    with the band where riders usually feel race-ready. Dashed lines project the plan."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.07)
    fig.add_bar(x=fit["date"], y=fit["load"], name="Daily load", marker_color="rgba(148,163,184,0.40)", row=1, col=1)
    fig.add_scatter(x=fit["date"], y=fit["ctl"], name="Fitness (CTL)", mode="lines", line=dict(color=BLUE, width=3), fill="tozeroy", fillcolor=rgba(BLUE, 0.10), row=1, col=1)
    fig.add_scatter(x=fit["date"], y=fit["atl"], name="Fatigue (ATL)", mode="lines", line=dict(color="#ec4899", width=2), row=1, col=1)
    tsb = fit["tsb"].astype(float)
    fig.add_hrect(y0=5, y1=25, fillcolor=rgba(GOOD, 0.08), line_width=0, row=2, col=1, annotation_text="race-ready", annotation_position="top left",
                  annotation_font=dict(size=10, color=GOOD))
    for part, colour in ((tsb.clip(lower=0), GOOD), (tsb.clip(upper=0), BAD)):
        fig.add_scatter(x=fit["date"], y=part, mode="lines", line=dict(width=0), fill="tozeroy", fillcolor=rgba(colour, 0.35), showlegend=False, hoverinfo="skip", row=2, col=1)
    fig.add_scatter(x=fit["date"], y=tsb, name="Form (TSB)", mode="lines", line=dict(color="#334155", width=1.8), row=2, col=1)
    if proj is not None and not proj.empty:
        for col, colr, name, row in (("ctl", BLUE, "Fitness if the plan is followed", 1), ("atl", "#ec4899", "Fatigue if the plan is followed", 1), ("tsb", "#64748b", "Form if the plan is followed", 2)):
            fig.add_scatter(x=proj["date"], y=proj[col], name=name, mode="lines", line=dict(color=colr, width=2, dash="dash"), opacity=0.8, row=row, col=1)
        fig.add_vrect(x0=proj["date"].iloc[0].isoformat(), x1=proj["date"].iloc[-1].isoformat(), fillcolor="rgba(245,158,11,0.07)", line_width=0, row="all", col=1)
    for r in races or []:
        day = r["start_local"][:10]
        fig.add_shape(type="line", x0=day, x1=day, y0=0, y1=1, yref="paper", line=dict(color="#dc2626", width=1, dash="dot"))
        fig.add_annotation(x=day, y=1, yref="paper", text=f"🏁 {r.get('name') or 'Race'}", showarrow=False, yanchor="bottom", font=dict(size=10, color="#dc2626"))
    fig.update_yaxes(title_text="Load", row=1, col=1)
    fig.update_yaxes(title_text="Form", row=2, col=1, zeroline=True, zerolinecolor=AXIS)
    return style(fig, "Fitness, fatigue and form" + (" (dashed: projection from the plan)" if proj is not None and not proj.empty else ""), 460, unified=True)


def ramp_chart(w: pd.DataFrame):
    d = w[w["ramp"].notna()]
    fig = go.Figure(go.Bar(x=d["week"], y=d["ramp"], marker_color=["#ef4444" if v > 8 else "#16a34a" if v >= 0 else "#64748b" for v in d["ramp"]],
                           text=[f"{v:+.1f}" for v in d["ramp"]], textposition="outside"))
    fig.add_hline(y=8, line_dash="dot", line_color="#ef4444", annotation_text="+8 / week: aggressive for most riders (rule of thumb)", annotation_position="top left")
    fig.update_layout(yaxis_title="CTL change in the week")
    return style(fig, "Fitness ramp rate (CTL change per week)", 320, legend=False)


def monotony_strain(w: pd.DataFrame):
    """Strain as an area, monotony as a line in its own panel with the 'little variation' zone (above 2) shaded."""
    d = w[w["monotony"].notna()]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.5, 0.5], vertical_spacing=0.1)
    fig.add_scatter(x=d["week"], y=d["strain"], name="Strain (load × monotony)", mode="lines+markers", line=dict(color="#ec4899", width=2.5),
                    fill="tozeroy", fillcolor=rgba("#ec4899", 0.12), marker=dict(size=6), row=1, col=1)
    fig.add_hrect(y0=2, y1=max(2.5, float(d["monotony"].max()) * 1.1 if len(d) else 2.5), fillcolor=rgba(BAD, 0.08), line_width=0, row=2, col=1,
                  annotation_text="little variation", annotation_position="top left", annotation_font=dict(size=10, color=BAD))
    fig.add_scatter(x=d["week"], y=d["monotony"], name="Monotony (mean / SD of daily load)", mode="lines+markers", line=dict(color="#7c3aed", width=2.5),
                    marker=dict(size=7, color=["#ef4444" if m > 2 else "#7c3aed" for m in d["monotony"]]), row=2, col=1)
    fig.update_yaxes(title_text="Strain", rangemode="tozero", row=1, col=1)
    fig.update_yaxes(title_text="Monotony", rangemode="tozero", row=2, col=1)
    return style(fig, "Monotony and strain (above 2: little variation between hard and easy days)", 380, unified=True)


def zone_distribution(z: pd.DataFrame):
    """Share of weekly time in low / moderate / high intensity as a 100% stacked area (bars when there are too few weeks to draw an area)."""
    fig = go.Figure()
    series = (("low", "Low (Z1–Z2)", "#3b82f6"), ("moderate", "Moderate (Z3)", "#22c55e"), ("high", "High (Z4+)", "#ef4444"))
    for col, name, colour in series:
        if len(z) >= 3:
            fig.add_scatter(x=z["week"], y=z[col], name=name, mode="lines", stackgroup="one", groupnorm="percent", line=dict(color=colour, width=1.5),
                            fillcolor=rgba(colour, 0.55))
        else:
            fig.add_bar(x=z["week"], y=z[col], name=name, marker_color=colour)
    fig.update_layout(barmode="stack", yaxis_title="% of time", yaxis_range=[0, 100])
    return style(fig, "Intensity distribution per week (indoor rides with power)", 320, unified=True)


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
