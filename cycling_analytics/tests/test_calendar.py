from datetime import date
import pandas as pd
from views.calendar_data import build_month, month_weeks, ride_summary


def ride(uid, day, **kw):
    return {"uid": uid, "start_local": f"{day}T08:00:00", "name": uid, "is_indoor": 0, "duration_s": 3600, "distance_m": 30000, "elevation_gain_m": 400,
            "training_load": 50, "duplicate_of": None, **kw}


def event(uid, day, cat="WORKOUT", **kw):
    return {"uid": uid, "start_local": f"{day}T00:00:00", "category": cat, "name": uid, "duration_s": 5400, "load": 80, "paired_activity": None, **kw}


def test_month_weeks_are_monday_first_and_cover_the_month():
    w = month_weeks(date(2026, 12, 1))
    assert w[0][0] == date(2026, 11, 30) and w[-1][-1] == date(2027, 1, 3) and all(len(x) == 7 for x in w) and w[0][0].weekday() == 0
    assert month_weeks(date(2027, 2, 1))[0][0] == date(2027, 2, 1) and len(month_weeks(date(2027, 2, 1))) == 4


def test_calendar_places_rides_and_planned_events_and_summarises_weeks():
    today = date(2026, 12, 16)
    rides = [ride("r1", "2026-12-14"), ride("r2", "2026-12-14", is_indoor=1, avg_power=190, duplicate_of="r1"), ride("r3", "2026-12-15", is_indoor=1, avg_power=190)]
    events = [event("done", "2026-12-15", paired_activity="r3"), event("w1", "2026-12-17"), event("race", "2026-12-20", "RACE_A"), event("w2", "2026-12-18", duration_s=3600, load=40)]
    m = build_month(rides, events, date(2026, 12, 1), today)
    assert [a["uid"] for a in m["days"][date(2026, 12, 14)]["rides"]] == ["r1"]                      # duplicate hidden
    assert [e["uid"] for e in m["days"][date(2026, 12, 15)]["events"]] == []                          # planned workout that was ridden is not shown twice
    assert [e["uid"] for e in m["days"][date(2026, 12, 20)]["events"]] == ["race"]
    week = m["summaries"][2]                                                                          # 14-20 Dec
    assert week["rides"] == 2 and week["hours"] == 2 and week["km"] == 60 and week["elev"] == 400 and week["load"] == 100
    assert week["planned"] == 2 and week["planned_hours"] == 2.5 and week["planned_load"] == 120      # only future planned workouts, not the race
    assert m["totals"]["rides"] == 2 and m["totals"]["planned"] == 2


def test_past_planned_workout_replaced_by_another_ride_is_not_shown():
    today = date(2026, 12, 23)
    race = ride("race", "2026-12-22", is_indoor=1, name="Italia Cup")
    events = [event("plan", "2026-12-22"), event("missed", "2026-12-21"), event("next", "2026-12-24")]
    days = build_month([race], events, date(2026, 12, 1), today)["days"]
    assert [e["uid"] for e in days[date(2026, 12, 22)]["events"]] == []                 # the race was ridden instead of the planned session
    assert [e["uid"] for e in days[date(2026, 12, 21)]["events"]] == ["missed"]         # no ride that day: still shown as planned
    assert [e["uid"] for e in days[date(2026, 12, 24)]["events"]] == ["next"]


def test_week_summary_reports_fitness_up_to_today():
    days = pd.date_range("2026-11-01", "2026-12-20")
    fc = pd.DataFrame({"date": days, "ctl": range(len(days)), "atl": 0.0, "tsb": 1.0})
    m = build_month([], [], date(2026, 12, 1), date(2026, 12, 16), fc)
    assert m["summaries"][2]["ctl"] == float(list(days).index(pd.Timestamp("2026-12-16")))            # the current week reports today's value
    assert m["summaries"][3]["ctl"] is None


def test_ride_summary_differs_for_indoor_and_outdoor():
    assert ride_summary(ride("a", "2026-12-01")) == "1:00 · 30.0 km · 400 m · 50 TSS"
    assert ride_summary(ride("a", "2026-12-01", is_indoor=1, avg_power=190)) == "1:00 · 30.0 km · 190 W · 50 TSS"
