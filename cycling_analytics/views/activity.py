from __future__ import annotations
from nicegui import run, ui
from analytics.climb_detection import climb_splits
from analytics.climb_records import match_climb
from analytics.power_model import KIND_LABEL, estimate_blocks, similar_efforts
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from config import Settings
from services import get_db
from views.activity_data import list_rows, load_ride
from views.kit import activity_url, chart, duration, fmt, frame, kpi, row, section, tab_set
from visualization import dashboard_charts as dc
from visualization.activity_charts import gradient_distribution, ride_power_curve, timeseries_figure
from visualization.elevation_profile import climb_km_figure, elevation_figure
from visualization.power_charts import calibration_figure, climb_hr_figure

HMM = "v => v ? Math.floor(v / 3600) + ':' + String(Math.floor(v % 3600 / 60)).padStart(2, '0') : ''"   # seconds -> h:mm (client side, keeps sorting numeric)
LIST_COLS = [("when", "Date", "left"), ("day", "Day", "left"), ("name", "Activity", "left"), ("kind", "Type", "left"), ("sport", "Sport", "left"),
             ("km", "Distance (km)", "right"), ("dur_s", "Duration (h:mm)", "right"), ("elev", "Elevation (m)", "right"), ("speed", "Avg speed (km/h)", "right"),
             ("avg_hr", "Avg HR", "right"), ("max_hr", "Max HR", "right"), ("avg_power", "Avg power (W)", "right"), ("np", "NP (W)", "right"),
             ("load", "Load (TSS)", "right"), ("source", "Source", "left"), ("streams", "Data", "center")]

# sidebar fields: (settings key, label, unit shown, factor from stored unit to shown unit, step). Lengths are shown in km, stored in metres.
TERRAIN_FIELDS = [("asc_thr", "Ascending above", "%", 1, 0.1), ("desc_thr", "Descending below", "%", 1, 0.1), ("false_flat_min", "False flat from", "%", 1, 0.1),
                  ("grad_window_m", "Gradient window", "km", 1000, 0.01), ("elev_smooth_m", "Elevation smoothing", "km", 1000, 0.05),
                  ("terrain_min_section_m", "Merge sections shorter than", "km", 1000, 0.05)]
CLIMB_FIELDS = [("climb_min_len_m", "Minimum length", "km", 1000, 0.1), ("climb_min_grad", "Minimum average gradient", "%", 1, 0.1),
                ("climb_min_gain_m", "Minimum elevation gain", "m", 1, 1), ("climb_merge_gap_m", "Merge gaps up to", "km", 1000, 0.05)]
INDOOR_FIELDS = [("indoor_min_section_s", "Merge sections shorter than", "s", 1, 15)]


