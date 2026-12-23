"""Builds the month calendar (past rides and planned events) without any UI code."""
from __future__ import annotations
from datetime import date, datetime, timedelta
import pandas as pd
from analytics import stats

PLANNED = "WORKOUT"


def month_weeks(first: date) -> list[list[date]]:
    """Monday-first weeks covering the month that starts on `first`."""
    start = first - timedelta(days=first.weekday())
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = nxt - timedelta(days=1)
    weeks, d = [], start
    while d <= end:
        weeks.append([d + timedelta(days=i) for i in range(7)])
        d += timedelta(days=7)
    return weeks


def hm(seconds) -> str:
    if not seconds or seconds != seconds:
        return ""
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}"


def ride_summary(a: dict) -> str:
    """Short second line for a ride chip: duration, distance and climbing (outdoor) or power (indoor), and load."""
    parts = [hm(a.get("duration_s"))]
    if a.get("distance_m"):
        parts.append(f"{a['distance_m'] / 1000:.1f} km")
    if a.get("is_indoor"):
        if a.get("avg_power"):
            parts.append(f"{a['avg_power']:.0f} W")
    elif a.get("elevation_gain_m"):
        parts.append(f"{a['elevation_gain_m']:.0f} m")
    if a.get("training_load"):
        parts.append(f"{a['training_load']:.0f} TSS")
    return " · ".join(p for p in parts if p)


def event_summary(e: dict) -> str:
    parts = [hm(e.get("duration_s"))]
    if e.get("distance_m"):
        parts.append(f"{e['distance_m'] / 1000:.0f} km")
    if e.get("load"):
        parts.append(f"{e['load']:.0f} TSS")
    return " · ".join(p for p in parts if p)


def _day(s: str) -> date:
    return datetime.fromisoformat(s).date()


def build_month(activities: list[dict], events: list[dict], first: date, today: date, fitness: pd.DataFrame | None = None) -> dict:
    weeks = month_weeks(first)
    lo, hi = weeks[0][0], weeks[-1][-1]
    days: dict[date, dict] = {d: {"rides": [], "events": []} for w in weeks for d in w}
    for a in activities:
        if a.get("duplicate_of") is None and a.get("start_local") and lo <= _day(a["start_local"]) <= hi:
            days[_day(a["start_local"])]["rides"].append(a)
    for d in days.values():
        d["rides"].sort(key=lambda a: a["start_local"])
    done = {a["uid"] for d in days.values() for a in d["rides"]}
    for e in events:
        if not e.get("start_local") or not (lo <= _day(e["start_local"]) <= hi):
            continue
        if e["category"] == PLANNED and e.get("paired_activity") in done:
            continue                                  # a planned workout that was ridden shows as the ride itself
        if e["category"] == PLANNED and _day(e["start_local"]) < today and days[_day(e["start_local"])]["rides"]:
            continue                                  # a past planned workout on a day with other rides was replaced by what was actually done (for example a race)
        days[_day(e["start_local"])]["events"].append(e)
    ctl = fitness.set_index(fitness["date"].dt.date) if fitness is not None and not fitness.empty else None
    summaries = []
    for w in weeks:
        rides = [a for d in w for a in days[d]["rides"]]
        planned = [e for d in w if d >= today for e in days[d]["events"] if e["category"] == PLANNED]
        s = {"hours": sum(a.get("duration_s") or 0 for a in rides) / 3600, "km": sum(a.get("distance_m") or 0 for a in rides) / 1000,
             "elev": sum(a.get("elevation_gain_m") or 0 for a in rides if not a.get("is_indoor")), "load": sum(a.get("training_load") or 0 for a in rides),
             "rides": len(rides), "planned_hours": sum(e.get("duration_s") or 0 for e in planned) / 3600,
             "planned_load": sum(e.get("load") or 0 for e in planned), "planned": len(planned), "ctl": None, "tsb": None}
        if ctl is not None and w[0] <= today:
            last = min(w[-1], today)
            if last in ctl.index:
                s["ctl"], s["tsb"] = float(ctl.loc[last, "ctl"]), float(ctl.loc[last, "tsb"])
        summaries.append(s)
    in_month = [d for w in weeks for d in w if d.month == first.month]
    rides_m = [a for d in in_month for a in days[d]["rides"]]
    upcoming = [e for d in in_month if d >= today for e in days[d]["events"] if e["category"] == PLANNED]
    totals = {"rides": len(rides_m), "hours": sum(a.get("duration_s") or 0 for a in rides_m) / 3600,
              "km": sum(a.get("distance_m") or 0 for a in rides_m) / 1000,
              "elev": sum(a.get("elevation_gain_m") or 0 for a in rides_m if not a.get("is_indoor")),
              "load": sum(a.get("training_load") or 0 for a in rides_m), "planned": len(upcoming),
              "planned_hours": sum(e.get("duration_s") or 0 for e in upcoming) / 3600}
    return {"weeks": weeks, "days": days, "summaries": summaries, "totals": totals}


def month_for(db, first: date, today: date | None = None) -> dict:
    """Month view data straight from the local cache."""
    today = today or date.today()
    weeks = month_weeks(first)
    lo, hi = weeks[0][0], weeks[-1][-1]
    allr = stats.activities_df(db)
    fc = stats.fitness_curve(allr) if not allr.empty else None
    return build_month(db.all_activities(), db.list_events(f"{lo}T00:00:00", f"{hi}T23:59:59"), first, today, fc)
