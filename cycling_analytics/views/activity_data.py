"""Loads and computes everything for one ride (runs in a worker thread, no UI code)."""
from __future__ import annotations
import json
import pandas as pd
from analytics import power_curve
from analytics.climb_detection import detect_climbs
from analytics.indoor_segments import segment_indoor
from analytics.power_model import estimate_climb, to_1hz
from analytics.ride_metrics import indoor_metrics, outdoor_metrics
from analytics.terrain import prepare_profile
from data.connectors.intervals import IntervalsConnector
from data.connectors.strava import StravaConnector
from data.preprocessing import clean_streams
from services import calibration_for, effective_ftp, effective_max_hr, get_db


def load_ride(uid: str) -> dict:
    db, cfg = get_db(), get_db().load_settings()
    act = db.get_activity(uid)
    res = {"act": act, "cfg": cfg, "indoor": bool(act["is_indoor"]), "note": None}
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
            return res
        mm = power_curve.mean_max(s["pw"].to_numpy(), s["hr"].to_numpy())
        if not ftp and "1200" in mm:
            ftp, res["ftp"], res["ftp_source"] = round(mm["1200"][0] * 0.95), round(mm["1200"][0] * 0.95), "estimated from this ride's best 20 min"
        res["metrics"] = indoor_metrics(s, ftp, hrmax)
        res["mmp"] = mm
        if ftp:
            res["prof"], res["secs"] = segment_indoor(s, ftp, int(cfg.indoor_min_section_s))
        return res
    profile = prepare_profile(streams, cfg)
    res["profile"] = profile
    if profile is None:
        res["climbs"] = []
        return res
    climbs = detect_climbs(profile, cfg)
    res["climbs"], res["terrain"] = climbs, outdoor_metrics(profile, climbs, hrmax)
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
            if ok:
                tot = sum(e["est_w"] * (c["t1"] - c["t0"]) for c, e in ok) / sum(c["t1"] - c["t0"] for c, _ in ok)
                db.set_meta(f"est:{uid}", json.dumps({"avg_w": tot, "n": len(ok)}))
        else:
            res["cal_error"] = state[1]
    return res
