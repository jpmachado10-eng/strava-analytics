"""Detect meaningful climbs from the smoothed gradient. Thresholds are configurable heuristics."""
from __future__ import annotations
import numpy as np
import pandas as pd
from config import Settings


def _runs(mask):
    runs, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1]:
                j += 1
            runs.append([i, j])
            i = j + 1
        else:
            i += 1
    return runs


def detect_climbs(p: pd.DataFrame, cfg: Settings) -> list[dict]:
    if p is None or len(p) < 3:
        return []
    step = float(p["dist_m"].iloc[1] - p["dist_m"].iloc[0])
    alt, g = p["alt_s"].to_numpy(), p["grade"].to_numpy()
    merged: list[list[int]] = []
    for r in _runs(g >= cfg.climb_min_grad):
        if merged and (r[0] - merged[-1][1]) * step <= cfg.climb_merge_gap_m:
            s, e = merged[-1][0], r[1]
            if (alt[e] - alt[s]) / ((e - s) * step) * 100 >= cfg.climb_min_grad:  # still a climb overall
                merged[-1][1] = r[1]
                continue
        merged.append(list(r))
    out = []
    for s, e in merged:
        length, gain = (e - s) * step, alt[e] - alt[s]
        if length < cfg.climb_min_len_m or gain < cfg.climb_min_gain_m or gain / length * 100 < cfg.climb_min_grad:
            continue
        sl = slice(s, e + 1)
        dur = None
        if "time_s" in p and np.isfinite(p["time_s"].iloc[e]) and np.isfinite(p["time_s"].iloc[s]):
            dur = float(p["time_s"].iloc[e] - p["time_s"].iloc[s])
        hr = p["hr"].to_numpy()[sl] if "hr" in p else np.array([np.nan])
        out.append({
            "climb_id": len(out) + 1, "start_km": p["dist_m"].iloc[s] / 1000, "end_km": p["dist_m"].iloc[e] / 1000,
            "start_idx": s, "end_idx": e, "length_m": length, "gain_m": float(gain),
            "avg_grade": float(gain / length * 100), "max_grade": float(np.nanmax(g[sl])),
            "duration_s": dur, "avg_speed_kmh": (length / dur * 3.6) if dur else None,
            "avg_hr": float(np.nanmean(hr)) if np.isfinite(hr).any() else None,
            "max_hr": float(np.nanmax(hr)) if np.isfinite(hr).any() else None,
            # filled in by the Phase 3 power model; never a measured value
            "est_power_w": None, "est_w_per_kg": None, "power_interval": None,
        })
    return out


def climb_splits(p: pd.DataFrame, c: dict, split_m: float = 1000.0, min_tail_m: float = 100.0, pw=None) -> list[dict]:
    """A climb cut into consecutive `split_m` pieces (the last one may be shorter; a tail under `min_tail_m` is merged into the piece before it),
    each with its elevation, average gradient and how the rider did. `pw` is the 1 Hz power series (index = elapsed second) when power was measured."""
    d, alt = p["dist_m"].to_numpy(), p["alt_s"].to_numpy()
    d0, d1 = float(d[c["start_idx"]]), float(d[c["end_idx"]])
    edges = list(np.arange(d0, d1, split_m)) + [d1]
    if len(edges) > 2 and edges[-1] - edges[-2] < min_tail_m:
        del edges[-2]
    t = p["time_s"].to_numpy() if "time_s" in p else None
    tok = t is not None and np.isfinite(t).sum() > 1
    hr = p["hr"].to_numpy() if "hr" in p else None
    out = []
    for k, (a, b) in enumerate(zip(edges[:-1], edges[1:]), start=1):
        e0, e1 = float(np.interp(a, d, alt)), float(np.interp(b, d, alt))
        length = b - a
        row = {"km": k, "start_km": (a - d0) / 1000, "end_km": (b - d0) / 1000, "length_m": length, "start_elev": e0, "end_elev": e1, "gain_m": e1 - e0,
               "avg_grade": (e1 - e0) / length * 100 if length else 0.0, "duration_s": None, "speed_kmh": None, "vam": None, "avg_hr": None, "avg_power": None}
        sel = (d >= a) & (d <= b)
        if hr is not None and np.isfinite(hr[sel]).any():
            row["avg_hr"] = float(np.nanmean(hr[sel]))
        if tok:
            ok = np.isfinite(t)
            t0, t1 = float(np.interp(a, d[ok], t[ok])), float(np.interp(b, d[ok], t[ok]))
            if t1 > t0:
                row["duration_s"], row["speed_kmh"] = t1 - t0, length / (t1 - t0) * 3.6
                row["vam"] = (e1 - e0) / (t1 - t0) * 3600
                if pw is not None:
                    seg = np.asarray(pw)[int(round(t0)):int(round(t1)) + 1]
                    row["avg_power"] = float(np.nanmean(seg)) if np.isfinite(seg).any() else None
        out.append(row)
    return out
