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
