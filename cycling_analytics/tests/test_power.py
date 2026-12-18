import numpy as np
import pandas as pd
import pytest
from analytics.physics_model import crank_power, physics_estimate
from analytics.power_model import (CalibrationError, build_calibration, build_windows, estimate_blocks,
                                   estimate_climb, fit_model, to_1hz)
from analytics.uncertainty import residual_interval
from analytics.validation import walk_forward_cv
from config import Settings
from tests.conftest import indoor_set, make_indoor


def outdoor_hr(hr=150.0, minutes=30, gaps=None):
    n = minutes * 60
    h = pd.DataFrame({"hr": np.full(n, hr), "pw": np.nan})
    if gaps:
        h.loc[gaps[0]:gaps[1], "hr"] = np.nan
    return h


CLIMB = {"avg_grade": 6.0, "avg_speed_kmh": 13.0}


def test_to_1hz_interpolates_only_short_gaps():
    df = pd.DataFrame({"time": [0, 1, 2, 5, 6, 30, 31], "heartrate": [100, 100, 100, 100, 100, 100, 100],
                       "watts": [0, 0, 0, 0, 0, 0, 0]})
    s = to_1hz(df)
    assert s.loc[3, "hr"] == 100 and np.isnan(s.loc[15, "hr"])      # 2 s gap filled, 24 s dropout kept
    assert s.loc[3, "pw"] == 0                                        # coasting zeros are data, not gaps


def test_windows_pair_power_with_delayed_hr():
    n = 1200
    pw = np.r_[np.full(600, 100.0), np.full(600, 300.0)]
    hr = np.r_[np.full(630, 100.0), np.full(570, 160.0)]            # HR steps 30 s after power
    w = build_windows(hr, pw, lag_s=30, durations=[120], stride=60)
    row = w[w["power"] > 290].iloc[0]
    assert row["hr"] == 160                                           # lag-aligned window sees the HR response
    w0 = build_windows(hr, pw, lag_s=0, durations=[120], stride=60)
    assert w0[w0["power"] > 290].iloc[0]["hr"] < 160                  # without lag the HR is still catching up


def test_calibration_recovers_lag_and_relationship():
    cal = build_calibration(indoor_set(8), Settings())
    # synthetic HR = 60 s trailing mean of power, delayed 30 s -> effective delay ~60 s
    assert cal.lag_s in (45, 60)
    lt = cal.lag_table.set_index("lag_s")["RMSE (W)"]
    assert lt[cal.lag_s] < 0.8 * lt[0]                                # aligning for the lag clearly reduces error
    m = cal.metrics.set_index("model")
    assert m.loc["linear", "MAE"] < 15 and m.loc["linear", "RMSE"] < m.loc["naive mean power", "RMSE"] * 0.5
    assert abs(m.loc["linear", "bias"]) < 6


def test_walk_forward_is_chronological_and_never_leaks():
    seen = []

    def fit(kind, tr):
        seen.append(set(tr["uid"]))
        return fit_model(kind, tr)

    ws = pd.concat([build_windows(to_1hz(a["df"])["hr"].to_numpy(), to_1hz(a["df"])["pw"].to_numpy(), 30, [300, 720], a["uid"], a["date"])
                    for a in indoor_set(6)], ignore_index=True)
    oof = walk_forward_cv(ws, ["linear"], fit)
    order = list(ws.groupby("uid")["date"].first().sort_values().index)
    assert set(oof["uid"]) == set(order[3:])                          # first 3 rides are only ever training data
    for tr, uid in zip(seen, order[3:]):
        assert uid not in tr and all(order.index(u) < order.index(uid) for u in tr)


def test_calibration_refuses_insufficient_data_and_suggests_longer_window():
    with pytest.raises(CalibrationError) as e:
        build_calibration(indoor_set(2), Settings(calibration_days=30))
    assert e.value.suggest_days == 60
    narrow = indoor_set(6, level_range=(150, 160))
    with pytest.raises(CalibrationError):
        build_calibration(narrow, Settings())
    no_hr = [{**a, "df": a["df"].drop(columns="heartrate")} for a in indoor_set(5)]
    with pytest.raises(CalibrationError):
        build_calibration(no_hr, Settings())


