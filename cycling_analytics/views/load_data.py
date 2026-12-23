"""Everything the training-load page shows (runs in a worker thread, no UI code)."""
from __future__ import annotations
from datetime import date, timedelta
import pandas as pd
from analytics import load, stats
from analytics.records import rolling_best
from services import get_db, indoor_dataset, power_rides


def build(weeks: int) -> dict | None:
    db, cfg = get_db(), get_db().load_settings()
    allr = stats.activities_df(db)
    if allr.empty:
        return None
    today = date.today()
    first_week = load.monday(today) - timedelta(weeks=weeks - 1)
    last_week = load.monday(today) + timedelta(weeks=3)                        # the plan for the coming weeks is shown too
    events = db.list_events(f"{first_week}T00:00:00", f"{today + timedelta(days=240)}T23:59:59")
    fit = load.fitness_series(load.daily_loads(allr, today))
    wk = load.weekly_table(allr, events, fit, first_week, last_week, today)
    dup_map = {a["uid"]: a["duplicate_of"] for a in db.all_activities() if a["duplicate_of"]}
    sessions = load.session_table(allr, events, first_week, today, dup_map)
    races = [e for e in events if e["category"].startswith("RACE") and _d(e) >= today]
    horizon = min(max([_d(r) for r in races[:1]] + [today + timedelta(days=56)]), today + timedelta(days=180))
    proj = load.project_fitness(fit, events, today, horizon)
    since = pd.Timestamp(first_week)
    ds = indoor_dataset(db, cfg, days=weeks * 7 + 7)
    rides = ds["rides"]
    zones = load.zone_groups(rides, list(wk["week"])) if not rides.empty and "power_zone_s" in rides else pd.DataFrame()
    ef = rides[rides["ef"].notna() & (rides["date"] >= since)][["date", "ef"]] if not rides.empty and "ef" in rides else pd.DataFrame()
    pr = power_rides(db, cfg, "All")["rides"]
    eftp = [p for p in rolling_best(pr, 1200, 42) if p["date"] >= first_week.isoformat()]
    return {"today": today, "weeks": weeks, "all": allr, "events": events, "fit": fit, "proj": proj, "weekly": wk, "sessions": sessions, "races": races,
            "summary": load.plan_summary([s for s in sessions if s["date"] < today.isoformat()]), "zones": zones, "ef": ef, "eftp": eftp,
            "n_no_load": int(allr[allr["date"] >= since]["training_load"].isna().sum()), "n_events": len(events), "ftp": ds.get("ftp")}


def _d(e: dict) -> date:
    return date.fromisoformat(e["start_local"][:10])
