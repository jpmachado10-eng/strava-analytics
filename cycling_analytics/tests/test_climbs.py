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


def _entry(uid, kind, length, grade, speed_kmh, power=None, climb_id=1, start_km=1.0, day="2026-12-01"):
    gain = length * grade / 100
    dur = length / (speed_kmh / 3.6)
    return {"uid": uid, "date": day, "name": uid, "kind": kind, "climb_id": climb_id, "start_km": start_km, "length_m": length, "gain_m": gain, "avg_grade": grade,
            "duration_s": dur, "avg_speed_kmh": speed_kmh, "avg_power_w": power}


def test_climb_ranking_uses_measured_power_else_physics_and_filters_by_length(cfg):
    from analytics.climb_records import rank_climbs
    cfg.rider_weight_kg, cfg.bike_weight_kg = 80.0, 10.0
    entries = [_entry("slow", "Indoor", 1500, 5, 10, 200), _entry("fast", "Indoor", 1500, 5, 12, 320), _entry("short", "Indoor", 900, 8, 20, 500),
               _entry("out_a", "Outdoor", 3000, 6, 14), _entry("out_b", "Outdoor", 3000, 6, 18), _entry("out_short", "Outdoor", 1500, 9, 20)]
    indoor = rank_climbs(entries, "Indoor", cfg)
    assert [r["uid"] for r in indoor] == ["fast", "slow"] and indoor[0]["rank"] == 1 and indoor[0]["w_per_kg"] == 320 / 80 and indoor[0]["power_source"] == "measured"   # 900 m is under the 1 km minimum
    outdoor = rank_climbs(entries, "Outdoor", cfg)
    assert [r["uid"] for r in outdoor] == ["out_b", "out_a"] and outdoor[0]["power_source"] == "physics"                 # 1.5 km is under the 2 km outdoor minimum
    assert 2.5 < outdoor[1]["w_per_kg"] < outdoor[0]["w_per_kg"] < 6                                                    # physics power rises with speed at the same gradient


def test_vam_ranking_favours_the_steeper_climb_for_the_same_power(cfg):
    from analytics.climb_records import rank_climbs
    cfg.rider_weight_kg, cfg.bike_weight_kg = 80.0, 10.0
    entries = [_entry("gentle", "Outdoor", 4000, 4, 22), _entry("steep", "Outdoor", 4000, 10, 11)]
    by_w = {r["uid"]: r["w_per_kg"] for r in rank_climbs(entries, "Outdoor", cfg)}
    assert abs(by_w["gentle"] - by_w["steep"]) < 0.05                                                                     # same effort (~3.7 W/kg)
    assert rank_climbs(entries, "Outdoor", cfg, "vam")[0]["uid"] == "steep"


def test_ride_climb_entries_take_measured_power_and_need_coverage(cfg):
    from analytics.climb_records import ride_climb_entries
    import numpy as np
    st = make_streams([(1000, 0, 8), (2500, 5, 5), (1000, 0, 8)], hr=150)
    p = prepare_profile(st, cfg)
    climbs = detect_climbs(p, cfg)
    pw = np.full(int(st["time"].max()) + 1, 250.0)
    assert ride_climb_entries(climbs, p, pw)[0]["avg_power_w"] == 250
    assert ride_climb_entries(climbs, p, None)[0]["avg_power_w"] is None
    pw[100:] = np.nan                                                                                                     # power drops out for most of the climb
    assert ride_climb_entries(climbs, p, pw)[0]["avg_power_w"] is None


def test_ride_ranks_and_matching_the_same_climb(cfg):
    from analytics.climb_records import match_climb, ride_ranks
    entries = [_entry("a", "Indoor", 1500, 5, 10, 200, climb_id=1, start_km=2.0), _entry("a", "Indoor", 2000, 6, 12, 300, climb_id=2, start_km=8.0),
               _entry("b", "Indoor", 1500, 5, 10, 250)]
    r = ride_ranks(entries, "a", "Indoor", cfg)
    assert {x["climb_id"]: (x["rank"], x["total"]) for x in r} == {2: (1, 3), 1: (3, 3)}                                   # b's 250 W sits between a's 300 W and 200 W climbs
    assert match_climb(r, 8.1)["climb_id"] == 2 and match_climb(r, 5.0) is None
