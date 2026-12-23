from analytics.climb_detection import detect_climbs
from analytics.terrain import prepare_profile
from tests.conftest import make_streams


def test_detects_single_climb(cfg):
    p = prepare_profile(make_streams([(1500, 0, 8), (2000, 6, 4), (1500, -5, 10)], hr=150), cfg)
    c = detect_climbs(p, cfg)
    assert len(c) == 1
    c = c[0]
    assert 1.4 < c["start_km"] < 1.6 and 3.4 < c["end_km"] < 3.7
    assert abs(c["avg_grade"] - 6) < 0.8 and c["avg_hr"] == 150 and c["est_power_w"] is None


def test_short_climbs_are_ignored(cfg):
    p = prepare_profile(make_streams([(2000, 0, 8), (200, 8, 4), (2000, 0, 8)]), cfg)
    assert detect_climbs(p, cfg) == []


def test_short_interruption_is_merged(cfg):
    p = prepare_profile(make_streams([(1000, 0, 8), (1000, 6, 4), (80, 0, 8), (1000, 6, 4), (1000, 0, 8)]), cfg)
    assert len(detect_climbs(p, cfg)) == 1


def test_long_flat_splits_climbs(cfg):
    p = prepare_profile(make_streams([(1000, 6, 4), (800, 0, 8), (1000, 6, 4), (500, 0, 8)]), cfg)
    assert len(detect_climbs(p, cfg)) == 2


def test_no_climbs_on_flat_or_empty(cfg):
    assert detect_climbs(prepare_profile(make_streams([(4000, 0, 8)]), cfg), cfg) == []
    assert detect_climbs(None, cfg) == []


def test_climb_is_split_per_km_with_average_gradient(cfg):
    from analytics.climb_detection import climb_splits
    import numpy as np
    st = make_streams([(1000, 0, 8), (1000, 4, 4), (1000, 8, 4), (700, 6, 4), (1000, 0, 8)], hr=150)
    st["watts"] = 200.0
    p = prepare_profile(st, cfg)
    c = detect_climbs(p, cfg)[0]
    sp = climb_splits(p, c, pw=st["watts"].to_numpy())
    assert [s["km"] for s in sp] == [1, 2, 3] and abs(sum(s["length_m"] for s in sp) - c["length_m"]) < 1e-6   # 2.7 km: two full km and a shorter last piece
    assert [round(s["avg_grade"]) for s in sp[:2]] == [4, 8] and sp[0]["start_km"] == 0 and sp[1]["start_elev"] == sp[0]["end_elev"]
    assert all(s["avg_power"] == 200 and s["avg_hr"] == 150 and s["duration_s"] > 0 for s in sp) and np.isclose(sp[-1]["end_km"], c["length_m"] / 1000)


def test_tiny_tail_is_merged_into_the_previous_km(cfg):
    from analytics.climb_detection import climb_splits
    p = prepare_profile(make_streams([(3000, 5, 5)]), cfg)
    assert [round(s["length_m"]) for s in climb_splits(p, {"start_idx": 0, "end_idx": 205})] == [1000, 1050]      # a 50 m tail joins the previous km
    assert [round(s["length_m"]) for s in climb_splits(p, {"start_idx": 0, "end_idx": 220})] == [1000, 1000, 200]  # a 200 m tail stays its own piece
