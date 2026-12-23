import numpy as np
import pandas as pd
import pytest
from analytics.indoor_segments import segment_indoor
from analytics.power_curve import fit_cp, mean_max
from analytics.ride_metrics import (HR_ZONES, POWER_ZONES, decoupling, indoor_metrics, normalized_power, time_in_zones, zone_index)
from analytics.stats import activities_df, calendar_grid, fitness_curve, kpis, weekly
from data.database import Database


def frame(pw, hr=None, cad=None):
    n = len(pw)
    return pd.DataFrame({"hr": np.full(n, 140.0) if hr is None else hr, "pw": pw, "cad": np.full(n, 90.0) if cad is None else cad})


def test_normalized_power_penalises_variability():
    assert normalized_power(np.full(600, 200.0)) == pytest.approx(200.0)
    var = np.tile(np.r_[np.full(60, 100.0), np.full(60, 300.0)], 5)
    assert normalized_power(var) > var.mean() + 5
    assert normalized_power(np.full(30, 200.0)) is None


def test_zone_boundaries_follow_coggan():
    z = zone_index([109, 110, 149, 150, 209, 210, 400], 200, POWER_ZONES)
    assert list(z) == [0, 1, 1, 2, 3, 4, 6]
    assert list(zone_index([np.nan, 100], 200, POWER_ZONES)) == [-1, 0]
    assert time_in_zones([100] * 10 + [250] * 5, 200, POWER_ZONES)[0] == 10 and time_in_zones([100], None, POWER_ZONES) is None


def test_decoupling_detects_hr_drift_and_needs_long_rides():
    pw = np.full(3600, 200.0)
    assert abs(decoupling(np.full(3600, 140.0), pw)) < 0.1
    drift = np.r_[np.full(1800, 140.0), np.full(1800, 154.0)]
    assert 6 < decoupling(drift, pw) < 12
    assert decoupling(np.full(1800, 140.0), np.full(1800, 200.0)) is None


def test_indoor_metrics_tss_and_if():
    m = indoor_metrics(frame(np.full(3600, 200.0)), ftp=200, max_hr=180)
    assert m["np"] == pytest.approx(200, rel=0.01) and m["if"] == pytest.approx(1.0, rel=0.01) and m["tss"] == pytest.approx(100, rel=0.02)
    assert m["kj"] == pytest.approx(720, rel=0.01) and m["vi"] == pytest.approx(1.0, rel=0.01) and m["power_zone_s"][3] == 3600
    assert "tss" not in indoor_metrics(frame(np.full(3600, 200.0)), ftp=None, max_hr=None)


def test_mean_max_and_gap_handling():
    pw = np.r_[np.full(600, 100.0), np.full(300, 300.0), np.full(600, 100.0)]
    mm = mean_max(pw, durations=[300, 600, 3000])
    assert mm["300"][0] == 300 and mm["600"][0] == pytest.approx(200.0) and "3000" not in mm
    gappy = np.r_[np.full(100, 200.0), np.full(50, np.nan), np.full(100, 200.0)]
    assert "250" not in mean_max(gappy, durations=[250])


def test_critical_power_fit_recovers_parameters():
    best = {t: 250 + 20000 / t for t in (180, 300, 600, 1200)}
    r = fit_cp(best)
    assert r["cp"] == pytest.approx(250, rel=1e-6) and r["w_prime_kj"] == pytest.approx(20, rel=1e-6) and r["r2"] > 0.999
    assert fit_cp({300: 300, 3600: 200}) is None


def test_indoor_segmentation_merges_spikes_and_flags_efforts():
    pw = np.r_[np.full(600, 120.0), np.full(300, 190.0), np.full(20, 600.0), np.full(300, 190.0), np.full(300, 120.0)]
    prof, secs = segment_indoor(frame(pw), ftp=200, min_len_s=90)
    assert list(secs["zone"]) == ["Z2", "Z4", "Z2"]                  # the 20 s sprint did not create its own section
    assert list(secs["effort"]) == [False, True, False]
    assert secs["duration_s"].sum() == len(pw) and secs["start_s"].iloc[0] == 0 and secs["end_s"].iloc[-1] == len(pw) - 1
    assert secs.loc[1, "avg_power"] > 190 and len(prof) == len(pw) // 5 + (1 if len(pw) % 5 else 0)


def make_db(tmp_path):
    db = Database(tmp_path / "s.db")
    base = pd.Timestamp("2026-10-05")
    for i in range(30):
        d = base + pd.Timedelta(days=i * 2)
        indoor = i % 2
        db.upsert_activity({"uid": f"x:{i}", "source": "intervals", "source_id": str(i), "name": f"r{i}", "start_local": d.strftime("%Y-%m-%dT08:00:00"),
                            "sport": "Ride", "is_indoor": indoor, "duration_s": 3600 + i * 60, "distance_m": 30000 + i * 500,
                            "elevation_gain_m": 0 if indoor else 400, "avg_hr": 140, "avg_speed_ms": 8.0, "training_load": 60 + i, "raw": "{}"})
    db.set_duplicates({"x:29": "x:28"})
    return db


def test_dashboard_stats(tmp_path):
    a = activities_df(make_db(tmp_path))
    assert len(a) == 29 and set(a["kind"]) == {"Indoor", "Outdoor"}            # the duplicate is excluded
    k = kpis(a)
    assert k["rides"] == 29 and k["hours"] == pytest.approx(a["hours"].sum()) and k["avg_hr"] == pytest.approx(140)
    w = weekly(a)
    assert w["rides"].sum() == 29 and (w["week"].dt.weekday == 0).all()
    f = fitness_curve(a)
    assert f["ctl"].iloc[-1] > f["ctl"].iloc[5] > 0 and f["atl"].iloc[-1] > f["ctl"].iloc[-1]   # ATL reacts faster than CTL
    assert fitness_curve(a.head(3)) is None
    z, txt, weeks = calendar_grid(a, weeks=12)
    assert z.shape == (7, 12) and np.isfinite(z).sum() <= 29 and len(weeks) == 12


def test_timeseries_figure_only_draws_channels_the_ride_has():
    from visualization.activity_charts import timeseries_figure
    df = pd.DataFrame({"time": np.arange(100), "watts": np.full(100, 150.0)})                       # indoor ride recorded without a heart-rate strap
    fig = timeseries_figure(df, 185, True)
    assert [t.name for t in fig.data if not t.name.endswith("(raw)")] == ["watts"]                    # one smoothed trace per channel, drawn over its faint raw signal
    assert len(timeseries_figure(pd.DataFrame({"time": np.arange(10)}), 185, False).data) == 0    # nothing to draw is not an error


def test_trend_line_stays_inside_the_dates_and_values_of_the_rides():
    from visualization.theme import trend_line
    days = pd.date_range("2026-10-01", periods=8, freq="7D")
    t = trend_line(days, [150, 152, 149, 155, 160, 158, 162, 165], "#000")
    x = pd.to_datetime(np.asarray(t.x))
    assert x.min() == days.min() and abs((x.max() - days.max()).days) <= 1                          # the smoother covers exactly the ridden period (once drew 1970-2030)
    assert 149 <= min(t.y) and max(t.y) <= 165 and t.y[-1] > t.y[0]                                 # a smoother never leaves the data range and follows the rising trend

