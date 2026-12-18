"""Indoor HR->power calibration and climb-level outdoor power estimation.

Design: the model is built on EFFORT WINDOWS (average HR over a window -> average power over that window), not on
instantaneous values, because HR lags power. The same representation is used outdoors, so a climb is treated like
a sustained indoor effort of the same duration. Outdoor estimates are labelled as estimates and carry flags whenever
the outdoor situation is not well covered by the indoor calibration data."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler
from analytics.physics_model import physics_estimate, total_mass
from analytics.uncertainty import residual_interval
from analytics.validation import error_by_group, metrics_table, walk_forward_cv
from config import Settings

DURATIONS_S = [120, 180, 300, 480, 720, 1200, 1800]
LAGS_S = [0, 15, 30, 45, 60]
SMOOTHING_S = [30, 60, 120, 180]
KINDS = ["linear", "spline", "duration_aware"]
KIND_LABEL = {"linear": "A · Linear HR→power", "spline": "B · Spline HR→power", "duration_aware": "C · Duration-aware"}
FEATURES = {"linear": ["hr"], "spline": ["hr"],
            "duration_aware": ["hr", "log_dur", "hr_x_logdur", "prior_hr", "hr_drift", "elapsed_min"]}


class CalibrationError(Exception):
    def __init__(self, reason: str, suggest_days: int | None = None):
        super().__init__(reason)
        self.reason, self.suggest_days = reason, suggest_days


# ---------------------------------------------------------------- data preparation
def to_1hz(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """1 Hz HR/power indexed by elapsed second. Short gaps (<=5 s) are interpolated; longer dropouts stay NaN.
    Zero watts are kept (coasting is real data)."""
    if df is None or "time" not in df or df.empty:
        return None
    d = df[pd.to_numeric(df["time"], errors="coerce").notna()].copy()
    d["t"] = pd.to_numeric(d["time"]).round().astype(int)
    d = d.groupby("t").mean(numeric_only=True)
    out = d.reindex(np.arange(0, int(d.index.max()) + 1))
    for c in ("heartrate", "watts", "cadence"):
        out[c] = out[c].interpolate(limit=5, limit_area="inside") if c in out else np.nan
    return out[["heartrate", "watts", "cadence"]].rename(columns={"heartrate": "hr", "watts": "pw", "cadence": "cad"})


def _cs(x):
    v = np.isfinite(x)
    return np.r_[0.0, np.cumsum(np.where(v, x, 0.0))], np.r_[0, np.cumsum(v)]


def _mean(cs, cn, a, b):
    n, s = cn[b] - cn[a], cs[b] - cs[a]
    return np.where(n > 0, s / np.maximum(n, 1), np.nan), n


def build_windows(hr, pw, lag_s: int, durations, uid="", date=None, stride=60, min_valid=0.9) -> pd.DataFrame:
    """Effort windows: power over [a, a+D) is paired with HR over [a+lag, a+lag+D) (HR responds after power)."""
    T = len(hr)
    csh, cnh = _cs(hr)
    csp, cnp = _cs(pw)
    parts = []
    for D in durations:
        last = T - D - lag_s
        if last < 0:
            continue
        a = np.arange(0, last + 1, stride)
        pm, pn = _mean(csp, cnp, a, a + D)
        hm, hn = _mean(csh, cnh, a + lag_s, a + lag_s + D)
        h1, _ = _mean(csh, cnh, a + lag_s, a + lag_s + D // 2)
        h2, _ = _mean(csh, cnh, a + lag_s + D // 2, a + lag_s + D)
        pa = np.maximum(a + lag_s - 300, 0)
        pr, prn = _mean(csh, cnh, pa, a + lag_s)
        ok = (pn >= min_valid * D) & (hn >= min_valid * D)
        parts.append(pd.DataFrame({"uid": uid, "date": date, "dur_s": D, "hr": hm, "prior_hr": np.where(prn >= 60, pr, np.nan),
                                   "hr_drift": h2 - h1, "elapsed_min": a / 60, "power": pm})[ok])
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(
        columns=["uid", "date", "dur_s", "hr", "prior_hr", "hr_drift", "elapsed_min", "power"])


def add_features(w: pd.DataFrame) -> pd.DataFrame:
    w = w.copy()
    w["log_dur"] = np.log(w["dur_s"] / 60)
    w["hr_x_logdur"] = w["hr"] * w["log_dur"]
    w["prior_hr"] = w["prior_hr"].fillna(w["hr"])
    w["hr_drift"] = w["hr_drift"].fillna(0.0)
    return w


# ---------------------------------------------------------------- models
class FittedModel:
    def __init__(self, kind: str, train: pd.DataFrame):
        self.kind, self.features = kind, FEATURES[kind]
        tr = add_features(train)
        self.hr_lo, self.hr_hi, self.el_hi = float(tr["hr"].min()), float(tr["hr"].max()), float(tr["elapsed_min"].max())
        if kind == "linear":
            self.pipe = make_pipeline(LinearRegression())
        elif kind == "spline":
            self.pipe = make_pipeline(SplineTransformer(n_knots=4, degree=3, knots="quantile", extrapolation="constant"),
                                      Ridge(alpha=1.0))
        else:
            self.pipe = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        self.pipe.fit(tr[self.features].to_numpy(), tr["power"].to_numpy())

    def predict(self, w: pd.DataFrame) -> np.ndarray:
        d = add_features(w)
        d["hr"] = d["hr"].clip(self.hr_lo, self.hr_hi)             # never extrapolate beyond the calibration data
        d["prior_hr"] = d["prior_hr"].clip(self.hr_lo, self.hr_hi)
        d["elapsed_min"] = d["elapsed_min"].clip(upper=self.el_hi)
        d["hr_x_logdur"] = d["hr"] * d["log_dur"]
        return np.clip(self.pipe.predict(d[self.features].to_numpy()), 0, None)


def fit_model(kind: str, train: pd.DataFrame) -> FittedModel:
    return FittedModel(kind, train)


@dataclass
class Calibration:
    windows: pd.DataFrame
    lag_s: int
    fitted: dict
    oof: pd.DataFrame
    metrics: pd.DataFrame
    selected: str
    by_group: dict
    lag_table: pd.DataFrame
    smoothing_table: pd.DataFrame
    n_activities: int
    date_range: tuple
    window_days: int
    skipped: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _cv_rmse(windows, kinds=("linear",)):
    oof = walk_forward_cv(windows, list(kinds), fit_model)
    if oof.empty:
        return None
    return float(np.sqrt(np.mean((oof["pred_linear"] - oof["power"]) ** 2)))


def build_calibration(indoor: list[dict], cfg: Settings, window_days: int | None = None) -> Calibration:
    """indoor: [{'uid','date','df'}] with time/heartrate/watts streams. Raises CalibrationError if data is insufficient."""
    days = window_days or cfg.calibration_days
    nxt = next((d for d in (14, 30, 60, 90) if d > days), None)
    series, skipped = [], []
    for a in sorted(indoor, key=lambda a: a["date"]):
        s = to_1hz(a["df"])
        if s is None or s["hr"].notna().sum() < 600 or s["pw"].notna().sum() < 600:
            skipped.append(f"{a['uid']}: no usable HR+power data")
            continue
        series.append((a["uid"], a["date"], s))
    if len(series) < 3:
        raise CalibrationError(f"Only {len(series)} indoor rides with usable HR and power in the last {days} days (need at least 3).", nxt)

    def windows_for(lag, durations, stride=60):
        return pd.concat([build_windows(s["hr"].to_numpy(), s["pw"].to_numpy(), lag, durations, u, d, stride)
                          for u, d, s in series], ignore_index=True)

    notes = []
    lag_rows = [{"lag_s": lag, "RMSE (W)": _cv_rmse(windows_for(lag, [180, 300, 720]))} for lag in LAGS_S]
    lag_table = pd.DataFrame(lag_rows)
    valid = lag_table.dropna()
    if valid.empty:
        lag_s = 30
        notes.append("Too few rides to select the HR lag by validation; a typical 30 s lag was assumed.")
    else:
        lag_s = int(valid.loc[valid["RMSE (W)"].idxmin(), "lag_s"])
    w = windows_for(lag_s, DURATIONS_S)
    if len(w) < 150:
        raise CalibrationError(f"Only {len(w)} valid effort windows (need at least 150).", nxt)
    if w["hr"].quantile(0.95) - w["hr"].quantile(0.05) < 15:
        raise CalibrationError("Indoor heart rate covers a very narrow range (<15 bpm), so the HR–power relationship cannot be calibrated.", nxt)
    oof = walk_forward_cv(w, KINDS, fit_model)
    if oof.empty:
        raise CalibrationError("Not enough chronologically earlier rides to validate the model.", nxt)
    metrics = metrics_table(oof, KINDS)
    best = metrics[metrics["model"].isin(KINDS)].sort_values("RMSE").iloc[0]["model"]
    selected = cfg.model if cfg.model in KINDS else best
    fitted = {k: fit_model(k, w) for k in KINDS}
    sm = []
    for s_ in SMOOTHING_S:
        sm.append({"smoothing_s": s_, "RMSE (W)": _cv_rmse(windows_for(lag_s, [s_], stride=s_))})
    return Calibration(w, lag_s, fitted, oof, metrics, selected, error_by_group(oof, selected), lag_table,
                       pd.DataFrame(sm), len(series), (str(series[0][1])[:10], str(series[-1][1])[:10]), days, skipped, notes)


# ---------------------------------------------------------------- outdoor climb estimation
def _outdoor_features(hr1hz: pd.DataFrame, t0: float, t1: float, lag: int):
    hr = hr1hz["hr"].to_numpy()
    csh, cnh = _cs(hr)
    a, b = int(round(t0)) + lag, int(round(t1)) + lag
    if a < 0 or b > len(hr) or b <= a:
        return None
    m, n = _mean(csh, cnh, np.array([a]), np.array([b]))
    mid = a + (b - a) // 2
    h1, _ = _mean(csh, cnh, np.array([a]), np.array([mid]))
    h2, _ = _mean(csh, cnh, np.array([mid]), np.array([b]))
    pa = max(a - 300, 0)
    pr, prn = _mean(csh, cnh, np.array([pa]), np.array([a]))
    return {"hr": float(m[0]), "valid_frac": float(n[0] / (b - a)), "hr_drift": float(h2[0] - h1[0]),
            "prior_hr": float(pr[0]) if prn[0] >= 60 else np.nan, "elapsed_min": t0 / 60}


def estimate_climb(cal: Calibration, hr1hz: pd.DataFrame, t0: float, t1: float, climb: dict, cfg: Settings,
                   level: float = 0.8) -> dict:
    kind = cal.selected
    dur = t1 - t0
    res = {"status": "no_estimate", "model": kind, "flags": [], "reliability": None, "est_w": None, "lo": None, "hi": None,
           "level": level, "physics": physics_estimate(climb.get("avg_speed_kmh"), climb["avg_grade"], cfg), "w_per_kg": None}
    if dur < cfg.min_segment_s:
        res["reason"] = (f"Climb lasts {dur:.0f} s, shorter than the minimum {cfg.min_segment_s} s: heart rate lags power by "
                         f"~{cal.lag_s} s, so an HR-based estimate would be misleading.")
        return res
    f = _outdoor_features(hr1hz, t0, t1, cal.lag_s)
    if f is None or f["valid_frac"] < 0.8 or not np.isfinite(f["hr"]):
        res["reason"] = "Heart-rate data is missing for more than 20% of this climb."
        return res
    row = pd.DataFrame([{"uid": "outdoor", "date": None, "dur_s": dur, **f, "power": np.nan}])
    est = float(cal.fitted[kind].predict(row)[0])
    similar = cal.windows[(cal.windows["dur_s"] >= dur / 1.5) & (cal.windows["dur_s"] <= dur * 1.5)]
    near = similar[(similar["hr"] - f["hr"]).abs() <= 5]
    flags = []
    if similar.empty or f["hr"] > similar["hr"].max() + 3 or f["hr"] < similar["hr"].min() - 3:
        rng = f"{similar['hr'].min():.0f}–{similar['hr'].max():.0f}" if len(similar) else "n/a"
        flags.append(f"Climb HR {f['hr']:.0f} bpm is outside the indoor range for similar durations ({rng} bpm); estimate is capped at the edge of the data.")
    if near["uid"].nunique() < 2 or len(near) < 10:
        flags.append(f"Few comparable indoor efforts (within 5 bpm and similar duration): {len(near)} windows from {near['uid'].nunique()} ride(s).")
    if dur > 1.25 * max(DURATIONS_S):
        flags.append("Climb is longer than any indoor effort window used for calibration.")
    if f["elapsed_min"] > cal.fitted[kind].el_hi:
        flags.append(f"Climb starts {f['elapsed_min']:.0f} min into the ride; indoor rides only cover {cal.fitted[kind].el_hi:.0f} min (elapsed-time effect capped).")
    iv = residual_interval(cal.oof, kind, dur, level)
    if iv is None:
        flags.append("Too few validation residuals to report an interval.")
        res.update(est_w=est)
    else:
        res.update(est_w=est, lo=max(est + iv[0], 0.0), hi=est + iv[1], interval_n=iv[2], interval_scope=iv[3])
    ph = res["physics"]
    if ph and res["lo"] is not None and (res["hi"] < ph["low"] or res["lo"] > ph["high"]):
        flags.append(f"HR-based and physics-based estimates disagree (physics {ph['low']:.0f}–{ph['high']:.0f} W).")
    mass, _ = total_mass(cfg)
    if cfg.rider_weight_kg:
        res["w_per_kg"] = est / cfg.rider_weight_kg
    res.update(status="estimated", flags=flags, features=f,
               reliability="Low" if flags else "Moderate")   # never "High": outdoor transfer is unverified
    return res


def estimate_blocks(cal: Calibration, hr1hz: pd.DataFrame, t0: float, t1: float, cfg: Settings) -> list[dict]:
    """Sequential block estimates (>= 3 min each) to show how the effort evolved. Not instantaneous power."""
    block = max(cfg.min_segment_s, 180)
    out, t = [], t0
    while t + block <= t1 + 1:
        f = _outdoor_features(hr1hz, t, t + block, cal.lag_s)
        if f and f["valid_frac"] >= 0.8 and np.isfinite(f["hr"]):
            row = pd.DataFrame([{"dur_s": block, **f}])
            out.append({"t_mid": t + block / 2, "est_w": float(cal.fitted[cal.selected].predict(row)[0]), "hr": f["hr"]})
        t += block
    return out


def similar_efforts(cal: Calibration, hr: float, dur: float, n: int = 5) -> pd.DataFrame:
    w = cal.windows[(cal.windows["dur_s"] >= dur / 1.3) & (cal.windows["dur_s"] <= dur * 1.3)].copy()
    if w.empty:
        return w
    w["gap"] = (w["hr"] - hr).abs()
    best = w.sort_values("gap").groupby("uid").head(1).head(n)   # best match per ride
    return best[["date", "dur_s", "hr", "power"]].rename(columns={"dur_s": "duration (s)", "hr": "avg HR", "power": "avg power (W, measured)"})
