from __future__ import annotations
from datetime import date, timedelta
from nicegui import run, ui
from analytics import records as rec
from analytics.power_curve import DURATIONS_S, fit_cp
from data.synchronization import fetch_period_streams, sync_all
from services import get_db, power_rides
from views.kit import activity_url, chart, frame, row, section, tab_set
from visualization import records_charts as rc

KEY_DURATIONS = [60, 300, 1200, 3600]
PERIODS = {"30": "Last 30 days", "90": "Last 90 days", "180": "Last 180 days", "season": "Current season", "custom": "Custom range (Personal records tab)"}


def build(scope: str) -> dict:
    db, cfg = get_db(), get_db().load_settings()
    d = power_rides(db, cfg, scope)
    rides = d["rides"]
    d["cfg"], d["history"] = cfg, rec.record_history(rides)
    d["all_time"] = rec.best_efforts(rides)
    d["seasons"] = sorted({r["season"] for r in rides}, reverse=True)
    d["by_season"] = {s: rec.best_efforts(rides, season=s) for s in d["seasons"]}
    d["curve_all"] = rec.best_efforts(rides, DURATIONS_S)
    d["curve_seasons"] = {s: rec.best_efforts(rides, DURATIONS_S, season=s) for s in d["seasons"]}
    return d


def _w(p, weight=None):
    return f"{p:.0f} W" + (f" · {p / weight:.2f} W/kg" if weight else "")


def _open(uid):
    ui.navigate.to(activity_url(uid))


@ui.page("/records")
async def records_page():
    state = {"scope": "All", "tab": "prs", "since": None, "until": None, "period": "90", "mode": "w"}
    with frame("Records"):
        with ui.row().classes("w-full items-center gap-4"):
            ui.label("Personal records & power curve").classes("text-2xl font-bold")
            ui.space()
            ui.toggle(["All", "Indoor", "Outdoor"], value=state["scope"], on_change=lambda e: (state.update(scope=e.value), content.refresh())).props("no-caps")
        ui.label("Best average power for 5, 15 and 30 s and 1, 2, 5, 10, 15, 20, 30, 45 and 60 min, from the power time-series of your rides.").classes("text-slate-600 -mt-3")

        @ui.refreshable
        async def content():
            sp = ui.spinner(size="lg")
            try:
                d = await run.io_bound(build, state["scope"])
            except Exception as e:
                sp.delete()
                ui.label(f"Records could not be computed: {type(e).__name__}: {e}").classes("bg-red-50 border rounded p-3 text-red-800 w-full")
                return
            sp.delete()
            _render(d, state, content)
        await content()


def _data_banner(d: dict, content):
    """Records need time-series: say how many rides are covered and offer to fetch the rest and older history."""
    async def download():
        n = ui.notification("Downloading time-series…", spinner=True, timeout=None)
        rep = await run.io_bound(fetch_period_streams, get_db(), 3650, 60)
        n.dismiss()
        ui.notify(f"Downloaded {rep['downloaded']} rides" + (f"; {rep['remaining']} more remain, press again" if rep["remaining"] else ""), type="positive")
        content.refresh()

    async def history(years):
        n = ui.notification(f"Fetching {years} year(s) of history…", spinner=True, timeout=None)
        rep = await run.io_bound(sync_all, get_db(), get_db().load_settings(), int(years * 366))
        n.dismiss()
        for e in rep["errors"][:3]:
            ui.notify(e, type="negative", multi_line=True)
        ui.notify(f"{rep['new']} new rides found. Now download their time-series.", type="positive")
        content.refresh()
    first = min((r["date"] for r in d["rides"]), default=None)
    with ui.card().classes("w-full shadow-none border bg-slate-100 flex-row items-center gap-4 flex-wrap"):
        ui.icon("info", color="primary")
        ui.label(f"{len(d['rides'])} of {d['n_total']} rides have power data; {d['n_missing']} have no time-series cached yet"
                 + (f". Oldest ride with power: {first}." if first else ".")).classes("flex-1")
        if d["n_missing"]:
            ui.button("Download time-series", icon="download", on_click=download).props("no-caps flat")
        sel = ui.select({1: "1 year", 2: "2 years", 3: "3 years", 5: "5 years"}, value=2, label="Older history").props("dense outlined").classes("w-32")
        ui.button("Fetch older rides", icon="history", on_click=lambda: history(sel.value)).props("no-caps flat")


