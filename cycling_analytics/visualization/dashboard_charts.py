from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from visualization.theme import AXIS, BAD, GOOD, INK, KIND_COLOR, WARN, lollipop_errors, rgba, style, trend_line


def weekly_volume(w: pd.DataFrame, metric: str = "hours", label: str = "Hours"):
    """Stacked weekly bars by indoor / outdoor (a composition, so bars suit it) with the 4-week rolling average as a line."""
    fig = go.Figure()
    for k in ("Indoor", "Outdoor"):
        d = w[w["kind"] == k]
        if not d.empty:
            fig.add_bar(x=d["week"], y=d[metric], name=k, marker_color=KIND_COLOR[k])
    tot = w.groupby("week")[metric].sum().sort_index()
    if len(tot) >= 4:
        fig.add_scatter(x=tot.index, y=tot.rolling(4, min_periods=2).mean(), name="4-week average", mode="lines", line=dict(color=INK, width=2.5, dash="dot"))
    fig.update_layout(barmode="stack", yaxis_title=label, xaxis_title=None)
    return style(fig, f"Weekly {label.lower()}", unified=True)


def weekly_climbing(w: pd.DataFrame):
    d = w[w["kind"] == "Outdoor"]
    fig = go.Figure(go.Bar(x=d["week"], y=d["elev"], name="Elevation gain (m)", marker_color=rgba("#16a34a", 0.85)))
    fig.add_trace(go.Scatter(x=d["week"], y=d["km"], name="Distance (km)", yaxis="y2", mode="lines+markers", line=dict(color=INK, width=2), marker=dict(size=6)))
    fig.update_layout(yaxis=dict(title="Elevation (m)"), yaxis2=dict(title="km", overlaying="y", side="right", showgrid=False, rangemode="tozero"))
    return style(fig, "Outdoor weekly climbing and distance", unified=True)


def fitness(fc: pd.DataFrame):
    from visualization.load_charts import fitness_form
    return fitness_form(fc)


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
    """Each ride as a dot, with a smoothed line per kind: the direction shows without joining unrelated rides."""
    fig = go.Figure()
    for k in ("Indoor", "Outdoor"):
        d = a[(a["kind"] == k) & a[col].notna()].sort_values("start")
        if not d.empty:
            fig.add_scatter(x=d["start"], y=d[col], mode="markers", name=k, marker=dict(color=rgba(KIND_COLOR[k], 0.55), size=8, line=dict(width=1, color="white")),
                            text=d["name"], hovertemplate="%{text}<br>%{x|%d %b %Y} · %{y:.1f}<extra>" + k + "</extra>")
            if len(d) >= 4:
                fig.add_trace(trend_line(d["start"], d[col], KIND_COLOR[k], f"{k} trend", showlegend=False))
    fig.update_layout(yaxis_title=label)
    return style(fig, title)


# ---- indoor nerd charts ------------------------------------------------------------------------------------------
def power_trend(r: pd.DataFrame):
    """Average and normalized power per ride (the shaded gap is how uneven the ride was) over a heart-rate panel."""
    d = r.sort_values("date")
    has_hr = d["avg_hr"].notna().any()
    fig = make_subplots(rows=2 if has_hr else 1, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32] if has_hr else [1], vertical_spacing=0.08)
    fig.add_scatter(x=d["date"], y=d["avg_power"], name="Average power", mode="lines+markers", line=dict(color="#93c5fd", width=2), marker=dict(size=6), row=1, col=1)
    fig.add_scatter(x=d["date"], y=d["np"], name="Normalized power", mode="lines+markers", line=dict(color="#1d4ed8", width=2.5), marker=dict(size=7),
                    fill="tonexty", fillcolor=rgba("#2563eb", 0.12), row=1, col=1)
    fig.update_yaxes(title_text="Watts", row=1, col=1)
    if has_hr:
        h = d[d["avg_hr"].notna()]
        fig.add_scatter(x=h["date"], y=h["avg_hr"], name="Average HR", mode="lines+markers", line=dict(color="#ef4444", width=2), marker=dict(size=6), row=2, col=1)
        fig.update_yaxes(title_text="bpm", range=[max(0, float(h["avg_hr"].min()) - 15), float(h["avg_hr"].max()) + 10], row=2, col=1)
    return style(fig, "Indoor power and heart rate per ride", 360 if has_hr else 320, unified=True)


