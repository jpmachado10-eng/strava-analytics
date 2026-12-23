"""Chooses the name of the activity that was actually done.

A ride can exist in several sources and be paired with a planned workout; some platforms name the upload after the plan
(for example "Z2 Endurance" for a day that turned into a race). The name shown is therefore chosen, never blindly copied:
generic default names ("Morning Ride") and the name of a planned workout of the same day lose against a real title,
and a ride that only carries its planned workout's name takes the name of the race scheduled for that day."""
from __future__ import annotations
import re

PLANNED, RACES = "WORKOUT", ("RACE_A", "RACE_B", "RACE_C")
GENERIC = re.compile(r"^((early |late )?(morning|lunch|afternoon|evening|night) )?(virtual |e-?bike |gravel |mountain bike )?ride$", re.I)


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


def resolve_names(acts: list[dict], events: list[dict]) -> dict[str, str | None]:
    """{uid: display name} for every non-duplicate activity. `acts` carry the sources' own names in `source_name` (falling back to `name`)."""
    own = lambda a: a.get("source_name") or a.get("name")
    members: dict[str, list[dict]] = {a["uid"]: [a] for a in acts if not a.get("duplicate_of")}
    for a in acts:
        if a.get("duplicate_of") in members:
            members[a["duplicate_of"]].append(a)
    by_day: dict[str, list[dict]] = {}
    for e in events:
        by_day.setdefault((e.get("start_local") or "")[:10], []).append(e)
    out: dict[str, str | None] = {}
    for uid, group in members.items():
        primary = group[0]
        day = (primary.get("start_local") or "")[:10]
        todays = by_day.get(day, [])
        ids = {a["uid"] for a in group}
        planned = {_norm(e.get("name")) for e in todays if e["category"] == PLANNED and e.get("name")}
        planned |= {_norm(e.get("name")) for e in events if e["category"] == PLANNED and e.get("paired_activity") in ids and e.get("name")}
        names = [own(a) for a in group if own(a)]
        if not names:
            out[uid] = None
            continue
        # higher is better; max() keeps the first (the primary's own name) on ties
        best = max(names, key=lambda n: (not GENERIC.match(n.strip())) * 2 + (_norm(n) not in planned))
        if _norm(best) in planned:
            races = [e for e in todays if e["category"] in RACES and e.get("name")]
            if len(races) == 1:
                best = races[0]["name"]
        out[uid] = best
    return out


def apply_display_names(db) -> None:
    acts = db.all_activities()
    day_lo = min((a["start_local"][:10] for a in acts if a.get("start_local")), default=None)
    events = db.list_events(f"{day_lo}T00:00:00", "2999-01-01T00:00:00") if day_lo else []
    db.set_display_names(resolve_names(acts, events))
