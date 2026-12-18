from __future__ import annotations
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

ZONE_PCT = [0.6, 0.7, 0.8, 0.9]  # simple %max-HR band edges, shown only when max HR is configured


def timeseries_figure(df, max_hr=None, indoor=False):
    """HR / speed / (measured power) over time with a shared x axis."""
    rows = [("heartrate", "Heart rate (bpm)")]
    if "velocity_smooth" in df:
        rows.append(("velocity_smooth", "Speed (km/h)"))
    if indoor and "watts" in df and df["watts"].notna().any():
        rows.append(("watts", "Power (W, measured)"))
    fig = make_subplots(rows=len(rows), cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        subplot_titles=[r[1] for r in rows])
    x = df["time"] / 60
    for i, (col, _) in enumerate(rows, start=1):
        y = df[col] * 3.6 if col == "velocity_smooth" else df[col]
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(width=1), name=col, showlegend=False), row=i, col=1)
        if y.notna().any():
            fig.add_hline(y=float(y.mean()), line_dash="dot", line_color="grey", row=i, col=1,
                          annotation_text=f"avg {y.mean():.0f}", annotation_position="top left")
            fig.add_hline(y=float(y.max()), line_dash="dot", line_color="#c44", row=i, col=1,
                          annotation_text=f"max {y.max():.0f}", annotation_position="top right")
    if max_hr:
        for pct in ZONE_PCT:
            fig.add_hline(y=max_hr * pct, line_width=0.6, line_color="#aaa", row=1, col=1)
    fig.update_xaxes(title_text="Time (min)", row=len(rows), col=1)
    fig.update_layout(height=250 * len(rows), margin=dict(l=10, r=10, t=30, b=10))
    return fig
