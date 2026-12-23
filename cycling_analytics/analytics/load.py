"""Training-load analysis: planned against actual per week and per session, fitness / fatigue / form (with a projection from the plan),
ramp rate, monotony and strain. Pure functions, no UI."""
from __future__ import annotations
from datetime import date, timedelta
import numpy as np
import pandas as pd

PLANNED_CATEGORIES = ("WORKOUT", "RACE_A", "RACE_B", "RACE_C")
CTL_DAYS, ATL_DAYS = 42, 7


def _day(s: str) -> date:
    return date.fromisoformat(s[:10])


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def daily_loads(acts: pd.DataFrame, until: date | None = None) -> pd.Series:
    """Actual training load per calendar day (0 on days without a ride), up to the last ride or `until`."""
    d = acts[acts["training_load"].notna()]
    if d.empty:
        return pd.Series(dtype=float)
    s = d.groupby(d["date"].dt.date)["training_load"].sum()
    return s.reindex(pd.date_range(s.index.min(), max(s.index.max(), acts["date"].max().date(), until or s.index.max())).date, fill_value=0.0)


def fitness_series(daily: pd.Series, seed_days: int = 28) -> pd.DataFrame:
    """CTL (42 d), ATL (7 d) and form (TSB = CTL - ATL, using the previous day's values) per day. Both start at the average load of the first
    `seed_days` days instead of zero, so the first weeks are not artificially low (an assumption: you were training before the data starts)."""
    if daily.empty:
        return pd.DataFrame(columns=["date", "load", "ctl", "atl", "tsb"])
    ctl = atl = float(daily.iloc[:seed_days].mean())
    rows = []
    for day, load in daily.items():
        rows.append({"date": pd.Timestamp(day), "load": float(load), "ctl": ctl, "atl": atl, "tsb": ctl - atl})
        ctl += (load - ctl) / CTL_DAYS
        atl += (load - atl) / ATL_DAYS
    return pd.DataFrame(rows)


def project_fitness(fit: pd.DataFrame, events: list[dict], today: date, until: date) -> pd.DataFrame:
    """Continue the fitness curve to `until` assuming the planned workouts and races are done exactly as planned (no ride on other days)."""
    if fit.empty or until <= today:
        return pd.DataFrame(columns=["date", "load", "ctl", "atl", "tsb"])
    last = fit.iloc[-1]
    ctl = last["ctl"] + (last["load"] - last["ctl"]) / CTL_DAYS
    atl = last["atl"] + (last["load"] - last["atl"]) / ATL_DAYS
    planned: dict[date, float] = {}
    for e in events:
        if e["category"] in PLANNED_CATEGORIES and e.get("load"):
            planned[_day(e["start_local"])] = planned.get(_day(e["start_local"]), 0.0) + float(e["load"])
    start = last["date"].date() + timedelta(days=1)
    rows = []
    for i in range((until - start).days + 1):
        day = start + timedelta(days=i)
        load = planned.get(day, 0.0) if day > today else 0.0
        rows.append({"date": pd.Timestamp(day), "load": load, "ctl": ctl, "atl": atl, "tsb": ctl - atl})
        ctl += (load - ctl) / CTL_DAYS
        atl += (load - atl) / ATL_DAYS
    out = pd.DataFrame(rows)
    return out[out["date"] > pd.Timestamp(today)].reset_index(drop=True) if not out.empty else out


def _planned(events: list[dict]) -> list[dict]:
    return [e for e in events if e["category"] in PLANNED_CATEGORIES and e.get("start_local")]


def weekly_table(acts: pd.DataFrame, events: list[dict], fit: pd.DataFrame, first_week: date, last_week: date, today: date) -> pd.DataFrame:
    """One row per Monday-first week: actual and planned load/hours/sessions, how much of the plan was done, CTL ramp, monotony and strain."""
    planned = _planned(events)
    daily = daily_loads(acts, today) if not acts.empty else pd.Series(dtype=float)
    fit_i = fit.set_index(fit["date"].dt.date) if not fit.empty else None
    rows, w = [], first_week
    while w <= last_week:
        days = [w + timedelta(days=i) for i in range(7)]
        a = acts[acts["date"].dt.date.isin(days)] if not acts.empty else acts
        p = [e for e in planned if _day(e["start_local"]) in days]
        r = {"week": pd.Timestamp(w), "sessions": len(a), "hours": float(a["hours"].sum()) if len(a) else 0.0,
             "load": float(a["training_load"].fillna(0).sum()) if len(a) else 0.0,
             "indoor_load": float(a.loc[a["kind"] == "Indoor", "training_load"].fillna(0).sum()) if len(a) else 0.0,
             "outdoor_load": float(a.loc[a["kind"] == "Outdoor", "training_load"].fillna(0).sum()) if len(a) else 0.0,
             "planned_sessions": len(p), "planned_hours": sum(e.get("duration_s") or 0 for e in p) / 3600, "planned_load": sum(e.get("load") or 0 for e in p)}
        r["compliance"] = r["load"] / r["planned_load"] * 100 if r["planned_load"] and days[-1] < today else None   # only judged once the week is over
        dl = np.array([float(daily.get(d, 0.0)) for d in days]) if len(daily) else np.zeros(7)
        past = [d for d in days if d <= today]
        r["monotony"] = float(dl.mean() / dl.std(ddof=1)) if len(past) == 7 and dl.std(ddof=1) > 0 else None
        r["strain"] = r["load"] * r["monotony"] if r["monotony"] else None
        end = min(days[-1], today)
        prev_end = w - timedelta(days=1)
        if fit_i is not None and end in fit_i.index and prev_end in fit_i.index:
            r["ctl"], r["atl"], r["tsb"] = float(fit_i.loc[end, "ctl"]), float(fit_i.loc[end, "atl"]), float(fit_i.loc[end, "tsb"])
            r["ramp"] = r["ctl"] - float(fit_i.loc[prev_end, "ctl"])
        else:
            r["ctl"] = r["atl"] = r["tsb"] = r["ramp"] = None
        rows.append(r)
        w += timedelta(days=7)
    return pd.DataFrame(rows)


