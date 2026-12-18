import json
import pandas as pd
from config import Settings
from data.database import Database
from data.synchronization import find_duplicates
from data.connectors.intervals import IntervalsConnector
from data.connectors.strava import StravaConnector


def act(uid, source, sid, start, dist=50000, dur=7200, indoor=0, **kw):
    return {"uid": uid, "source": source, "source_id": sid, "name": uid, "start_local": start, "sport": "Ride",
            "is_indoor": indoor, "duration_s": dur, "distance_m": dist, "has_streams": 0, "raw": "{}", **kw}


def test_dedupe_by_stable_id_even_when_times_differ():
    a = act("intervals:1", "intervals", "1", "2026-12-01T08:00:00", raw=json.dumps({"strava_id": 99}))
    b = act("strava:99", "strava", "99", "2026-12-01T08:09:00")
    assert find_duplicates([a, b]) == {"strava:99": "intervals:1"}


def test_dedupe_by_time_and_distance():
    a, b = act("intervals:1", "intervals", "1", "2026-12-01T08:00:00"), act("strava:2", "strava", "2", "2026-12-01T08:00:40", dist=50400)
    assert len(find_duplicates([a, b])) == 1


def test_similar_name_alone_is_not_a_duplicate():
    a = act("intervals:1", "intervals", "1", "2026-12-01T08:00:00")
    b = act("strava:2", "strava", "2", "2026-12-02T08:00:00")
    c = act("strava:3", "strava", "3", "2026-12-01T08:00:30", dist=30000)   # same start, very different distance
    assert find_duplicates([a, b, c]) == {}


def test_primary_prefers_activity_with_streams():
    a = act("intervals:1", "intervals", "1", "2026-12-01T08:00:00")
    b = act("strava:2", "strava", "2", "2026-12-01T08:00:10", has_streams=1)
    assert find_duplicates([a, b]) == {"intervals:1": "strava:2"}


def test_database_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    db.upsert_activity(act("intervals:1", "intervals", "1", "2026-12-01T08:00:00", indoor=1, avg_hr=140))
    db.upsert_activity(act("intervals:2", "intervals", "2", "2026-12-02T08:00:00", indoor=0))
    db.upsert_activity(act("intervals:1", "intervals", "1", "2026-12-01T08:00:00", indoor=1, avg_hr=150))  # update
    assert len(db.list_activities(True)) == 1 and db.list_activities(True).iloc[0]["avg_hr"] == 150
    db.save_streams("intervals:1", pd.DataFrame({"time": [0, 1], "heartrate": [100, 110]}))
    assert db.load_streams("intervals:1")["heartrate"].tolist() == [100, 110] and db.load_streams("x") is None
    assert db.get_activity("intervals:1")["has_streams"] == 1
    db.set_duplicates({"intervals:2": "intervals:1"})
    assert db.list_activities(False).empty and len(db.list_activities(False, include_duplicates=True)) == 1


def test_settings_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    assert db.load_settings().calibration_days == 30
    db.save_settings(Settings(rider_weight_kg=70.0, asc_thr=3.0))
    s = db.load_settings()
    assert s.rider_weight_kg == 70.0 and s.asc_thr == 3.0 and s.max_hr is None


def test_connector_normalization_skips_stubs_and_flags_indoor():
    assert IntervalsConnector.normalize({"id": "i1", "start_date_local": "2026-12-01T08:00:00"}) is None   # no type
    a = IntervalsConnector.normalize({"id": "i2", "type": "VirtualRide", "start_date_local": "2026-12-01T08:00:00",
                                      "icu_average_watts": 180, "moving_time": 3000})
    assert a["is_indoor"] == 1 and a["avg_power"] == 180
    s = StravaConnector.normalize({"id": 5, "sport_type": "Ride", "start_date_local": "2026-12-01T08:00:00Z",
                                   "average_watts": 170, "device_watts": False})
    assert s["avg_power"] is None            # Strava's estimated watts must not be treated as measured


def test_defaults_include_weights_and_stored_nulls_do_not_override_them(tmp_path):
    s = Settings()
    assert s.rider_weight_kg == 82.0 and s.bike_weight_kg == 8.5 and s.equipment_weight_kg is None
    db = Database(tmp_path / "t.db")
    db.set_meta("settings", json.dumps({"rider_weight_kg": None, "bike_weight_kg": None, "max_hr": None, "asc_thr": 3.0}))
    r = db.load_settings()
    assert r.rider_weight_kg == 82.0 and r.bike_weight_kg == 8.5 and r.asc_thr == 3.0 and r.max_hr is None


