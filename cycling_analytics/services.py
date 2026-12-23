"""Framework-independent application services: DB handle, cached calibration, cached per-ride metrics."""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from functools import lru_cache
import numpy as np
import pandas as pd
from analytics import power_curve
from analytics.power_model import CalibrationError, build_calibration, to_1hz
from analytics.ride_metrics import indoor_metrics, outdoor_metrics
from analytics.terrain import prepare_profile
from analytics.climb_detection import detect_climbs
from analytics.climb_records import ride_climb_entries
from config import DB_PATH
from data.calibration_data import load_indoor, window_bounds
from data.database import Database
from data.naming import apply_display_names


@lru_cache(maxsize=1)
def get_db() -> Database:
    db = Database(DB_PATH)
    apply_display_names(db)
    return db


# ---------------------------------------------------------------- calibration cache
_CAL: dict = {}


def calibration_for(ref_local: str, cfg):
    db = get_db()
    since, until = window_bounds(ref_local, cfg.calibration_days)
    sig = tuple(a["uid"] for a in db.indoor_with_streams(since, until))
    key = (cfg.calibration_days, cfg.model, cfg.min_segment_s, sig)   # the calibration depends on the rides in the window, not on when it is asked for
    if key not in _CAL:
        c = type(cfg).from_dict(cfg.to_dict())
        try:
            _CAL[key] = ("ok", build_calibration(load_indoor(db, ref_local, cfg.calibration_days), c, cfg.calibration_days))
        except CalibrationError as e:
            _CAL[key] = ("error", e)
        if len(_CAL) > 12:
            _CAL.pop(next(iter(_CAL)))
    return _CAL[key]


# ---------------------------------------------------------------- per-ride caches (stored in SQLite meta)
def _cached(db, key: str, sig: str, fn):
    raw = db.get_meta(key)
    if raw:
        j = json.loads(raw)
        if j.get("sig") == sig:
            return j["v"]
    v = fn()
    db.set_meta(key, json.dumps({"sig": sig, "v": v}))
    return v


def ride_mmp(db, uid: str) -> dict | None:
    def f():
        df = db.load_streams(uid)
        s = to_1hz(df) if df is not None else None
        if s is None or s["pw"].notna().sum() < 60:
            return None
        return power_curve.mean_max(s["pw"].to_numpy(), s["hr"].to_numpy())
    return _cached(db, f"mmp:{uid}", "v2", f)


def ride_indoor_metrics(db, uid: str, ftp, max_hr) -> dict | None:
    def f():
        df = db.load_streams(uid)
        s = to_1hz(df) if df is not None else None
        return indoor_metrics(s, ftp, max_hr) if s is not None else None
    return _cached(db, f"im:{uid}", f"{round(ftp or 0)}|{round(max_hr or 0)}", f)


def ride_outdoor_metrics(db, uid: str, cfg, max_hr) -> dict | None:
    def f():
        df = db.load_streams(uid)
        p = prepare_profile(df, cfg) if df is not None else None
        return outdoor_metrics(p, detect_climbs(p, cfg), max_hr) if p is not None else None
    sig = "|".join(str(x) for x in (cfg.asc_thr, cfg.desc_thr, cfg.false_flat_min, cfg.grad_window_m, cfg.elev_smooth_m, cfg.terrain_min_section_m,
                                    cfg.climb_min_len_m, cfg.climb_min_grad, cfg.climb_min_gain_m, cfg.climb_merge_gap_m, round(max_hr or 0)))
    return _cached(db, f"om:{uid}", sig, f)


