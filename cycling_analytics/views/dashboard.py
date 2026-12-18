from __future__ import annotations
import numpy as np
from nicegui import run, ui
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from data.synchronization import fetch_period_streams, sync_all
from services import get_db
from views import dashboard_data as dd
from views.kit import activity_url, chart, clickable_table, fmt, frame, kpi, row, section
from visualization import dashboard_charts as dc


@ui.page("/")
async def dashboard():
    state = {"which": "Combined", "days": 90}
    with frame("Dashboard"):
        with ui.row().classes("w-full items-center gap-4"):
            ui.label("Training overview").classes("text-2xl font-bold")
            ui.space()
            ui.toggle(["Combined", "Indoor", "Outdoor"], value=state["which"], on_change=lambda e: (state.update(which=e.value), content.refresh())).props("no-caps")
            ui.select({30: "Last 30 days", 90: "Last 90 days", 180: "Last 180 days", 365: "Last year"}, value=state["days"],
                      on_change=lambda e: (state.update(days=e.value), content.refresh())).props("dense outlined")
            sync_btn = ui.button("Synchronize", icon="sync", on_click=lambda: do_sync()).props("no-caps")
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

        async def do_sync():
            sync_btn.disable()
            note = ui.notification("Synchronizing…", spinner=True, timeout=None)
            rep = await run.io_bound(sync_all, get_db(), get_db().load_settings())
            note.dismiss()
            for name, status in rep["sources"].items():
                ui.notify(f"{name}: {status}", type="positive" if status == "ok" else "warning" if status == "not configured" else "negative")
            for e in rep["errors"][:3]:
                ui.notify(e, type="negative", multi_line=True)
            sync_btn.enable()
            content.refresh()

        async def download():
            note = ui.notification("Downloading time-series…", spinner=True, timeout=None)
            rep = await run.io_bound(fetch_period_streams, get_db(), state["days"])
            note.dismiss()
            ui.notify(f"Downloaded {rep['downloaded']} rides" + (f"; {rep['remaining']} more remain, press again" if rep["remaining"] else ""), type="positive")
            content.refresh()

        state["download"] = download
        await content()

        section("Last 10 indoor rides", "Click a row to open the analysis. Power values here are measured.")
        db = get_db()
        clickable_table(dd.columns(dd.COLS_IN), dd.table_rows(db, True), lambda r: ui.navigate.to(activity_url(r["uid"])))
        section("Last 10 outdoor rides", "Estimated climbing power is a model output (set when you open a ride), never a measurement.")
        clickable_table(dd.columns(dd.COLS_OUT), dd.table_rows(db, False), lambda r: ui.navigate.to(activity_url(r["uid"])))


def _render(d: dict, state: dict):
    which, a, k = d["which"], d["a"], d["k"]
    if a.empty:
        ui.label(f"No {which.lower()} rides in this period.").classes("text-slate-600")
        return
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
    w = d["weekly"]
    section("Volume and load")
    with row():
        chart(dc.weekly_volume(w, "hours", "Hours"))
        if which == "Combined":
            chart(dc.mix_donut(a))
        else:
            chart(dc.weekly_volume(w, "km", "Distance (km)"))
    with row():
        if d["fc"] is not None:
            chart(dc.fitness(d["fc"]), 1)
        else:
            ui.label("Fitness curve needs at least 5 rides with a training load over 2+ weeks.").classes("text-sm text-slate-500")
    with row():
        chart(dc.calendar(*d["cal"]), 2)
        chart(dc.duration_hist(a), 2)
    if d["n_streams"] < d["n_rides"] and which != "Combined" or (which == "Combined" and d["n_streams"] < d["n_rides"]):
        with ui.card().classes("w-full bg-amber-50 border shadow-none flex-row items-center gap-4"):
            ui.icon("info", color="amber")
            ui.label(f"Detailed stats use time-series, which are cached for {d['n_streams']} of {d['n_rides']} rides in this period.").classes("flex-1")
            ui.button("Download time-series", icon="download", on_click=state["download"]).props("no-caps flat")
    if which in ("Indoor", "Combined") and d.get("indoor") and not d["indoor"]["rides"].empty:
        _indoor(d)
    if which in ("Outdoor", "Combined"):
        _outdoor(d)


def _indoor(d):
    ind = d["indoor"]
    r = ind["rides"]
    section("Indoor performance", f"Based on {ind['n_streams']} of {ind['n_indoor']} indoor rides with cached time-series. FTP: {fmt(ind['ftp'], 0, ' W')} ({ind['ftp_source']}).")
    with row():
        chart(dc.power_trend(r))
        chart(dc.efficiency(r))
    with row():
        chart(dc.mean_max(ind["best"], d.get("cp")))
        chart(dc.if_tss(r) if "tss" in r and r["tss"].notna().any() else dc.zone_stack(r, "hr_zone_s", HR_ZONES, "Time in heart-rate zones per ride"))
    with row():
        if ind["ftp"]:
            chart(dc.zone_stack(r, "power_zone_s", POWER_ZONES, "Time in power zones per ride (Coggan, % of FTP)"))
        chart(dc.zone_stack(r, "hr_zone_s", HR_ZONES, f"Time in heart-rate zones per ride (max HR {fmt(ind['max_hr'], 0)}: {ind['max_hr_source']})"))
    if d.get("cp"):
        ui.label("The critical-power fit is only meaningful if your best 3–20 min efforts were close to maximal; otherwise it underestimates.").classes("text-xs text-slate-500")


def _outdoor(d):
    a, o = d["a"][d["a"]["kind"] == "Outdoor"], d.get("outdoor")
    if a.empty:
        return
    section("Outdoor performance")
    with row():
        chart(dc.dist_vs_elev(a))
        chart(dc.weekly_climbing(d["weekly"] if d["which"] == "Outdoor" else __import__("analytics.stats", fromlist=["x"]).weekly(a)))
    with row():
        chart(dc.trend(a, "avg_speed_kmh", "km/h", "Average speed per ride"))
        chart(dc.trend(a, "avg_hr", "bpm", "Average heart rate per ride"))
    if o is not None and not o.empty:
        section("Terrain and climbing", f"From {len(o)} outdoor rides with cached time-series.")
        with row():
            chart(dc.terrain_mix(o))
            chart(dc.vam_trend(o))
        with row():
            chart(dc.hr_by_terrain(o), 1)
