import numpy as np
from analytics.terrain import classify, prepare_profile
from tests.conftest import make_streams


def test_classification_boundaries(cfg):
    g = np.array([3.0, 2.0, 1.0, 0.5, 0.49, -2.0, -2.1])
    assert list(classify(g, cfg)) == ["Ascending", "False flat", "False flat", "False flat", "Flat", "Flat", "Descending"]


def test_profile_terrain_sections(cfg):
    df = make_streams([(1000, 0, 8), (2000, 5, 5), (1000, -4, 10), (1000, 1.0, 8)])
    p = prepare_profile(df, cfg)
    at = lambda km: p.loc[(p.dist_m - km * 1000).abs().idxmin(), "terrain"]
    assert at(0.5) == "Flat" and at(2.0) == "Ascending" and at(3.5) == "Descending" and at(4.5) == "False flat"


def test_noisy_elevation_does_not_flip_terrain(cfg):
    p = prepare_profile(make_streams([(3000, 0, 8)], alt_noise=0.5), cfg)      # barometric-grade noise
    assert (p["terrain"] == "Flat").mean() > 0.95
    p = prepare_profile(make_streams([(3000, 0, 8)], alt_noise=1.5), cfg)      # poor GPS-grade noise
    assert p["terrain"].isin(["Ascending", "Descending"]).mean() < 0.05


def test_spike_is_removed(cfg):
    df = make_streams([(3000, 0, 8)])
    df.loc[200, "altitude"] += 80
    p = prepare_profile(df, cfg)
    assert p["alt_s"].max() < 110 and p["grade"].abs().max() < 5


def test_fallbacks_return_none(cfg):
    df = make_streams([(3000, 0, 8)])
    assert prepare_profile(df.drop(columns="altitude"), cfg) is None
    assert prepare_profile(make_streams([(300, 0, 8)]), cfg) is None
    df["altitude"] = np.nan
    assert prepare_profile(df, cfg) is None


def test_short_runs_are_merged_into_clear_sections(cfg):
    from analytics.terrain import merge_short_sections, sections
    t = np.array(["Flat"] * 30 + ["Ascending"] * 3 + ["Flat"] * 20 + ["False flat"] * 2 + ["Ascending"] * 40)
    m = merge_short_sections(t, 10.0, 100.0)                       # runs under 100 m disappear
    assert list(m[:53]) == ["Flat"] * 53 and list(m[53:]) == ["Ascending"] * 42
    assert merge_short_sections(np.array(["Flat"] * 5), 10.0, 100.0).tolist() == ["Flat"] * 5   # single run untouched


def test_real_shaped_profile_has_few_long_sections(cfg):
    from analytics.terrain import sections
    df = make_streams([(1500, 0, 8), (2500, 4, 5), (1500, 2.3, 7), (2000, -4, 10), (1500, 0.2, 8)], alt_noise=0.6)
    p = prepare_profile(df, cfg)
    secs = sections(p)
    assert len(secs) <= 8 and all((b - a + 1) * 10 >= cfg.terrain_min_section_m for _, a, b in secs[:-1])
    assert secs[0][1] == 0 and secs[-1][2] == len(p) - 1 and all(secs[i][2] + 1 == secs[i + 1][1] for i in range(len(secs) - 1))


def test_figure_draws_one_polygon_per_section_and_covers_the_whole_profile(cfg):
    from analytics.terrain import sections
    from visualization.elevation_profile import elevation_figure
    p = prepare_profile(make_streams([(1500, 0, 8), (2500, 5, 5), (1500, -4, 10)]), cfg)
    fig = elevation_figure(p, [], None, "hr")
    polys = [t for t in fig.data if t.fill == "toself"]
    assert sum(list(t.x).count(None) for t in polys) == len(sections(p))      # a polygon per section, not per profile
    for t in polys:                                                          # each polygon stays inside its own section
        x = [v for v in t.x if v is not None]
        assert max(x) - min(x) < p["dist_m"].iloc[-1] / 1000 * 0.9


def test_terrain_sections_table_tiles_the_ride_in_km(cfg):
    from analytics.terrain import terrain_sections
    p = prepare_profile(make_streams([(1500, 0, 8), (2500, 5, 5), (1500, -4, 10)]), cfg)
    secs = terrain_sections(p)
    assert secs[0]["start_km"] == 0 and abs(secs[-1]["end_km"] - p["dist_m"].iloc[-1] / 1000) < 0.02
    assert all(abs(secs[i]["end_km"] - secs[i + 1]["start_km"]) < 1e-9 for i in range(len(secs) - 1))
    climb = max(secs, key=lambda s: s["elev_delta_m"])
    assert climb["terrain"] == "Ascending" and 4.5 < climb["avg_grade"] < 5.5 and 2.2 < climb["length_km"] < 2.8
    assert climb["avg_speed_kmh"] is not None and abs(climb["avg_speed_kmh"] - 18) < 3


def test_gradient_distribution_covers_all_distance(cfg):
    from visualization.activity_charts import gradient_distribution
    p = prepare_profile(make_streams([(1500, 0, 8), (2500, 5, 5), (1500, -4, 10)]), cfg)
    fig = gradient_distribution(p, cfg)
    assert abs(sum(fig.data[0].y) - len(p) * 0.01) < 1e-6

