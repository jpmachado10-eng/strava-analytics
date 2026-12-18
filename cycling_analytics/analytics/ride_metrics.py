"""Per-ride physiology/performance metrics for the 'cycling nerd' views. Pure functions, no UI."""
from __future__ import annotations
import numpy as np
import pandas as pd

# Coggan power zones (fractions of FTP) and simple %HRmax zones
POWER_ZONES = [("Z1 Recovery", 0.0, 0.55, "#94a3b8"), ("Z2 Endurance", 0.55, 0.75, "#3b82f6"), ("Z3 Tempo", 0.75, 0.90, "#22c55e"),
               ("Z4 Threshold", 0.90, 1.05, "#eab308"), ("Z5 VO2max", 1.05, 1.20, "#f97316"),
               ("Z6 Anaerobic", 1.20, 1.50, "#ef4444"), ("Z7 Sprint", 1.50, 99.0, "#a855f7")]
HR_ZONES = [("Z1 Recovery", 0.0, 0.60, "#94a3b8"), ("Z2 Endurance", 0.60, 0.70, "#3b82f6"), ("Z3 Tempo", 0.70, 0.80, "#22c55e"),
            ("Z4 Threshold", 0.80, 0.90, "#f97316"), ("Z5 Maximal", 0.90, 99.0, "#ef4444")]


def zone_index(values, ref: float, zones) -> np.ndarray:
    """Zone number (0-based) per sample; -1 where the value is missing."""
    v = np.asarray(values, float)
    edges = np.round(np.array([z[2] for z in zones[:-1]]) * ref, 6)   # avoid float artefacts such as 0.55*200=110.00000000000001
    out = np.searchsorted(edges, np.where(np.isfinite(v), v, 0), side="right")
    return np.where(np.isfinite(v), out, -1)


def time_in_zones(values, ref: float | None, zones, dt: float = 1.0) -> list[float] | None:
    if not ref:
        return None
    z = zone_index(values, ref, zones)
    return [float((z == i).sum() * dt) for i in range(len(zones))]


def normalized_power(pw) -> float | None:
    s = pd.Series(np.asarray(pw, float))
    r = s.rolling(30, min_periods=20).mean().dropna()
    return float(np.mean(r ** 4) ** 0.25) if len(r) >= 60 else None


def decoupling(hr, pw, skip_s: int = 600) -> float | None:
    """Pw:HR decoupling in % (positive = HR drifts up relative to power). Needs a steady ride of at least 40 min."""
    hr, pw = np.asarray(hr, float), np.asarray(pw, float)
    if len(hr) < 2400:
        return None
    hr, pw = hr[skip_s:], pw[skip_s:]
    h = len(hr) // 2
    ef = []
    for a, b in ((0, h), (h, len(hr))):
        n, m = normalized_power(pw[a:b]), np.nanmean(hr[a:b])
        if n is None or not np.isfinite(m) or m <= 0:
            return None
        ef.append(n / m)
    return float((ef[0] - ef[1]) / ef[0] * 100)


def indoor_metrics(s: pd.DataFrame, ftp: float | None, max_hr: float | None) -> dict:
    """s: 1 Hz frame with hr, pw, cad (see power_model.to_1hz)."""
    pw, hr = s["pw"].to_numpy(), s["hr"].to_numpy()
    n_valid = int(np.isfinite(pw).sum())
    m = {"duration_s": int(len(s)), "valid_power_s": n_valid}
    if n_valid < 60:
        return m
    avg = float(np.nanmean(pw))
    npw = normalized_power(pw)
    ahr = float(np.nanmean(hr)) if np.isfinite(hr).any() else None
    cad = s["cad"].to_numpy()
    m.update(avg_power=avg, np=npw, vi=(npw / avg if npw and avg else None), avg_hr=ahr,
             max_hr=float(np.nanmax(hr)) if ahr else None, ef=(npw / ahr if npw and ahr else None),
             decoupling=decoupling(hr, pw) if ahr else None, kj=float(np.nansum(pw) / 1000),
             avg_cadence=float(np.nanmean(cad[cad > 0])) if np.isfinite(cad).any() and (cad > 0).any() else None,
             max_power=float(np.nanmax(pw)))
    if ftp and npw:
        m["if"] = npw / ftp
        m["tss"] = len(s) * npw * (npw / ftp) / (ftp * 3600) * 100
    m["power_zone_s"] = time_in_zones(pw, ftp, POWER_ZONES)
    m["hr_zone_s"] = time_in_zones(hr, max_hr, HR_ZONES)
    return m


def outdoor_metrics(profile: pd.DataFrame, climbs: list[dict], max_hr: float | None) -> dict:
    """Terrain-aware stats from the gridded profile (10 m steps) and the detected climbs."""
    m = {}
    step = float(profile["dist_m"].iloc[1] - profile["dist_m"].iloc[0])
    for terrain, g in profile.groupby("terrain"):
        d = {"km": len(g) * step / 1000}
        if "time_s" in g:
            t = g["time_s"].diff().clip(lower=0, upper=30)
            d["time_s"] = float(t.sum())
        if "hr" in g and g["hr"].notna().any():
            d["avg_hr"] = float(g["hr"].mean())
        if "speed_kmh" in g and g["speed_kmh"].notna().any():
            d["avg_speed"] = float(g["speed_kmh"].mean())
        m[terrain] = d
    tot_t = sum(v.get("time_s", 0) for v in m.values()) or None
    gain = sum(c["gain_m"] for c in climbs)
    ct = sum(c["duration_s"] or 0 for c in climbs)
    m["_summary"] = {"n_climbs": len(climbs), "climb_gain_m": gain, "climb_time_s": ct,
                     "climb_share": (ct / tot_t) if tot_t else None, "vam": (gain / ct * 3600) if ct else None,
                     "max_descent_kmh": float(profile.loc[profile["terrain"] == "Descending", "speed_kmh"].max())
                     if "speed_kmh" in profile and (profile["terrain"] == "Descending").any() else None}
    if "hr" in profile:
        m["_summary"]["hr_zone_s"] = time_in_zones(profile["hr"].to_numpy(), max_hr, HR_ZONES, dt=step / max(
            float(np.nanmean(profile["speed_kmh"]) / 3.6) if "speed_kmh" in profile else 5, 0.1))
    return m
