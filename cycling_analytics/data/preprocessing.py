"""Quality checks for raw time-series. Flags/removes invalid samples; never invents data."""
from __future__ import annotations
import numpy as np
import pandas as pd

HR_RANGE = (30, 230)
MAX_SPEED_MS = 30.0           # ~108 km/h
ALT_RANGE = (-430, 9000)
MAX_POWER_W = 2500


def clean_streams(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d = d[pd.to_numeric(d["time"], errors="coerce").notna()].copy()
    d["time"] = d["time"].astype(float)
    d = d.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    for c in d.columns:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    if "heartrate" in d:
        d.loc[~d["heartrate"].between(*HR_RANGE), "heartrate"] = np.nan
    if "velocity_smooth" in d:
        d.loc[(d["velocity_smooth"] < 0) | (d["velocity_smooth"] > MAX_SPEED_MS), "velocity_smooth"] = np.nan
    if "altitude" in d:
        d.loc[~d["altitude"].between(*ALT_RANGE), "altitude"] = np.nan
    if "watts" in d:  # zero watts are legitimate (coasting); only impossible values are removed
        d.loc[(d["watts"] < 0) | (d["watts"] > MAX_POWER_W), "watts"] = np.nan
    if "distance" in d:
        d["distance"] = d["distance"].ffill().cummax()   # distance can never go backwards
    elif "velocity_smooth" in d:
        dt = d["time"].diff().fillna(0)
        dt = dt.where(dt <= 10, 0)                       # do not integrate speed across long dropouts
        d["distance"] = (d["velocity_smooth"].fillna(0) * dt).cumsum()
    return d
