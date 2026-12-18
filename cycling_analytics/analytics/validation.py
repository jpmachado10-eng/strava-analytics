"""Chronological (walk-forward, activity-level) validation. Adjacent samples are never split between train and test."""
from __future__ import annotations
import numpy as np
import pandas as pd


def walk_forward_cv(windows: pd.DataFrame, kinds: list[str], fit_fn, min_train: int = 3, min_train_windows: int = 30):
    """Train on all earlier activities, test on the next one. fit_fn(kind, train_df) -> object with .predict(df)."""
    acts = windows.groupby("uid")["date"].first().sort_values()
    order = list(acts.index)
    rows = []
    for i in range(min_train, len(order)):
        tr, te = windows[windows["uid"].isin(order[:i])], windows[windows["uid"] == order[i]]
        if len(tr) < min_train_windows or te.empty:
            continue
        out = te[["uid", "date", "dur_s", "hr", "power"]].copy()
        out["in_range"] = te["hr"].between(tr["hr"].min(), tr["hr"].max())
        out["naive"] = float(tr["power"].mean())
        out["train_activities"] = i
        for k in kinds:
            out[f"pred_{k}"] = fit_fn(k, tr).predict(te)
        rows.append(out)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def _m(y, p):
    e = p - y
    return {"n": int(len(y)), "MAE": float(np.mean(np.abs(e))), "RMSE": float(np.sqrt(np.mean(e ** 2))), "bias": float(np.mean(e))}


def metrics_table(oof: pd.DataFrame, kinds: list[str]) -> pd.DataFrame:
    rows = []
    for name, col in [("naive mean power", "naive")] + [(k, f"pred_{k}") for k in kinds]:
        m = _m(oof["power"].to_numpy(), oof[col].to_numpy())
        ir = oof[oof["in_range"]]
        m["RMSE (HR within training range)"] = _m(ir["power"].to_numpy(), ir[col].to_numpy())["RMSE"] if len(ir) else np.nan
        rows.append({"model": name, **m})
    return pd.DataFrame(rows)


def error_by_group(oof: pd.DataFrame, kind: str) -> dict[str, pd.DataFrame]:
    d = oof.assign(err=oof[f"pred_{kind}"] - oof["power"])
    out = {}
    try:
        d["intensity"] = pd.qcut(d["power"], 3, labels=["low power", "mid power", "high power"], duplicates="drop")
    except ValueError:
        d["intensity"] = "all"
    d["duration"] = pd.cut(d["dur_s"], [0, 180, 480, 900, 1e9], labels=["≤3 min", "3–8 min", "8–15 min", ">15 min"])
    for g in ("intensity", "duration"):
        t = d.groupby(g, observed=True)["err"].agg(n="count", MAE=lambda x: x.abs().mean(),
                                                   RMSE=lambda x: float(np.sqrt((x ** 2).mean())), bias="mean")
        out[g] = t.reset_index()
    return out
