"""Loads the indoor rides that make up the calibration window (relative to the outdoor ride being analysed)."""
from __future__ import annotations
from datetime import datetime, timedelta


def window_bounds(ref_local: str, days: int) -> tuple[str, str]:
    ref = datetime.fromisoformat(ref_local[:19])
    return (ref - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00"), ref.strftime("%Y-%m-%dT%H:%M:%S")


def load_indoor(db, ref_local: str, days: int) -> list[dict]:
    since, until = window_bounds(ref_local, days)
    out = []
    for a in db.indoor_with_streams(since, until):
        df = db.load_streams(a["uid"])
        if df is not None:
            out.append({"uid": a["uid"], "date": a["start_local"], "df": df})
    return out
