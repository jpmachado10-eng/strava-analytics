"""Cycling Analytics: run with `python main.py`, then open http://localhost:8081"""
from nicegui import ui

import views.activity  # noqa: F401  (registers the pages)
import views.calendar_view  # noqa: F401
import views.dashboard  # noqa: F401
import views.load  # noqa: F401
import views.power_model  # noqa: F401
import views.records  # noqa: F401
import views.settings  # noqa: F401

if __name__ in {"__main__", "__mp_main__"}:
    ui.run(title="Cycling Analytics", favicon="🚴", port=8081, reload=False, show=True)
