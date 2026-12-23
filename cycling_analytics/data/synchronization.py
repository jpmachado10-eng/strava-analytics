"""Sync from the connectors into SQLite, then deduplicate across sources."""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from data.connectors.base import MissingCredentials
from data.connectors.intervals import IntervalsConnector
from data.connectors.strava import StravaConnector
from data.naming import apply_display_names
from data.preprocessing import clean_streams


def _t(a):
    return datetime.fromisoformat(a["start_local"])


def _raw(a):
    try:
        return json.loads(a.get("raw") or "{}")
    except ValueError:
        return {}


def _same(a: dict, b: dict) -> bool:
    # 1) stable identifiers: Intervals stores the linked Strava id
    for x, y in ((a, b), (b, a)):
        if x["source"] == "intervals" and y["source"] == "strava":
            sid = _raw(x).get("strava_id")
            if sid and str(sid) == str(y["source_id"]):
                return True
    # 2) metadata: start within 2 min AND similar distance (or duration when distance is missing)
    if abs((_t(a) - _t(b)).total_seconds()) > 120:
        return False
    da, db_ = a.get("distance_m") or 0, b.get("distance_m") or 0
    if da > 0 and db_ > 0:
        return abs(da - db_) / max(da, db_) <= 0.05
    ta, tb = a.get("duration_s") or 0, b.get("duration_s") or 0
    return ta > 0 and tb > 0 and abs(ta - tb) / max(ta, tb) <= 0.05


def _rank(a: dict):
    filled = sum(1 for k in ("avg_hr", "avg_power", "distance_m", "elevation_gain_m", "avg_speed_ms") if a.get(k))
    return (a.get("has_streams") or 0, filled, a["source"] == "intervals")


def find_duplicates(acts: list[dict]) -> dict[str, str]:
    """Returns {duplicate_uid: primary_uid}. The primary has streams / the most complete data."""
    acts = sorted(acts, key=_t)
    parent = {a["uid"]: a["uid"] for a in acts}

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    by_strava = {a["source_id"]: a["uid"] for a in acts if a["source"] == "strava"}
    for a in acts:                                    # stable identifiers first
        sid = _raw(a).get("strava_id") if a["source"] == "intervals" else None
        if sid and str(sid) in by_strava:
            parent[find(a["uid"])] = find(by_strava[str(sid)])
    for i, a in enumerate(acts):                      # then start time + distance/duration
        for b in acts[i + 1:]:
            if (_t(b) - _t(a)).total_seconds() > 300:
                break
            if _same(a, b):
                parent[find(b["uid"])] = find(a["uid"])
    groups: dict[str, list[dict]] = {}
    for a in acts:
        groups.setdefault(find(a["uid"]), []).append(a)
    out = {}
    for members in groups.values():
        if len(members) > 1:
            primary = max(members, key=_rank)
            out.update({m["uid"]: primary["uid"] for m in members if m["uid"] != primary["uid"]})
    return out


def refresh_profile(db) -> dict | None:
    """Cache FTP / max HR from Intervals.icu. Returns None when Intervals.icu is not configured."""
    conn = IntervalsConnector()
    if not conn.configured():
        return None
    prof = conn.athlete_profile()
    db.set_meta("athlete_profile", json.dumps({**prof, "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M")}))
    return prof


def sync_events(db, conn: IntervalsConnector, days_back: int = 120, days_ahead: int = 180) -> int:
    oldest = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%dT00:00:00")
    newest = (datetime.now() + timedelta(days=days_ahead)).strftime("%Y-%m-%dT23:59:59")
    events = conn.list_events(oldest, newest)
    db.replace_events(events, oldest, newest)
    return len(events)


def sync_all(db, settings, days_back: int = 120, prefetch: int = 10) -> dict:
    report = {"new": 0, "streams": 0, "events": 0, "sources": {}, "errors": []}
    conns = {"intervals": IntervalsConnector(), "strava": StravaConnector(db)}
    oldest = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%dT00:00:00")
    newest = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00")
    for name, conn in conns.items():
        if not conn.configured():
            report["sources"][name] = "not configured"
            continue
        try:
            before = len(db.all_activities())
            for a in conn.list_activities(oldest, newest):
                db.upsert_activity(a)
            report["sources"][name] = "ok"
            report["new"] += len(db.all_activities()) - before
        except Exception as e:  # network/auth problems must never break an offline-capable app
            report["sources"][name] = "error"
            report["errors"].append(f"{name}: {e}")
    if conns["intervals"].configured():
        try:
            report["events"] = sync_events(db, conns["intervals"], days_back=days_back)
        except Exception as e:
            report["errors"].append(f"calendar: {e}")
        try:
            refresh_profile(db)
        except Exception as e:
            report["errors"].append(f"athlete profile: {e}")
    db.set_duplicates(find_duplicates(db.all_activities()))
    apply_display_names(db)
    # prefetch streams for the activities shown on the dashboard
    for indoor in (True, False):
        df = db.list_activities(indoor, prefetch)
        for _, row in df.iterrows():
            if row["has_streams"]:
                continue
            try:
                s = conns[row["source"]].fetch_streams(row["source_id"])
                if s is not None:
                    db.save_streams(row["uid"], clean_streams(s))
                    report["streams"] += 1
            except (MissingCredentials, Exception) as e:
                report["errors"].append(f"streams {row['uid']}: {e}")
    db.set_meta("last_sync", datetime.now().strftime("%Y-%m-%d %H:%M"))
    return report


def fetch_indoor_streams(db, days: int, until: str | None = None) -> dict:
    """Download time-series for indoor rides in the calibration window that are not cached yet."""
    until = until or datetime.now().strftime("%Y-%m-%dT23:59:59")
    since = (datetime.fromisoformat(until) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    conns = {"intervals": IntervalsConnector(), "strava": StravaConnector(db)}
    rep = {"downloaded": 0, "errors": []}
    for a in db.indoor_without_streams(since, until):
        try:
            s = conns[a["source"]].fetch_streams(a["source_id"])
            if s is not None:
                db.save_streams(a["uid"], clean_streams(s))
                rep["downloaded"] += 1
        except Exception as e:
            rep["errors"].append(f"{a['uid']}: {e}")
    return rep


def fetch_period_streams(db, days: int, limit: int = 40) -> dict:
    """Download time-series for cached rides (indoor and outdoor) in the last `days` days, newest first."""
    import pandas as pd
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    conns = {"intervals": IntervalsConnector(), "strava": StravaConnector(db)}
    rows = [a for a in db.all_activities() if a["duplicate_of"] is None and not a["has_streams"] and (a["start_local"] or "") >= since]
    rows.sort(key=lambda a: a["start_local"], reverse=True)
    rep = {"downloaded": 0, "remaining": max(len(rows) - limit, 0), "errors": []}
    for a in rows[:limit]:
        try:
            s = conns[a["source"]].fetch_streams(a["source_id"])
            if s is not None:
                db.save_streams(a["uid"], clean_streams(s))
                rep["downloaded"] += 1
        except Exception as e:
            rep["errors"].append(f"{a['uid']}: {e}")
    return rep