def test_interval_coverage_is_roughly_nominal_and_needs_enough_data():
    cal = build_calibration(indoor_set(9), Settings())
    iv = residual_interval(cal.oof, "linear", 300, 0.8)
    res = cal.oof["power"] - cal.oof["pred_linear"]
    cover = ((res >= iv[0]) & (res <= iv[1])).mean()
    assert 0.7 < cover < 0.9 and iv[2] >= 40
    assert residual_interval(cal.oof.head(10), "linear", 300) is None


def test_estimate_is_sensible_and_never_rated_high():
    cfg = Settings(rider_weight_kg=70, bike_weight_kg=8)
    cal = build_calibration(indoor_set(8), cfg)
    hr = 65 + 0.35 * 220                                              # ~ what 220 W produces in the synthetic world
    r = estimate_climb(cal, outdoor_hr(hr), 600, 1500, CLIMB, cfg)
    assert r["status"] == "estimated" and abs(r["est_w"] - 220) < 30 and r["lo"] < r["est_w"] < r["hi"]
    assert r["reliability"] in ("Low", "Moderate") and r["w_per_kg"] == pytest.approx(r["est_w"] / 70)
    assert r["level"] == 0.8


def test_no_estimate_for_short_climbs_or_missing_hr():
    cfg = Settings()
    cal = build_calibration(indoor_set(8), cfg)
    short = estimate_climb(cal, outdoor_hr(), 600, 600 + 90, CLIMB, cfg)
    assert short["status"] == "no_estimate" and short["est_w"] is None and "lags" in short["reason"]
    gap = estimate_climb(cal, outdoor_hr(gaps=(700, 1200)), 600, 1500, CLIMB, cfg)
    assert gap["status"] == "no_estimate" and "missing" in gap["reason"]


def test_hr_outside_calibration_range_is_flagged_and_capped():
    cfg = Settings()
    cal = build_calibration(indoor_set(8, level_range=(120, 250)), cfg)
    r = estimate_climb(cal, outdoor_hr(185), 600, 1500, CLIMB, cfg)
    assert r["status"] == "estimated" and r["reliability"] == "Low"
    assert any("outside the indoor range" in f for f in r["flags"])
    assert r["est_w"] <= cal.windows["power"].max()                    # capped, not extrapolated


def test_physics_disagreement_is_flagged():
    cfg = Settings(rider_weight_kg=70, bike_weight_kg=8, equipment_weight_kg=1)
    cal = build_calibration(indoor_set(8), cfg)
    r = estimate_climb(cal, outdoor_hr(65 + 0.35 * 220), 600, 1500, {"avg_grade": 12.0, "avg_speed_kmh": 22.0}, cfg)
    assert any("disagree" in f for f in r["flags"]) and r["reliability"] == "Low"


def test_blocks_are_at_least_three_minutes():
    cfg = Settings()
    cal = build_calibration(indoor_set(8), cfg)
    b = estimate_blocks(cal, outdoor_hr(150), 600, 1500, cfg)
    assert len(b) == 5 and all(x["est_w"] > 0 for x in b)


def test_physics_known_values_and_missing_weight():
    # 78 kg total, 6% grade, 13 km/h, no wind: gravity + rolling + drag, hand-computed
    v, m = 13 / 3.6, 78
    th = np.arctan(0.06)
    expect = (m * 9.80665 * v * (np.sin(th) + 0.005 * np.cos(th)) + 0.5 * 1.2 * 0.32 * v ** 3) / 0.97
    assert crank_power(v, 6, m, 0.005, 0.32, 1.2, 0.0, 0.97) == pytest.approx(expect)
    cfg = Settings(rider_weight_kg=70, bike_weight_kg=8)
    p = physics_estimate(13, 6, cfg)
    assert p["low"] < p["watts"] < p["high"] and p["watts"] == pytest.approx(expect, rel=1e-6)
    assert physics_estimate(13, 6, Settings(rider_weight_kg=None, bike_weight_kg=None)) is None                # no rider weight -> no physics, nothing assumed
    assert "bike weight not set" in physics_estimate(13, 6, Settings(rider_weight_kg=70, bike_weight_kg=None))["notes"][0]