def _render(d: dict, state: dict, content):
    _data_banner(d, content)
    if not d["rides"]:
        ui.label("No rides with power data yet. Download the time-series of your rides, or widen the scope.").classes("text-slate-600")
        return
    panels = tab_set([("prs", "Personal records", "emoji_events"), ("curve", "Power curve", "show_chart")], state)
    with panels["prs"]:
        _records_tab(d, state)
    with panels["curve"]:
        _curve_tab(d, state)


# ------------------------------------------------------------------------------------------------ personal records
def _records_tab(d: dict, state: dict):
    weight = d["cfg"].rider_weight_kg
    best, history = d["all_time"], d["history"]
    recent = rec.recent_records(history, date.today(), 30)
    section("All-time personal records", "A gold card means the record was set in the last 30 days. Click a card to open that ride.")
    with ui.row().classes("w-full gap-3 flex-wrap"):
        for dur in rec.PR_DURATIONS:
            b = best.get(dur)
            new = dur in recent
            with ui.card().classes("w-[170px] p-3 gap-0 shadow-none border cursor-pointer").style("border:2px solid #f59e0b;background:#fffbeb" if new else "") as card:
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label(rec.duration_label(dur)).classes("text-xs uppercase tracking-wide text-slate-500")
                    if new:
                        ui.badge("NEW PR", color="amber-8")
                ui.label(f"{b['power']:.0f} W" if b else "–").classes("text-2xl font-bold text-slate-800")
                ui.label(f"{b['power'] / weight:.2f} W/kg" if b and weight else " ").classes("text-xs text-slate-600")
                ui.label(f"{b['date']} · {b['kind']}" if b else "no data").classes("text-xs text-slate-500")
                ui.label(b["name"] if b else " ").classes("text-xs text-slate-500 truncate w-full")
            if b:
                card.on("click", lambda uid=b["uid"]: _open(uid))
    section("Latest records broken", "Every time one of the all-time records was beaten, newest first.")
    rows = [{"id": f"{h['uid']}|{h['duration']}", "date": h["date"], "dur": rec.duration_label(h["duration"]), "p": round(h["power"]), "prev": round(h["previous"]) if h["previous"] else None,
             "gain": round(h["power"] - h["previous"]) if h["previous"] else None, "name": h["name"], "uid": h["uid"]} for h in reversed(history[-40:])]
    cols = [{"name": k, "label": l, "field": k, "align": "left" if k in ("date", "dur", "name") else "right", "sortable": True}
            for k, l in [("date", "Date"), ("dur", "Duration"), ("p", "New record (W)"), ("prev", "Previous (W)"), ("gain", "Gain (W)"), ("name", "Ride")]]
    t = ui.table(columns=cols, rows=rows, row_key="id", pagination=8).classes("w-full cursor-pointer").props("flat dense")
    t.on("rowClick", lambda e: _open(e.args[1]["uid"]))
    ui.label("The first ride with power sets every record, so the earliest entries are not real improvements.").classes("text-xs text-slate-500 -mt-2")

    section("Per season", f"Seasons {'are calendar years' if d['cfg'].season_start_month == 1 else 'start in month ' + str(d['cfg'].season_start_month)} (change in Settings). "
                          "The season holding the all-time record is highlighted.")
    seasons = d["seasons"]
    rows = []
    for dur in rec.PR_DURATIONS:
        r = {"dur": rec.duration_label(dur), "all": f"{best[dur]['power']:.0f}" if dur in best else "–", "best": None}
        top = 0
        for s in seasons:
            b = d["by_season"][s].get(dur)
            r[f"s{s}"] = f"{b['power']:.0f}" if b else "–"
            if b and b["power"] > top:
                top, r["best"] = b["power"], f"s{s}"
        rows.append(r)
    cols = [{"name": "dur", "label": "Duration", "field": "dur", "align": "left"}, {"name": "all", "label": "All time (W)", "field": "all", "align": "right"}] + [
        {"name": f"s{s}", "label": f"{s} (W)", "field": f"s{s}", "align": "right"} for s in seasons]
    t = ui.table(columns=cols, rows=rows, row_key="dur").classes("w-full").props("flat dense")
    t.add_slot("body-cell", '<q-td :props="props" :class="props.row.best === props.col.name ? \'bg-amber-100 text-weight-bold\' : \'\'">{{ props.value }}</q-td>')

    section("Custom range", "Pick any period (for example a training block or a race build) to see the best efforts inside it.")
    _custom_range(d, state)


