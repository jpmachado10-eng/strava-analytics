"""Calendar: past rides and planned events (workouts, races, notes) from the local cache, similar to the Intervals.icu calendar."""
from __future__ import annotations
import calendar as cal
from datetime import date, datetime, timedelta
from nicegui import ui
from services import get_db
from views import calendar_data as cd
from views.kit import activity_url, frame, kpi, sync_button, tab_set

# category -> (label, emoji, background, border colour)
EVENT_STYLE = {
    "WORKOUT": ("Planned workout", "📋", "#fef3c7", "#f59e0b"), "RACE_A": ("Race A", "🏁", "#fee2e2", "#dc2626"),
    "RACE_B": ("Race B", "🏁", "#ffedd5", "#ea580c"), "RACE_C": ("Race C", "🏁", "#fef9c3", "#ca8a04"),
    "NOTE": ("Note", "📝", "#f1f5f9", "#64748b"), "HOLIDAY": ("Holiday", "🌴", "#ccfbf1", "#0d9488"),
    "SICK": ("Sick", "🤒", "#fae8ff", "#c026d3"), "INJURED": ("Injured", "🩹", "#fae8ff", "#c026d3"),
    "TARGET": ("Target", "🎯", "#e0e7ff", "#4f46e5"), "PLAN": ("Training plan", "🗓", "#ede9fe", "#7c3aed")}
RIDE_STYLE = {True: ("#dbeafe", "#2563eb"), False: ("#dcfce7", "#16a34a")}   # indoor / outdoor
RACES = ("RACE_A", "RACE_B", "RACE_C", "TARGET")


def _chip(bg: str, border: str, title: str, sub: str, on_click, dashed: bool = False):
    with ui.element("div").classes("rounded px-1 py-0.5 mb-1 cursor-pointer overflow-hidden w-full").style(
            f"min-width:0;background:{bg};border-left:3px {'dashed' if dashed else 'solid'} {border}") as el:
        ui.label(title).classes("text-xs font-medium leading-tight truncate w-full")
        if sub:
            ui.label(sub).classes("text-[11px] text-slate-600 leading-tight truncate w-full")
    el.on("click", on_click)
    el.tooltip(f"{title}\n{sub}" if sub else title)


def show_event(e: dict):
    label, emoji, _, border = EVENT_STYLE.get(e["category"], (e["category"], "", "", "#64748b"))
    with ui.dialog() as dlg, ui.card().classes("min-w-[420px] max-w-[640px] gap-2"):
        ui.label(f"{emoji} {e.get('name') or label}").classes("text-lg font-bold")
        ui.label(f"{label} · {datetime.fromisoformat(e['start_local']):%A %d %B %Y}").classes("text-sm text-slate-500")
        details = [("Planned time", cd.hm(e.get("duration_s"))), ("Distance", f"{e['distance_m'] / 1000:.0f} km" if e.get("distance_m") else ""),
                   ("Planned load", f"{e['load']:.0f} TSS" if e.get("load") else ""), ("Sport", e.get("type") or "")]
        with ui.row().classes("gap-6"):
            for k, v in details:
                if v:
                    with ui.column().classes("gap-0"):
                        ui.label(k).classes("text-xs uppercase text-slate-500")
                        ui.label(v).classes("font-semibold")
        if e.get("description"):
            ui.label(e["description"]).classes("text-sm whitespace-pre-line")
        ui.button("Close", on_click=dlg.close).props("flat no-caps")
    dlg.open()


