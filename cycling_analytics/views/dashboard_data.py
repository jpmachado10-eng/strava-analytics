"""Computes everything the dashboard shows (runs in a worker thread, no UI code)."""
from __future__ import annotations
import pandas as pd
from analytics import stats
from analytics.power_curve import fit_cp
from services import get_db, indoor_dataset, outdoor_dataset


def build(which: str, days: int) -> dict | None:
    db, cfg = get_db(), get_db().load_settings()
    allr = stats.activities_df(db, days)
    if allr.empty:
        return None
    a = stats.scope(allr, which)
    out = {"which": which, "all": allr, "a": a, "k": stats.kpis(a), "weekly": stats.weekly(a) if not a.empty else None,
           "fc": stats.fitness_curve(a), "cal": stats.calendar_grid(a) if not a.empty else None}
    n_total = len(allr)
    out["n_rides"], out["n_streams"] = n_total, int(allr["has_streams"].sum())
    if which in ("Indoor", "Combined"):
        ds = indoor_dataset(db, cfg, days)
        out["indoor"] = ds
        out["cp"] = fit_cp({t: b["power"] for t, b in ds["best"].items()}) if ds["best"] else None
    if which in ("Outdoor", "Combined"):
        out["outdoor"] = outdoor_dataset(db, cfg, days)
    return out


def table_rows(db, indoor: bool) -> list[dict]:
    df = db.list_activities(indoor=indoor, limit=10)
    rows = []
    for r in df.to_dict("records"):
        ntr = lambda k, f=1: None if r.get(k) in (None, 0) or r.get(k) != r.get(k) else round(r[k] * f, 0 if f == 1 else 1)
        rows.append({"uid": r["uid"], "date": (r["start_local"] or "")[:16].replace("T", " "), "name": r["name"],
                     "duration": round((r["duration_s"] or 0) / 60), "km": round((r["distance_m"] or 0) / 1000, 1),
                     "elev": round(r["elevation_gain_m"] or 0), "avg_hr": ntr("avg_hr"), "max_hr": ntr("max_hr"),
                     "avg_power": ntr("avg_power"), "np": ntr("np_power"), "speed": ntr("avg_speed_ms", 3.6),
                     "vmax": ntr("max_speed_ms", 3.6), "load": ntr("training_load"), "source": r["source"],
                     "est": (round(__import__("json").loads(db.get_meta(f"est:{r['uid']}"))["avg_w"]) if db.get_meta(f"est:{r['uid']}") else None)})
    return rows


COLS_IN = [("date", "Date", "left"), ("name", "Activity", "left"), ("duration", "Duration (min)", "right"), ("km", "Distance (km)", "right"),
           ("avg_hr", "Avg HR", "right"), ("max_hr", "Max HR", "right"), ("avg_power", "Avg power (W, measured)", "right"),
           ("np", "NP (W, measured)", "right"), ("speed", "Avg speed (km/h)", "right"), ("load", "Training load", "right"), ("source", "Source", "left")]
COLS_OUT = [("date", "Date", "left"), ("name", "Activity", "left"), ("duration", "Duration (min)", "right"), ("km", "Distance (km)", "right"),
            ("elev", "Elevation gain (m)", "right"), ("avg_hr", "Avg HR", "right"), ("max_hr", "Max HR", "right"), ("speed", "Avg speed (km/h)", "right"),
            ("vmax", "Max speed (km/h)", "right"), ("est", "Est. climbing power (W, model)", "right"), ("source", "Source", "left")]


def columns(spec):
    return [{"name": k, "label": l, "field": k, "align": al, "sortable": True} for k, l, al in spec]
