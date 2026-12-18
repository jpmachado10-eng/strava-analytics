"""Intervals.icu REST API (API key, basic auth). Primary source: it holds the Garmin uploads with full streams."""
from __future__ import annotations
import json, os
import pandas as pd
from .base import MissingCredentials, RIDE_TYPES, STREAM_COLS, get_json

BASE = "https://intervals.icu/api/v1"
# bookkeeping categories (eFTP changes, fitness resets, season markers) are not calendar entries worth showing
EVENT_CATEGORIES = {"WORKOUT", "RACE_A", "RACE_B", "RACE_C", "NOTE", "PLAN", "HOLIDAY", "SICK", "INJURED", "TARGET"}


def parse_profile(sport_settings: list[dict]) -> dict:
    """FTP and max HR for cycling from Intervals.icu sport settings (the entry whose types include a ride type)."""
    rides = [s for s in sport_settings or [] if set(s.get("types") or []) & RIDE_TYPES]
    pick = next((s for s in rides if s.get("ftp")), rides[0] if rides else {})
    return {"ftp": pick.get("ftp") or None, "indoor_ftp": pick.get("indoor_ftp") or None,
            "max_hr": pick.get("max_hr") or None, "lthr": pick.get("lthr") or None}


class IntervalsConnector:
    name = "intervals"

    def __init__(self, api_key: str | None = None, athlete_id: str | None = None):
        self.key = api_key or os.getenv("INTERVALS_ICU_API_KEY")
        self.athlete = athlete_id or os.getenv("INTERVALS_ICU_ATHLETE_ID")

    def configured(self) -> bool:
        return bool(self.key and self.athlete)

    def _get(self, path: str, **params):
        if not self.configured():
            raise MissingCredentials("Set INTERVALS_ICU_API_KEY and INTERVALS_ICU_ATHLETE_ID in .env")
        return get_json(f"{BASE}{path}", auth=("API_KEY", self.key), params=params)

    def list_activities(self, oldest: str, newest: str) -> list[dict]:
        rows = self._get(f"/athlete/{self.athlete}/activities", oldest=oldest, newest=newest)
        return [a for a in (self.normalize(r) for r in rows) if a]

    @staticmethod
    def normalize(r: dict) -> dict | None:
        if r.get("type") not in RIDE_TYPES or not r.get("start_date_local"):
            return None  # skips empty stub entries (no type) that Strava-linked imports can create
        return {
            "uid": f"intervals:{r['id']}", "source": "intervals", "source_id": str(r["id"]),
            "name": r.get("name"), "start_local": str(r["start_date_local"])[:19], "sport": r.get("type"),
            "is_indoor": int(bool(r.get("trainer")) or r.get("type") == "VirtualRide"),
            "duration_s": r.get("moving_time") or r.get("elapsed_time"),
            "distance_m": r.get("distance"),
            "elevation_gain_m": r.get("total_elevation_gain"),
            "avg_hr": r.get("average_heartrate"), "max_hr": r.get("max_heartrate"),
            "avg_power": r.get("icu_average_watts") or r.get("average_watts"),
            "np_power": r.get("icu_weighted_avg_watts"),
            "avg_speed_ms": r.get("average_speed"), "max_speed_ms": r.get("max_speed"),
            "training_load": r.get("icu_training_load"),
            "raw": json.dumps({"strava_id": r.get("strava_id")}),
        }

    # calendar events (planned workouts, races, notes...) ---------------------------------------------------------
    def list_events(self, oldest: str, newest: str) -> list[dict]:
        rows = self._get(f"/athlete/{self.athlete}/events", oldest=oldest[:10], newest=newest[:10])
        return [e for e in (self.normalize_event(r) for r in rows) if e]

    @staticmethod
    def normalize_event(r: dict) -> dict | None:
        if r.get("category") not in EVENT_CATEGORIES or not r.get("start_date_local"):
            return None
        paired = r.get("paired_activity_id")
        return {
            "uid": f"intervals:{r['id']}", "start_local": str(r["start_date_local"])[:19],
            "end_local": str(r["end_date_local"])[:19] if r.get("end_date_local") else None,
            "category": r["category"], "type": r.get("type"), "name": r.get("name"), "description": r.get("description"),
            "duration_s": r.get("moving_time") or r.get("time_target"),
            "distance_m": r.get("distance") or r.get("distance_target"),
            "load": r.get("icu_training_load") or r.get("load_target"),
            "indoor": int(bool(r.get("indoor"))), "paired_activity": f"intervals:{paired}" if paired else None,
        }

    # athlete profile (FTP, max HR) --------------------------------------------------------------------------------
    def athlete_profile(self) -> dict:
        try:
            settings = self._get(f"/athlete/{self.athlete}/sport-settings")
        except Exception:                      # older API shape: the settings are embedded in the athlete record
            settings = self._get(f"/athlete/{self.athlete}").get("sportSettings", [])
        return parse_profile(settings)

    def fetch_streams(self, source_id: str) -> pd.DataFrame | None:
        payload = self._get(f"/activity/{source_id}/streams.json", types=",".join(STREAM_COLS))
        items = payload if isinstance(payload, list) else payload.get("streams", [])
        cols = {i["type"]: i["data"] for i in items if i.get("type") in STREAM_COLS and i.get("data")}
        if "time" not in cols:
            return None
        return pd.DataFrame({k: pd.Series(v) for k, v in cols.items()})
