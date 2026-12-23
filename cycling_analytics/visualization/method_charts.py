"""Plots that explain and audit the outdoor power methodology."""
from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from analytics.uncertainty import coverage_curve
from visualization.theme import style

KIND_NAMES = {"linear": "A · Linear", "spline": "B · Spline", "duration_aware": "C · Duration-aware"}


def lag_fig(cal):
    t = cal.lag_table.dropna()
    fig = go.Figure(go.Scatter(x=t["lag_s"], y=t["RMSE (W)"], mode="lines+markers", line=dict(color="#2563eb", width=3)))
    fig.add_vline(x=cal.lag_s, line_dash="dash", line_color="#f59e0b", annotation_text=f"selected {cal.lag_s} s")
    fig.update_layout(xaxis_title="HR lag applied (s)", yaxis_title="Validation RMSE (W)")
    return style(fig, "Heart rate lags power: choosing the lag", 280, legend=False)


def smoothing_fig(cal):
    t = cal.smoothing_table.dropna()
    best = t["RMSE (W)"].idxmin()
    fig = go.Figure(go.Scatter(x=t["smoothing_s"], y=t["RMSE (W)"], mode="lines+markers", line=dict(color="#7c3aed", width=3), marker=dict(size=8),
                               fill="tozeroy", fillcolor="rgba(124,58,237,0.07)", hovertemplate="%{x} s window: %{y:.1f} W<extra></extra>"))
    fig.add_scatter(x=[t.loc[best, "smoothing_s"]], y=[t.loc[best, "RMSE (W)"]], mode="markers+text", text=["lowest"], textposition="top center",
                    marker=dict(size=15, symbol="star", color="#f59e0b", line=dict(width=1, color="white")), hoverinfo="skip")
    fig.update_layout(xaxis_title="Averaging window (s)", yaxis_title="Validation RMSE (W)", yaxis_rangemode="tozero",
                      xaxis_range=[float(t["smoothing_s"].min()) - 10, float(t["smoothing_s"].max()) + 12])
    return style(fig, "Longer averaging cancels HR lag and noise", 280, legend=False)


def model_bars(cal):
    m = cal.metrics
    names = [KIND_NAMES.get(x, "Naive mean power") for x in m["model"]]
    fig = go.Figure()
    fig.add_bar(x=names, y=m["MAE"], name="MAE", marker_color="#93c5fd")
    fig.add_bar(x=names, y=m["RMSE"], name="RMSE", marker_color="#2563eb")
    fig.add_scatter(x=names, y=m["bias"], name="Bias", mode="markers", marker=dict(size=11, color="#ef4444", symbol="diamond"))
    fig.update_layout(barmode="group", yaxis_title="Watts")
    return style(fig, "Out-of-sample error by model (naive = predict the average)", 320)


def pred_vs_actual(cal):
    o, col = cal.oof, f"pred_{cal.selected}"
    fig = go.Figure()
    fig.add_scatter(x=o["power"], y=o[col], mode="markers", marker=dict(size=5, opacity=0.4, color=o["dur_s"] / 60, colorscale="Viridis",
                                                                       colorbar=dict(title="min")),
                    hovertemplate="measured %{x:.0f} W<br>predicted %{y:.0f} W<extra></extra>")
    lim = [float(min(o["power"].min(), o[col].min())), float(max(o["power"].max(), o[col].max()))]
    fig.add_scatter(x=lim, y=lim, mode="lines", line=dict(color="#111827", dash="dash"), name="perfect")
    fig.update_layout(xaxis_title="Measured power (W)", yaxis_title="Predicted power (W)")
    return style(fig, f"Predicted vs measured ({KIND_NAMES[cal.selected]}, walk-forward)", 340, legend=False)


