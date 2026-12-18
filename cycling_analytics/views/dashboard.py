from __future__ import annotations
import numpy as np
from nicegui import run, ui
from analytics import stats
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from data.synchronization import fetch_period_streams
from services import get_db
from views import dashboard_data as dd
from views.kit import activity_url, chart, clickable_table, fmt, frame, kpi, row, section, sync_button, tab_set
from visualization import dashboard_charts as dc


@ui.page("/dashboard")
async def dashboard():
    state = {"which": "Combined", "days": 90, "tab": "overview"}
    with frame("Dashboard"):
        with ui.row().classes("w-full items-center gap-4"):
            ui.label("Training overview").classes("text-2xl font-bold")
            ui.space()
            ui.toggle(["Combined", "Indoor", "Outdoor"], value=state["which"], on_change=lambda e: (state.update(which=e.value), content.refresh())).props("no-caps")
            ui.select({30: "Last 30 days", 90: "Last 90 days", 180: "Last 180 days", 365: "Last year"}, value=state["days"],
                      on_change=lambda e: (state.update(days=e.value), content.refresh())).props("dense outlined")
            sync_button(on_done=lambda: content.refresh())
        last = ui.label().classes("text-xs text-slate-500 -mt-3")

        @ui.refreshable
        async def content():
            last.set_text(f"Last synchronized: {get_db().get_meta('last_sync', 'never')} · data is cached locally and works offline")
            spinner = ui.spinner(size="lg")
            d = await run.io_bound(dd.build, state["which"], state["days"])
            spinner.delete()
            if d is None:
                ui.label("No activities yet. Fill in .env and press Synchronize.").classes("text-slate-600")
                return
            _render(d, state)

        async def download():
            note = ui.notification("Downloading time-series…", spinner=True, timeout=None)
            rep = await run.io_bound(fetch_period_streams, get_db(), state["days"])
            note.dismiss()
            ui.notify(f"Downloaded {rep['downloaded']} rides" + (f"; {rep['remaining']} more remain, press again" if rep["remaining"] else ""), type="positive")
            content.refresh()

        state["download"] = download
        await content()


def _render(d: dict, state: dict):
    which, a = d["which"], d["a"]
    if a.empty:
        ui.label(f"No {which.lower()} rides in this period.").classes("text-slate-600")
        return
    if d["n_streams"] < d["n_rides"]:
        with ui.card().classes("w-full bg-amber-50 border shadow-none flex-row items-center gap-4"):
            ui.icon("info", color="amber")
            ui.label(f"Detailed stats use time-series, which are cached for {d['n_streams']} of {d['n_rides']} rides in this period.").classes("flex-1")
            ui.button("Download time-series", icon="download", on_click=state["download"]).props("no-caps flat")
    ind = d.get("indoor")
    has_indoor = which in ("Indoor", "Combined") and ind is not None and not ind["rides"].empty
    out = d.get("outdoor")
    has_outdoor = which in ("Outdoor", "Combined") and not d["a"][d["a"]["kind"] == "Outdoor"].empty
    has_terrain = has_outdoor and out is not None and not out.empty
    items = [("overview", "Overview", "dashboard"), ("load", "Fitness & load", "monitor_heart")]
    if has_indoor:
        items += [("indoor", "Indoor performance", "bolt"), ("zones", "Intensity zones", "donut_large")]
    if has_outdoor:
        items.append(("outdoor", "Outdoor performance", "directions_bike"))
    if has_terrain:
        items.append(("terrain", "Terrain & climbing", "landscape"))
    items.append(("rides", "Recent rides", "table_rows"))
    panels = tab_set(items, state)
    with panels["overview"]:
        _overview(d, state)
    with panels["load"]:
        _load(d)
    if has_indoor:
        with panels["indoor"]:
            _indoor(d)
        with panels["zones"]:
            _zones(d)
    if has_outdoor:
        with panels["outdoor"]:
            _outdoor(d)
    if has_terrain:
        with panels["terrain"]:
            _terrain(out)
    with panels["rides"]:
        _recent()


