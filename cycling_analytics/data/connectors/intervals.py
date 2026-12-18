"""Intervals.icu REST API (API key, basic auth). Primary source: it holds the Garmin uploads with full streams."""
from __future__ import annotations
import json, os
import pandas as pd
from .base import MissingCredentials, RIDE_TYPES, STREAM_COLS, get_json

BASE = "https://intervals.icu/api/v1"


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

    def fetch_streams(self, source_id: str) -> pd.DataFrame | None:
        payload = self._get(f"/activity/{source_id}/streams.json", types=",".join(STREAM_COLS))
        items = payload if isinstance(payload, list) else payload.get("streams", [])
        cols = {i["type"]: i["data"] for i in items if i.get("type") in STREAM_COLS and i.get("data")}
        if "time" not in cols:
            return None
        return pd.DataFrame({k: pd.Series(v) for k, v in cols.items()})