def session_table(acts: pd.DataFrame, events: list[dict], since: date, today: date, dup_map: dict[str, str] | None = None) -> list[dict]:
    """Every ride since `since` next to the workout planned for it, plus planned workouts that were not ridden.
    status: 'As planned' (paired in Intervals.icu), 'Replaced' (another ride on a day whose planned workout was not paired), 'Unplanned', 'Missed'.
    `dup_map` maps a duplicate's uid to the uid of the ride that is shown, so a workout paired with either source's copy is found."""
    dup_map = dup_map or {}
    planned = [e for e in events if e["category"] == "WORKOUT" and e.get("start_local")]
    by_pair = {dup_map.get(e["paired_activity"], e["paired_activity"]): e for e in planned if e.get("paired_activity")}
    used: set[str] = set()
    out = []
    for a in acts[acts["date"].dt.date >= since].sort_values("start").itertuples():
        e = by_pair.get(a.uid)
        status = "As planned" if e else "Unplanned"
        if not e:
            day = a.date.date()
            cand = [p for p in planned if _day(p["start_local"]) == day and not p.get("paired_activity") and p["uid"] not in used]
            if cand:
                e, status = cand[0], "Replaced"
        if e:
            used.add(e["uid"])
        load = None if pd.isna(a.training_load) else float(a.training_load)
        out.append({"date": a.start.strftime("%Y-%m-%d"), "uid": a.uid, "name": a.name or "Ride", "kind": a.kind, "hours": float(a.hours), "load": load,
                    "load_per_h": load / a.hours if load and a.hours else None, "planned": e is not None,
                    "planned_name": e.get("name") if e else None, "planned_hours": (e.get("duration_s") or 0) / 3600 if e else None,
                    "planned_load": e.get("load") if e else None,
                    "delta": load - e["load"] if e and e.get("load") and load is not None else None, "status": status})
    for e in planned:
        if e["uid"] not in used and since <= _day(e["start_local"]) < today and not e.get("paired_activity"):
            out.append({"date": e["start_local"][:10], "uid": None, "name": None, "kind": None, "hours": None, "load": None, "load_per_h": None, "planned": True,
                        "planned_name": e.get("name"), "planned_hours": (e.get("duration_s") or 0) / 3600, "planned_load": e.get("load"), "delta": None,
                        "status": "Missed"})
    return sorted(out, key=lambda r: r["date"], reverse=True)


def plan_summary(sessions: list[dict]) -> dict:
    """Plan adherence over a set of sessions."""
    planned = [s for s in sessions if s["planned"]]
    pl, al = sum(s["planned_load"] or 0 for s in planned), sum(s["load"] or 0 for s in planned if s["load"])
    return {"planned": len(planned), "as_planned": sum(s["status"] == "As planned" for s in planned), "replaced": sum(s["status"] == "Replaced" for s in planned),
            "missed": sum(s["status"] == "Missed" for s in planned), "unplanned": sum(s["status"] == "Unplanned" for s in sessions),
            "planned_load": pl, "actual_load_on_planned": al, "load_pct": al / pl * 100 if pl else None}


def zone_groups(rides: pd.DataFrame, weeks: list[pd.Timestamp]) -> pd.DataFrame:
    """Share of time per week at low (Z1-Z2), moderate (Z3) and high (Z4+) intensity from the indoor power zones."""
    rows = []
    for w in weeks:
        r = rides[(rides["date"] >= w) & (rides["date"] < w + pd.Timedelta(days=7)) & rides["power_zone_s"].notna()]
        if r.empty:
            continue
        m = np.array(r["power_zone_s"].tolist(), float).sum(axis=0)
        tot = m.sum()
        if tot:
            rows.append({"week": w, "low": m[:2].sum() / tot * 100, "moderate": m[2] / tot * 100, "high": m[3:].sum() / tot * 100, "hours": tot / 3600})
    return pd.DataFrame(rows)
