"""Segments an indoor ride into sections of similar intensity (the indoor counterpart of the terrain profile)."""
from __future__ import annotations
import numpy as np
import pandas as pd
from analytics.ride_metrics import POWER_ZONES, normalized_power, zone_index
from analytics.terrain import merge_short_sections, runs_of

PLOT_STEP_S = 5
EFFORT_MIN_ZONE, EFFORT_MIN_S = 3, 180          # Z4+ for at least 3 min counts as a hard effort


def segment_indoor(s: pd.DataFrame, ftp: float, min_len_s: int = 90, smooth_s: int = 30):
    """Returns (profile, sections). profile: 5 s grid with smoothed power/HR/cadence and a zone label per sample."""
    pw = s["pw"].fillna(0.0)                           # dropouts are treated as coasting for segmentation only
    sm = pw.rolling(smooth_s, center=True, min_periods=1).mean()
    labels = np.array([f"Z{i + 1}" for i in zone_index(sm.to_numpy(), ftp, POWER_ZONES)])
    labels = merge_short_sections(labels, 1.0, min_len_s)
    secs = []
    for z, a, b in runs_of(labels):
        seg = s.iloc[a:b + 1]
        dur = b - a + 1
        p, h = seg["pw"].to_numpy(), seg["hr"].to_numpy()
        half = dur // 2
        drift = (np.nanmean(h[half:]) - np.nanmean(h[:half])) if dur >= 120 and np.isfinite(h).sum() > 20 else None
        npw = normalized_power(p) if dur >= 60 else None
        ahr = float(np.nanmean(h)) if np.isfinite(h).any() else None
        avg = float(np.nanmean(p)) if np.isfinite(p).any() else None
        zi = int(z[1:]) - 1
        secs.append({"section": len(secs) + 1, "zone": z, "zone_name": POWER_ZONES[zi][0], "start_s": a, "end_s": b, "duration_s": dur,
                     "avg_power": avg, "np": npw, "pct_ftp": (avg / ftp * 100) if avg else None, "avg_hr": ahr,
                     "hr_drift": float(drift) if drift is not None else None,
                     "avg_cadence": float(np.nanmean(seg["cad"][seg["cad"] > 0])) if (seg["cad"] > 0).any() else None,
                     "ef": (npw / ahr) if npw and ahr else None, "kj": float(np.nansum(p) / 1000),
                     "effort": bool(zi >= EFFORT_MIN_ZONE and dur >= EFFORT_MIN_S)})
    grid = np.arange(0, len(s), PLOT_STEP_S)
    prof = pd.DataFrame({"t_s": grid, "power": sm.to_numpy()[grid], "hr": s["hr"].rolling(15, center=True, min_periods=1).mean().to_numpy()[grid],
                         "cad": s["cad"].to_numpy()[grid], "zone": labels[grid]})
    return prof, pd.DataFrame(secs)
