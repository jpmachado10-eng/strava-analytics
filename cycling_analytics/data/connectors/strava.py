"""Strava API (OAuth refresh token). Secondary source; mainly useful for segments in later phases."""
from __future__ import annotations
import json, os
from datetime import datetime
import pandas as pd
import requests
from .base import MissingCredentials, RIDE_TYPES, STREAM_COLS, get_json

API = "https://www.strava.com/api/v3"


class StravaConnector:
    name = "strava"

    def __init__(self, db=None):
        self.db = db
        self.cid = os.getenv("STRAVA_CLIENT_ID")
        self.secret = os.getenv("STRAVA_CLIENT_SECRET")
        self._access = None

    def _refresh_token(self) -> str | None:
        """The .env token wins whenever it changed. A rotated token saved by a previous run is only
        used while it still descends from the current .env token."""
        env = os.getenv("STRAVA_REFRESH_TOKEN")
        if self.db:
            saved, origin = self.db.get_meta("strava_refresh_token"), self.db.get_meta("strava_token_origin")
            if saved and origin == env:
                return saved
        return env

    def configured(self) -> bool:
        return bool(self.cid and self.secret and self._refresh_token())

    def _token(self) -> str:
        if not self.configured():
            raise MissingCredentials("Set STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, STRAVA_REFRESH_TOKEN in .env "
                                     "(run scripts/strava_authorize.py once)")
        if not self._access:
            r = requests.post("https://www.strava.com/oauth/token", timeout=30, data={
                "client_id": self.cid, "client_secret": self.secret,
                "grant_type": "refresh_token", "refresh_token": self._refresh_token()})
            r.raise_for_status()
            j = r.json()
            self._access = j["access_token"]
            if self.db and j.get("refresh_token"):  # Strava may rotate refresh tokens
                self.db.set_meta("strava_refresh_token", j["refresh_token"])
                self.db.set_meta("strava_token_origin", os.getenv("STRAVA_REFRESH_TOKEN") or "")
        return self._access

    def _get(self, path, **params):
        return get_json(f"{API}{path}", headers={"Authorization": f"Bearer {self._token()}"}, params=params)

    def list_activities(self, oldest: str, newest: str) -> list[dict]:
        after = int(datetime.fromisoformat(oldest).timestamp())
        out, page = [], 1
        while True:
            rows = self._get("/athlete/activities", after=after, per_page=100, page=page)
            out += [a for a in (self.normalize(r) for r in rows) if a]
            if len(rows) < 100:
                return out
            page += 1

    @staticmethod
    def normalize(r: dict) -> dict | None:
        if (r.get("sport_type") or r.get("type")) not in RIDE_TYPES:
            return None
        return {
            "uid": f"strava:{r['id']}", "source": "strava", "source_id": str(r["id"]),
            "name": r.get("name"), "start_local": str(r["start_date_local"])[:19],
            "sport": r.get("sport_type") or r.get("type"),
            "is_indoor": int(bool(r.get("trainer")) or r.get("sport_type") == "VirtualRide"),
            "duration_s": r.get("moving_time"), "distance_m": r.get("distance"),
            "elevation_gain_m": r.get("total_elevation_gain"),
            "avg_hr": r.get("average_heartrate"), "max_hr": r.get("max_heartrate"),
            # Strava's average_watts is only a measurement when device_watts is true
            "avg_power": r.get("average_watts") if r.get("device_watts") else None,
            "np_power": r.get("weighted_average_watts") if r.get("device_watts") else None,
            "avg_speed_ms": r.get("average_speed"), "max_speed_ms": r.get("max_speed"),
            "training_load": None, "raw": json.dumps({"device_watts": r.get("device_watts")}),
        }

    def fetch_streams(self, source_id: str) -> pd.DataFrame | None:
        s = self._get(f"/activities/{source_id}/streams", keys=",".join(STREAM_COLS), key_by_type="true")
        cols = {k: v["data"] for k, v in s.items() if k in STREAM_COLS}
        return pd.DataFrame({k: pd.Series(v) for k, v in cols.items()}) if "time" in cols else None
