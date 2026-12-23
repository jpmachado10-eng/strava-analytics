"""Page smoke tests through NiceGUI's user simulation. Any rendering exception fails the test."""
import asyncio
import json
import time
from datetime import datetime
from nicegui import ui
from nicegui.testing import User
from services import get_db

OUT, IN = "intervals:out1", "intervals:100"


def titles(user: User) -> list[str]:
    out = []
    for e in user.find(ui.plotly).elements:
        fig = e.figure
        t = fig.layout.title.text if hasattr(fig, "layout") else (fig.get("layout", {}).get("title", {}) or {}).get("text")
        out.append(t or "")
    return out


def tab_names(user: User) -> list[str]:
    return [t.props["name"] for t in user.find(ui.tab).elements]


async def until(cond, timeout: float = 5.0):
    """refresh() runs in the background, so poll until the page reflects the change."""
    end = time.monotonic() + timeout
    while True:
        try:
            if cond():
                return
        except AssertionError:                  # the content is still loading (nothing to find yet)
            pass
        assert time.monotonic() < end, "page did not update in time"
        await asyncio.sleep(0.05)


async def test_calendar_is_the_home_page_with_planned_events(user: User):
    await user.open("/")
    await user.should_see("Calendar")
    await user.should_see("Week")
    assert set(tab_names(user)) == set(["month", "agenda"])
    await user.should_see("Synthetic planned ride")          # agenda lists upcoming planned workouts
    await user.should_see("Synthetic race")


async def test_dashboard_has_sub_tabs_and_recent_tables(user: User):
    await user.open("/dashboard")
    await user.should_see("Training overview")
    assert set(tab_names(user)) == set(["overview", "load", "indoor", "zones", "outdoor", "terrain", "rides"])
    assert any("Weekly hours" in t for t in titles(user))
    await user.should_see("Last 10 indoor rides")
    await user.should_see("Last 10 outdoor rides")
    tables = list(user.find(ui.table).elements)
    by_first = {t.rows[0]["name"].split()[1]: t for t in tables}              # element order is not page order
    indoor, outdoor = by_first["indoor"], by_first["outdoor"]
    assert len(indoor.rows) == 8 and [r["name"] for r in outdoor.rows] == ["Synthetic outdoor"]   # duplicate from the 2nd source not listed
    assert {"date", "name", "duration", "km", "avg_hr", "avg_power", "np", "speed"} <= set(indoor.rows[0])
    assert {"elev", "vmax", "est"} <= set(outdoor.rows[0])


async def test_dashboard_scopes_show_nerd_plots(user: User):
    await user.open("/dashboard")
    toggle = user.find(ui.toggle).elements.pop()
    toggle.set_value("Indoor")
    await until(lambda: "outdoor" not in tab_names(user) and "indoor" in tab_names(user))
    assert any("Best power and heart rate by duration" in t for t in titles(user))
    assert any("Aerobic efficiency" in t for t in titles(user))
    toggle.set_value("Outdoor")
    await until(lambda: "indoor" not in tab_names(user) and "terrain" in tab_names(user))
    await user.should_see("Terrain and climbing")
    assert any("Climbing speed" in t for t in titles(user))


async def test_activities_list_shows_detail_columns_and_filters(user: User):
    await user.open("/activity")
    await user.should_see("Activities")
    table = list(user.find(ui.table).elements)[0]
    assert len(table.rows) == 9                                                # 8 indoor + 1 outdoor, duplicate hidden
    assert {"when", "day", "name", "kind", "sport", "km", "dur_s", "elev", "speed", "avg_hr", "avg_power", "load"} <= {c["name"] for c in table.columns}
    ride = next(r for r in table.rows if r["uid"] == OUT)
    assert ride["kind"] == "Outdoor" and ride["elev"] == 420 and ride["streams"] == "✓" and ride["km"] > 10
    user.find(ui.toggle).elements.pop().set_value("Outdoor")
    await until(lambda: [r["uid"] for r in list(user.find(ui.table).elements)[0].rows] == [OUT])


async def test_indoor_activity_has_segmented_profile(user: User):
    await user.open(f"/activity?uid={IN}")
    await user.should_see("Synthetic indoor 1")
    await user.should_see("Sections group consecutive time at a similar intensity")
    await user.should_see("HR drift")
    assert set(tab_names(user)) == set(["profile", "route", "climbs", "terrain", "stats", "ts"])
    assert any(e.props.get("label") == "Merge sections shorter than (s)" for e in user.find(ui.number).elements)


