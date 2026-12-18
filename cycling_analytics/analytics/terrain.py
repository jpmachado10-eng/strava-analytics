"""Distance-gridded elevation profile, smoothed gradient and terrain classification."""
from __future__ import annotations
import numpy as np
import pandas as pd
from config import Settings

TERRAINS = ["Ascending", "False flat", "Flat", "Descending"]
TERRAIN_COLORS = {"Ascending": "#d62728", "Descending": "#1f77b4", "False flat": "#ff7f0e", "Flat": "#2ca02c"}
MAX_ABS_GRADE = 40.0


def classify(grade, cfg: Settings):
    return np.select([grade > cfg.asc_thr, grade < cfg.desc_thr, grade >= cfg.false_flat_min],
                     ["Ascending", "Descending", "False flat"], "Flat")


def merge_short_sections(terrain: np.ndarray, step_m: float, min_len_m: float) -> np.ndarray:
    """Merge runs shorter than min_len_m into the longer neighbouring run, so the profile shows real sections
    instead of colour flicker where the gradient hovers around a threshold."""
    t = np.asarray(terrain).astype(object).copy()
    while True:
        edges = np.flatnonzero(t[1:] != t[:-1]) + 1
        starts, ends = np.r_[0, edges], np.r_[edges, len(t)]
        if len(starts) <= 1:
            return t.astype(str)
        lens = (ends - starts) * step_m
        j = int(np.argmin(lens))
        if lens[j] >= min_len_m:
            return t.astype(str)
        left = lens[j - 1] if j > 0 else -1
        right = lens[j + 1] if j < len(lens) - 1 else -1
        t[starts[j]:ends[j]] = t[starts[j - 1]] if left >= right else t[starts[j + 1]]


def runs_of(labels) -> list[tuple[str, int, int]]:
    """Contiguous runs of equal labels as (label, first_idx, last_idx)."""
    t = np.asarray(labels)
    edges = np.flatnonzero(t[1:] != t[:-1]) + 1
    starts, ends = np.r_[0, edges], np.r_[edges, len(t)]
    return [(str(t[a]), int(a), int(b - 1)) for a, b in zip(starts, ends)]


def sections(profile: pd.DataFrame) -> list[tuple[str, int, int]]:
    """Contiguous terrain sections as (terrain, first_idx, last_idx)."""
    t = profile["terrain"].to_numpy()
    edges = np.flatnonzero(t[1:] != t[:-1]) + 1
    starts, ends = np.r_[0, edges], np.r_[edges, len(t)]
    return [(str(t[a]), int(a), int(b - 1)) for a, b in zip(starts, ends)]


def terrain_sections(p: pd.DataFrame) -> list[dict]:
    """One row per contiguous terrain section: where it is, how long and steep, and how the rider did on it."""
    step = float(p["dist_m"].iloc[1] - p["dist_m"].iloc[0])
    out = []
    for terrain, i0, i1 in sections(p):
        j = min(i1 + 1, len(p) - 1)               # include the boundary so consecutive sections tile the ride
        length = (j - i0) * step
        delta = float(p["alt_s"].iloc[j] - p["alt_s"].iloc[i0])
        dur = None
        if "time_s" in p and np.isfinite(p["time_s"].iloc[j]) and np.isfinite(p["time_s"].iloc[i0]):
            dur = float(p["time_s"].iloc[j] - p["time_s"].iloc[i0])
        hr = p["hr"].iloc[i0:j + 1] if "hr" in p else None
        out.append({"id": len(out) + 1, "terrain": terrain, "start_km": float(p["dist_m"].iloc[i0]) / 1000, "end_km": float(p["dist_m"].iloc[j]) / 1000,
                    "length_km": length / 1000, "elev_delta_m": delta, "avg_grade": delta / length * 100 if length else 0.0,
                    "duration_s": dur, "avg_speed_kmh": length / dur * 3.6 if dur else None,
                    "avg_hr": float(hr.mean()) if hr is not None and hr.notna().any() else None})
    return out


def _interp(xg, x, y):
    ok = np.isfinite(y)
    return np.interp(xg, x[ok], y[ok], left=np.nan, right=np.nan) if ok.sum() > 1 else np.full(len(xg), np.nan)


def prepare_profile(streams: pd.DataFrame, cfg: Settings, step_m: float = 10.0) -> pd.DataFrame | None:
    """Returns a profile on a regular distance grid, or None if distance/elevation are unusable."""
    if not {"distance", "altitude"} <= set(streams.columns):
        return None
    d = streams[streams["distance"].notna() & streams["altitude"].notna()].copy()
    if d.empty:
        return None
    d = d[np.r_[True, np.diff(d["distance"].to_numpy()) > 0]]
    if len(d) < 20 or d["distance"].iloc[-1] - d["distance"].iloc[0] < 500:
        return None
    x = d["distance"].to_numpy(float)
    grid = np.arange(x[0], x[-1], step_m)
    alt = pd.Series(np.interp(grid, x, d["altitude"].to_numpy(float)))
    alt = alt.rolling(5, center=True, min_periods=1).median()                      # spike removal
    n = max(1, int(round(cfg.elev_smooth_m / step_m)))
    alt_s = alt.rolling(n, center=True, min_periods=1).mean().to_numpy()           # smoothing
    w = max(1, int(round(cfg.grad_window_m / step_m / 2)))
    i = np.arange(len(grid))
    i0, i1 = np.clip(i - w, 0, None), np.clip(i + w, None, len(grid) - 1)
    grade = np.clip((alt_s[i1] - alt_s[i0]) / (np.maximum(i1 - i0, 1) * step_m) * 100, -MAX_ABS_GRADE, MAX_ABS_GRADE)
    raw = classify(grade, cfg)
    out = pd.DataFrame({"dist_m": grid, "alt_s": alt_s, "grade": grade,
                        "terrain": merge_short_sections(raw, step_m, cfg.terrain_min_section_m), "terrain_raw": raw})
    for col, name in [("time", "time_s"), ("heartrate", "hr"), ("watts", "watts"), ("cadence", "cadence")]:
        if col in d:
            out[name] = _interp(grid, x, d[col].to_numpy(float))
    if "velocity_smooth" in d:
        out["speed_kmh"] = _interp(grid, x, d["velocity_smooth"].to_numpy(float)) * 3.6
    return out
