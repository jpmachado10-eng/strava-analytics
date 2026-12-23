"""Loads and computes everything for one ride (runs in a worker thread, no UI code)."""
from __future__ import annotations
import json
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from analytics import power_curve
from analytics.climb_detection import detect_climbs
from analytics.climb_records import ride_ranks
from analytics.indoor_segments import segment_indoor
from analytics.power_model import estimate_climb, to_1hz
from analytics.ride_metrics import indoor_metrics, normalized_power, outdoor_metrics
from analytics.terrain import prepare_profile, terrain_sections
from data.connectors.intervals import IntervalsConnector
from data.connectors.strava import StravaConnector
from data.preprocessing import clean_streams
from services import calibration_for, climb_dataset, effective_ftp, effective_max_hr, get_db


def list_rows(db, kind: str = "All", days: int | None = None, query: str = "", with_streams: bool = False) -> list[dict]:
    """Table rows for the Activities list, newest first. Duplicates across sources are hidden."""
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00") if days else ""
    q = query.strip().lower()
    rows = []
    for a in sorted(db.all_activities(), key=lambda a: a["start_local"] or "", reverse=True):
        if a["duplicate_of"] or not a["start_local"] or a["start_local"] < cutoff:
            continue
        if kind != "All" and bool(a["is_indoor"]) != (kind == "Indoor"):
            continue
        if with_streams and not a["has_streams"]:
            continue
        if q and q not in f"{a['name'] or ''} {a['sport'] or ''} {a['start_local'][:10]}".lower():
            continue
        dt = datetime.fromisoformat(a["start_local"])
        num = lambda k, f=1, nd=0: None if not a.get(k) else round(a[k] * f, nd)
        rows.append({"uid": a["uid"], "when": f"{dt:%Y-%m-%d %H:%M}", "day": f"{dt:%a}", "name": a["name"] or "Ride",
                     "kind": "Indoor" if a["is_indoor"] else "Outdoor", "sport": a["sport"] or "", "km": num("distance_m", 0.001, 1),
                     "dur_s": a["duration_s"] or None, "elev": None if a["is_indoor"] else num("elevation_gain_m"),
                     "speed": num("avg_speed_ms", 3.6, 1), "avg_hr": num("avg_hr"), "max_hr": num("max_hr"),
                     "avg_power": num("avg_power"), "np": num("np_power"), "load": num("training_load"),
                     "source": a["source"], "streams": "✓" if a["has_streams"] else ""})
    return rows


def _add_measured_power(climbs: list[dict], profile, s, cfg, ftp) -> None:
    """Measured power over each climb (from the 1 Hz power channel, by the climb's start and end time)."""
    if s["pw"].notna().sum() < 60:
        return
    pw = s["pw"].to_numpy()
    for c in climbs:
        t0, t1 = profile["time_s"].iloc[c["start_idx"]], profile["time_s"].iloc[c["end_idx"]]
        if pd.isna(t0) or pd.isna(t1) or t1 <= t0:
            continue
        c["t0"], c["t1"] = float(t0), float(t1)
        seg = pw[int(round(t0)):int(round(t1)) + 1]
        if not np.isfinite(seg).any():
            continue
        c["avg_power_w"] = float(np.nanmean(seg))
        c["np_w"] = normalized_power(seg)
        c["w_per_kg"] = c["avg_power_w"] / cfg.rider_weight_kg if cfg.rider_weight_kg else None
        c["pct_ftp"] = c["avg_power_w"] / ftp * 100 if ftp else None


def _attach_ranks(res: dict, db, uid: str) -> None:
    """Where each climb of this ride stands in the Records climb ranking (W/kg). Only for the saved settings: a custom segmentation detects other climbs."""
    res["climb_ranks"] = []
    if res["custom"] or not res.get("climbs"):
        return
    try:
        data = climb_dataset(db, res["cfg"])
        res["climb_ranks"] = ride_ranks(data["climbs"], uid, "Indoor" if res["indoor"] else "Outdoor", res["cfg"])
    except Exception:                                       # the ranking is an extra: never block the ride analysis
        pass