def efficiency(r: pd.DataFrame):
    """Efficiency factor per ride with its trend; decoupling below it as stems, green while under the 5% rule of thumb."""
    d = r.sort_values("date")
    e = d[d["ef"].notna()]
    c = d[d["decoupling"].notna()]
    fig = make_subplots(rows=2 if not c.empty else 1, cols=1, shared_xaxes=True, row_heights=[0.62, 0.38] if not c.empty else [1], vertical_spacing=0.09)
    fig.add_scatter(x=e["date"], y=e["ef"], name="Efficiency factor (NP/HR)", mode="markers", marker=dict(color=rgba("#7c3aed", 0.6), size=9, line=dict(width=1, color="white")), row=1, col=1)
    if len(e) >= 4:
        fig.add_trace(trend_line(e["date"], e["ef"], "#7c3aed", "EF trend", showlegend=False), row=1, col=1)
    fig.update_yaxes(title_text="W per bpm", row=1, col=1)
    if not c.empty:
        fig.add_hrect(y0=-5, y1=5, fillcolor=rgba(GOOD, 0.08), line_width=0, row=2, col=1, annotation_text="well coupled (< 5%)", annotation_position="top left",
                      annotation_font=dict(size=10, color=GOOD))
        fig.add_scatter(x=c["date"], y=c["decoupling"], name="Pw:HR decoupling (%)", mode="markers", error_y=lollipop_errors(c["decoupling"]),
                        marker=dict(size=9, color=[GOOD if abs(v) < 5 else WARN if abs(v) < 8 else BAD for v in c["decoupling"]], line=dict(width=1, color="white")), row=2, col=1)
        fig.update_yaxes(title_text="Decoupling %", zeroline=True, zerolinecolor=AXIS, row=2, col=1)
    return style(fig, "Aerobic efficiency and decoupling (steady rides ≥ 40 min)", 400 if not c.empty else 320, unified=True)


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
    """Best power for every duration (top) and the heart rate held during each of those efforts (bottom), on a shared log-time axis."""
    if not best:
        return style(go.Figure(), "Best efforts")
    t = list(best)
    hr = [(k, best[k]["hr"]) for k in t if best[k]["hr"]]
    fig = make_subplots(rows=2 if hr else 1, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28] if hr else [1], vertical_spacing=0.08)
    fig.add_scatter(x=t, y=[best[k]["power"] for k in t], name="Best power (measured)", mode="lines+markers", line=dict(color="#2563eb", width=3), marker=dict(size=7),
                    fill="tozeroy", fillcolor=rgba("#2563eb", 0.08),
                    text=[f"{best[k]['date']} · {best[k]['name']}" for k in t], hovertemplate="%{x:.0f} s · %{y:.0f} W<br>%{text}<extra></extra>", row=1, col=1)
    if cp:
        x = np.geomspace(180, 1200, 40)
        fig.add_scatter(x=x, y=cp["cp"] + cp["w_prime_kj"] * 1000 / x, name=f"CP model (CP {cp['cp']:.0f} W, W′ {cp['w_prime_kj']:.1f} kJ)", mode="lines",
                        line=dict(color="#f59e0b", width=2, dash="dash"), row=1, col=1)
    fig.update_yaxes(title_text="Watts", rangemode="tozero", row=1, col=1)
    if hr:
        fig.add_scatter(x=[a for a, _ in hr], y=[b for _, b in hr], name="HR during that effort", mode="lines+markers", line=dict(color="#ef4444", width=1.5), marker=dict(size=6),
                        hovertemplate="%{x:.0f} s · %{y:.0f} bpm<extra></extra>", row=2, col=1)
        fig.update_yaxes(title_text="bpm", row=2, col=1)
    ticks = [5, 15, 60, 300, 1200, 3600]
    fig.update_xaxes(type="log", tickvals=ticks, ticktext=["5 s", "15 s", "1 min", "5 min", "20 min", "60 min"], tickangle=0)
    return style(fig, "Best power and heart rate by duration (indoor)", 400 if hr else 340)


