from datetime import date
import pandas as pd
from analytics import load, records as rec
from data.naming import resolve_names


# ------------------------------------------------------------------------------------------------ names
def act(uid, name, day="2026-12-22", source="intervals", dup=None):
    return {"uid": uid, "name": name, "source_name": name, "start_local": f"{day}T18:00:00", "source": source, "duplicate_of": dup}


def ev(uid, cat, name, day="2026-12-22", paired=None):
    return {"uid": uid, "category": cat, "name": name, "start_local": f"{day}T00:00:00", "paired_activity": paired}


def test_name_is_the_real_title_not_the_planned_workout_or_a_default():
    acts = [act("i1", "Z2 Endurance (60')"), act("s1", "Italia Cup - week 8", "2026-12-22", "strava", dup="i1"),
            act("i2", "Maia Road Cycling", "2026-12-08"), act("s2", "Morning Ride", "2026-12-08", "strava", dup="i2")]
    names = resolve_names(acts, [ev("w", "WORKOUT", "Z2 Endurance (60')")])
    assert names == {"i1": "Italia Cup - week 8", "i2": "Maia Road Cycling"}       # the planned name loses to the real one; a generic default loses to a real one


def test_ride_that_only_carries_the_planned_name_takes_the_race_of_the_day():
    acts = [act("i1", "Z2 Endurance (60')")]
    events = [ev("w", "WORKOUT", "Z2 Endurance (60')"), ev("r", "RACE_B", "Italia Cup - week 8")]
    assert resolve_names(acts, events) == {"i1": "Italia Cup - week 8"}
    assert resolve_names(acts, events[:1]) == {"i1": "Z2 Endurance (60')"}          # no race that day: keep the name it has
    assert resolve_names([act("i1", "My own title")], events) == {"i1": "My own title"}


# ------------------------------------------------------------------------------------------------ records
def ride(uid, day, mmp, season=None, kind="Indoor"):
    return {"uid": uid, "date": day, "name": uid, "kind": kind, "season": season or rec.season_of(day), "mmp": {str(k): [v, 140] for k, v in mmp.items()}}


RIDES = [ride("a", "2025-11-01", {5: 900, 60: 500, 300: 330, 1200: 280}), ride("b", "2025-12-01", {5: 850, 60: 520, 300: 320}),
         ride("c", "2026-02-01", {5: 880, 60: 540, 300: 345, 1200: 290, 3600: 250}), ride("d", "2026-12-01", {5: 910, 300: 340})]


def test_seasons_follow_the_configured_start_month():
    assert rec.season_of("2026-12-01") == "2026" and rec.season_of("2026-12-01", 11) == "2026/27" and rec.season_of("2026-02-01", 11) == "2025/26"
    assert rec.season_range("2025/26", 11) == ("2025-11-01", "2026-10-31") and rec.season_range("2026") == ("2026-01-01", "2026-12-31")


def test_best_efforts_per_season_and_custom_range():
    assert {d: b["power"] for d, b in rec.best_efforts(RIDES).items()} == {5: 910, 60: 540, 300: 345, 1200: 290, 3600: 250}
    assert rec.best_efforts(RIDES, season="2025")[300]["uid"] == "a" and rec.best_efforts(RIDES, season="2026")[5]["uid"] == "d"
    r = rec.best_efforts(RIDES, since="2025-12-01", until="2026-02-01")                 # dates are inclusive
    assert r[5]["uid"] == "c" and r[60]["uid"] == "c" and 3600 in r
    assert rec.best_efforts(RIDES, since="2027-01-01") == {}


def test_record_history_and_recent_new_prs():
    h = rec.record_history(RIDES)
    five = [x for x in h if x["duration"] == 5]
    assert [(x["uid"], x["power"], x["previous"]) for x in five] == [("a", 900, None), ("d", 910, 900)]
    assert set(rec.recent_records(h, date(2026, 12, 10), 30)) == {5}                    # only the 5 s record was beaten within 30 days (d's 5 min is below c's)
    assert rec.recent_records(h, date(2027, 6, 1), 30) == {}


def test_comparison_and_insights_point_to_the_weak_durations():
    all_time = rec.best_efforts(RIDES)
    current = rec.best_efforts(RIDES, since="2026-12-01")
    prev = rec.best_efforts(RIDES, since="2026-01-01", until="2026-11-30")
    c = {r["duration"]: r for r in rec.compare(current, all_time)}
    assert c[5]["pct"] == 100 and c[60]["pct"] is None
    assert rec.previous_period("2026-12-01", "2026-12-30") == ("2026-11-01", "2026-11-30")
    text = " ".join(rec.insights(current, all_time, prev, date(2026, 12, 20)))
    assert "No effort of these lengths" in text and "Records older than" in text
    shape = rec.shape_by_period({"2025": rec.best_efforts(RIDES, season="2025")})
    assert shape[0]["1200"] == 100 and round(shape[0]["300"]) == 118