def load_ride(uid: str, cfg=None) -> dict:
    """`cfg` overrides the saved settings for this view only (sidebar 'Apply'); nothing derived from it is persisted."""
    db = get_db()
    custom = cfg is not None
    cfg = cfg or db.load_settings()
    act = db.get_activity(uid)
    res = {"act": act, "cfg": cfg, "custom": custom, "indoor": bool(act["is_indoor"]), "note": None}
    streams = db.load_streams(uid)
    if streams is None:
        conn = IntervalsConnector() if act["source"] == "intervals" else StravaConnector(db)
        if conn.configured():
            try:
                s = conn.fetch_streams(act["source_id"])
                if s is not None:
                    streams = clean_streams(s)
                    db.save_streams(uid, streams)
            except Exception as e:
                res["note"] = f"Could not download time-series ({e})."
    res["streams"] = streams
    if streams is None:
        return res
    ftp, ftp_src = effective_ftp(db, cfg)
    hrmax, hr_src = effective_max_hr(db, cfg)
    res.update(ftp=ftp, ftp_source=ftp_src, max_hr=hrmax, max_hr_source=hr_src)
    s = to_1hz(streams)
    if res["indoor"]:
        if s["pw"].notna().sum() < 60:
            res["note"] = "This indoor ride has no usable power data."
        else:
            mm = power_curve.mean_max(s["pw"].to_numpy(), s["hr"].to_numpy())
            if not ftp and "1200" in mm:
                ftp, res["ftp"], res["ftp_source"] = round(mm["1200"][0] * 0.95), round(mm["1200"][0] * 0.95), "estimated from this ride's best 20 min"
            res["metrics"] = indoor_metrics(s, ftp, hrmax)
            res["mmp"] = mm
            if ftp:
                res["prof"], res["secs"] = segment_indoor(s, ftp, int(cfg.indoor_min_section_s))
        profile = prepare_profile(streams, cfg)                   # virtual rides have a route too: same terrain and climb analysis, with measured power
        res["profile"] = profile
        res["climbs"], res["estimates"], res["cal"], res["cal_error"], res["hr1hz"] = [], {}, None, None, s
        if profile is not None:
            climbs = detect_climbs(profile, cfg)
            _add_measured_power(climbs, profile, s, cfg, ftp)
            res["climbs"], res["terrain"], res["sections"] = climbs, outdoor_metrics(profile, climbs, hrmax), terrain_sections(profile)
        _attach_ranks(res, db, uid)
        return res
    profile = prepare_profile(streams, cfg)
    res["profile"] = profile
    if profile is None:
        res["climbs"] = []
        return res
    climbs = detect_climbs(profile, cfg)
    res["climbs"], res["terrain"], res["sections"] = climbs, outdoor_metrics(profile, climbs, hrmax), terrain_sections(profile)
    res["hr1hz"], res["estimates"], res["cal"], res["cal_error"] = s, {}, None, None
    if climbs:
        state = calibration_for(act["start_local"], cfg)
        if state[0] == "ok":
            res["cal"] = state[1]
            for c in climbs:
                t0, t1 = profile["time_s"].iloc[c["start_idx"]], profile["time_s"].iloc[c["end_idx"]]
                c["t0"], c["t1"] = float(t0), float(t1)
                if pd.notna(t0) and pd.notna(t1):
                    res["estimates"][c["climb_id"]] = estimate_climb(state[1], s, t0, t1, c, cfg)
            ok = [(c, res["estimates"][c["climb_id"]]) for c in climbs if res["estimates"].get(c["climb_id"], {}).get("status") == "estimated"]
            if ok and not custom:
                tot = sum(e["est_w"] * (c["t1"] - c["t0"]) for c, e in ok) / sum(c["t1"] - c["t0"] for c, _ in ok)
                db.set_meta(f"est:{uid}", json.dumps({"avg_w": tot, "n": len(ok)}))
        else:
            res["cal_error"] = state[1]
    _attach_ranks(res, db, uid)
    return res