def _day_cell(d: date, items: dict, month: int, today: date):
    other = d.month != month
    with ui.element("div").classes("p-1 flex flex-col").style(f"background:{'#f8fafc' if other else '#ffffff'};min-height:122px;min-width:0;overflow:hidden;{'opacity:.6;' if other else ''}"):
        with ui.row().classes("items-center justify-between w-full"):
            lab = ui.label(f"{d.day} {d:%b}" if d.day == 1 else str(d.day)).classes("text-xs rounded-full px-1.5 " + (
                "bg-primary text-white font-bold" if d == today else "text-slate-500"))
            if d == today:
                lab.tooltip("Today")
        for a in items["rides"]:
            bg, border = RIDE_STYLE[bool(a["is_indoor"])]
            _chip(bg, border, a["name"] or "Ride", cd.ride_summary(a), lambda a=a: ui.navigate.to(activity_url(a["uid"])))
        for e in items["events"]:
            label, emoji, bg, border = EVENT_STYLE.get(e["category"], (e["category"], "", "#f1f5f9", "#64748b"))
            planned = e["category"] == cd.PLANNED
            _chip(bg, border, f"{emoji} {e.get('name') or label}", cd.event_summary(e), lambda e=e: show_event(e), dashed=planned)


def _week_cell(s: dict):
    with ui.element("div").classes("p-2 flex flex-col gap-0").style("background:#f8fafc;min-height:122px"):
        if s["rides"]:
            ui.label(f"{s['hours']:.1f} h").classes("text-base font-bold text-slate-800")
            ui.label(f"{s['km']:.0f} km" + (f" · {s['elev']:.0f} m" if s["elev"] else "")).classes("text-xs text-slate-600")
            if s["load"]:
                ui.label(f"Load {s['load']:.0f}").classes("text-xs text-slate-600")
        else:
            ui.label("–").classes("text-slate-400")
        if s["planned"]:
            ui.label(f"Planned {s['planned_hours']:.1f} h" + (f" · {s['planned_load']:.0f}" if s["planned_load"] else "")).classes("text-xs font-medium").style("color:#b45309")
        if s["ctl"] is not None:
            ui.label(f"Fitness {s['ctl']:.0f} · Form {s['tsb']:+.0f}").classes("text-[11px] text-slate-500 mt-auto")


def _month_grid(m: dict, first: date, today: date):
    with ui.element("div").classes("w-full").style("display:grid;grid-template-columns:repeat(7,minmax(0,1fr)) 150px;gap:1px;background:#e2e8f0;border:1px solid #e2e8f0"):
        for h in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Week"]:
            ui.label(h).classes("text-xs font-semibold text-slate-600 text-center py-1 bg-slate-100")
        for week, summary in zip(m["weeks"], m["summaries"]):
            for d in week:
                _day_cell(d, m["days"][d], first.month, today)
            _week_cell(summary)


def _legend():
    with ui.row().classes("gap-4 items-center text-xs text-slate-600"):
        for label, (bg, border) in (("Indoor ride", RIDE_STYLE[True]), ("Outdoor ride", RIDE_STYLE[False]), ("Planned workout", EVENT_STYLE["WORKOUT"][2:]),
                                    ("Race / target", EVENT_STYLE["RACE_A"][2:]), ("Note / holiday / illness", EVENT_STYLE["NOTE"][2:])):
            with ui.row().classes("items-center gap-1"):
                ui.element("div").classes("w-3 h-3 rounded").style(f"background:{bg};border:1px solid {border}")
                ui.label(label)


