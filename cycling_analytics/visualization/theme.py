from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go

KIND_COLOR = {"Indoor": "#2563eb", "Outdoor": "#16a34a", "Combined": "#f59e0b"}
INK, MUTED, GRID, AXIS = "#0f172a", "#64748b", "#eef2f7", "#cbd5e1"
GOOD, WARN, BAD = "#16a34a", "#f59e0b", "#ef4444"


def rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def style(fig: go.Figure, title: str | None = None, height: int = 320, legend: bool = True, unified: bool = False) -> go.Figure:
    """One look for every chart: light horizontal grid, no vertical grid or zero lines, rounded bars, white hover cards. `unified` shows all series at one x in a single hover card."""
    shown = sum(1 for t in fig.data if t.showlegend is not False and t.name)
    legend_pos = dict(orientation="h", y=-0.2, yanchor="top", x=0, xanchor="left") if shown > 3 else dict(orientation="h", y=1.0, yanchor="bottom", x=1, xanchor="right")
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=48 if title else 16, b=10),
                      font=dict(family="Inter, system-ui, sans-serif", size=12, color=MUTED), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", showlegend=legend,
                      legend=dict(**legend_pos, font=dict(size=11), bgcolor="rgba(0,0,0,0)"),
                      title=dict(text=title, x=0, font=dict(size=14, color=INK)) if title else None,
                      hoverlabel=dict(bgcolor="white", bordercolor=AXIS, font=dict(size=12, color=INK)),
                      hovermode="x unified" if unified else fig.layout.hovermode or "closest")
    fig.update_xaxes(showgrid=False, zeroline=False, showline=True, linecolor=AXIS, ticks="outside", tickcolor=AXIS, title_font=dict(size=11), automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, showline=False, title_font=dict(size=11), automargin=True)
    if fig.layout.bargap is None:
        fig.update_layout(bargap=0.25)
    fig.update_traces(marker_cornerradius=3, selector=dict(type="bar"))
    return fig


def smooth(y, window: int = 5) -> np.ndarray:
    """Centred rolling mean that tolerates gaps and short series (a trend line, not a fit)."""
    return pd.Series(np.asarray(y, float)).rolling(window, center=True, min_periods=max(1, window // 2)).mean().to_numpy()


def trend_line(x, y, color: str, name: str = "Trend", bandwidth_days: float | None = None, **kw) -> go.Scatter:
    """A smooth trend to lay over scattered per-ride points, so the direction is visible without joining unrelated rides. Gaussian-kernel smoother over
    time (Nadaraya-Watson), so unevenly spaced rides are weighted by how close they are in days; the default bandwidth is an eighth of the date range (at least 5 days)."""
    t = pd.to_datetime(pd.Series(np.asarray(x))).to_numpy().astype("datetime64[ns]").astype("int64") / 86.4e12
    v = np.asarray(y, float)
    ok = np.isfinite(v)
    t, v = t[ok], v[ok]
    bw = bandwidth_days or max(5.0, (t.max() - t.min()) / 8 if len(t) else 5.0)
    grid = np.linspace(t.min(), t.max(), 60) if len(t) else np.array([])
    w = np.exp(-0.5 * ((grid[:, None] - t[None, :]) / bw) ** 2)
    fit = (w @ v) / w.sum(axis=1).clip(min=1e-12) if len(t) else np.array([])
    return go.Scatter(x=(grid * 86.4e12).astype("int64").astype("datetime64[ns]"), y=fit, mode="lines", name=name, line=dict(color=color, width=3), hoverinfo="skip", **kw)


def lollipop_errors(values, base: float = 0.0) -> dict:
    """error_y that draws a stem from each marker down (or up) to `base`."""
    v = np.asarray(values, float)
    return dict(type="data", symmetric=False, array=np.clip(base - v, 0, None), arrayminus=np.clip(v - base, 0, None), width=0, thickness=2, color="rgba(100,116,139,0.45)")
