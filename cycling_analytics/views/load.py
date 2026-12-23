from __future__ import annotations
from datetime import timedelta
import pandas as pd
from nicegui import run, ui
from views import load_data as ld
from views.kit import activity_url, chart, frame, fmt, kpi, row, section, sync_button, tab_set
from visualization import load_charts as lc


@ui.page("/load")
async def load_page():
    state = {"weeks": 12, "tab": "weekly"}
    with frame("Training load"):
        with ui.row().classes("w-full items-center gap-4"):
            ui.label("Training load").classes("text-2xl font-bold")
            ui.space()
            ui.select({8: "Last 8 weeks", 12: "Last 12 weeks", 26: "Last 26 weeks", 52: "Last 52 weeks"}, value=state["weeks"],
                      on_change=lambda e: (state.update(weeks=e.value), content.refresh())).props("dense outlined")
            sync_button(on_done=lambda: content.refresh())
        ui.label("Load per session and per week against the plan in Intervals.icu, and what it does to your fitness, fatigue and form.").classes("text-slate-600 -mt-3")

        @ui.refreshable
        async def content():
            sp = ui.spinner(size="lg")
            try:
                d = await run.io_bound(ld.build, state["weeks"])
            except Exception as e:
                sp.delete()
                ui.label(f"The load analysis could not be computed: {type(e).__name__}: {e}").classes("bg-red-50 border rounded p-3 text-red-800 w-full")
                return
            sp.delete()
            if d is None:
                ui.label("No activities yet. Press Synchronize.").classes("text-slate-600")
                return
            _render(d, state)
        await content()


def _render(d: dict, state: dict):
    if not d["n_events"]:
        ui.label("No planned workouts are cached, so only actual load is shown. Planned items come from your Intervals.icu calendar: press Synchronize.").classes(
            "bg-amber-50 border rounded p-2 text-amber-800 w-full")
    if d["n_no_load"]:
        ui.label(f"{d['n_no_load']} rides in this period have no training load from Intervals.icu and count as 0.").classes("text-xs text-slate-500")
    panels = tab_set([("weekly", "Weekly: plan vs actual", "date_range"), ("sessions", "Sessions", "format_list_bulleted"), ("form", "Fitness & form", "monitor_heart"),
                      ("markers", "Fitness markers", "trending_up")], state)
    with panels["weekly"]:
        _weekly(d)
    with panels["sessions"]:
        _sessions(d)
    with panels["form"]:
        _form(d)
    with panels["markers"]:
        _markers(d)


def _weekly(d: dict):
    w, today = d["weekly"], d["today"]
    cur = w[w["week"] == pd.Timestamp(today - timedelta(days=today.weekday()))].iloc[0]
    past = w[w["compliance"].notna()]
    with row():
        kpi("This week: load", fmt(cur["load"], 0), f"planned {fmt(cur['planned_load'], 0)}" if cur["planned_load"] else "nothing planned")
        kpi("This week: time", f"{cur['hours']:.1f} h", f"planned {cur['planned_hours']:.1f} h" if cur["planned_hours"] else None)
        kpi("Average weekly load", fmt(w[w["week"] <= cur["week"]]["load"].mean(), 0), f"over {len(w[w['week'] <= cur['week']])} weeks")
        kpi("Plan followed (load)", fmt(past["load"].sum() / past["planned_load"].sum() * 100, 0, " %") if not past.empty and past["planned_load"].sum() else "–", "completed weeks with a plan")
        kpi("Fitness (CTL)", fmt(d["fit"]["ctl"].iloc[-1], 0), f"form {d['fit']['tsb'].iloc[-1]:+.0f}")
    with row():
        chart(lc.weekly_plan_actual(w, "load", "Training load (TSS)"))
        chart(lc.weekly_plan_actual(w, "hours", "Hours"))
    section("Week by week")
    rows = [{"week": f"{r.week:%d %b}", "sessions": int(r.sessions), "hours": round(r.hours, 1), "phours": round(r.planned_hours, 1) or None, "load": round(r.load),
             "pload": round(r.planned_load) or None, "pct": round(r.compliance) if pd.notna(r.compliance) else None, "ctl": _r(r.ctl), "ramp": _r(r.ramp, 1), "mono": _r(r.monotony, 2),
             "strain": _r(r.strain)} for r in w.itertuples()]
    cols = [{"name": k, "label": l, "field": k, "align": "left" if k == "week" else "right"} for k, l in
            [("week", "Week of"), ("sessions", "Rides"), ("hours", "Hours"), ("phours", "Planned h"), ("load", "Load"), ("pload", "Planned load"), ("pct", "% of plan"),
             ("ctl", "CTL (end)"), ("ramp", "CTL change"), ("mono", "Monotony"), ("strain", "Strain")]]
    ui.table(columns=cols, rows=rows, row_key="week").classes("w-full").props("flat dense")
    ui.label("Planned values come from the workouts and races in your Intervals.icu calendar. A week is only judged against its plan once it is over.").classes("text-xs text-slate-500")