def _agenda(db, today: date):
    events = db.list_events(f"{today}T00:00:00", f"{today + timedelta(days=90)}T23:59:59")
    nxt = next((e for e in events if e["category"] in RACES), None)
    with ui.row().classes("w-full gap-4"):
        kpi("Planned items (90 days)", str(len(events)), f"{sum(e['category'] == cd.PLANNED for e in events)} workouts")
        if nxt:
            days = (datetime.fromisoformat(nxt["start_local"]).date() - today).days
            kpi("Next race / target", f"in {days} days" if days else "today", nxt.get("name") or EVENT_STYLE[nxt["category"]][0])
        wk = [e for e in events if e["category"] == cd.PLANNED and datetime.fromisoformat(e["start_local"]).date() < today + timedelta(days=7)]
        kpi("Planned next 7 days", f"{sum(e.get('duration_s') or 0 for e in wk) / 3600:.1f} h", f"{len(wk)} workouts · load {sum(e.get('load') or 0 for e in wk):.0f}")
    if not events:
        ui.label("No planned workouts, races or notes in the next 90 days. They come from your Intervals.icu calendar: configure the API key in .env and press Synchronize.").classes("text-slate-600")
        return
    rows = []
    for e in events:
        label, emoji, _, _ = EVENT_STYLE.get(e["category"], (e["category"], "", "", ""))
        dt = datetime.fromisoformat(e["start_local"])
        rows.append({"id": e["uid"], "date": f"{dt:%a %d %b}", "iso": e["start_local"], "type": f"{emoji} {label}", "name": e.get("name") or "", "time": cd.hm(e.get("duration_s")),
                     "load": round(e["load"]) if e.get("load") else None, "sport": e.get("type") or "",
                     "desc": (e.get("description") or "").replace("\n", " ")[:120]})
    cols = [{"name": k, "label": l, "field": k, "align": a, "sortable": k in ("date", "load")} for k, l, a in
            [("date", "Date", "left"), ("type", "Type", "left"), ("name", "Name", "left"), ("time", "Planned time", "right"), ("load", "Load (TSS)", "right"),
             ("sport", "Sport", "left"), ("desc", "Description", "left")]]
    t = ui.table(columns=cols, rows=rows, row_key="id", pagination=15).classes("w-full cursor-pointer").props("flat dense")
    by_uid = {e["uid"]: e for e in events}
    t.on("rowClick", lambda e: show_event(by_uid[e.args[1]["id"]]))


@ui.page("/")
async def calendar_page():
    db = get_db()
    state = {"month": date.today().replace(day=1), "tab": "month"}

    def shift(delta: int):
        y, mo = divmod(state["month"].year * 12 + state["month"].month - 1 + delta, 12)
        state["month"] = date(y, mo + 1, 1)
        month_view.refresh()

    def to_today():
        state["month"] = date.today().replace(day=1)
        month_view.refresh()

    def reload():
        month_view.refresh()
        agenda_view.refresh()

    with frame("Calendar"):
        with ui.row().classes("w-full items-center gap-2"):
            ui.label("Calendar").classes("text-2xl font-bold mr-4")
            ui.button(icon="chevron_left", on_click=lambda: shift(-1)).props("flat round dense")
            title = ui.label().classes("text-lg font-semibold w-48 text-center")
            ui.button(icon="chevron_right", on_click=lambda: shift(1)).props("flat round dense")
            ui.button("Today", on_click=to_today).props("outline no-caps dense")
            ui.space()
            sync_button(on_done=reload)
        panels = tab_set([("month", "Month", "calendar_month"), ("agenda", "Agenda", "event_note")], state)

        @ui.refreshable
        def month_view():
            first, today = state["month"], date.today()
            title.set_text(f"{cal.month_name[first.month]} {first.year}")
            m = cd.month_for(db, first, today)
            t = m["totals"]
            with ui.row().classes("w-full gap-4"):
                kpi("Rides", str(t["rides"]), f"{cal.month_name[first.month]}")
                kpi("Time", f"{t['hours']:.1f} h")
                kpi("Distance", f"{t['km']:,.0f} km")
                kpi("Climbing", f"{t['elev']:,.0f} m", "outdoor rides")
                kpi("Training load", f"{t['load']:.0f}" if t["load"] else "–", "from Intervals.icu")
                kpi("Still planned", str(t["planned"]), f"{t['planned_hours']:.1f} h" if t["planned"] else "no planned workouts")
            _month_grid(m, first, today)
            _legend()

        @ui.refreshable
        def agenda_view():
            _agenda(db, date.today())

        with panels["month"]:
            month_view()
        with panels["agenda"]:
            agenda_view()