def _mmss(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _rnd(v, nd: int | None = 0):
    """Rounded number for a table cell; None for missing values (a DataFrame turns None into NaN, which cannot be rounded or shown)."""
    return None if v is None or v != v else (round(v) if nd == 0 else round(v, nd))


# ------------------------------------------------------------------------------------------------ list
def _picker(db):
    st = {"kind": "All", "days": 365, "q": "", "streams": False}
    ui.label("Activities").classes("text-2xl font-bold")
    ui.label("Click a ride to open its analysis. Filter by type and period, or search by name, sport or date (for example 2026-12).").classes("text-slate-600 -mt-3")

    def changed(**kw):
        st.update(kw)
        table.refresh()
    with ui.row().classes("w-full items-center gap-4"):
        ui.input(placeholder="Search name, sport or date", on_change=lambda e: changed(q=e.value or "")).props("outlined dense clearable debounce=250").classes("w-72").add_slot(
            "prepend", '<q-icon name="search" />')
        ui.toggle(["All", "Indoor", "Outdoor"], value="All", on_change=lambda e: changed(kind=e.value)).props("no-caps")
        ui.select({30: "Last 30 days", 90: "Last 90 days", 180: "Last 180 days", 365: "Last year", 0: "All time"}, value=365,
                  on_change=lambda e: changed(days=e.value)).props("dense outlined")
        ui.switch("With time-series only", on_change=lambda e: changed(streams=e.value))

    @ui.refreshable
    def table():
        rows = list_rows(db, st["kind"], st["days"] or None, st["q"], st["streams"])
        if not rows:
            ui.label("No rides match. Synchronize on the Calendar or Dashboard to fetch rides, or widen the filters.").classes("text-slate-600")
            return
        km, hrs = sum(r["km"] or 0 for r in rows), sum(r["dur_s"] or 0 for r in rows) / 3600
        ui.label(f"{len(rows)} rides · {km:,.0f} km · {hrs:,.1f} h · {sum(r['elev'] or 0 for r in rows):,.0f} m climbing").classes("text-sm text-slate-500")
        cols = [{"name": k, "label": l, "field": k, "align": a, "sortable": True, **({":format": HMM} if k == "dur_s" else {})} for k, l, a in LIST_COLS]
        t = ui.table(columns=cols, rows=rows, row_key="uid", pagination={"rowsPerPage": 20, "sortBy": "when", "descending": True}).classes(
            "w-full cursor-pointer").props("flat dense")
        t.add_slot("body-cell-kind", '<q-td :props="props"><q-badge :color="props.value === \'Indoor\' ? \'primary\' : \'secondary\'" :label="props.value" /></q-td>')
        t.on("rowClick", lambda e: ui.navigate.to(activity_url(e.args[1]["uid"])))
    table()


# ------------------------------------------------------------------------------------------------ sidebar
def _show(v, factor):
    return None if v is None else round(v / factor, 4)


def _sidebar(drawer, indoor: bool, db, state: dict, body):
    """Segmentation controls for this ride. 'Apply' re-segments only this view; 'Save as default' writes them to Settings."""
    holder = {"saved": db.load_settings()}
    inputs: dict[str, tuple] = {}
    groups = ([("Intensity sections", INDOOR_FIELDS, "Consecutive time at a similar intensity (Coggan zone) is grouped into one section; shorter runs are merged into a neighbour.")] if indoor else []) + [
        ("Terrain profile", TERRAIN_FIELDS, "How the gradient is measured and when a stretch counts as ascending, flat or descending."),
        ("Climb detection", CLIMB_FIELDS, "What qualifies as a climb. Elevation gain is vertical, so it stays in metres.")]

    def values() -> dict:
        d = holder["saved"].to_dict()
        for key, (w, factor) in inputs.items():
            if w.value is not None:
                d[key] = round(float(w.value) * factor, 3)
        return d

    def apply():
        d = values()
        if not (d["desc_thr"] < d["false_flat_min"] <= d["asc_thr"]):
            ui.notify("Thresholds must satisfy: descending < false flat ≤ ascending", type="negative")
            return
        state["cfg"] = Settings.from_dict(d)
        badge.set_visibility(True)
        body.refresh()

    def reset():
        for key, (w, factor) in inputs.items():
            w.set_value(_show(getattr(holder["saved"], key), factor))
        state["cfg"] = None
        badge.set_visibility(False)
        body.refresh()

    def save():
        holder["saved"] = Settings.from_dict(values())
        db.save_settings(holder["saved"])
        state["cfg"] = None
        badge.set_visibility(False)
        ui.notify("Saved as the default for all rides", type="positive")
        body.refresh()

    with drawer:
        ui.label("Segments & climbs").classes("text-lg font-bold")
        ui.label("Change the values and press Apply to re-segment this ride. They only apply to this view until you save them as the default.").classes("text-xs text-slate-500")
        with ui.row().classes("w-full gap-2 mt-1"):
            ui.button("Apply", icon="check", on_click=apply).props("no-caps unelevated color=primary").classes("flex-1")
            ui.button("Reset", icon="restart_alt", on_click=reset).props("no-caps flat")
        ui.button("Save as default", icon="save", on_click=save).props("outline no-caps dense").classes("w-full")
        badge = ui.badge("Custom values applied to this ride (not saved)", color="amber-8").classes("p-2 whitespace-normal")
        badge.set_visibility(False)
        for title, fields, hint in groups:
            ui.label(title).classes("font-semibold mt-3")
            ui.label(hint).classes("text-xs text-slate-500 -mt-2")
            for key, label, unit, factor, step in fields:
                w = ui.number(f"{label} ({unit})", value=_show(getattr(holder["saved"], key), factor), step=step, format="%g",
                              **({"min": 0} if unit != "%" else {})).props("outlined dense").classes("w-full")
                inputs[key] = (w, factor)


# ------------------------------------------------------------------------------------------------ page
@ui.page("/activity")
async def activity(uid: str = "", climb: float | None = None):
    db = get_db()
    act = db.get_activity(uid) if uid else None
    with frame("Activities", sidebar="Segments & climbs" if act else False) as drawer:
        if act is None:
            _picker(db)
            return
        state = {"cfg": None, "tab": "climbs" if climb is not None else None}
        ui.link("← All activities", "/activity").classes("text-sm no-underline text-primary")

        @ui.refreshable
        async def body():
            spinner = ui.spinner(size="lg")
            try:
                d = await run.io_bound(load_ride, uid, state["cfg"])
            except Exception as e:
                spinner.delete()
                ui.label(f"This ride could not be analysed: {type(e).__name__}: {e}").classes("bg-red-50 border rounded p-3 text-red-800 w-full")
                return
            spinner.delete()
            d["focus_km"] = climb
            _header(d)
            if d.get("note"):
                ui.label(d["note"]).classes("text-amber-700")
            if d["streams"] is None:
                ui.label("No time-series cached for this ride, so charts are unavailable.").classes("text-slate-600")
                return
            try:
                (_indoor if d["indoor"] else _outdoor)(d, state)
            except Exception as e:                      # a rendering problem must not leave a half-built page
                ui.label(f"Part of this analysis could not be shown: {type(e).__name__}: {e}").classes("bg-red-50 border rounded p-3 text-red-800 w-full")
        _sidebar(drawer, bool(act["is_indoor"]), db, state, body)
        await body()


def _header(d):
    a = d["act"]
    with ui.row().classes("items-center gap-3"):
        ui.label(a["name"] or "Ride").classes("text-2xl font-bold")
        ui.badge("indoor" if d["indoor"] else "outdoor", color="primary" if d["indoor"] else "secondary")
        ui.label(f"{a['start_local'][:16].replace('T', ' ')} · {a['source']}").classes("text-slate-500")
        if d.get("custom"):
            ui.badge("custom segmentation", color="amber-8")
    with row():
        kpi("Distance", f"{(a['distance_m'] or 0) / 1000:.1f} km")
        kpi("Moving time", duration(a["duration_s"]))
        if not d["indoor"] or a["elevation_gain_m"]:
            kpi("Elevation gain", f"{a['elevation_gain_m'] or 0:.0f} m")
        if a["avg_speed_ms"]:
            kpi("Avg speed", f"{a['avg_speed_ms'] * 3.6:.1f} km/h", f"max {a['max_speed_ms'] * 3.6:.0f} km/h" if a["max_speed_ms"] else None)
        kpi("Avg / max HR", f"{fmt(a['avg_hr'])} / {fmt(a['max_hr'])}")
        if a["avg_power"]:
            kpi("Avg power", f"{a['avg_power']:.0f} W", "measured")
        if a["training_load"]:
            kpi("Training load", f"{a['training_load']:.0f}", "Intervals.icu")


# ------------------------------------------------------------------------------------------------ indoor
def _indoor(d, state):
    m, secs, prof, cfg = d.get("metrics"), d.get("secs"), d.get("prof"), d["cfg"]
    sel = {"sec": None}
    panels = tab_set([("profile", "Intensity profile", "bolt"), ("route", "Route profile", "terrain"), ("climbs", "Climbs", "trending_up"),
                      ("terrain", "Terrain & zones", "landscape"), ("stats", "Zones & stats", "insights"), ("ts", "Time-series", "show_chart")], state)
    missing = "This ride has no usable distance/elevation data, so the route and climbs are unavailable."
    for name, build in (("route", _profile_tab), ("climbs", _climbs_tab), ("terrain", _terrain_stats)):
        with panels[name]:
            if d.get("profile") is None:
                ui.label(missing).classes("text-amber-700")
            else:
                build(d)
    with panels["profile"]:
        if secs is None:
            ui.label("Set your FTP in Settings (or ride more indoors so it can be estimated) to segment this ride by intensity." if m else
                     "No usable power data, so the ride cannot be segmented by intensity.").classes("text-slate-600")
        else:
            ui.label(f"Sections group consecutive time at a similar intensity (Coggan zones from FTP {d['ftp']:.0f} W, {d['ftp_source']}); "
                     f"runs shorter than {cfg.indoor_min_section_s:.0f} s are merged (sidebar). Hard efforts (Z4+ for 3+ min) are numbered on the chart.").classes("text-sm text-slate-500")

            @ui.refreshable
            def fig():
                chart(dc.indoor_profile(prof, secs, sel["sec"]), 1)
            fig()
            rows = [{"n": int(s.section), "zone": s.zone_name, "start": _mmss(s.start_s), "dur": _mmss(s.duration_s), "p": _rnd(s.avg_power),
                     "np": _rnd(s.np), "pct": _rnd(s.pct_ftp), "hr": _rnd(s.avg_hr), "drift": _rnd(s.hr_drift, 1), "cad": _rnd(s.avg_cadence),
                     "ef": _rnd(s.ef, 2), "kj": _rnd(s.kj), "effort": "★ effort" if s.effort else ""} for s in secs.itertuples()]
            cols = [{"name": k, "label": l, "field": k, "align": "left" if k in ("zone", "start", "dur", "effort") else "right", "sortable": True}
                    for k, l in [("n", "#"), ("zone", "Zone"), ("start", "Start"), ("dur", "Duration"), ("p", "Avg W"), ("np", "NP W"), ("pct", "% FTP"),
                                 ("hr", "Avg HR"), ("drift", "HR drift (bpm)"), ("cad", "Cadence"), ("ef", "EF (W/bpm)"), ("kj", "kJ"), ("effort", "")]]
            t = ui.table(columns=cols, rows=rows, row_key="n", selection="single", pagination=15).classes("w-full").props("flat dense")
            t.on_select(lambda e: (sel.update(sec=e.selection[0]["n"] if e.selection else None), fig.refresh()))
            ui.label("HR drift = second-half minus first-half average HR within the section (steady sections only; it is also affected by the changing power).").classes("text-xs text-slate-500")
    with panels["stats"]:
        _indoor_stats(d, m)
    with panels["ts"]:
        chart(timeseries_figure(d["streams"], d.get("max_hr"), True), 1)


def _indoor_stats(d, m):
    if not m or "avg_power" not in m:
        ui.label("Not enough power data for statistics.").classes("text-slate-600")
        return
    with row():
        kpi("Normalized power", fmt(m["np"], 0, " W"), f"VI {fmt(m.get('vi'), 2)}")
        kpi("Intensity factor", fmt(m.get("if"), 2), f"FTP {fmt(d.get('ftp'))} W")
        kpi("TSS", fmt(m.get("tss"), 0), "needs FTP")
        kpi("Work", f"{m['kj']:.0f} kJ")
        kpi("Efficiency factor", fmt(m.get("ef"), 2), "NP / avg HR")
        kpi("Pw:HR decoupling", fmt(m.get("decoupling"), 1, " %"), "rides ≥ 40 min" if m.get("decoupling") is None else "positive = HR drifts up")
        kpi("Avg cadence", fmt(m.get("avg_cadence"), 0, " rpm"))
        kpi("Max power", fmt(m.get("max_power"), 0, " W"))
    with row():
        if m.get("power_zone_s"):
            chart(dc.zone_bars(m["power_zone_s"], POWER_ZONES, f"Time in power zones (FTP {fmt(d.get('ftp'))} W)"))
        if m.get("hr_zone_s"):
            chart(dc.zone_bars(m["hr_zone_s"], HR_ZONES, f"Time in HR zones (max HR {fmt(d.get('max_hr'))}: {d['max_hr_source']})"))
    mm = d.get("mmp") or {}
    if mm:
        section("Best efforts in this ride")
        lab = {"5": "5 s", "60": "1 min", "300": "5 min", "600": "10 min", "1200": "20 min", "1800": "30 min", "3600": "60 min"}
        rows = [{"d": lab[k], "p": round(v[0]), "hr": round(v[1]) if v[1] else None, "w": round(v[0] / d["act"]["avg_power"], 2) if d["act"]["avg_power"] else None}
                for k, v in mm.items() if k in lab]
        with row():
            chart(ride_power_curve(mm, d["act"]["avg_power"]))
            ui.table(columns=[{"name": k, "label": l, "field": k, "align": "right"} for k, l in [("d", "Duration"), ("p", "Best avg power (W)"), ("hr", "HR during effort"), ("w", "× ride average")]],
                     rows=rows).classes("w-full lg:w-[calc(50%-0.5rem)]").props("flat dense")


# ------------------------------------------------------------------------------------------------ outdoor
def _outdoor(d, state):
    profile = d.get("profile")
    panels = tab_set([("profile", "Profile & segments", "terrain"), ("climbs", "Climbs", "trending_up"), ("terrain", "Terrain & zones", "landscape"),
                      ("ts", "Time-series", "show_chart")], state)
    missing = "This ride has no usable distance/elevation data, so terrain and climbs are unavailable."
    for name, build in (("profile", _profile_tab), ("climbs", _climbs_tab), ("terrain", _terrain_stats)):
        with panels[name]:
            if profile is None:
                ui.label(missing).classes("text-amber-700")
            else:
                build(d)
    with panels["ts"]:
        if "heartrate" in d["streams"] and d["streams"]["heartrate"].notna().any():
            chart(timeseries_figure(d["streams"], d.get("max_hr"), False), 1)
        else:
            ui.label("No heart-rate data.").classes("text-slate-600")


def _overlays(profile) -> dict:
    opts = {"hr": "Heart rate", "speed_kmh": "Speed", "none": "None"}
    return {"watts": "Power (measured)", **opts} if "watts" in profile and profile["watts"].notna().any() else opts


def _profile_tab(d):
    cfg, profile, climbs, secs = d["cfg"], d["profile"], d.get("climbs", []), d.get("sections", [])
    opts = _overlays(profile)
    first = next(iter(opts))
    sel, ov = {"sec": None}, {"v": first}

    @ui.refreshable
    def fig():
        chart(elevation_figure(profile, climbs, None, None if ov["v"] == "none" else ov["v"], sel["sec"]), 1)
    with ui.row().classes("items-center gap-3"):
        ui.label("Overlay").classes("text-sm text-slate-500")
        ui.toggle(opts, value=first, on_change=lambda e: (ov.update(v=e.value), fig.refresh())).props("no-caps dense")
    fig()
    ui.label(f"Gradient window {cfg.grad_window_m / 1000:g} km, elevation smoothing {cfg.elev_smooth_m / 1000:g} km, terrain sections shorter than "
             f"{cfg.terrain_min_section_m / 1000:g} km merged. Change them in the sidebar.").classes("text-xs text-slate-500")
    section("Segments", f"{len(secs)} terrain sections with the current settings. Select one to highlight it on the profile.")
    rows = [{"id": s["id"], "terrain": s["terrain"], "start": round(s["start_km"], 2), "len": round(s["length_km"], 2), "delta": round(s["elev_delta_m"]),
             "grade": round(s["avg_grade"], 1), "dur": _mmss(s["duration_s"]) if s["duration_s"] else None,
             "spd": round(s["avg_speed_kmh"], 1) if s["avg_speed_kmh"] else None, "hr": round(s["avg_hr"]) if s["avg_hr"] else None} for s in secs]
    cols = [{"name": k, "label": l, "field": k, "align": "left" if k == "terrain" else "right", "sortable": True} for k, l in
            [("id", "#"), ("terrain", "Terrain"), ("start", "Start (km)"), ("len", "Length (km)"), ("delta", "Elevation change (m)"), ("grade", "Avg gradient (%)"),
             ("dur", "Time (m:ss)"), ("spd", "Avg speed (km/h)"), ("hr", "Avg HR")]]
    t = ui.table(columns=cols, rows=rows, row_key="id", selection="single", pagination=12).classes("w-full").props("flat dense")
    t.on_select(lambda e: (sel.update(sec=next(s for s in secs if s["id"] == e.selection[0]["id"]) if e.selection else None), fig.refresh()))


def _climbs_tab(d):
    profile, climbs = d["profile"], d.get("climbs", [])
    focus = min((c for c in climbs if d.get("focus_km") is not None and abs(c["start_km"] - d["focus_km"]) <= 0.3), key=lambda c: abs(c["start_km"] - d["focus_km"]), default=None)
    state = {"sel": focus["climb_id"] if focus else None}

    @ui.refreshable
    def fig():
        chart(elevation_figure(profile, climbs, state["sel"], "watts" if "watts" in _overlays(profile) else "hr"), 1)
    fig()
    _climbs(d, state, fig)


def _terrain_stats(d):
    t = d.get("terrain")
    if not t:
        ui.label("No terrain statistics available.").classes("text-slate-600")
        return
    s = t["_summary"]
    with row():
        kpi("Climbs", str(s["n_climbs"]), f"{s['climb_gain_m']:.0f} m gained")
        kpi("Time climbing", duration(s["climb_time_s"]), f"{(s['climb_share'] or 0):.0%} of riding time")
        kpi("VAM", fmt(s["vam"], 0, " m/h"), "climbing speed")
        kpi("Top descent speed", fmt(s["max_descent_kmh"], 0, " km/h"))
    rows = [{"t": k, "km": round(v["km"], 1), "time": duration(v.get("time_s")), "hr": round(v["avg_hr"]) if v.get("avg_hr") else None,
             "spd": round(v["avg_speed"], 1) if v.get("avg_speed") else None} for k, v in t.items() if not k.startswith("_")]
    ui.table(columns=[{"name": k, "label": l, "field": k, "align": "left" if k in ("t", "time") else "right"} for k, l in
                      [("t", "Terrain"), ("km", "Distance (km)"), ("time", "Time"), ("hr", "Avg HR"), ("spd", "Avg speed (km/h)")]],
             rows=rows).classes("w-full max-w-[720px]").props("flat dense")
    with row():
        chart(gradient_distribution(d["profile"], d["cfg"]))
        if s.get("hr_zone_s") and any(s["hr_zone_s"]):
            chart(dc.zone_bars(s["hr_zone_s"], HR_ZONES, f"Time in HR zones (max HR {fmt(d.get('max_hr'))}: {d['max_hr_source']})"))


def _climbs(d, state, fig):
    climbs, est, cal, cfg = d["climbs"], d["estimates"], d.get("cal"), d["cfg"]
    section("Climbs")
    if not climbs:
        ui.label("No climbs meet the current criteria. Lower the minimum length, gradient or gain in the sidebar and press Apply.").classes("text-slate-600")
        return
    if d.get("cal_error") is not None:
        e = d["cal_error"]
        ui.label("No outdoor power estimate: " + e.reason + (f" Try a longer calibration window ({e.suggest_days} days) in Settings." if e.suggest_days else "")
                 + " The Power model page can download indoor data.").classes("bg-amber-50 border rounded p-2 text-amber-800 w-full")
    rows = []
    measured = d["indoor"]
    ranks = d.get("climb_ranks") or []
    for c in climbs:
        e = est.get(c["climb_id"])
        ok = e and e["status"] == "estimated"
        rk = match_climb(ranks, c["start_km"])
        rows.append({"id": c["climb_id"], "rank": f"#{rk['rank']} of {rk['total']}" if rk else "–", "from": round(c["start_km"], 2), "len": round(c["length_m"] / 1000, 2), "gain": round(c["gain_m"]), "grade": round(c["avg_grade"], 1),
                     "maxg": round(c["max_grade"], 1), "dur": round(c["duration_s"] / 60, 1) if c["duration_s"] else None, "spd": round(c["avg_speed_kmh"], 1) if c["avg_speed_kmh"] else None,
                     "hr": round(c["avg_hr"]) if c["avg_hr"] else None, "vam": round(c["gain_m"] / c["duration_s"] * 3600) if c["duration_s"] else None,
                     "pw": _rnd(c.get("avg_power_w")), "np": _rnd(c.get("np_w")), "wkg": _rnd(c.get("w_per_kg"), 2), "pct": _rnd(c.get("pct_ftp")),
                     "est": (f"{e['est_w']:.0f} ({e['lo']:.0f}–{e['hi']:.0f})" if e.get("lo") is not None else f"{e['est_w']:.0f}") if ok else "–",
                     "rel": e["reliability"] if ok else ("no estimate" if e else "–")})
    tail = ([("pw", "Avg W (measured)"), ("np", "NP W"), ("wkg", "W/kg"), ("pct", "% FTP")] if measured else
            [("est", "Est. W (model, 80% indoor interval)"), ("rel", "Reliability")])
    cols = [{"name": k, "label": l, "field": k, "align": "right", "sortable": True} for k, l in
            [("id", "#"), ("rank", "Rank (W/kg)"), ("from", "Start (km)"), ("len", "Length (km)"), ("gain", "Gain (m)"), ("grade", "Avg %"), ("maxg", "Max %"), ("dur", "Min"), ("spd", "km/h"),
             ("hr", "Avg HR"), ("vam", "VAM m/h"), *tail]]

    @ui.refreshable
    def panel():
        if state["sel"] is not None:
            _climb_panel(d, next(c for c in climbs if c["climb_id"] == state["sel"]))

    def pick(e):
        state["sel"] = e.selection[0]["id"] if e.selection else None
        fig.refresh()
        panel.refresh()
    sel_row = next((r for r in rows if r["id"] == state["sel"]), None)
    page = {"rowsPerPage": 12, "page": rows.index(sel_row) // 12 + 1} if sel_row else 12
    t = ui.table(columns=cols, rows=rows, row_key="id", selection="single", pagination=page).classes("w-full").props("flat dense")
    if sel_row:
        t.selected = [sel_row]
    t.on_select(pick)
    ui.label("Select a climb for details, including every km with its average gradient. " + (
        "Power on this indoor ride is measured." if measured else "Power in this table is a model estimate (no outdoor power meter data), never a measurement.")
        + " The rank compares each climb with the climbs of the same kind (indoor from "
        f"{cfg.rank_min_len_indoor_m / 1000:g} km, outdoor from {cfg.rank_min_len_outdoor_m / 1000:g} km) in the Records tab; shorter climbs are not ranked.").classes(
        "text-xs text-slate-500")
    panel()


def _climb_splits(d, c) -> list[dict]:
    pw = d["hr1hz"]["pw"].to_numpy() if d["indoor"] and d.get("hr1hz") is not None else None
    return climb_splits(d["profile"], c, pw=pw)


def _climb_km_section(d, c):
    """The climb cut per km (average gradient, elevation, time, heart rate and measured power of each km)."""
    splits = _climb_splits(d, c)
    if not splits:
        return
    section("Per kilometre", "Each km of the climb is coloured by its average gradient; the strip underneath lists the gradients.")
    chart(climb_km_figure(d["profile"], c, splits), 1)
    rows = [{"km": f"{s['start_km']:.0f}–{s['end_km']:.1f}" if s["length_m"] < 999 else f"{s['start_km']:.0f}–{s['end_km']:.0f}", "len": round(s["length_m"] / 1000, 2),
             "from": round(s["start_elev"]), "to": round(s["end_elev"]), "gain": round(s["gain_m"]), "grade": round(s["avg_grade"], 1),
             "time": _mmss(s["duration_s"]) if s["duration_s"] else None, "spd": _rnd(s["speed_kmh"], 1), "vam": _rnd(s["vam"]), "hr": _rnd(s["avg_hr"]), "pw": _rnd(s["avg_power"])}
            for s in splits]
    cols = [("km", "Km of the climb"), ("len", "Length (km)"), ("from", "Start elev. (m)"), ("to", "End elev. (m)"), ("gain", "Gain (m)"), ("grade", "Avg gradient (%)"),
            ("time", "Time (m:ss)"), ("spd", "km/h"), ("vam", "VAM m/h"), ("hr", "Avg HR")] + ([("pw", "Avg W")] if d["indoor"] and any(r["pw"] for r in rows) else [])
    ui.table(columns=[{"name": k, "label": l, "field": k, "align": "left" if k == "km" else "right"} for k, l in cols], rows=rows).classes("w-full").props("flat dense")


def _climb_panel(d, c):
    e, cal, cfg, hr1hz = d["estimates"].get(c["climb_id"]), d.get("cal"), d["cfg"], d["hr1hz"]
    ui.separator()
    ui.label(f"Climb {c['climb_id']}: {c['length_m'] / 1000:.2f} km at {c['avg_grade']:.1f}%").classes("text-xl font-semibold")
    dur = c["duration_s"]
    items = {"Duration": f"{int(dur // 60)} min {int(dur % 60):02d} s" if dur else "–", "Elevation gain": f"{c['gain_m']:.0f} m",
             "Average HR": f"{c['avg_hr']:.0f} bpm" if c["avg_hr"] else "–", "Average speed": f"{c['avg_speed_kmh']:.1f} km/h" if c["avg_speed_kmh"] else "–",
             "VAM": f"{c['gain_m'] / dur * 3600:.0f} m/h" if dur else "–"}
    rk = match_climb(d.get("climb_ranks") or [], c["start_km"])
    if rk:
        items["Climb rank (W/kg)"] = f"#{rk['rank']} of {rk['total']} {'indoor' if d['indoor'] else 'outdoor'}: {rk['w_per_kg']:.2f} W/kg ({'measured' if rk['power_source'] == 'measured' else 'estimated'})"
    if c.get("avg_power_w") is not None:
        items.update({"Average power (measured)": f"{c['avg_power_w']:.0f} W", "Normalized power": fmt(c.get("np_w"), 0, " W"),
                      "Power per kg": f"{c['w_per_kg']:.2f} W/kg" if c.get("w_per_kg") else "set rider weight in Settings", "% of FTP": fmt(c.get("pct_ftp"), 0, " %")})
    if e and e["status"] == "estimated":
        ph = e["physics"]
        items.update({"Estimated power (model)": f"{e['est_w']:.0f} W", "Estimated W/kg": f"{e['w_per_kg']:.2f}" if e["w_per_kg"] else "set rider weight in Settings",
                      "Indoor-model interval (80%)": f"{e['lo']:.0f}–{e['hi']:.0f} W" if e.get("lo") is not None else "not available",
                      "Physics check (assumptions)": f"{ph['watts']:.0f} W (plausible {ph['low']:.0f}–{ph['high']:.0f})" if ph else "needs rider weight",
                      "Reliability": e["reliability"]})
    elif e:
        items["Estimate"] = "not produced"
        if e.get("physics"):
            ph = e["physics"]
            items["Physics check only"] = f"{ph['watts']:.0f} W (plausible {ph['low']:.0f}–{ph['high']:.0f})"
    with row():
        for k, v in items.items():
            kpi(k, v)
    _climb_km_section(d, c)
    if not e:
        return
    if e["status"] == "no_estimate":
        ui.label(e["reason"]).classes("bg-amber-50 border rounded p-2 text-amber-800 w-full")
        return
    for f in e["flags"]:
        ui.label("⚠ " + f).classes("bg-amber-50 border rounded p-2 text-amber-800 w-full")
    ui.label(f"Model: {KIND_LABEL[e['model']]}. The interval comes from {e.get('interval_n', 0)} out-of-sample indoor residuals ({e.get('interval_scope', 'n/a')}); it does not "
             "include the extra uncertainty of transferring from indoor to outdoor riding, which is not quantified. "
             + ((e["physics"]["assumptions"] + ". " + "; ".join(e["physics"]["notes"])) if e["physics"] else "")).classes("text-xs text-slate-500")
    t0, t1 = c["t0"], c["t1"]
    blocks = estimate_blocks(cal, hr1hz, t0, t1, cfg) if (t1 - t0) >= 2 * max(cfg.min_segment_s, 180) else []
    with row():
        chart(climb_hr_figure(hr1hz, t0, t1, blocks))
        chart(calibration_figure(cal, e, t1 - t0))
    sim = similar_efforts(cal, e["features"]["hr"], t1 - t0)
    if not sim.empty:
        ui.label("Most similar indoor efforts (similar duration, closest heart rate; measured)").classes("font-semibold")
        rows = [{"date": str(r["date"])[:10], "dur": round(r["duration (s)"]), "hr": round(r["avg HR"]), "p": round(r["avg power (W, measured)"])}
                for _, r in sim.iterrows()]
        ui.table(columns=[{"name": k, "label": l, "field": k, "align": "right"} for k, l in [("date", "Date"), ("dur", "Duration (s)"), ("hr", "Avg HR"), ("p", "Avg power (W, measured)")]],
                 rows=rows).classes("w-full max-w-[640px]").props("flat dense")