def _custom_range(d: dict, state: dict):
    weight = d["cfg"].rider_weight_kg
    rides = d["rides"]
    today = date.today()

    @ui.refreshable
    def result():
        since, until = state["since"] or None, state["until"] or None
        if not since and not until:
            ui.label("Choose a start and/or end date.").classes("text-sm text-slate-500")
            return
        best = rec.best_efforts(rides, since=since, until=until)
        n = sum(1 for r in rides if (not since or r["date"] >= since) and (not until or r["date"] <= until))
        if not best:
            ui.label("No rides with power in that range.").classes("text-sm text-slate-500")
            return
        ui.label(f"{n} rides with power between {since or 'the start'} and {until or 'today'}.").classes("text-sm text-slate-500")
        rows = []
        for dur in rec.PR_DURATIONS:
            b, a = best.get(dur), d["all_time"].get(dur)
            rows.append({"dur": rec.duration_label(dur), "p": round(b["power"]) if b else None, "wkg": round(b["power"] / weight, 2) if b and weight else None,
                         "hr": round(b["hr"]) if b and b["hr"] else None, "pct": round(b["power"] / a["power"] * 100) if b and a else None,
                         "pr": "🏆 all-time record" if b and a and b["uid"] == a["uid"] else "", "date": b["date"] if b else None, "name": b["name"] if b else "",
                         "uid": b["uid"] if b else ""})
        cols = [{"name": k, "label": l, "field": k, "align": "left" if k in ("dur", "date", "name", "pr") else "right"} for k, l in
                [("dur", "Duration"), ("p", "Best (W)"), ("wkg", "W/kg"), ("hr", "HR in effort"), ("pct", "% of all-time record"), ("pr", ""), ("date", "Date"), ("name", "Ride")]]
        t = ui.table(columns=cols, rows=rows, row_key="dur").classes("w-full cursor-pointer").props("flat dense")
        t.on("rowClick", lambda e: _open(e.args[1]["uid"]) if e.args[1]["uid"] else None)

    def set_range(**kw):
        state.update(kw)
        result.refresh()
    quick = {"Last 30 days": 30, "Last 90 days": 90, "Last 180 days": 180, "Last 365 days": 365}
    with ui.row().classes("items-center gap-3"):
        a = ui.input("From", value=state["since"], on_change=lambda e: set_range(since=e.value)).props("type=date outlined dense clearable").classes("w-44")
        b = ui.input("To", value=state["until"], on_change=lambda e: set_range(until=e.value)).props("type=date outlined dense clearable").classes("w-44")
        for label, n in quick.items():
            ui.button(label, on_click=lambda n=n: (a.set_value((today - timedelta(days=n)).isoformat()), b.set_value(today.isoformat()))).props("flat no-caps dense")
    result()


# ------------------------------------------------------------------------------------------------ power curve
def _period_bounds(d: dict, state: dict) -> tuple[str, str, str]:
    today = date.today()
    p = state["period"]
    if p == "custom" and (state["since"] or state["until"]):
        return state["since"] or "1970-01-01", state["until"] or today.isoformat(), "Custom range"
    if p == "season":
        cur = rec.season_of(today.isoformat(), d["cfg"].season_start_month)
        lo, hi = rec.season_range(cur, d["cfg"].season_start_month)
        return lo, min(hi, today.isoformat()), f"Season {cur}"
    n = int(p) if p.isdigit() else 90
    return (today - timedelta(days=n - 1)).isoformat(), today.isoformat(), f"Last {n} days"


