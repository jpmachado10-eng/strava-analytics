from __future__ import annotations
import pandas as pd
from nicegui import run, ui
from analytics.power_model import KIND_LABEL, estimate_blocks, similar_efforts
from analytics.ride_metrics import HR_ZONES, POWER_ZONES
from services import get_db
from views.activity_data import load_ride
from views.kit import activity_url, chart, duration, fmt, frame, kpi, row, section
from visualization import dashboard_charts as dc
from visualization.activity_charts import timeseries_figure
from visualization.elevation_profile import elevation_figure
from visualization.power_charts import calibration_figure, climb_hr_figure


def _mmss(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"


@ui.page("/activity")
async def activity(uid: str = ""):
    db = get_db()
    with frame("Activity"):
        if not uid or db.get_activity(uid) is None:
            ui.label("Choose a ride").classes("text-2xl font-bold")
            import pandas as pd
            recent = pd.concat([db.list_activities(True, 10), db.list_activities(False, 10)])
            if recent.empty:
                ui.label("No rides cached yet. Synchronize on the dashboard.").classes("text-slate-600")
            for r in recent.sort_values("start_local", ascending=False).itertuples():
                ui.link(f"{r.start_local[:10]} · {r.name} · {'indoor' if r.is_indoor else 'outdoor'}", activity_url(r.uid))
            return
        spinner = ui.spinner(size="lg")
        d = await run.io_bound(load_ride, uid)
        spinner.delete()
        a = d["act"]
        with ui.row().classes("items-center gap-3"):
            ui.label(a["name"] or "Ride").classes("text-2xl font-bold")
            ui.badge("indoor" if d["indoor"] else "outdoor", color="primary" if d["indoor"] else "secondary")
            ui.label(f"{a['start_local'][:16].replace('T', ' ')} · {a['source']}").classes("text-slate-500")
        with row():
            kpi("Distance", f"{(a['distance_m'] or 0) / 1000:.1f} km")
            kpi("Moving time", duration(a["duration_s"]))
            if not d["indoor"]:
                kpi("Elevation gain", f"{a['elevation_gain_m'] or 0:.0f} m")
            kpi("Avg / max HR", f"{fmt(a['avg_hr'])} / {fmt(a['max_hr'])}")
            if a["avg_power"]:
                kpi("Avg power", f"{a['avg_power']:.0f} W", "measured")
        if d.get("note"):
            ui.label(d["note"]).classes("text-amber-700")
        if d["streams"] is None:
            ui.label("No time-series cached for this ride, so charts are unavailable.").classes("text-slate-600")
            return
        (_indoor if d["indoor"] else _outdoor)(d)


# ------------------------------------------------------------------------------------------------ indoor
def _indoor(d):
    m, secs, prof, cfg = d.get("metrics"), d.get("secs"), d.get("prof"), d["cfg"]
    state = {"sel": None}
    with ui.tabs().classes("w-full") as tabs:
        t_prof, t_ts, t_stats = ui.tab("Profile"), ui.tab("Time-series"), ui.tab("Zones & stats")
    with ui.tab_panels(tabs, value=t_prof).classes("w-full bg-transparent"):
        with ui.tab_panel(t_prof).classes("p-0 gap-3"):
            if secs is None:
                ui.label("Set your FTP in Settings (or ride more indoors so it can be estimated) to segment this ride by intensity.").classes("text-slate-600")
            else:
                ui.label(f"Sections group consecutive time at a similar intensity (Coggan zones from FTP {d['ftp']:.0f} W, {d['ftp_source']}); "
                         f"runs shorter than {cfg.indoor_min_section_s:.0f} s are merged. Hard efforts (Z4+ for 3+ min) are numbered on the chart.").classes("text-sm text-slate-500")

                @ui.refreshable
                def fig():
                    chart(dc.indoor_profile(prof, secs, state["sel"]), 1)
                fig()
                rows = [{"n": int(s.section), "zone": s.zone_name, "start": _mmss(s.start_s), "dur": _mmss(s.duration_s), "p": round(s.avg_power or 0),
                         "np": round(s.np) if s.np else None, "pct": round(s.pct_ftp) if s.pct_ftp else None, "hr": round(s.avg_hr) if s.avg_hr else None,
                         "drift": round(s.hr_drift, 1) if s.hr_drift is not None else None, "cad": round(s.avg_cadence) if s.avg_cadence else None,
                         "ef": round(s.ef, 2) if s.ef else None, "kj": round(s.kj), "effort": "★ effort" if s.effort else ""} for s in secs.itertuples()]
                cols = [{"name": k, "label": l, "field": k, "align": "left" if k in ("zone", "start", "dur", "effort") else "right", "sortable": True}
                        for k, l in [("n", "#"), ("zone", "Zone"), ("start", "Start"), ("dur", "Duration"), ("p", "Avg W"), ("np", "NP W"), ("pct", "% FTP"),
                                     ("hr", "Avg HR"), ("drift", "HR drift (bpm)"), ("cad", "Cadence"), ("ef", "EF (W/bpm)"), ("kj", "kJ"), ("effort", "")]]
                t = ui.table(columns=cols, rows=rows, row_key="n", selection="single", pagination=15).classes("w-full").props("flat dense")
                t.on_select(lambda e: (state.update(sel=e.selection[0]["n"] if e.selection else None), fig.refresh()))
                ui.label("HR drift = second-half minus first-half average HR within the section (steady sections only; it is also affected by the changing power).").classes("text-xs text-slate-500")
        with ui.tab_panel(t_ts).classes("p-0"):
            chart(timeseries_figure(d["streams"], cfg.max_hr, True), 1)
        with ui.tab_panel(t_stats).classes("p-0 gap-3"):
            _indoor_stats(d, m)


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
        ui.table(columns=[{"name": k, "label": l, "field": k, "align": "right"} for k, l in [("d", "Duration"), ("p", "Best avg power (W)"), ("hr", "HR during effort"), ("w", "× ride average")]],
                 rows=rows).classes("w-full max-w-[640px]").props("flat dense")


# ------------------------------------------------------------------------------------------------ outdoor
def _outdoor(d):
    cfg, profile, climbs = d["cfg"], d.get("profile"), d.get("climbs", [])
    state = {"sel": None}
    with ui.tabs().classes("w-full") as tabs:
        t_prof, t_ts, t_stats = ui.tab("Profile & climbs"), ui.tab("Time-series"), ui.tab("Terrain & zones")
    with ui.tab_panels(tabs, value=t_prof).classes("w-full bg-transparent"):
        with ui.tab_panel(t_prof).classes("p-0 gap-3"):
            if profile is None:
                ui.label("This ride has no usable distance/elevation data, so terrain and climbs are unavailable.").classes("text-amber-700")
            else:
                ov = {"v": "hr"}

                @ui.refreshable
                def fig():
                    chart(elevation_figure(profile, climbs, state["sel"], None if ov["v"] == "none" else ov["v"]), 1)
                with ui.row().classes("items-center gap-3"):
                    ui.label("Overlay").classes("text-sm text-slate-500")
                    ui.toggle({"hr": "Heart rate", "speed_kmh": "Speed", "none": "None"}, value="hr", on_change=lambda e: (ov.update(v=e.value), fig.refresh())).props("no-caps dense")
                fig()
                ui.label(f"Gradient window {cfg.grad_window_m:.0f} m, elevation smoothing {cfg.elev_smooth_m:.0f} m, terrain sections shorter than "
                         f"{cfg.terrain_min_section_m:.0f} m merged (Settings).").classes("text-xs text-slate-500")
                _climbs(d, state, fig)
        with ui.tab_panel(t_ts).classes("p-0"):
            if "heartrate" in d["streams"] and d["streams"]["heartrate"].notna().any():
                chart(timeseries_figure(d["streams"], cfg.max_hr, False), 1)
            else:
                ui.label("No heart-rate data.").classes("text-slate-600")
        with ui.tab_panel(t_stats).classes("p-0 gap-3"):
            _terrain_stats(d)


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
    if s.get("hr_zone_s") and any(s["hr_zone_s"]):
        with row():
            chart(dc.zone_bars(s["hr_zone_s"], HR_ZONES, f"Time in HR zones (max HR {fmt(d.get('max_hr'))}: {d['max_hr_source']})"))


def _climbs(d, state, fig):
    climbs, est, cal, cfg = d["climbs"], d["estimates"], d.get("cal"), d["cfg"]
    section("Climbs")
    if not climbs:
        ui.label("No climbs meet the current criteria (Settings → climb detection).").classes("text-slate-600")
        return
    if d.get("cal_error") is not None:
        e = d["cal_error"]
        ui.label("No outdoor power estimate: " + e.reason + (f" Try a longer calibration window ({e.suggest_days} days) in Settings." if e.suggest_days else "")
                 + " The Power model page can download indoor data.").classes("bg-amber-50 border rounded p-2 text-amber-800 w-full")
    rows = []
    for c in climbs:
        e = est.get(c["climb_id"])
        ok = e and e["status"] == "estimated"
        rows.append({"id": c["climb_id"], "from": round(c["start_km"], 1), "len": round(c["length_m"]), "gain": round(c["gain_m"]), "grade": round(c["avg_grade"], 1),
                     "dur": round(c["duration_s"] / 60, 1) if c["duration_s"] else None, "spd": round(c["avg_speed_kmh"], 1) if c["avg_speed_kmh"] else None,
                     "hr": round(c["avg_hr"]) if c["avg_hr"] else None, "vam": round(c["gain_m"] / c["duration_s"] * 3600) if c["duration_s"] else None,
                     "est": (f"{e['est_w']:.0f} ({e['lo']:.0f}–{e['hi']:.0f})" if e.get("lo") is not None else f"{e['est_w']:.0f}") if ok else "–",
                     "rel": e["reliability"] if ok else ("no estimate" if e else "–")})
    cols = [{"name": k, "label": l, "field": k, "align": "right", "sortable": True} for k, l in
            [("id", "#"), ("from", "Start km"), ("len", "Length m"), ("gain", "Gain m"), ("grade", "Avg %"), ("dur", "Min"), ("spd", "km/h"), ("hr", "Avg HR"),
             ("vam", "VAM m/h"), ("est", "Est. W (model, 80% indoor interval)"), ("rel", "Reliability")]]

    @ui.refreshable
    def panel():
        if state["sel"] is not None:
            _climb_panel(d, next(c for c in climbs if c["climb_id"] == state["sel"]))

    def pick(e):
        state["sel"] = e.selection[0]["id"] if e.selection else None
        fig.refresh()
        panel.refresh()
    t = ui.table(columns=cols, rows=rows, row_key="id", selection="single", pagination=12).classes("w-full").props("flat dense")
    t.on_select(pick)
    ui.label("Select a climb for details. Power in this table is a model estimate (no outdoor power meter data), never a measurement.").classes("text-xs text-slate-500")
    panel()


def _climb_panel(d, c):
    e, cal, cfg, hr1hz = d["estimates"].get(c["climb_id"]), d.get("cal"), d["cfg"], d["hr1hz"]
    ui.separator()
    ui.label(f"Climb {c['climb_id']}: {c['length_m'] / 1000:.1f} km at {c['avg_grade']:.1f}%").classes("text-xl font-semibold")
    dur = c["duration_s"]
    items = {"Duration": f"{int(dur // 60)} min {int(dur % 60):02d} s" if dur else "–", "Elevation gain": f"{c['gain_m']:.0f} m",
             "Average HR": f"{c['avg_hr']:.0f} bpm" if c["avg_hr"] else "–", "Average speed": f"{c['avg_speed_kmh']:.1f} km/h" if c["avg_speed_kmh"] else "–",
             "VAM": f"{c['gain_m'] / dur * 3600:.0f} m/h" if dur else "–"}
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