# ------------------------------------------------------------------------------------------------ load
def acts_df(rows):
    d = pd.DataFrame(rows)
    d["start"] = pd.to_datetime(d["start"])
    d["date"] = d["start"].dt.normalize()
    d["hours"] = d["hours"].astype(float)
    return d


def test_weekly_plan_vs_actual_and_ramp():
    acts = acts_df([{"uid": f"r{i}", "name": f"r{i}", "start": f"2026-11-{2 + i:02d}T18:00:00", "hours": 1, "training_load": 60.0, "kind": "Indoor"} for i in range(28)])
    events = [{"uid": "p1", "category": "WORKOUT", "start_local": "2026-11-09T00:00:00", "load": 100, "duration_s": 3600, "name": "p", "paired_activity": None},
              {"uid": "p2", "category": "WORKOUT", "start_local": "2026-11-10T00:00:00", "load": 100, "duration_s": 3600, "name": "p", "paired_activity": None}]
    today = date(2026, 12, 1)
    fit = load.fitness_series(load.daily_loads(acts, today))
    assert fit["ctl"].iloc[0] == 60                                                     # seeded with the average load, not zero
    w = load.weekly_table(acts, events, fit, date(2026, 11, 2), date(2026, 11, 29), today).set_index("week")
    wk = w.loc[pd.Timestamp("2026-11-09")]
    assert wk["load"] == 420 and wk["planned_load"] == 200 and wk["planned_sessions"] == 2 and round(wk["compliance"]) == 210
    assert abs(wk["ramp"]) < 1                                                          # a constant load of 60 a day leaves fitness flat


def test_sessions_pair_replace_or_miss_the_planned_workouts():
    acts = acts_df([{"uid": "intervals:1", "name": "Planned ride", "start": "2026-12-14T18:00:00", "hours": 1, "training_load": 55.0, "kind": "Indoor"},
                    {"uid": "intervals:2", "name": "Italia Cup", "start": "2026-12-15T18:00:00", "hours": 1, "training_load": 101.0, "kind": "Indoor"},
                    {"uid": "intervals:3", "name": "Extra", "start": "2026-12-16T18:00:00", "hours": 1, "training_load": 30.0, "kind": "Indoor"}])
    plan = lambda uid, day, paired=None: {"uid": uid, "category": "WORKOUT", "start_local": f"{day}T00:00:00", "name": "Z2 " + uid, "load": 50, "duration_s": 3600, "paired_activity": paired}
    events = [plan("e1", "2026-12-14", "strava:9"), plan("e2", "2026-12-15"), plan("e3", "2026-12-17"), plan("e4", "2026-12-30")]
    rows = load.session_table(acts, events, date(2026, 12, 1), date(2026, 12, 20), {"strava:9": "intervals:1"})
    status = {r["uid"] or r["planned_name"]: r["status"] for r in rows}
    assert status == {"intervals:1": "As planned", "intervals:2": "Replaced", "intervals:3": "Unplanned", "Z2 e3": "Missed"}   # e4 is in the future
    assert next(r for r in rows if r["uid"] == "intervals:2")["delta"] == 51
    s = load.plan_summary(rows)
    assert (s["planned"], s["as_planned"], s["replaced"], s["missed"], s["unplanned"]) == (3, 1, 1, 1, 1)


def test_projection_follows_the_planned_load_after_today():
    acts = acts_df([{"uid": f"r{i}", "name": "r", "start": f"2026-11-{1 + i:02d}T18:00:00", "hours": 1, "training_load": 50.0, "kind": "Indoor"} for i in range(20)])
    today = date(2026, 11, 20)
    fit = load.fitness_series(load.daily_loads(acts, today))
    ev = [{"category": "WORKOUT", "start_local": "2026-11-22T00:00:00", "load": 300}]
    p = load.project_fitness(fit, ev, today, date(2026, 11, 25))
    assert p["date"].iloc[0] == pd.Timestamp("2026-11-21") and len(p) == 5
    assert p["atl"].iloc[2] > p["atl"].iloc[1] + 20 and p["ctl"].iloc[2] > p["ctl"].iloc[1]                          # the 300 TSS day on the 22nd shows up the day after
