import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def make_streams(sections, hr=140, seed=0, alt_noise=0.0):
    """Synthetic fixture: sections = [(length_m, grade_pct, speed_ms)] sampled at 1 Hz. TEST DATA ONLY."""
    rng = np.random.default_rng(seed)
    t, d, a, v = [0.0], [0.0], [100.0], []
    for length, grade, speed in sections:
        for _ in range(int(length / speed)):
            t.append(t[-1] + 1); d.append(d[-1] + speed); a.append(a[-1] + speed * grade / 100); v.append(speed)
    v.append(v[-1])
    alt = np.array(a) + rng.normal(0, alt_noise, len(a))
    return pd.DataFrame({"time": t, "distance": d, "altitude": alt, "heartrate": hr, "velocity_smooth": v})


@pytest.fixture
def cfg():
    from config import Settings
    return Settings()


def make_indoor(seed, date, minutes=60, lag=30, gain=0.35, rest=65, noise=1.5, level_range=(120, 320)):
    """Synthetic indoor ride (TEST DATA ONLY): stepped power, HR = rest + gain * smoothed power delayed by `lag` s."""
    rng = np.random.default_rng(seed)
    n = minutes * 60
    p = np.zeros(n)
    i = 0
    while i < n:
        L = int(rng.integers(180, 720))
        p[i:i + L] = rng.uniform(*level_range)
        i += L
    p = p + rng.normal(0, 8, n)
    ps = pd.Series(p).rolling(60, min_periods=1).mean().to_numpy()
    hr = rest + gain * np.r_[np.full(lag, ps[0]), ps[:-lag]] + rng.normal(0, noise, n)
    return {"uid": f"intervals:{seed}", "date": date,
            "df": pd.DataFrame({"time": np.arange(n), "heartrate": hr, "watts": p})}


def indoor_set(n=8, **kw):
    return [make_indoor(100 + i, f"2026-11-{10 + i:02d}T18:00:00", **kw) for i in range(n)]
