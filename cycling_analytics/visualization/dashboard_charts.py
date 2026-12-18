from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from visualization.theme import KIND_COLOR, style


def weekly_volume(w: pd.DataFrame, metric: str = "hours", label: str = "Hours"):
    fig = go.Figure()
    for k in ("Indoor", "Outdoor"):
        d = w[w["kind"] == k]
        if not d.empty:
            fig.add_bar(x=d["week"], y=d[metric], name=k, marker_color=KIND_COLOR[k])
    fig.update_layout(barmode="stack", yaxis_title=label, xaxis_title=None)
    return style(fig, f"Weekly {label.lower()}")


def weekly_climbing(w: pd.DataFrame):
    d = w[w["kind"] == "Outdoor"]
    fig = go.Figure(go.Bar(x=d["week"], y=d["elev"], name="Elevation gain (m)", marker_color="#16a34a"))
    fig.add_trace(go.Scatter(x=d["week"], y=d["km"], name="Distance (km)", yaxis="y2", mode="lines+markers", line=dict(color="#334155")))
    fig.update_layout(yaxis=dict(title="Elevation (m)"), yaxis2=dict(title="km", overlaying="y", side="right", showgrid=False))
    return style(fig, "Outdoor weekly climbing and distance")


def fitness(fc: pd.DataFrame):
    fig = go.Figure()
    fig.add_bar(x=fc["date"], y=fc["load"], name="Daily load", marker_color="rgba(148,163,184,0.45)")
    fig.add_scatter(x=fc["date"], y=fc["ctl"], name="Fitness (CTL, 42 d)", line=dict(color="#2563eb", width=3))
    fig.add_scatter(x=fc["date"], y=fc["atl"], name="Fatigue (ATL, 7 d)", line=dict(color="#ec4899", width=2))
    fig.add_scatter(x=fc["date"], y=fc["tsb"], name="Form (TSB)", line=dict(color="#16a34a", width=2, dash="dot"))
    return style(fig, "Fitness and fatigue (from training load)", 340)


def calendar(z, txt, weeks):
    fig = go.Figure(go.Heatmap(z=z, text=txt, hoverinfo="text", x=[f"{w:%d %b}" for w in weeks], y=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                               colorscale=[[0, "#dcfce7"], [0.5, "#22c55e"], [1, "#14532d"]], xgap=3, ygap=3, showscale=False))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(nticks=10)
    return style(fig, "Training calendar (hours per day)", 230, legend=False)


def mix_donut(a: pd.DataFrame):
    g = a.groupby("kind")["hours"].sum()
    fig = go.Figure(go.Pie(labels=g.index, values=g.values, hole=0.62, marker_colors=[KIND_COLOR[k] for k in g.index], textinfo="label+percent"))
    return style(fig, "Time split", 260, legend=False)


def duration_hist(a: pd.DataFrame):
    fig = go.Figure()
    for k in ("Indoor", "Outdoor"):
        d = a[a["kind"] == k]
        if not d.empty:
            fig.add_histogram(x=d["hours"], name=k, marker_color=KIND_COLOR[k], xbins=dict(size=0.5), opacity=0.85)
    fig.update_layout(barmode="stack", xaxis_title="Ride duration (h)", yaxis_title="Rides")
    return style(fig, "Ride length distribution", 280)


def dist_vs_elev(a: pd.DataFrame):
    d = a[a["kind"] == "Outdoor"]
    fig = go.Figure(go.Scatter(x=d["km"], y=d["elev"], mode="markers", text=d["name"], customdata=d["start"].dt.strftime("%d %b"),
                               marker=dict(size=np.clip(d["hours"] * 7, 8, 40), color=d["avg_hr"], colorscale="YlOrRd", showscale=True,
                                           colorbar=dict(title="Avg HR"), line=dict(width=1, color="white")),
                               hovertemplate="%{text}<br>%{customdata}<br>%{x:.0f} km · %{y:.0f} m<extra></extra>"))
    fig.update_layout(xaxis_title="Distance (km)", yaxis_title="Elevation gain (m)")
    return style(fig, "Outdoor rides: distance vs climbing (bubble = duration)", 340, legend=False)


def trend(a: pd.DataFrame, col: str, label: str, title: str):
    fig = go.Figure()
    for k in ("Indoor", "Outdoor"):
        d = a[(a["kind"] == k) & a[col].notna()]
        if not d.empty:
            fig.add_scatter(x=d["start"], y=d[col], mode="markers+lines", name=k, line=dict(color=KIND_COLOR[k], width=1.5), marker=dict(size=7))
    fig.update_layout(yaxis_title=label)
    return style(fig, title)