def residuals(cal):
    o = cal.oof
    r = o["power"] - o[f"pred_{cal.selected}"]
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Residual distribution", "Residuals by effort duration"))
    fig.add_histogram(x=r, marker_color="#2563eb", nbinsx=40, opacity=0.85, row=1, col=1)
    fig.add_vline(x=0, line_color="#111827", line_dash="dash", row=1, col=1)
    palette = ["#93c5fd", "#60a5fa", "#2563eb", "#1e3a8a"]
    for i, (d, g) in enumerate(o.assign(r=r).groupby(pd.cut(o["dur_s"], [0, 180, 480, 900, 1e9], labels=["≤3", "3–8", "8–15", ">15 min"]), observed=True)):
        fig.add_violin(y=g["r"], name=str(d), line_color=palette[i % 4], fillcolor=palette[i % 4], opacity=0.55, box_visible=True, meanline_visible=True, points=False,
                       showlegend=False, row=1, col=2)
    fig.update_xaxes(title_text="measured − predicted (W)", row=1, col=1)
    fig.update_yaxes(title_text="W", zeroline=True, zerolinecolor="#94a3b8", row=1, col=2)
    return style(fig, None, 300, legend=False)


def coverage_fig(cal):
    c = coverage_curve(cal.oof, cal.selected)
    fig = go.Figure()
    fig.add_scatter(x=[0.45, 0.95], y=[0.45, 0.95], mode="lines", line=dict(color="#94a3b8", dash="dash"), name="ideal")
    if c:
        fig.add_scatter(x=[a for a, _, _ in c], y=[b for _, b, _ in c], mode="lines+markers", line=dict(color="#16a34a", width=3), name="empirical",
                        text=[f"{n} windows" for *_, n in c])
    fig.update_layout(xaxis_title="Nominal interval level", yaxis_title="Share of later windows inside the interval", xaxis_tickformat=".0%", yaxis_tickformat=".0%")
    return style(fig, "Are the intervals honest? (walk-forward coverage)", 300)


def hr_coverage(cal, climb_hrs: list[float] | None):
    w = cal.windows
    fig = go.Figure(go.Histogram(x=w["hr"], nbinsx=40, marker_color="#93c5fd", name="Indoor effort windows"))
    for i, h in enumerate(climb_hrs or []):
        fig.add_vline(x=h, line_color="#ef4444", line_width=1.5, opacity=0.7, annotation_text="climb" if i == 0 else None)
    fig.update_layout(xaxis_title="Average heart rate (bpm)", yaxis_title="Indoor windows")
    return style(fig, "Does indoor data cover your outdoor climbs? (red = climb average HR)", 300, legend=False)


def curves_by_duration(cal):
    fig = go.Figure()
    hr = np.linspace(w := float(cal.windows["hr"].quantile(0.02)), float(cal.windows["hr"].quantile(0.98)), 50)
    for dur, col in ((180, "#3b82f6"), (300, "#22c55e"), (600, "#f59e0b"), (1200, "#ef4444")):
        g = pd.DataFrame({"dur_s": dur, "hr": hr, "prior_hr": hr, "hr_drift": 0.0, "elapsed_min": float(cal.windows["elapsed_min"].median())})
        fig.add_scatter(x=hr, y=cal.fitted[cal.selected].predict(g), name=f"{dur // 60} min effort", line=dict(color=col, width=2))
    fig.update_layout(xaxis_title="Average heart rate (bpm)", yaxis_title="Predicted average power (W)")
    return style(fig, f"What the {KIND_NAMES[cal.selected]} model learned: HR → power by duration", 320)


def data_per_ride(cal):
    w = cal.windows.copy()
    w["day"] = pd.to_datetime(w["date"]).dt.strftime("%d %b")
    fig = go.Figure()
    for d, g in w.groupby("day", sort=False):
        fig.add_box(y=g["hr"], name=d, marker_color="#2563eb", showlegend=False)
    fig.update_layout(yaxis_title="Window average HR (bpm)", xaxis_type="category")
    return style(fig, "Heart-rate range covered by each indoor ride", 300, legend=False)


def learning_curve(cal):
    o = cal.oof.assign(err=(cal.oof[f"pred_{cal.selected}"] - cal.oof["power"]) ** 2)
    g = o.groupby("train_activities")["err"].mean().pow(0.5).reset_index()
    fig = go.Figure(go.Scatter(x=g["train_activities"], y=g["err"], mode="lines+markers", line=dict(color="#7c3aed", width=3)))
    fig.update_layout(xaxis_title="Indoor rides available for training", yaxis_title="Next-ride RMSE (W)")
    return style(fig, "Does more history help? (walk-forward learning curve)", 280, legend=False)
