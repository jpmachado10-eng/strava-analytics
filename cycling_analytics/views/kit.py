"""Shared NiceGUI layout and small UI helpers."""
from __future__ import annotations
from contextlib import contextmanager
from urllib.parse import quote
from nicegui import ui

NAV = [("Dashboard", "/"), ("Activity", "/activity"), ("Power model", "/power-model"), ("Settings", "/settings")]


@contextmanager
def frame(active: str):
    ui.colors(primary="#2563eb", secondary="#16a34a", accent="#f59e0b")
    ui.query("body").classes("bg-slate-50")
    with ui.header().classes("bg-white text-slate-800 shadow-sm items-center px-6 h-14"):
        ui.label("🚴 Cycling Analytics").classes("text-lg font-bold mr-8")
        for name, path in NAV:
            ui.link(name, path).classes("px-3 py-1 rounded no-underline " + ("bg-blue-50 text-primary font-bold" if name == active else "text-slate-600"))
    with ui.column().classes("w-full max-w-[1400px] mx-auto p-4 gap-4"):
        yield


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


def activity_url(uid: str) -> str:
    return f"/activity?uid={quote(uid, safe='')}"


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