# ---- indoor nerd charts ------------------------------------------------------------------------------------------
def power_trend(r: pd.DataFrame):
    d = r.sort_values("date")
    fig = go.Figure()
    fig.add_bar(x=d["date"], y=d["avg_power"], name="Average power", marker_color="#93c5fd")
    fig.add_scatter(x=d["date"], y=d["np"], name="Normalized power", mode="markers+lines", line=dict(color="#1d4ed8"))
    if d["avg_hr"].notna().any():
        fig.add_scatter(x=d["date"], y=d["avg_hr"], name="Average HR", yaxis="y2", mode="markers", marker=dict(color="#ef4444", symbol="diamond"))
        fig.update_layout(yaxis2=dict(title="bpm", overlaying="y", side="right", showgrid=False))
    fig.update_layout(yaxis_title="Watts")
    return style(fig, "Indoor power and heart rate per ride", 340)


def efficiency(r: pd.DataFrame):
    d = r.sort_values("date")
    fig = go.Figure()
    e = d[d["ef"].notna()]
    fig.add_scatter(x=e["date"], y=e["ef"], name="Efficiency factor (NP/HR)", mode="markers+lines", line=dict(color="#7c3aed"))
    c = d[d["decoupling"].notna()]
    if not c.empty:
        fig.add_bar(x=c["date"], y=c["decoupling"], name="Pw:HR decoupling (%)", yaxis="y2", marker_color="rgba(244,114,182,0.55)")
        fig.update_layout(yaxis2=dict(title="Decoupling %", overlaying="y", side="right", showgrid=False))
    fig.update_layout(yaxis_title="W per bpm")
    return style(fig, "Aerobic efficiency and decoupling (steady rides ≥ 40 min)", 340)


def zone_stack(r: pd.DataFrame, key: str, zones, title: str):
    d = r[r[key].notna()].sort_values("date")
    fig = go.Figure()
    if d.empty:
        return style(fig, title)
    mat = np.array(d[key].tolist(), float)
    pct = mat / mat.sum(axis=1, keepdims=True).clip(min=1) * 100
    labels = d["date"].dt.strftime("%d %b")
    for i, z in enumerate(zones):
        fig.add_bar(x=labels, y=pct[:, i], name=z[0], marker_color=z[3])
    fig.update_layout(barmode="stack", yaxis_title="% of ride", xaxis_type="category")
    return style(fig, title, 320)


def mean_max(best: dict, cp: dict | None):
    fig = go.Figure()
    if not best:
        return style(fig, "Best efforts")
    t = list(best)
    fig.add_scatter(x=t, y=[best[k]["power"] for k in t], name="Best power (measured)", mode="lines+markers", line=dict(color="#2563eb", width=3),
                    text=[f"{best[k]['date']} · {best[k]['name']}" for k in t], hovertemplate="%{x:.0f} s · %{y:.0f} W<br>%{text}<extra></extra>")
    hr = [(k, best[k]["hr"]) for k in t if best[k]["hr"]]
    if hr:
        fig.add_scatter(x=[a for a, _ in hr], y=[b for _, b in hr], name="HR during that effort", yaxis="y2", mode="markers", marker=dict(color="#ef4444", symbol="diamond"))
        fig.update_layout(yaxis2=dict(title="bpm", overlaying="y", side="right", showgrid=False))
    if cp:
        x = np.linspace(180, 1200, 40)
        fig.add_scatter(x=x, y=cp["cp"] + cp["w_prime_kj"] * 1000 / x, name=f"CP model (CP {cp['cp']:.0f} W, W′ {cp['w_prime_kj']:.1f} kJ)",
                        line=dict(color="#f59e0b", dash="dash"))
    ticks = [5, 15, 60, 300, 600, 1200, 3600]
    fig.update_xaxes(type="log", tickvals=ticks, ticktext=["5 s", "15 s", "1 min", "5 min", "10 min", "20 min", "60 min"])
    fig.update_layout(yaxis_title="Watts")
    return style(fig, "Best power and heart rate by duration (indoor)", 360)


def if_tss(r: pd.DataFrame):
    d = r[r["tss"].notna()] if "tss" in r else r.iloc[0:0]
    fig = go.Figure(go.Scatter(x=d["if"], y=d["tss"], mode="markers+text", text=d["date"].dt.strftime("%d %b"), textposition="top center",
                               marker=dict(size=np.clip(d["duration_s"] / 240, 8, 40), color="#2563eb", opacity=0.7)))
    fig.update_layout(xaxis_title="Intensity factor (NP / FTP)", yaxis_title="TSS")
    return style(fig, "Ride stress: intensity vs TSS (bubble = duration)", 320, legend=False)


