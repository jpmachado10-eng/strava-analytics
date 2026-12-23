"""Mean-maximal power curve, critical power fit and per-ride caching helpers."""
from __future__ import annotations
import numpy as np
from scipy import stats

DURATIONS_S = [1, 5, 10, 15, 30, 60, 120, 180, 300, 480, 600, 720, 900, 1200, 1800, 2400, 2700, 3600]
CP_RANGE_S = (180, 1200)


def mean_max(pw, hr=None, durations=DURATIONS_S, min_valid: float = 0.9) -> dict:
    """Best average power for each duration (and the HR during that best effort). NaN gaps count as missing, zeros as data."""
    pw = np.asarray(pw, float)
    v = np.isfinite(pw)
    cs = np.r_[0.0, np.cumsum(np.where(v, pw, 0.0))]
    cn = np.r_[0, np.cumsum(v)]
    if hr is not None:
        hr = np.asarray(hr, float)
        hv = np.isfinite(hr)
        ch, chn = np.r_[0.0, np.cumsum(np.where(hv, hr, 0.0))], np.r_[0, np.cumsum(hv)]
    out = {}
    for D in durations:
        if len(pw) < D:
            continue
        n = cn[D:] - cn[:-D]
        mean = np.where(n >= min_valid * D, (cs[D:] - cs[:-D]) / np.maximum(n, 1), -np.inf)
        i = int(np.argmax(mean))
        if not np.isfinite(mean[i]):
            continue
        h = None
        if hr is not None:
            hn = chn[i + D] - chn[i]
            h = float((ch[i + D] - ch[i]) / hn) if hn >= 0.5 * D else None
        out[str(D)] = [float(mean[i]), h]
    return out


def fit_cp(best: dict[int, float]) -> dict | None:
    """2-parameter critical power model: work = CP*t + W'. Only meaningful if the efforts were close to maximal."""
    pts = [(t, p) for t, p in best.items() if CP_RANGE_S[0] <= t <= CP_RANGE_S[1]]
    if len(pts) < 3:
        return None
    t = np.array([a for a, _ in pts], float)
    work = np.array([a * b for a, b in pts], float)
    r = stats.linregress(t, work)
    if r.slope <= 0:
        return None
    return {"cp": float(r.slope), "w_prime_kj": float(r.intercept / 1000), "r2": float(r.rvalue ** 2), "n": len(pts)}