def _overview(d: dict, state: dict):
    which, a, k, w = d["which"], d["a"], d["k"], d["weekly"]
    with row():
        kpi("Rides", f"{k['rides']}")
        kpi("Time", f"{k['hours']:.1f} h", f"{k['hours'] / max(state['days'] / 7, 1):.1f} h per week")
        kpi("Distance", f"{k['km']:,.0f} km", f"avg {fmt(k['avg_speed'], 1, ' km/h')}")
        if which != "Indoor":
            kpi("Climbing", f"{k['elev']:,.0f} m", f"{k['elev'] / max(k['km'], 1):.1f} m per km")
        kpi("Avg heart rate", fmt(k["avg_hr"], 0, " bpm"))
        kpi("Training load", fmt(k["load"], 0), "from Intervals.icu" if k["load"] else "not available")
        ind, cp = d.get("indoor"), d.get("cp")
        if which == "Indoor" and ind and not ind["rides"].empty:
            r = ind["rides"]
            kpi("Avg normalized power", fmt(np.average(r["np"].dropna(), weights=r.loc[r["np"].notna(), "duration_s"]), 0, " W"), "indoor, measured")
            kpi("Work", f"{r['kj'].sum():,.0f} kJ")
            kpi("FTP", fmt(ind["ftp"], 0, " W"), ind["ftp_source"][:42])
            if cp:
                kpi("Critical power", f"{cp['cp']:.0f} W", f"W′ {cp['w_prime_kj']:.1f} kJ · fit R² {cp['r2']:.2f}")
    with row():
        chart(dc.weekly_volume(w, "hours", "Hours"))
        chart(dc.mix_donut(a) if which == "Combined" else dc.weekly_volume(w, "km", "Distance (km)"))
    with row():
        chart(dc.duration_hist(a))
        chart(dc.weekly_volume(w, "km", "Distance (km)") if which == "Combined" else dc.trend(a, "avg_hr", "bpm", "Average heart rate per ride"))


def _load(d: dict):
    w = d["weekly"]
    with row():
        if d["fc"] is not None:
            chart(dc.fitness(d["fc"]), 1)
        else:
            ui.label("Fitness curve needs at least 5 rides with a training load over 2+ weeks.").classes("text-sm text-slate-500")
    with row():
        chart(dc.weekly_volume(w, "load", "Training load"))
        chart(dc.calendar(*d["cal"]))
    ui.label("Fitness (CTL) and fatigue (ATL) are exponentially weighted averages of the daily load; form is fitness minus fatigue. The curve starts from zero at the first ride in the "
             "period, so early values are low.").classes("text-xs text-slate-500")


def _indoor(d: dict):
    ind, r = d["indoor"], d["indoor"]["rides"]
    section("Indoor performance", f"Based on {ind['n_streams']} of {ind['n_indoor']} indoor rides with cached time-series. FTP: {fmt(ind['ftp'], 0, ' W')} ({ind['ftp_source']}).")
    with row():
        chart(dc.power_trend(r))
        chart(dc.efficiency(r))
    with row():
        chart(dc.mean_max(ind["best"], d.get("cp")))
        chart(dc.if_tss(r) if "tss" in r and r["tss"].notna().any() else dc.zone_stack(r, "hr_zone_s", HR_ZONES, "Time in heart-rate zones per ride"))
    if d.get("cp"):
        ui.label("The critical-power fit is only meaningful if your best 3–20 min efforts were close to maximal; otherwise it underestimates.").classes("text-xs text-slate-500")


def _zones(d: dict):
    ind, r = d["indoor"], d["indoor"]["rides"]
    section("Time in zones per indoor ride")
    with row():
        if ind["ftp"]:
            chart(dc.zone_stack(r, "power_zone_s", POWER_ZONES, f"Time in power zones per ride (Coggan, FTP {fmt(ind['ftp'], 0)} W: {ind['ftp_source'][:30]})"))
        chart(dc.zone_stack(r, "hr_zone_s", HR_ZONES, f"Time in heart-rate zones per ride (max HR {fmt(ind['max_hr'], 0)}: {ind['max_hr_source']})"))


def _outdoor(d: dict):
    a = d["a"][d["a"]["kind"] == "Outdoor"]
    section("Outdoor performance")
    with row():
        chart(dc.dist_vs_elev(a))
        chart(dc.weekly_climbing(d["weekly"] if d["which"] == "Outdoor" else stats.weekly(a)))
    with row():
        chart(dc.trend(a, "avg_speed_kmh", "km/h", "Average speed per ride"))
        chart(dc.trend(a, "avg_hr", "bpm", "Average heart rate per ride"))


def _terrain(o):
    section("Terrain and climbing", f"From {len(o)} outdoor rides with cached time-series. Segmentation uses the defaults saved from the Activities sidebar.")
    with row():
        chart(dc.terrain_mix(o))
        chart(dc.vam_trend(o))
    with row():
        chart(dc.hr_by_terrain(o), 1)


def _recent():
    db = get_db()
    section("Last 10 indoor rides", "Click a row to open the analysis. Power values here are measured.")
    clickable_table(dd.columns(dd.COLS_IN), dd.table_rows(db, True), lambda r: ui.navigate.to(activity_url(r["uid"])))
    section("Last 10 outdoor rides", "Estimated climbing power is a model output (set when you open a ride), never a measurement.")
    clickable_table(dd.columns(dd.COLS_OUT), dd.table_rows(db, False), lambda r: ui.navigate.to(activity_url(r["uid"])))
    ui.link("Browse all activities →", "/activity").classes("text-primary no-underline")
