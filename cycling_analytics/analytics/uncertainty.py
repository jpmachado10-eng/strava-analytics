"""Prediction intervals from out-of-sample indoor residuals (walk-forward validation)."""
from __future__ import annotations
import numpy as np


def residual_interval(oof, kind: str, dur_s: float, level: float = 0.8, min_n: int = 40):
    """Returns (lo_offset, hi_offset, n, scope) to add to a prediction, or None if there is too little data.
    Uses residuals from windows of similar duration when there are enough, otherwise all durations.
    These are INDOOR intervals: they do not include the extra uncertainty of transferring to outdoor riding."""
    if oof is None or oof.empty or f"pred_{kind}" not in oof:
        return None
    res = (oof["power"] - oof[f"pred_{kind}"]).to_numpy()
    similar = ((oof["dur_s"] >= dur_s / 1.5) & (oof["dur_s"] <= dur_s * 1.5)).to_numpy()
    for mask, scope in ((similar, "similar durations"), (np.ones(len(res), bool), "all durations")):
        r = res[mask & np.isfinite(res)]
        if len(r) >= min_n:
            a = (1 - level) / 2
            return float(np.quantile(r, a)), float(np.quantile(r, 1 - a)), int(len(r)), scope
    return None


def coverage_curve(oof, kind: str, levels=(0.5, 0.6, 0.7, 0.8, 0.9), min_n: int = 40):
    """Empirical coverage of residual intervals, strictly walk-forward: the interval for ride j is built only from the
    residuals of rides before j. Returns [(nominal, empirical, n_windows)]; empty if there are too few rides."""
    if oof is None or oof.empty or f"pred_{kind}" not in oof:
        return []
    d = oof.assign(res=oof["power"] - oof[f"pred_{kind}"]).sort_values("date")
    order = list(dict.fromkeys(d["uid"]))
    out = []
    for lv in levels:
        hit = tot = 0
        for j in range(1, len(order)):
            past = d[d["uid"].isin(order[:j])]["res"].to_numpy()
            if len(past) < min_n:
                continue
            a = (1 - lv) / 2
            lo, hi = np.quantile(past, a), np.quantile(past, 1 - a)
            cur = d[d["uid"] == order[j]]["res"].to_numpy()
            hit += int(((cur >= lo) & (cur <= hi)).sum())
            tot += len(cur)
        if tot:
            out.append((lv, hit / tot, tot))
    return out
