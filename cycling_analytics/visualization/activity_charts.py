from __future__ import annotations
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from analytics.terrain import TERRAIN_COLORS, classify
from visualization.theme import rgba, style

ZONE_PCT = [0.6, 0.7, 0.8, 0.9]  # simple %max-HR band edges, shown only when max HR is configured


def gradient_distribution(p, cfg, limit: int = 15):
    """Distance ridden at each gradient (1% bins), coloured by the terrain class that gradient falls into."""
    step_km = float(p["dist_m"].iloc[1] - p["dist_m"].iloc[0]) / 1000
    centers = np.arange(-limit, limit + 1)
    idx = np.clip(np.round(p["grade"].to_numpy()), -limit, limit).astype(int) + limit
    km = np.bincount(idx, minlength=len(centers)) * step_km
    colors = [TERRAIN_COLORS[t] for t in classify(centers.astype(float), cfg)]
    fig = go.Figure(go.Bar(x=centers, y=km, marker_color=colors, hovertemplate="%{x}% gradient: %{y:.1f} km<extra></extra>"))
    fig.update_layout(xaxis_title="Gradient (%)", yaxis_title="Distance (km)", bargap=0.1)
    return style(fig, "Distance by gradient (colour = terrain class)", 300, legend=False)


def ride_power_curve(mm: dict, avg_power: float | None = None):
    """This ride's best average power for each duration (and the HR during that effort)."""
    labels = {1: "1 s", 5: "5 s", 15: "15 s", 30: "30 s", 60: "1 min", 300: "5 min", 600: "10 min", 1200: "20 min", 1800: "30 min", 3600: "60 min"}
    pts = [(int(k), v[0], v[1]) for k, v in mm.items() if int(k) in labels]
    fig = go.Figure()
    if pts:
        t = [p[0] for p in pts]
        fig.add_scatter(x=t, y=[p[1] for p in pts], mode="lines+markers", name="Best power", line=dict(color="#2563eb", width=3))
        if any(p[2] for p in pts):
            fig.add_scatter(x=[p[0] for p in pts if p[2]], y=[p[2] for p in pts if p[2]], mode="markers", name="HR during effort", yaxis="y2",
                            marker=dict(color="#ef4444", symbol="diamond"))
            fig.update_layout(yaxis2=dict(title="bpm", overlaying="y", side="right", showgrid=False))
        if avg_power:
            fig.add_hline(y=avg_power, line_dash="dot", line_color="grey", annotation_text=f"ride average {avg_power:.0f} W", annotation_position="bottom right")
        fig.update_xaxes(type="log", tickvals=list(labels)[:len(labels)], ticktext=list(labels.values()))
    fig.update_layout(yaxis_title="Watts")
    return style(fig, "Power curve of this ride", 320)


def timeseries_figure(df, max_hr=None, indoor=False):
    """HR / speed / (measured power) over time with a shared x axis. Only channels the ride actually has are drawn."""
    rows = []
    if "heartrate" in df and df["heartrate"].notna().any():
        rows.append(("heartrate", "Heart rate (bpm)"))
    if "velocity_smooth" in df and df["velocity_smooth"].notna().any():
        rows.append(("velocity_smooth", "Speed (km/h)"))
    if indoor and "watts" in df and df["watts"].notna().any():
        rows.append(("watts", "Power (W, measured)"))
    if not rows:
        return go.Figure().update_layout(height=120, annotations=[dict(text="This ride has no heart-rate, speed or power channels.", showarrow=False)])
    fig = make_subplots(rows=len(rows), cols=1, shared_xaxes=True, vertical_spacing=0.07,
                        subplot_titles=[r[1] for r in rows])
    x = df["time"] / 60
    dt = float(np.nanmedian(np.diff(df["time"].to_numpy()))) if len(df) > 2 else 1.0
    win = max(1, int(round(30 / dt))) if dt > 0 else 1
    colours = {"heartrate": "#ef4444", "velocity_smooth": "#16a34a", "watts": "#2563eb"}
    for i, (col, _) in enumerate(rows, start=1):
        y = df[col] * 3.6 if col == "velocity_smooth" else df[col]
        c = colours[col]
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(width=1, color=rgba(c, 0.25)), name=f"{col} (raw)", showlegend=False, hoverinfo="skip"), row=i, col=1)
        fig.add_trace(go.Scatter(x=x, y=y.rolling(win, center=True, min_periods=1).mean(), mode="lines", line=dict(width=2, color=c), name=col, showlegend=False,
                                 hovertemplate="%{x:.1f} min · %{y:.0f}<extra>30 s average</extra>"), row=i, col=1)
        if y.notna().any():
            fig.add_hline(y=float(y.mean()), line_dash="dot", line_color="grey", row=i, col=1,
                          annotation_text=f"avg {y.mean():.0f}", annotation_position="top left")
            fig.add_hline(y=float(y.max()), line_dash="dot", line_color="#c44", row=i, col=1,
                          annotation_text=f"max {y.max():.0f}", annotation_position="top right")
    if max_hr:
        for pct in ZONE_PCT:
            fig.add_hline(y=max_hr * pct, line_width=0.6, line_color="#aaa", row=1, col=1)
    fig.update_xaxes(title_text="Time (min)", row=len(rows), col=1)
    style(fig, None, 250 * len(rows), legend=False)
    fig.update_layout(margin=dict(l=10, r=10, t=30, b=10))
    return fig