def ride_climb_records(db, uid: str, cfg) -> list[dict]:
    """Detected climbs of one ride with their measured power (cached per ride; the ranking metrics are derived later from the current settings)."""
    def f():
        df = db.load_streams(uid)
        p = prepare_profile(df, cfg) if df is not None else None
        if p is None:
            return []
        s = to_1hz(df)
        pw = s["pw"].to_numpy() if s is not None and s["pw"].notna().sum() >= 60 else None
        return ride_climb_entries(detect_climbs(p, cfg), p, pw)
    sig = "|".join(str(x) for x in (cfg.asc_thr, cfg.desc_thr, cfg.false_flat_min, cfg.grad_window_m, cfg.elev_smooth_m,
                                    cfg.climb_min_len_m, cfg.climb_min_grad, cfg.climb_min_gain_m, cfg.climb_merge_gap_m))
    return _cached(db, f"cl:{uid}", "v1|" + sig, f)


def climb_dataset(db, cfg) -> dict:
    """Every detected climb of the cached rides (duplicates hidden): {'climbs': [entry], 'n_rides': rides analysed, 'n_missing': rides without time-series}."""
    out = {"climbs": [], "n_rides": 0, "n_missing": 0}
    for a in sorted(db.all_activities(), key=lambda a: a["start_local"] or ""):
        if a["duplicate_of"] or not a["start_local"]:
            continue
        if not a["has_streams"]:
            out["n_missing"] += 1
            continue
        try:
            recs = ride_climb_records(db, a["uid"], cfg)
        except Exception:                                   # one unreadable ride must not hide the others
            continue
        out["n_rides"] += 1
        meta = {"uid": a["uid"], "date": a["start_local"][:10], "name": a["name"] or "Ride", "kind": "Indoor" if a["is_indoor"] else "Outdoor"}
        out["climbs"] += [{**meta, **r} for r in recs]
    return out


# ---------------------------------------------------------------- derived athlete parameters
def athlete_profile(db) -> dict:
    """FTP / max HR cached from Intervals.icu at the last sync (empty when never fetched)."""
    raw = db.get_meta("athlete_profile")
    return json.loads(raw) if raw else {}


def athlete_settings(s, prof: dict, rider, bike, ftp, max_hr) -> dict:
    """Settings dict for the athlete fields. FTP / max HR equal to the Intervals.icu value are stored as 'follow Intervals.icu' (None),
    so a later change in Intervals.icu is picked up automatically; anything else is a manual override."""
    def own(v, from_intervals):
        return float(v) if v not in (None, "", 0) and not (from_intervals and float(v) == float(from_intervals)) else None
    d = s.to_dict()
    d.update(rider_weight_kg=float(rider) if rider not in (None, "", 0) else None, bike_weight_kg=float(bike) if bike not in (None, "", 0) else None,
             equipment_weight_kg=None, ftp_w=own(ftp, prof.get("ftp")), max_hr=own(max_hr, prof.get("max_hr")))
    return d


def effective_ftp(db, cfg, days: int = 90) -> tuple[float | None, str]:
    if cfg.ftp_w:
        return cfg.ftp_w, "set in Settings"
    p = athlete_profile(db)
    if p.get("ftp"):
        return float(p["ftp"]), "from Intervals.icu"
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    best = 0.0
    for a in db.indoor_with_streams(since, "2999-01-01T00:00:00"):
        m = ride_mmp(db, a["uid"])
        if m and "1200" in m:
            best = max(best, m["1200"][0])
    return (round(best * 0.95), f"estimated: 95% of best 20-min power ({best:.0f} W) in the last {days} days") if best else (None, "unknown")


def effective_max_hr(db, cfg, days: int = 180) -> tuple[float | None, str]:
    if cfg.max_hr:
        return cfg.max_hr, "set in Settings"
    p = athlete_profile(db)
    if p.get("max_hr"):
        return float(p["max_hr"]), "from Intervals.icu"
    a = pd.DataFrame(db.all_activities())
    if a.empty or a["max_hr"].dropna().empty:
        return None, "unknown"
    return float(a["max_hr"].max()), "highest max HR on record"