# ---- outdoor nerd charts -----------------------------------------------------------------------------------------
def terrain_mix(rows: pd.DataFrame):
    from analytics.terrain import TERRAINS, TERRAIN_COLORS
    fig = go.Figure()
    d = rows.sort_values("date")
    for t in TERRAINS:
        fig.add_bar(x=d["date"].dt.strftime("%d %b"), y=[x.get(t, 0) for x in d["terrain_km"]], name=t, marker_color=TERRAIN_COLORS[t])
    fig.update_layout(barmode="stack", yaxis_title="km", xaxis_type="category")
    return style(fig, "Distance by terrain per outdoor ride", 320)


def vam_trend(rows: pd.DataFrame):
    d = rows[rows["vam"].notna()].sort_values("date")
    fig = go.Figure(go.Scatter(x=d["date"], y=d["vam"], mode="markers+lines", line=dict(color="#16a34a"),
                               text=d["name"], hovertemplate="%{text}<br>VAM %{y:.0f} m/h<extra></extra>"))
    fig.update_layout(yaxis_title="VAM (m/h)")
    return style(fig, "Climbing speed (VAM) per outdoor ride", 300, legend=False)


def hr_by_terrain(rows: pd.DataFrame):
    from analytics.terrain import TERRAINS, TERRAIN_COLORS
    fig = go.Figure()
    d = rows.sort_values("date")
    for t in TERRAINS:
        fig.add_scatter(x=d["date"], y=[x.get(t) for x in d["terrain_hr"]], name=t, mode="markers+lines", line=dict(color=TERRAIN_COLORS[t]))
    fig.update_layout(yaxis_title="Average HR (bpm)")
    return style(fig, "Average heart rate by terrain", 300)


# ---- single-ride charts ------------------------------------------------------------------------------------------
def indoor_profile(prof: pd.DataFrame, secs: pd.DataFrame, selected: int | None = None):
    """Smoothed power coloured by intensity zone (one polygon per section), HR on a second axis, sections numbered."""
    fig = go.Figure()
    by_zone = {z[0].split()[0]: ([], []) for z in POWER_ZONES}
    for s in secs.itertuples():
        seg = prof[(prof["t_s"] >= s.start_s) & (prof["t_s"] <= s.end_s + 5)]
        if seg.empty:
            continue
        x = (seg["t_s"] / 60).tolist()
        y = seg["power"].tolist()
        xs, ys = by_zone[s.zone]
        xs += [*x, x[-1], x[0], x[0], None]
        ys += [*y, 0, 0, y[0], None]
    for z in POWER_ZONES:
        key = z[0].split()[0]
        xs, ys = by_zone[key]
        if xs:
            fig.add_trace(go.Scatter(x=xs, y=ys, name=z[0], fill="toself", mode="lines", fillcolor=z[3], line=dict(color=z[3], width=0.5), hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=prof["t_s"] / 60, y=prof["power"], mode="lines", name="Power (30 s smoothed)", showlegend=False,
                             line=dict(color="rgba(0,0,0,0.55)", width=1), hovertemplate="%{x:.1f} min · %{y:.0f} W<extra></extra>"))
    if prof["hr"].notna().any():
        fig.add_trace(go.Scatter(x=prof["t_s"] / 60, y=prof["hr"], mode="lines", name="Heart rate (bpm)", yaxis="y2", line=dict(color="#111827", width=1.4), hoverinfo="skip"))
        fig.update_layout(yaxis2=dict(title="bpm", overlaying="y", side="right", showgrid=False))
    for s in secs.itertuples():
        if s.section == selected:
            fig.add_vrect(x0=s.start_s / 60, x1=s.end_s / 60, fillcolor="gold", opacity=0.3, line_width=2)
        elif s.effort:
            fig.add_annotation(x=(s.start_s + s.end_s) / 120, y=1.0, yref="paper", text=str(s.section), showarrow=False, font=dict(size=10, color="#555"), yanchor="bottom")
    fig.update_layout(xaxis_title="Time (min)", yaxis_title="Power (W)", hovermode="x", yaxis=dict(rangemode="tozero"))
    return style(fig, None, 400)


def zone_bars(seconds: list[float] | None, zones, title: str, unit_label: str = "min"):
    fig = go.Figure()
    if seconds:
        tot = sum(seconds) or 1
        fig.add_bar(y=[z[0] for z in zones], x=[s / 60 for s in seconds], orientation="h", marker_color=[z[3] for z in zones],
                    text=[f"{s / tot:.0%}" for s in seconds], textposition="outside")
        fig.update_yaxes(autorange="reversed")
        fig.update_layout(xaxis_title="Minutes")
    return style(fig, title, 280, legend=False)
