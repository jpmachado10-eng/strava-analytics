"""Personal records and power-curve comparisons from per-ride mean-maximal power. Pure functions, no UI.

A ride is a dict {uid, date 'YYYY-MM-DD', name, kind 'Indoor'|'Outdoor', season, mmp} where mmp maps a duration in seconds (as str) to [watts, hr]."""
from __future__ import annotations
from datetime import date, datetime, timedelta

PR_DURATIONS = [5, 15, 30, 60, 120, 300, 600, 900, 1200, 1800, 2700, 3600]


def duration_label(s: int) -> str:
    return f"{s} s" if s < 60 else f"{s // 60} min"


def season_of(day: str, start_month: int = 1) -> str:
    """Season of a 'YYYY-MM-DD' date: the calendar year ('2026') or, when seasons start later in the year, '2025/26'."""
    y, m = int(day[:4]), int(day[5:7])
    if start_month <= 1:
        return str(y)
    s = y if m >= start_month else y - 1
    return f"{s}/{str(s + 1)[2:]}"


def season_range(label: str, start_month: int = 1) -> tuple[str, str]:
    """First and last day (inclusive) of a season label."""
    y = int(label[:4])
    if start_month <= 1:
        return f"{y}-01-01", f"{y}-12-31"
    end = date(y + 1, start_month, 1) - timedelta(days=1)
    return f"{y}-{start_month:02d}-01", end.isoformat()


def best_efforts(rides: list[dict], durations=PR_DURATIONS, since: str | None = None, until: str | None = None, season: str | None = None) -> dict[int, dict]:
    """Best power per duration among the rides inside the filter (dates inclusive). {duration: {power, hr, uid, date, name, kind}}."""
    out: dict[int, dict] = {}
    for r in rides:
        if (since and r["date"] < since) or (until and r["date"] > until) or (season and r["season"] != season):
            continue
        for d in durations:
            v = (r.get("mmp") or {}).get(str(d))
            if v and (d not in out or v[0] > out[d]["power"]):
                out[d] = {"power": v[0], "hr": v[1], "uid": r["uid"], "date": r["date"], "name": r["name"], "kind": r.get("kind")}
    return out


def record_history(rides: list[dict], durations=PR_DURATIONS) -> list[dict]:
    """Every time an all-time record was broken, oldest first: {duration, power, previous, date, uid, name}."""
    best: dict[int, float] = {}
    out = []
    for r in sorted(rides, key=lambda r: r["date"]):
        for d in durations:
            v = (r.get("mmp") or {}).get(str(d))
            if v and v[0] > best.get(d, 0):
                out.append({"duration": d, "power": v[0], "previous": best.get(d), "date": r["date"], "uid": r["uid"], "name": r["name"]})
                best[d] = v[0]
    return out


def recent_records(history: list[dict], today: date, days: int = 30) -> dict[int, dict]:
    """The latest record per duration if it was set within the last `days` days."""
    since = (today - timedelta(days=days)).isoformat()
    last: dict[int, dict] = {}
    for h in history:
        last[h["duration"]] = h
    return {d: h for d, h in last.items() if h["date"] >= since}


def compare(current: dict[int, dict], reference: dict[int, dict], durations=PR_DURATIONS) -> list[dict]:
    """Period against a reference (previous period, or the all-time bests): watts, difference and percentage per duration."""
    rows = []
    for d in durations:
        c, r = current.get(d), reference.get(d)
        rows.append({"duration": d, "current": c["power"] if c else None, "reference": r["power"] if r else None,
                     "delta": c["power"] - r["power"] if c and r else None, "pct": c["power"] / r["power"] * 100 if c and r else None})
    return rows


def previous_period(since: str, until: str) -> tuple[str, str]:
    """The period of equal length immediately before [since, until]."""
    a, b = date.fromisoformat(since), date.fromisoformat(until)
    n = (b - a).days + 1
    return (a - timedelta(days=n)).isoformat(), (a - timedelta(days=1)).isoformat()


