"""Page smoke tests through NiceGUI's user simulation. Any rendering exception fails the test."""
import pytest
from nicegui import ui
from nicegui.testing import User

OUT, IN = "intervals:out1", "intervals:100"


def titles(user: User) -> list[str]:
    out = []
    for e in user.find(ui.plotly).elements:
        fig = e.figure
        t = fig.layout.title.text if hasattr(fig, "layout") else (fig.get("layout", {}).get("title", {}) or {}).get("text")
        out.append(t or "")
    return out


async def test_dashboard_combined_and_tables(user: User):
    await user.open("/")
    await user.should_see("Training overview")
    await user.should_see("Volume and load")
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
    await user.open("/")
    toggle = user.find(ui.toggle).elements.pop()
    toggle.set_value("Indoor")
    await user.should_see("Indoor performance")
    assert any("Best power and heart rate by duration" in t for t in titles(user))
    assert any("Aerobic efficiency" in t for t in titles(user))
    toggle.set_value("Outdoor")
    await user.should_see("Outdoor performance")
    await user.should_see("Terrain and climbing")
    assert any("Climbing speed" in t for t in titles(user))


async def test_indoor_activity_has_segmented_profile(user: User):
    await user.open(f"/activity?uid={IN}")
    await user.should_see("Synthetic indoor 1")
    await user.should_see("Sections group consecutive time at a similar intensity")
    await user.should_see("HR drift")


async def test_outdoor_activity_has_terrain_and_climbs(user: User):
    await user.open(f"/activity?uid={OUT}")
    await user.should_see("Synthetic outdoor")
    await user.should_see("Gradient window")
    await user.should_see("Climbs")
    await user.should_see("Select a climb for details")


async def test_power_model_page_has_methodology_plots(user: User):
    await user.open("/power-model")
    await user.should_see("Aligning heart rate with power")
    await user.should_see("Which model, and how good")
    await user.should_see("Can it be trusted for your climbs?")
    plots = [e for e in user.find(ui.plotly).elements]
    assert len(plots) >= 9


async def test_settings_defaults_include_your_weights(user: User):
    await user.open("/settings")
    await user.should_see("Rider weight (kg)")
    vals = {e.props.get("label"): e.value for e in user.find(ui.number).elements}
    assert vals["Rider weight (kg)"] == 82.0 and vals["Bike incl. all components (kg)"] == 8.5
