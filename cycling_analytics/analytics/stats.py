"""Aggregate statistics across rides for the dashboard (weekly volume, fitness curve, calendar, KPIs)."""
from __future__ import annotations
import numpy as np
import pandas as pd


def activities_df(db, days: int | None = None) -> pd.DataFrame:
    a = pd.DataFrame(db.all_activities())
    if a.empty:
        return a
    a = a[a["duplicate_of"].isna()].copy()
    a["start"] = pd.to_datetime(a["start_local"])
    if days:
        a = a[a["start"] >= a["start"].max().normalize() - pd.Timedelta(days=days)]
    a["date"] = a["start"].dt.normalize()
    a["hours"] = a["duration_s"].fillna(0) / 3600
    a["km"] = a["distance_m"].fillna(0) / 1000
    a["elev"] = a["elevation_gain_m"].fillna(0)
    a["kind"] = np.where(a["is_indoor"] == 1, "Indoor", "Outdoor")
    a["avg_speed_kmh"] = a["avg_speed_ms"] * 3.6
    return a.sort_values("start").reset_index(drop=True)


def scope(df: pd.DataFrame, which: str) -> pd.DataFrame:
    return df if which == "Combined" else df[df["kind"] == which]


def kpis(df: pd.DataFrame) -> dict:
    if df.empty:
        return {}
    w = df["duration_s"].fillna(0)
    hr = df["avg_hr"].notna()
    return {"rides": len(df), "hours": df["hours"].sum(), "km": df["km"].sum(), "elev": df["elev"].sum(),
            "avg_hr": float(np.average(df.loc[hr, "avg_hr"], weights=w[hr].clip(lower=1))) if hr.any() else None,
            "load": df["training_load"].sum() if df["training_load"].notna().any() else None,
            "longest_h": df["hours"].max(), "avg_speed": df["km"].sum() / df["hours"].sum() if df["hours"].sum() else None}


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    d = df.assign(week=df["date"] - pd.to_timedelta(df["date"].dt.weekday, unit="D"))
    return d.groupby(["week", "kind"]).agg(rides=("uid", "count"), hours=("hours", "sum"), km=("km", "sum"), elev=("elev", "sum"),
                                           load=("training_load", "sum")).reset_index()


def fitness_curve(df: pd.DataFrame) -> pd.DataFrame | None:
    """CTL/ATL/TSB (42/7-day exponentially weighted load). Starts from zero at the first ride, so early values are low."""
    d = df[df["training_load"].notna()]
    if len(d) < 5 or (d["date"].max() - d["date"].min()).days < 14:
        return None
    daily = d.groupby("date")["training_load"].sum().reindex(pd.date_range(d["date"].min(), df["date"].max()), fill_value=0.0)
    ctl = atl = 0.0
    rows = []
    for day, load in daily.items():
        rows.append({"date": day, "load": load, "ctl": ctl, "atl": atl, "tsb": ctl - atl})   # form uses the previous day's values
        ctl += (load - ctl) / 42
        atl += (load - atl) / 7
    return pd.DataFrame(rows)


def calendar_grid(df: pd.DataFrame, weeks: int = 26):
    """Hours per day as a weekday x week matrix for a calendar heatmap."""
    end = df["date"].max()
    start = (end - pd.to_timedelta(end.weekday(), unit="D")) - pd.Timedelta(weeks=weeks - 1)
    per_day = df.groupby("date")["hours"].sum()
    days = pd.date_range(start, end + pd.Timedelta(days=6 - end.weekday()))
    z = np.full((7, weeks), np.nan)
    txt = np.full((7, weeks), "", dtype=object)
    for d in days:
        wk, wd = (d - start).days // 7, d.weekday()
        if wk < weeks and d <= end:
            h = float(per_day.get(d, 0.0))
            z[wd, wk] = h if h > 0 else np.nan
            txt[wd, wk] = f"{d:%a %d %b %Y}: {h:.1f} h" if h > 0 else f"{d:%a %d %b %Y}: rest"
    return z, txt, [start + pd.Timedelta(weeks=i) for i in range(weeks)]