def if_tss(r: pd.DataFrame):
    """Intensity against stress. Dotted curves are rides of equal length (TSS = hours × IF² × 100), so a point's position reads as 'how hard for how long'."""
    d = r[r["tss"].notna()] if "tss" in r else r.iloc[0:0]
    fig = go.Figure()
    if not d.empty:
        x = np.linspace(max(0.3, float(d["if"].min()) - 0.05), float(d["if"].max()) + 0.05, 40)
        for h in (1, 2, 3, 4):
            if (h * x ** 2 * 100).min() < d["tss"].max() * 1.3:
                fig.add_scatter(x=x, y=h * x ** 2 * 100, mode="lines", line=dict(color=AXIS, width=1, dash="dot"), hoverinfo="skip", showlegend=False)
                fig.add_annotation(x=x[-1], y=h * x[-1] ** 2 * 100, text=f"{h} h", showarrow=False, xanchor="left", font=dict(size=10, color="#94a3b8"))
    fig.add_trace(go.Scatter(x=d["if"], y=d["tss"], mode="markers", text=d["date"].dt.strftime("%d %b"),
                             marker=dict(size=np.clip(d["duration_s"] / 240, 10, 40), color=d["if"], colorscale="Blues", cmin=0.4, showscale=False, opacity=0.85, line=dict(width=1, color="white")),
                             hovertemplate="%{text}<br>IF %{x:.2f} · TSS %{y:.0f}<extra></extra>"))
    fig.update_layout(xaxis_title="Intensity factor (NP / FTP)", yaxis_title="TSS")
    return style(fig, "Ride stress: intensity vs TSS (bubble = duration, dotted = equal length)", 340, legend=False)


# ---- outdoor nerd charts -----------------------------------------------------------------------------------------
def terrain_mix(rows: pd.DataFrame):
    from analytics.terrain import TERRAINS, TERRAIN_COLORS
    fig = go.Figure()
    d = rows.sort_values("date")
    for t in TERRAINS:
        fig.add_bar(x=d["date"].dt.strftime("%d %b"), y=[x.get(t, 0) for x in d["terrain_km"]], name=t, marker_color=TERRAIN_COLORS[t])
    fig.update_layout(barmode="stack", yaxis_title="km", xaxis_type="category")
    return style(fig, "Distance by terrain per outdoor ride", 320, unified=True)


def vam_trend(rows: pd.DataFrame):
    d = rows[rows["vam"].notna()].sort_values("date")
    fig = go.Figure(go.Scatter(x=d["date"], y=d["vam"], mode="markers", marker=dict(color=rgba("#16a34a", 0.6), size=9, line=dict(width=1, color="white")),
                               text=d["name"], hovertemplate="%{text}<br>VAM %{y:.0f} m/h<extra></extra>"))
    if len(d) >= 4:
        fig.add_trace(trend_line(d["date"], d["vam"], "#16a34a", "Trend"))
    fig.update_layout(yaxis_title="VAM (m/h)")
    return style(fig, "Climbing speed (VAM) per outdoor ride", 300, legend=False)


def hr_by_terrain(rows: pd.DataFrame):
    from analytics.terrain import TERRAINS, TERRAIN_COLORS
    fig = go.Figure()
    d = rows.sort_values("date")
    for t in TERRAINS:
        y = [x.get(t) for x in d["terrain_hr"]]
        fig.add_scatter(x=d["date"], y=y, name=t, mode="markers", legendgroup=t, marker=dict(color=rgba(TERRAIN_COLORS[t], 0.55), size=8, line=dict(width=1, color="white")))
        ok = pd.Series(y, dtype=float).notna().to_numpy()
        if ok.sum() >= 4:
            fig.add_trace(trend_line(d["date"].to_numpy()[ok], np.asarray(y, float)[ok], TERRAIN_COLORS[t], t, legendgroup=t, showlegend=False))
    fig.update_layout(yaxis_title="Average HR (bpm)")
    return style(fig, "Average heart rate by terrain", 320)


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
