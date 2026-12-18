"""Root conftest: NiceGUI user-simulation plugin and a throw-away database seeded with SYNTHETIC rides (tests only)."""
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cia-test-")
os.environ["CYCLING_DB_PATH"] = str(Path(_TMP) / "ui_test.db")
for k in ("INTERVALS_ICU_API_KEY", "INTERVALS_ICU_ATHLETE_ID", "STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN"):
    os.environ.pop(k, None)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

pytest_plugins = ["nicegui.testing.user_plugin"]


def pytest_sessionstart(session):
    """Seed once: 8 indoor rides, 1 outdoor ride with hills, one duplicate pair."""
    from data.database import Database
    from data.preprocessing import clean_streams
    from tests.conftest import indoor_set, make_streams
    db = Database(os.environ["CYCLING_DB_PATH"])
    now = datetime.now().replace(microsecond=0)
    for i, a in enumerate(indoor_set(8)):
        d = (now - timedelta(days=26 - i * 3, hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
        db.upsert_activity({"uid": a["uid"], "source": "intervals", "source_id": a["uid"].split(":")[1], "name": f"Synthetic indoor {i + 1}", "start_local": d,
                            "sport": "VirtualRide", "is_indoor": 1, "duration_s": 3600, "distance_m": 30000, "avg_hr": 138, "max_hr": 170, "avg_power": 190,
                            "np_power": 205, "avg_speed_ms": 8.3, "training_load": 55 + i * 4, "raw": "{}"})
        db.save_streams(a["uid"], a["df"])
    st = make_streams([(2000, 0, 8), (3500, 6, 4), (2000, -5, 10), (3500, 3.5, 5), (2000, 0, 8)], hr=150)
    st["heartrate"] = 150 + 12 * ((st["altitude"] - 100) > 50)          # synthetic HR response to climbing
    d = (now - timedelta(days=1)).strftime("%Y-%m-%dT09:00:00")
    db.upsert_activity({"uid": "intervals:out1", "source": "intervals", "source_id": "out1", "name": "Synthetic outdoor", "start_local": d, "sport": "Ride",
                        "is_indoor": 0, "duration_s": int(st["time"].iloc[-1]), "distance_m": float(st["distance"].iloc[-1]), "elevation_gain_m": 420,
                        "avg_hr": 152, "max_hr": 168, "avg_speed_ms": 6.4, "max_speed_ms": 13, "training_load": 90, "raw": "{}"})
    db.save_streams("intervals:out1", clean_streams(st))
    db.upsert_activity({"uid": "strava:dup", "source": "strava", "source_id": "dup", "name": "Duplicate of outdoor", "start_local": d, "sport": "Ride", "is_indoor": 0,
                        "duration_s": int(st["time"].iloc[-1]), "distance_m": float(st["distance"].iloc[-1]), "raw": "{}"})
    from data.synchronization import find_duplicates
    db.set_duplicates(find_duplicates(db.all_activities()))
    when = (now + timedelta(days=3)).strftime("%Y-%m-%dT07:00:00")
    db.replace_events([{"uid": "intervals:900", "start_local": when, "category": "WORKOUT", "type": "Ride", "name": "Synthetic planned ride", "duration_s": 5400, "load": 80},
                       {"uid": "intervals:901", "start_local": (now + timedelta(days=10)).strftime("%Y-%m-%dT00:00:00"), "category": "RACE_A", "name": "Synthetic race"}],
                      (now - timedelta(days=200)).strftime("%Y-%m-%dT00:00:00"), (now + timedelta(days=200)).strftime("%Y-%m-%dT00:00:00"))