async def test_short_intensity_sections_can_be_applied(user: User):
    """Sections shorter than a minute have no normalized power; the table must still render (it used to crash and leave the page empty)."""
    await user.open(f"/activity?uid={IN}")
    await user.should_see("HR drift")
    nums = {e.props.get("label"): e for e in user.find(ui.number).elements}
    nums["Merge sections shorter than (s)"].set_value(0)                      # no merging at all: many sections under 60 s, which have no normalized power
    user.find(kind=ui.button, content="Apply").click()
    await user.should_see("custom segmentation")
    await until(lambda: any(len(t.rows) > 12 and any(r["np"] is None for r in t.rows) for t in user.find(ui.table).elements if t.rows and "np" in t.rows[0]))
    await user.should_not_see("could not be shown")


async def test_outdoor_activity_has_terrain_climbs_and_a_km_sidebar(user: User):
    await user.open(f"/activity?uid={OUT}")
    await user.should_see("Synthetic outdoor")
    await user.should_see("Gradient window")
    await user.should_see("Select a climb for details")
    assert set(tab_names(user)) == set(["profile", "climbs", "terrain", "ts"])
    nums = {e.props.get("label"): e for e in user.find(ui.number).elements}
    assert nums["Minimum length (km)"].value == 0.3 and nums["Gradient window (km)"].value == 0.05      # stored in metres, shown in km
    assert not any(k and k.endswith("(m)") and "length" in k.lower() for k in nums)
    nums["Minimum length (km)"].set_value(4)                                                           # nothing climbs 4 km at the required gradient here
    user.find(kind=ui.button, content="Apply").click()
    await user.should_see("No climbs meet the current criteria")
    await user.should_see("custom segmentation")


async def test_records_page_lists_prs_per_season_and_custom_range(user: User):
    await user.open("/records")
    await user.should_see("All-time personal records")
    await user.should_see("Latest records broken")
    await user.should_see("Custom range")
    assert set(tab_names(user)) == set(["prs", "curve", "climbs"])
    tables = [t for t in user.find(ui.table).elements if t.rows and "dur" in t.rows[0] and "all" in t.rows[0]]
    assert tables and [r["dur"] for r in tables[0].rows] == ["5 s", "15 s", "30 s", "1 min", "2 min", "5 min", "10 min", "15 min", "20 min", "30 min", "45 min", "60 min"]
    user.find(ui.tabs).elements.pop().set_value("curve")
    await until(lambda: any("Power curve" in t for t in titles(user)))
    await user.should_see("Where to improve")
    user.find(ui.tabs).elements.pop().set_value("climbs")
    await user.should_see("How the ranking works")
    await user.should_see("Indoor climbs (from 1 km)")


async def test_training_load_page_compares_planned_and_actual(user: User):
    await user.open("/load")
    await user.should_see("Training load")
    await user.should_see("Week by week")
    assert set(tab_names(user)) == set(["weekly", "sessions", "form", "markers"])
    assert any("Planned against actual per week (load)" in t for t in titles(user))


async def test_power_model_page_has_methodology_plots(user: User):
    await user.open("/power-model")
    await user.should_see("Aligning heart rate with power")
    await user.should_see("Which model, and how good")
    await user.should_see("Can it be trusted for your climbs?")
    assert set(tab_names(user)) == set(["alignment", "accuracy", "learned", "trust", "method"])
    plots = [e for e in user.find(ui.plotly).elements]
    assert len(plots) >= 9


async def test_settings_has_one_bike_input_and_prefills_ftp_and_max_hr_from_intervals(user: User):
    db = get_db()
    db.set_meta("athlete_profile", json.dumps({"ftp": 251, "max_hr": 186, "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M")}))
    try:
        await user.open("/settings")
        await user.should_see("Bike + equipment (kg)")
        vals = {e.props.get("label"): e.value for e in user.find(ui.number).elements}
        assert vals["Rider weight (kg)"] == 82.0 and vals["Bike + equipment (kg)"] == 8.5
        assert vals["FTP (W)"] == 251 and vals["Maximum HR (bpm)"] == 186
        assert not any(k and ("Extra equipment" in k or "Gradient" in k or "Minimum length" in k) for k in vals)   # segmentation moved to the activity sidebar
    finally:
        db.set_meta("athlete_profile", "")
