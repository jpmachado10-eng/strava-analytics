from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go


def calibration_figure(cal, est: dict, dur_s: float):
    """Indoor HR vs power for efforts of similar duration, fitted model, indoor interval, and the outdoor climb."""
    w = cal.windows[(cal.windows["dur_s"] >= dur_s / 1.5) & (cal.windows["dur_s"] <= dur_s * 1.5)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=w["hr"], y=w["power"], mode="markers", name="Indoor efforts (measured)",
                             marker=dict(size=5, opacity=0.45, color="#1f77b4"),
                             hovertemplate="%{x:.0f} bpm · %{y:.0f} W<extra>indoor, measured</extra>"))
    if len(w) > 5:
        grid = np.linspace(w["hr"].min(), w["hr"].max(), 60)
        g = pd.DataFrame({"dur_s": dur_s, "hr": grid, "prior_hr": grid, "hr_drift": 0.0,
                          "elapsed_min": float(w["elapsed_min"].median())})
        y = cal.fitted[cal.selected].predict(g)
        if est.get("lo") is not None:
            lo, hi = est["lo"] - est["est_w"], est["hi"] - est["est_w"]
            fig.add_trace(go.Scatter(x=np.r_[grid, grid[::-1]], y=np.r_[y + hi, (y + lo)[::-1]], fill="toself", mode="none",
                                     fillcolor="rgba(214,39,40,0.15)", name=f"Indoor-model {int(est['level'] * 100)}% interval"))
        fig.add_trace(go.Scatter(x=grid, y=y, mode="lines", name="Fitted model", line=dict(color="#d62728", width=2)))
    f = est["features"]
    err = None if est.get("lo") is None else dict(type="data", symmetric=False,
                                                  array=[est["hi"] - est["est_w"]], arrayminus=[est["est_w"] - est["lo"]])
    fig.add_trace(go.Scatter(x=[f["hr"]], y=[est["est_w"]], mode="markers", name="This climb (ESTIMATE)", error_y=err,
                             marker=dict(size=14, symbol="star", color="gold", line=dict(width=1, color="black"))))
    fig.update_layout(xaxis_title="Average heart rate (bpm)", yaxis_title="Average power (W)", height=380,
                      margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=-0.25))
    return fig


def climb_hr_figure(hr1hz: pd.DataFrame, t0: float, t1: float, blocks: list[dict]):
    a, b = max(int(t0) - 120, 0), min(int(t1) + 60, len(hr1hz) - 1)
    seg = hr1hz.iloc[a:b + 1]
    fig = go.Figure(go.Scatter(x=seg.index / 60, y=seg["hr"], mode="lines", name="Heart rate (bpm, measured)",
                               line=dict(color="#333", width=1.3)))
    fig.add_vrect(x0=t0 / 60, x1=t1 / 60, fillcolor="gold", opacity=0.18, line_width=0)
    if blocks:
        xs, ys = [], []
        for bl in blocks:
            half = (bl["t_mid"] - t0)
            xs += [bl["t_mid"] / 60]
            ys += [bl["est_w"]]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines+markers", name="Estimated power per ≥3-min block (model)",
                                 yaxis="y2", line=dict(color="#d62728", dash="dot", shape="hv"), marker=dict(symbol="diamond")))
        fig.update_layout(yaxis2=dict(title="Estimated power (W)", overlaying="y", side="right", showgrid=False))
    fig.update_layout(xaxis_title="Ride time (min)", yaxis_title="Heart rate (bpm)", height=320,
                      margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=-0.3))
    return fig