def test_profile_parsing_picks_the_cycling_sport_settings():
    from data.connectors.intervals import parse_profile
    p = parse_profile([{"types": ["Run"], "ftp": None, "max_hr": 190}, {"types": ["VirtualRide", "Ride"], "ftp": 251, "indoor_ftp": 245, "max_hr": 186, "lthr": 170}])
    assert p == {"ftp": 251, "indoor_ftp": 245, "max_hr": 186, "lthr": 170}
    assert parse_profile([{"types": ["Run"], "ftp": 300}]) == {"ftp": None, "indoor_ftp": None, "max_hr": None, "lthr": None}


def test_ftp_and_max_hr_default_to_intervals_unless_overridden(tmp_path):
    from services import effective_ftp, effective_max_hr
    db = Database(tmp_path / "t.db")
    db.set_meta("athlete_profile", json.dumps({"ftp": 251, "max_hr": 186, "fetched_at": "2026-12-01 08:00"}))
    assert effective_ftp(db, Settings()) == (251.0, "from Intervals.icu") and effective_max_hr(db, Settings()) == (186.0, "from Intervals.icu")
    assert effective_ftp(db, Settings(ftp_w=240))[0] == 240 and effective_max_hr(db, Settings(max_hr=190))[0] == 190


def test_saving_the_intervals_value_keeps_following_intervals():
    from services import athlete_settings
    prof = {"ftp": 251, "max_hr": 186}
    d = athlete_settings(Settings(equipment_weight_kg=1.5), prof, 82, 9.0, 251, 190)
    assert d["ftp_w"] is None and d["max_hr"] == 190.0                      # same as Intervals -> follow it; different -> manual override
    assert d["bike_weight_kg"] == 9.0 and d["equipment_weight_kg"] is None  # one combined input replaces the two weights


def test_events_replace_window_and_normalization(tmp_path):
    from data.connectors.intervals import IntervalsConnector
    db = Database(tmp_path / "t.db")
    ev = lambda i, day, cat="WORKOUT", **kw: IntervalsConnector.normalize_event({"id": i, "start_date_local": f"{day}T00:00:00", "category": cat, "name": f"e{i}", **kw})
    assert ev(9, "2026-12-20", "SET_EFTP") is None                          # bookkeeping entries are not calendar items
    w = ev(1, "2026-12-20", moving_time=3600, icu_training_load=70, paired_activity_id="i5")
    assert w["duration_s"] == 3600 and w["load"] == 70 and w["paired_activity"] == "intervals:i5"
    db.replace_events([w, ev(2, "2026-12-22", "RACE_A")], "2026-12-01T00:00:00", "2027-01-01T00:00:00")
    db.replace_events([ev(2, "2026-12-22", "RACE_A")], "2026-12-01T00:00:00", "2027-01-01T00:00:00")   # event 1 was deleted upstream
    assert [e["name"] for e in db.list_events("2026-12-01T00:00:00", "2026-12-31T23:59:59")] == ["e2"]


def test_activity_list_rows_hide_duplicates_and_filter(tmp_path):
    from views.activity_data import list_rows
    db = Database(tmp_path / "t.db")
    now = __import__("datetime").datetime.now()
    day = lambda n: (now - __import__("datetime").timedelta(days=n)).strftime("%Y-%m-%dT07:30:00")
    db.upsert_activity(act("intervals:1", "intervals", "1", day(2), indoor=1, name="Zwift"))
    db.upsert_activity(act("intervals:2", "intervals", "2", day(3), indoor=0, elevation_gain_m=800, name="Hills"))
    db.upsert_activity(act("strava:3", "strava", "3", day(3), indoor=0, name="Hills (Strava)"))
    db.set_duplicates({"strava:3": "intervals:2"})
    rows = list_rows(db)
    assert [r["uid"] for r in rows] == ["intervals:1", "intervals:2"]        # newest first, duplicate hidden
    assert rows[1]["km"] == 50.0 and rows[1]["elev"] == 800 and rows[0]["elev"] is None and rows[0]["kind"] == "Indoor"
    assert [r["uid"] for r in list_rows(db, kind="Outdoor")] == ["intervals:2"]
    assert [r["uid"] for r in list_rows(db, query="zwi")] == ["intervals:1"] and list_rows(db, days=1) == []
