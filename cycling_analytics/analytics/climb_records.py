"""Ranking of a rider's climbs (Records tab). Pure functions, no UI.

A climb is ranked by its power per kilogram of rider: measured power when the ride has it, otherwise the steady-state physics power implied by the
climb's average speed and gradient (the formula in analytics.physics_model). W/kg is preferred to VAM because VAM grows with the gradient for the same
effort, so it favours steep climbs; VAM stays available as an alternative ranking.

A climb entry is {uid, date, name, kind 'Indoor'|'Outdoor', climb_id, start_km, length_m, gain_m, avg_grade, duration_s, avg_speed_kmh, avg_power_w (measured, or None)}."""
from __future__ import annotations
import numpy as np
from config import Settings
from analytics.physics_model import crank_power, total_mass

RANK_BY = {"wkg": "Power (W/kg)", "vam": "VAM (m/h)"}


def ride_climb_entries(climbs: list[dict], profile, pw: np.ndarray | None = None, min_coverage: float = 0.8) -> list[dict]:
    """JSON-friendly climb records of one ride (from detect_climbs on `profile`), with the average measured power over each climb when the 1 Hz power
    series `pw` (index = elapsed second) covers at least `min_coverage` of it."""
    out = []
    for c in climbs:
        if not c.get("duration_s"):
            continue
        watts = None
        if pw is not None:
            t0, t1 = profile["time_s"].iloc[c["start_idx"]], profile["time_s"].iloc[c["end_idx"]]
            seg = np.asarray(pw[int(round(t0)):int(round(t1)) + 1], dtype=float) if np.isfinite([t0, t1]).all() else np.array([])
            if len(seg) and np.isfinite(seg).mean() >= min_coverage and np.nanmean(seg) > 0:
                watts = float(np.nanmean(seg))
        out.append({"climb_id": int(c["climb_id"]), "start_km": float(c["start_km"]), "length_m": float(c["length_m"]), "gain_m": float(c["gain_m"]),
                    "avg_grade": float(c["avg_grade"]), "duration_s": float(c["duration_s"]), "avg_speed_kmh": float(c["avg_speed_kmh"]), "avg_power_w": watts})
    return out


def min_length_m(kind: str, cfg: Settings) -> float:
    return cfg.rank_min_len_indoor_m if kind == "Indoor" else cfg.rank_min_len_outdoor_m


def climb_power(c: dict, cfg: Settings) -> tuple[float | None, str | None]:
    """(watts, 'measured' | 'physics') of a climb. The physics value ignores wind and drafting, so it is a lower-confidence estimate."""
    if c.get("avg_power_w"):
        return float(c["avg_power_w"]), "measured"
    mass, _ = total_mass(cfg)
    if mass is None or not c.get("avg_speed_kmh"):
        return None, None
    w = crank_power(c["avg_speed_kmh"] / 3.6, c["avg_grade"], mass, cfg.crr, cfg.cda, cfg.air_density, cfg.wind_ms, cfg.drivetrain_eff)
    return (w, "physics") if w > 0 else (None, None)


def score_climb(c: dict, cfg: Settings) -> dict:
    """The climb with its ranking metrics added: power_w, power_source, w_per_kg and vam."""
    w, src = climb_power(c, cfg)
    dur = c.get("duration_s")
    return {**c, "power_w": w, "power_source": src, "w_per_kg": w / cfg.rider_weight_kg if w and cfg.rider_weight_kg else None,
            "vam": c["gain_m"] / dur * 3600 if dur else None}


def rank_climbs(entries: list[dict], kind: str, cfg: Settings, by: str = "wkg") -> list[dict]:
    """Climbs of one kind that are long enough, best first, each with its 1-based `rank`."""
    key = "w_per_kg" if by == "wkg" else "vam"
    scored = [score_climb(e, cfg) for e in entries if e["kind"] == kind and e["length_m"] >= min_length_m(kind, cfg)]
    scored = sorted((s for s in scored if s[key]), key=lambda s: -s[key])
    return [{**s, "rank": i} for i, s in enumerate(scored, start=1)]


def ride_ranks(entries: list[dict], uid: str, kind: str, cfg: Settings, by: str = "wkg") -> list[dict]:
    """The ranked climbs of one ride, each with its `rank` and the number of ranked climbs of that kind (`total`)."""
    ranked = rank_climbs(entries, kind, cfg, by)
    return [{**r, "total": len(ranked)} for r in ranked if r["uid"] == uid]


def match_climb(ranks: list[dict], start_km: float, tol_km: float = 0.3) -> dict | None:
    """The ranked climb of a ride that starts closest to `start_km` (the same climb, detected with possibly slightly different settings)."""
    near = [r for r in ranks if abs(r["start_km"] - start_km) <= tol_km]
    return min(near, key=lambda r: abs(r["start_km"] - start_km)) if near else None
