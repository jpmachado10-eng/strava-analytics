"""Shared NiceGUI layout and small UI helpers."""
from __future__ import annotations
import inspect
from contextlib import contextmanager
from urllib.parse import quote
from nicegui import run, ui
from data.synchronization import sync_all
from services import get_db

NAV = [("Calendar", "/"), ("Dashboard", "/dashboard"), ("Training load", "/load"), ("Activities", "/activity"), ("Records", "/records"), ("Power model", "/power-model"),
       ("Settings", "/settings")]


@contextmanager
def frame(active: str, sidebar: bool | str = False):
    """Page chrome. With `sidebar` (True or a button label) a right-hand drawer is created and yielded (fill it with `with drawer:`)."""
    ui.colors(primary="#2563eb", secondary="#16a34a", accent="#f59e0b")
    ui.query("body").classes("bg-slate-50")
    drawer = ui.right_drawer(value=True, bordered=True, fixed=True).props("width=340 breakpoint=1100").classes("bg-white p-4") if sidebar else None
    with ui.header().classes("bg-white text-slate-800 shadow-sm items-center px-6 h-14"):
        ui.label("🚴 Cycling Analytics").classes("text-lg font-bold mr-8")
        for name, path in NAV:
            ui.link(name, path).classes("px-3 py-1 rounded no-underline " + ("bg-blue-50 text-primary font-bold" if name == active else "text-slate-600"))
        if drawer is not None:
            ui.space()
            ui.button(sidebar if isinstance(sidebar, str) else "Filters", icon="tune", on_click=drawer.toggle).props("flat no-caps dense").classes("text-primary")
    with ui.column().classes("w-full max-w-[1400px] mx-auto p-4 gap-4"):
        yield drawer


def tab_set(items: list[tuple], state: dict, key: str = "tab") -> dict:
    """Sub-tabs with lazily-filled panels: returns {name: panel}; fill each with `with panels[name]:`.
    The selected tab is kept in `state[key]` so it survives a refresh of the surrounding content."""
    names = [i[0] for i in items]
    current = state.get(key) if state.get(key) in names else names[0]
    state[key] = current

    def changed(e):
        state[key] = e.value
    with ui.tabs(value=current, on_change=changed).props("align=left no-caps inline-label outside-arrows mobile-arrows").classes(
            "w-full bg-white border rounded text-slate-600").props("active-color=primary indicator-color=primary") as tabs:
        for i in items:
            ui.tab(i[0], label=i[1], icon=i[2] if len(i) > 2 else None)
    panels = {}
    with ui.tab_panels(tabs, value=current, keep_alive=False).classes("w-full bg-transparent"):
        for n in names:
            panels[n] = ui.tab_panel(n).classes("p-0 gap-3 pt-3")
    return panels


def sync_button(on_done=None):
    """Synchronize with Intervals.icu / Strava (activities, calendar events, FTP and max HR), then call `on_done`."""
    btn = ui.button("Synchronize", icon="sync").props("no-caps")

    async def go():
        btn.disable()
        note = ui.notification("Synchronizing…", spinner=True, timeout=None)
        rep = await run.io_bound(sync_all, get_db(), get_db().load_settings())
        note.dismiss()
        for name, status in rep["sources"].items():
            ui.notify(f"{name}: {status}", type="positive" if status == "ok" else "warning" if status == "not configured" else "negative")
        if rep.get("events"):
            ui.notify(f"Calendar: {rep['events']} planned events and notes", type="positive")
        for e in rep["errors"][:3]:
            ui.notify(e, type="negative", multi_line=True)
        btn.enable()
        if on_done:
            r = on_done()
            if inspect.isawaitable(r):
                await r
    btn.on_click(go)
    return btn


def kpi(label: str, value: str, sub: str | None = None):
    with ui.card().classes("min-w-[150px] flex-1 p-3 gap-0 shadow-none border"):
        ui.label(label).classes("text-xs uppercase tracking-wide text-slate-500")
        ui.label(value).classes("text-2xl font-bold text-slate-800")
        if sub:
            ui.label(sub).classes("text-xs text-slate-500")


def chart(fig, cols: int = 2):
    """A Plotly figure in a card; `cols` = how many fit side by side on a wide screen."""
    with ui.card().classes("p-2 shadow-none border " + {1: "w-full", 2: "w-full lg:w-[calc(50%-0.5rem)]", 3: "w-full lg:w-[calc(33%-0.5rem)]"}[cols]):
        ui.plotly(fig).classes("w-full")


def section(title: str, hint: str | None = None):
    ui.label(title).classes("text-lg font-semibold text-slate-800 mt-2")
    if hint:
        ui.label(hint).classes("text-sm text-slate-500 -mt-3")


def row():
    return ui.row().classes("w-full gap-4")


def activity_url(uid: str, climb_km: float | None = None) -> str:
    """Link to a ride; `climb_km` (km at which a climb starts) opens the climbs tab with that climb selected."""
    return f"/activity?uid={quote(uid, safe='')}" + (f"&climb={climb_km:.3f}" if climb_km is not None else "")


def fmt(v, nd=0, unit="", dash="–"):
    return dash if v is None or v != v else f"{v:,.{nd}f}{unit}"


def duration(s):
    if s is None or s != s:
        return "–"
    s = int(s)
    return f"{s // 3600} h {s % 3600 // 60:02d} min" if s >= 3600 else f"{s // 60} min {s % 60:02d} s"


def clickable_table(columns: list[dict], rows: list[dict], on_click, key="uid", page_size=10):
    t = ui.table(columns=columns, rows=rows, row_key=key, pagination=page_size).classes("w-full cursor-pointer").props("flat dense")
    t.on("rowClick", lambda e: on_click(e.args[1]))
    return t