def _curve_tab(d: dict, state: dict):
    weight = d["cfg"].rider_weight_kg

    @ui.refreshable
    def body():
        rides = d["rides"]
        today = date.today()
        since, until, label = _period_bounds(d, state)
        current = rec.best_efforts(rides, DURATIONS_S, since=since, until=until)
        curves = {"All time": d["curve_all"], **{f"Season {s}": d["curve_seasons"][s] for s in d["seasons"][:4]}}
        if current and label not in curves:
            curves[label] = current
        cp = fit_cp({t: b["power"] for t, b in d["curve_all"].items()})
        chart(rc.power_curves(curves, state["mode"], weight, cp, "All time"), 1)
        if cp:
            ui.label(f"Critical-power fit of the all-time curve (3–20 min): CP {cp['cp']:.0f} W, W′ {cp['w_prime_kj']:.1f} kJ, R² {cp['r2']:.2f}. "
                     "Meaningful only if those efforts were close to maximal.").classes("text-xs text-slate-500")
        if state["mode"] == "wkg" and not weight:
            ui.label("Set your rider weight in Settings to see W/kg.").classes("text-amber-700 text-sm")

        section(f"Where to improve: {label}", f"{since} → {until}. The period is compared with your all-time records and with the equal period before it.")
        pbest = rec.best_efforts(rides, since=since, until=until)
        p0, p1 = rec.previous_period(since, until)
        prev = rec.best_efforts(rides, since=p0, until=p1)
        if not pbest:
            ui.label("No rides with power in this period.").classes("text-slate-600")
            return
        with row():
            chart(rc.comparison_bars(rec.compare(pbest, d["all_time"]), "Period as a percentage of your all-time records", "all-time record"))
            chart(rc.comparison_bars(rec.compare(pbest, prev), f"Period as a percentage of the previous period ({p0} → {p1})", "previous period"))
        notes = rec.insights(pbest, d["all_time"], prev, today)
        with ui.card().classes("w-full shadow-none border"):
            ui.label("What the numbers say").classes("font-semibold")
            for n in notes:
                ui.label("• " + n).classes("text-sm")
            if not notes:
                ui.label("Nothing stands out: the period matches your records and the previous period.").classes("text-sm text-slate-500")
        _comparison_table(pbest, prev, d["all_time"], today, weight)

        section("Shape of your curve by season", "Each season's best power as a percentage of that season's own 20-minute power: it shows which end of the curve you are building, "
                                                  "independent of overall fitness.")
        shape = rec.shape_by_period({f"Season {s}": d["by_season"][s] for s in d["seasons"]})
        if shape:
            cols = [{"name": "period", "label": "Season", "field": "period", "align": "left"}] + [{"name": str(x), "label": rec.duration_label(x), "field": str(x), "align": "right"}
                                                                                                    for x in rec.PR_DURATIONS]
            ui.table(columns=cols, rows=[{k: (round(v) if isinstance(v, float) else v) for k, v in r.items()} for r in shape], row_key="period").classes("w-full").props("flat dense")
        else:
            ui.label("Needs a 20-minute effort in a season.").classes("text-sm text-slate-500")

        section("Progression", "Each dot is the best effort of one ride; the line is the running all-time record.")
        chart(rc.progression_chart({k: rec.progression(rides, k) for k in KEY_DURATIONS}), 1)
        chart(rc.rolling_chart({k: rec.rolling_best(rides, k, 42) for k in KEY_DURATIONS}, 42), 1)

    with ui.row().classes("items-center gap-4"):
        ui.toggle({"w": "Watts", "wkg": "W/kg", "pct20": "% of 20 min"}, value=state["mode"], on_change=lambda e: (state.update(mode=e.value), body.refresh())).props("no-caps dense")
        ui.select(PERIODS, value=state["period"], label="Compare period", on_change=lambda e: (state.update(period=e.value), body.refresh())).props("dense outlined").classes("w-72")
    body()


def _comparison_table(pbest, prev, all_time, today, weight):
    rows = []
    for dur in rec.PR_DURATIONS:
        c, p, a = pbest.get(dur), prev.get(dur), all_time.get(dur)
        rows.append({"dur": rec.duration_label(dur), "cur": round(c["power"]) if c else None, "wkg": round(c["power"] / weight, 2) if c and weight else None,
                     "prev": round(p["power"]) if p else None, "dprev": round(c["power"] - p["power"]) if c and p else None,
                     "all": round(a["power"]) if a else None, "pct": round(c["power"] / a["power"] * 100) if c and a else None,
                     "age": (today - date.fromisoformat(a["date"])).days if a else None})
    cols = [{"name": k, "label": l, "field": k, "align": "left" if k == "dur" else "right"} for k, l in
            [("dur", "Duration"), ("cur", "Period best (W)"), ("wkg", "W/kg"), ("prev", "Previous period (W)"), ("dprev", "Change (W)"), ("all", "All-time record (W)"),
             ("pct", "% of record"), ("age", "Record set (days ago)")]]
    ui.table(columns=cols, rows=rows, row_key="dur").classes("w-full").props("flat dense")