def days_since(best: dict[int, dict], today: date) -> dict[int, int]:
    return {d: (today - date.fromisoformat(b["date"])).days for d, b in best.items()}


def progression(rides: list[dict], duration: int) -> list[dict]:
    """Best power at one duration per ride over time, with the running record: [{date, power, record, name}]."""
    out, rec = [], 0.0
    for r in sorted(rides, key=lambda r: r["date"]):
        v = (r.get("mmp") or {}).get(str(duration))
        if v:
            rec = max(rec, v[0])
            out.append({"date": r["date"], "power": v[0], "record": rec, "name": r["name"], "uid": r["uid"]})
    return out


def rolling_best(rides: list[dict], duration: int, window_days: int = 42) -> list[dict]:
    """Best power at `duration` over the trailing `window_days` days, evaluated at every ride: [{date, power}]."""
    pts = [(datetime.fromisoformat(r["date"]), r["mmp"][str(duration)][0]) for r in sorted(rides, key=lambda r: r["date"]) if (r.get("mmp") or {}).get(str(duration))]
    out = []
    for t, _ in pts:
        w = [p for u, p in pts if t - timedelta(days=window_days) < u <= t]
        out.append({"date": t.date().isoformat(), "power": max(w)})
    return out


def shape_by_period(bests: dict[str, dict[int, dict]], reference_s: int = 1200, durations=PR_DURATIONS) -> list[dict]:
    """Each period's best power at every duration as a percentage of that period's own 20-minute power (the shape of the curve, independent of fitness level)."""
    rows = []
    for label, best in bests.items():
        ref = best.get(reference_s)
        if ref:
            rows.append({"period": label, **{str(d): best[d]["power"] / ref["power"] * 100 for d in durations if d in best}})
    return rows


def insights(current: dict[int, dict], all_time: dict[int, dict], previous: dict[int, dict], today: date, stale_days: int = 120) -> list[str]:
    """Plain-language findings about where the selected period stands. Everything is relative to the rider's own history."""
    notes = []
    vs_all = [r for r in compare(current, all_time) if r["pct"] is not None]
    gaps = sorted((r for r in vs_all if r["pct"] < 95), key=lambda r: r["pct"])[:3]
    for r in gaps:
        age = (today - date.fromisoformat(all_time[r["duration"]]["date"])).days
        notes.append(f"{duration_label(r['duration'])}: {r['pct']:.0f}% of your record ({r['current']:.0f} vs {r['reference']:.0f} W, set {age} days ago). "
                     "This is where you are furthest from your best: train it, or test it with a maximal effort.")
    for r in sorted((r for r in compare(current, previous) if r["delta"] is not None and r["pct"] >= 102), key=lambda r: -r["pct"])[:3]:
        notes.append(f"{duration_label(r['duration'])} improved by {r['delta']:.0f} W ({r['pct'] - 100:.0f}%) over the previous period.")
    for r in sorted((r for r in compare(current, previous) if r["delta"] is not None and r["pct"] <= 97), key=lambda r: r["pct"])[:3]:
        notes.append(f"{duration_label(r['duration'])} dropped by {-r['delta']:.0f} W ({100 - r['pct']:.0f}%) against the previous period.")
    stale = [d for d, n in days_since(all_time, today).items() if n > stale_days and d in PR_DURATIONS]
    if stale:
        notes.append("Records older than " + f"{stale_days} days (not challenged recently): " + ", ".join(duration_label(d) for d in sorted(stale)) + ".")
    missing = [d for d in PR_DURATIONS if d not in current]
    if missing and current:
        notes.append("No effort of these lengths in the period: " + ", ".join(duration_label(d) for d in missing) + ".")
    if 1200 in current and 3600 in current:
        notes.append(f"Your 60-minute power is {current[3600]['power'] / current[1200]['power'] * 100:.0f}% of your 20-minute power in this period (endurance of your threshold power; "
                     "a higher share means better sustained power).")
    return notes