def _r(v, nd=0):
    return None if v is None or v != v else (round(v) if nd == 0 else round(v, nd))


def _sessions(d: dict):
    rows, s = d["sessions"], d["summary"]
    with row():
        kpi("Planned sessions", str(s["planned"]), "past, in this period")
        kpi("Ridden as planned", str(s["as_planned"]), "paired with a ride")
        kpi("Replaced", str(s["replaced"]), "another ride that day")
        kpi("Missed", str(s["missed"]), "no ride that day")
        kpi("Unplanned rides", str(s["unplanned"]))
        kpi("Load vs plan", fmt(s["load_pct"], 0, " %") if s["load_pct"] else "–", "on planned days")
    chart(lc.session_load(rows), 1)
    section("Sessions", "A planned workout that was not paired with a ride but has another ride the same day counts as replaced (for example a race instead of the planned session). Click a ride to open it.")
    table_rows = [{"id": f"{i}", "date": r["date"], "name": r["name"] or "–", "kind": r["kind"] or "", "hours": _r(r["hours"], 1), "load": _r(r["load"]), "lph": _r(r["load_per_h"]),
                   "pname": r["planned_name"] or "", "phours": _r(r["planned_hours"], 1), "pload": _r(r["planned_load"]), "delta": _r(r["delta"]), "status": r["status"], "uid": r["uid"]}
                  for i, r in enumerate(rows)]
    cols = [{"name": k, "label": l, "field": k, "align": "left" if k in ("date", "name", "kind", "pname", "status") else "right", "sortable": True} for k, l in
            [("date", "Date"), ("name", "Ride"), ("kind", "Type"), ("hours", "Hours"), ("load", "Load"), ("lph", "Load / h"), ("pname", "Planned workout"), ("phours", "Planned h"),
             ("pload", "Planned load"), ("delta", "Load − plan"), ("status", "Status")]]
    t = ui.table(columns=cols, rows=table_rows, row_key="id", pagination={"rowsPerPage": 15}).classes("w-full cursor-pointer").props("flat dense")
    t.add_slot("body-cell-status", '<q-td :props="props"><q-badge :color="{\'As planned\':\'positive\',\'Replaced\':\'amber-8\',\'Missed\':\'negative\',\'Unplanned\':\'grey-7\'}[props.value]" :label="props.value" /></q-td>')
    t.on("rowClick", lambda e: ui.navigate.to(activity_url(e.args[1]["uid"])) if e.args[1]["uid"] else None)


def _form(d: dict):
    fit = d["fit"]
    chart(lc.fitness_form(fit, d["proj"], d["races"]), 1)
    ui.label("Fitness (CTL) and fatigue (ATL) are exponentially weighted averages of daily load (42 and 7 days); form is fitness minus fatigue. Both start at the average load of the "
             "first four weeks of data instead of zero. The dashed projection assumes every planned workout and race is ridden as planned and nothing else.").classes("text-xs text-slate-500")
    with row():
        chart(lc.ramp_chart(d["weekly"]))
        chart(lc.monotony_strain(d["weekly"]))
    ui.label("Ramp rate: how fast fitness is being built per week. Monotony: how little your daily load varies (hard and easy days should alternate); strain: weekly load multiplied "
             "by monotony. These are guides for managing fatigue, not limits.").classes("text-xs text-slate-500")


def _markers(d: dict):
    ui.label("What shows that you are getting fitter: higher estimated FTP at a similar heart rate, better efficiency on steady rides, and more of your time spent at the intensity you intend.").classes(
        "text-sm text-slate-600")
    chart(lc.eftp_trend(d["eftp"], d["ef"]), 1)
    ui.label("Estimated FTP is 95% of your best 20-minute power in the previous 42 days (it needs a maximal effort of that length, otherwise it reads low). Efficiency factor is "
             "normalized power divided by average HR on indoor rides; a rise on similar rides means more power for the same heart rate.").classes("text-xs text-slate-500")
    if not d["zones"].empty:
        chart(lc.zone_distribution(d["zones"]), 1)
        ui.label("Most of the time at low intensity with a smaller share at high intensity is a typical endurance build; the share of moderate (Z3) time shows how much 'grey zone' you ride.").classes(
            "text-xs text-slate-500")
    else:
        ui.label("The intensity distribution needs indoor rides with cached power time-series in this period.").classes("text-sm text-slate-500")
