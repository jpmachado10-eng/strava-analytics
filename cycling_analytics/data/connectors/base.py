from __future__ import annotations
import time
import requests

RIDE_TYPES = {"Ride", "VirtualRide", "EBikeRide", "GravelRide", "MountainBikeRide"}
STREAM_COLS = ["time", "distance", "altitude", "heartrate", "watts", "velocity_smooth", "cadence"]


class MissingCredentials(Exception):
    pass


def get_json(url: str, retries: int = 3, **kw):
    """GET with simple backoff on rate limiting (429) and transient 5xx."""
    for attempt in range(retries):
        r = requests.get(url, timeout=30, **kw)
        if r.status_code in (429, 500, 502, 503) and attempt < retries - 1:
            time.sleep(2 ** attempt * 2)
            continue
        r.raise_for_status()
        return r.json()
