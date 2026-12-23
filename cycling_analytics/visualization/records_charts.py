from __future__ import annotations
import numpy as np
import plotly.graph_objects as go
from analytics.records import duration_label
from visualization.theme import BAD, GOOD, INK, WARN, lollipop_errors, rgba, style

TICKS = [5, 15, 30, 60, 120, 300, 600, 1200, 1800, 3600]
PALETTE = ["#2563eb", "#16a34a", "#9333ea", "#0891b2", "#db2777", "#ea580c", "#65a31d"]


def _y(best: dict, d: int, mode: str, weight, ref: dict | None):
    p = best[d]["power"]
    return p / weight if mode == "wkg" else (p / ref[1200]["power"] * 100 if mode == "pct20" and ref and 1200 in ref else p)


def power_curves(curves: dict[str, dict], mode: str = "w", weight: float | None = None, cp: dict | None = None, all_time: str = "All time"):
    """Power-duration curves, one line per period. mode: 'w' watts, 'wkg' watts per kg, 'pct20' percent of each curve's own 20-minute power.
    The all-time curve is drawn gold, the other periods in colour."""
    fig = go.Figure()
    unit = {"w": "Watts", "wkg": "W/kg", "pct20": "% of 20-min power"}[mode]
    colours = iter(PALETTE)
    for label, best in curves.items():
        ds = [d for d in sorted(best) if mode != "wkg" or weight]
        if mode == "pct20" and 1200 not in best:
            continue
        if not ds:
            continue
        gold = label == all_time
        fig.add_scatter(x=ds, y=[_y(best, d, mode, weight, best) for d in ds], name=label, mode="lines+markers",
                        line=dict(color="#f59e0b" if gold else next(colours), width=4 if gold else 2, dash="solid"), marker=dict(size=6),
                        text=[f"{best[d]['date']} · {best[d]['name']}" for d in ds],
                        hovertemplate="%{x:.0f} s · %{y:.2f}<br>%{text}<extra>" + label + "</extra>")
    if cp and mode == "w":
        x = np.geomspace(180, 3600, 40)
        fig.add_scatter(x=x, y=cp["cp"] + cp["w_prime_kj"] * 1000 / x, name=f"CP model (CP {cp['cp']:.0f} W, W′ {cp['w_prime_kj']:.1f} kJ)", line=dict(color="#94a3b8", dash="dash"))
    fig.update_xaxes(type="log", tickvals=TICKS, ticktext=[duration_label(t) for t in TICKS])
    fig.update_layout(yaxis_title=unit)
    return style(fig, "Power curve: best average power for every duration", 420)


def comparison_bars(rows: list[dict], title: str, ref_label: str):
    """Current period as a percentage of a reference (previous period or the all-time best), per duration, as a lollipop: the stem runs from the 100% line
    to the value, so the distance from the reference reads directly. Green at or above the reference, amber within 5%, red below."""
    rows = [r for r in rows if r["pct"] is not None]
    pct = [r["pct"] for r in rows]
    fig = go.Figure()
    fig.add_hrect(y0=95, y1=100, fillcolor=rgba(WARN, 0.10), line_width=0)
    fig.add_hline(y=100, line_color="#94a3b8", line_width=1.5, annotation_text=ref_label, annotation_position="top left", annotation_font=dict(size=10, color="#64748b"))
    fig.add_trace(go.Scatter(x=[duration_label(r["duration"]) for r in rows], y=pct, mode="markers+text", error_y=lollipop_errors(pct, 100),
                             marker=dict(size=13, color=[GOOD if p >= 100 else WARN if p >= 95 else BAD for p in pct], line=dict(width=2, color="white")),
                             text=[f"{p:.0f}%" for p in pct], textposition=["top center" if p >= 100 else "bottom center" for p in pct], textfont=dict(size=11, color=INK),
                             hovertemplate="%{x}: %{y:.1f}% of " + ref_label + "<extra></extra>"))
    lo, hi = (min(pct + [95]), max(pct + [105])) if pct else (90, 110)
    if not pct:
        fig.add_annotation(text="No effort at the same durations in both periods", showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper", font=dict(size=13, color="#94a3b8"))
    fig.update_layout(yaxis_title=f"% of {ref_label}", yaxis_range=[lo - 6, hi + 6], xaxis_type="category")
    return style(fig, title, 320, legend=False)


def progression_chart(series: dict[int, list[dict]]):
    """Best power per ride at a few key durations over time; the line is the running all-time record."""
    fig = go.Figure()
    colours = iter(PALETTE)
    for d, pts in series.items():
        if not pts:
            continue
        c = next(colours)
        fig.add_scatter(x=[p["date"] for p in pts], y=[p["power"] for p in pts], mode="markers", name=f"{duration_label(d)} (ride best)", marker=dict(color=c, size=7, opacity=0.6),
                        text=[p["name"] for p in pts], hovertemplate="%{text}<br>%{x} · %{y:.0f} W<extra>" + duration_label(d) + "</extra>")
        fig.add_scatter(x=[p["date"] for p in pts], y=[p["record"] for p in pts], mode="lines", name=f"{duration_label(d)} record", line=dict(color=c, shape="hv", width=2))
    fig.update_layout(yaxis_title="Watts")
    return style(fig, "Progression: best power per ride and running record", 400)


def rolling_chart(series: dict[int, list[dict]], window_days: int):
    fig = go.Figure()
    colours = iter(PALETTE)
    for d, pts in series.items():
        if pts:
            fig.add_scatter(x=[p["date"] for p in pts], y=[p["power"] for p in pts], mode="lines+markers", name=duration_label(d), line=dict(color=next(colours), width=2, shape="hv"))
    fig.update_layout(yaxis_title="Watts")
    return style(fig, f"Form: best power over the trailing {window_days} days", 340)