def power_rides(db, cfg, scope: str = "All") -> dict:
    """Rides with measured power and their mean-maximal curves (indoor, outdoor or both), for records and power-curve views."""
    from analytics.records import season_of
    out = {"rides": [], "n_total": 0, "n_streams": 0, "n_missing": 0}
    for a in sorted(db.all_activities(), key=lambda a: a["start_local"] or ""):
        kind = "Indoor" if a["is_indoor"] else "Outdoor"
        if a["duplicate_of"] or not a["start_local"] or scope not in ("All", kind):
            continue
        out["n_total"] += 1
        if not a["has_streams"]:
            out["n_missing"] += 1
            continue
        out["n_streams"] += 1
        m = ride_mmp(db, a["uid"])
        if m:
            day = a["start_local"][:10]
            out["rides"].append({"uid": a["uid"], "date": day, "name": a["name"] or "Ride", "kind": kind, "mmp": m, "season": season_of(day, cfg.season_start_month),
                                 "avg_power": a["avg_power"]})
    return out


def indoor_dataset(db, cfg, days: int = 180) -> dict:
    """Per-ride metrics and best-effort curve over cached indoor rides in the period."""
    a = pd.DataFrame(db.all_activities())
    if a.empty:
        return {"rides": pd.DataFrame(), "best": {}, "n_indoor": 0, "n_streams": 0}
    a = a[(a["is_indoor"] == 1) & a["duplicate_of"].isna()].copy()
    a = a[pd.to_datetime(a["start_local"]) >= pd.Timestamp.now() - pd.Timedelta(days=days)]
    ftp, ftp_src = effective_ftp(db, cfg)
    hrmax, hr_src = effective_max_hr(db, cfg)
    rows, best = [], {}
    for r in a.itertuples():
        if not r.has_streams:
            continue
        m = ride_indoor_metrics(db, r.uid, ftp, hrmax)
        if not m or "avg_power" not in m:
            continue
        rows.append({"uid": r.uid, "date": pd.Timestamp(r.start_local), "name": r.name, **{k: v for k, v in m.items() if not k.endswith("_s") or k in ("duration_s",)},
                     "power_zone_s": m.get("power_zone_s"), "hr_zone_s": m.get("hr_zone_s")})
        for d, (p, h) in (ride_mmp(db, r.uid) or {}).items():
            if int(d) not in best or p > best[int(d)]["power"]:
                best[int(d)] = {"power": p, "hr": h, "uid": r.uid, "date": r.start_local[:10], "name": r.name}
    return {"rides": pd.DataFrame(rows), "best": dict(sorted(best.items())), "n_indoor": len(a), "n_streams": len(rows),
            "ftp": ftp, "ftp_source": ftp_src, "max_hr": hrmax, "max_hr_source": hr_src}


def outdoor_dataset(db, cfg, days: int = 180) -> pd.DataFrame:
    """Per-ride terrain/climbing stats for cached outdoor rides in the period."""
    a = pd.DataFrame(db.all_activities())
    if a.empty:
        return pd.DataFrame()
    a = a[(a["is_indoor"] == 0) & a["duplicate_of"].isna() & (a["has_streams"] == 1)]
    a = a[pd.to_datetime(a["start_local"]) >= pd.Timestamp.now() - pd.Timedelta(days=days)]
    hrmax, _ = effective_max_hr(db, cfg)
    rows = []
    for r in a.itertuples():
        m = ride_outdoor_metrics(db, r.uid, cfg, hrmax)
        if not m:
            continue
        s = m["_summary"]
        rows.append({"uid": r.uid, "date": pd.Timestamp(r.start_local), "name": r.name, "vam": s["vam"], "n_climbs": s["n_climbs"],
                     "climb_gain": s["climb_gain_m"], "climb_share": s["climb_share"], "max_descent": s["max_descent_kmh"],
                     "terrain_km": {k: v["km"] for k, v in m.items() if not k.startswith("_")},
                     "terrain_hr": {k: v.get("avg_hr") for k, v in m.items() if not k.startswith("_")}})
    return pd.DataFrame(rows)
