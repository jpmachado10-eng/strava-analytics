from __future__ import annotations
from datetime import datetime
import pandas as pd
from nicegui import run, ui
from analytics.climb_detection import detect_climbs
from analytics.power_model import KIND_LABEL
from analytics.terrain import prepare_profile
from analytics.uncertainty import coverage_curve
from data.calibration_data import window_bounds
from data.synchronization import fetch_indoor_streams
from services import calibration_for, get_db
from views.kit import chart, frame, kpi, row, section, tab_set
from visualization import method_charts as mc


def _climb_hrs(db, cfg) -> list[float]:
    """Average HR of the climbs in the most recent outdoor ride with cached time-series."""
    for a in db.list_activities(False, 10).to_dict("records"):
        s = db.load_streams(a["uid"]) if a["has_streams"] else None
        p = prepare_profile(s, cfg) if s is not None else None
        if p is not None:
            return [c["avg_hr"] for c in detect_climbs(p, cfg) if c["avg_hr"]]
    return []


def _compute():
    db, cfg = get_db(), get_db().load_settings()
    ref = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    since, until = window_bounds(ref, cfg.calibration_days)
    return {"cfg": cfg, "have": len(db.indoor_with_streams(since, until)), "missing": len(db.indoor_without_streams(since, until)),
            "state": calibration_for(ref, cfg), "climb_hrs": _climb_hrs(db, cfg)}


@ui.page("/power-model")
async def power_model():
    state = {"tab": "alignment"}
    with frame("Power model"):
        ui.label("Power model").classes("text-2xl font-bold")
        ui.label("How outdoor climbing power is estimated from your indoor heart-rate and power history, and how far that can be trusted.").classes("text-slate-600 -mt-3")

        @ui.refreshable
        async def content():
            sp = ui.spinner(size="lg")
            try:
                d = await run.io_bound(_compute)
            except Exception as e:                      # show the cause instead of an endless spinner
                sp.delete()
                ui.label(f"The power model could not be built: {type(e).__name__}: {e}").classes("bg-red-50 border rounded p-3 text-red-800 w-full")
                return
            sp.delete()
            cfg, state_ = d["cfg"], d["state"]
            with ui.row().classes("items-center gap-4"):
                b = ui.button("Download indoor data", icon="download", on_click=lambda: download()).props("no-caps")
                if d["missing"] == 0:
                    b.disable()
                ui.label(f"Calibration window: last {cfg.calibration_days} days · {d['have']} indoor rides cached, {d['missing']} still to download (change the window in Settings)").classes("text-sm text-slate-500")
            if state_[0] == "error":
                e = state_[1]
                ui.label(e.reason + (f" Suggestion: use a longer window of {e.suggest_days} days in Settings. More data is not automatically better, because older rides may not "
                                     "reflect your current fitness." if e.suggest_days else "")).classes("bg-amber-50 border rounded p-3 text-amber-800 w-full")
                _method()
            else:
                _report(state_[1], d, state)

        async def download():
            n = ui.notification("Downloading indoor time-series…", spinner=True, timeout=None)
            rep = await run.io_bound(fetch_indoor_streams, get_db(), get_db().load_settings().calibration_days)
            n.dismiss()
            ui.notify(f"Downloaded {rep['downloaded']} rides", type="positive")
            content.refresh()
        await content()


def _report(cal, d, state):
    w = cal.windows
    with row():
        kpi("Indoor rides used", str(cal.n_activities), f"{cal.date_range[0]} → {cal.date_range[1]}")
        kpi("Effort windows", f"{len(w):,}", "2–30 min, overlapping")
        kpi("HR lag", f"{cal.lag_s} s", "chosen by validation")
        kpi("Indoor HR range", f"{w['hr'].quantile(.02):.0f}–{w['hr'].quantile(.98):.0f} bpm", "2nd–98th percentile")
        kpi("Active model", KIND_LABEL[cal.selected].split(" · ")[0], "auto = lowest RMSE" if d["cfg"].model == "auto" else "chosen in Settings")
    for n in cal.notes + cal.skipped:
        ui.label("• " + n).classes("text-sm text-slate-500")
    best = cal.metrics[cal.metrics["model"].isin(["linear", "spline", "duration_aware"])].sort_values("RMSE").iloc[0]
    naive = cal.metrics[cal.metrics["model"] == "naive mean power"].iloc[0]
    verdict = (f"The best model ({KIND_LABEL[best['model']]}) has an out-of-sample RMSE of {best['RMSE']:.0f} W versus {naive['RMSE']:.0f} W for simply predicting your average power. "
               + ("So heart rate carries real information about power in your data." if best["RMSE"] < 0.8 * naive["RMSE"] else
                  "That is not a clear improvement, so treat estimates with great caution."))
    ui.label(verdict).classes("bg-blue-50 border rounded p-3 w-full")
    out = 1 - cal.oof["in_range"].mean()
    if out > 0.1:
        ui.label(f"⚠ {out:.0%} of validation windows had a heart rate outside what the model had seen in training, so those errors are extrapolation errors. "
                 "This happens when a single hard ride is the only indoor data at high HR.").classes("bg-amber-50 border rounded p-2 text-amber-800 w-full")

    panels = tab_set([("alignment", "1 · HR alignment", "sync_alt"), ("accuracy", "2 · Model accuracy", "rule"), ("learned", "3 · What it learned", "psychology"),
                      ("trust", "4 · Trust & coverage", "verified_user"), ("method", "Method & limits", "menu_book")], state)
    with panels["alignment"]:
        section("Aligning heart rate with power", "Heart rate responds to power with a delay. The model pairs each power window with the HR measured slightly later.")
        with row():
            chart(mc.lag_fig(cal))
            chart(mc.smoothing_fig(cal))
    with panels["accuracy"]:
        section("Which model, and how good", "Every ride is predicted using only earlier rides (walk-forward). The first 3 rides are training-only.")
        with row():
            chart(mc.model_bars(cal))
            chart(mc.pred_vs_actual(cal))
        with row():
            chart(mc.residuals(cal), 1)
        mt = cal.metrics.copy()
        mt["model"] = mt["model"].map(lambda k: KIND_LABEL.get(k, "Naive: always predict the mean"))
        ui.table(columns=[{"name": c, "label": c, "field": c, "align": "left" if c == "model" else "right"} for c in mt.columns],
                 rows=[{c: (round(v, 1) if isinstance(v, float) else v) for c, v in r.items()} for r in mt.to_dict("records")]).classes("w-full").props("flat dense")
    with panels["learned"]:
        section("What the model learned")
        with row():
            chart(mc.curves_by_duration(cal))
            chart(mc.learning_curve(cal))
    with panels["trust"]:
        section("Can it be trusted for your climbs?", "These plots show where the estimate is solid and where it is extrapolating.")
        with row():
            chart(mc.hr_coverage(cal, d["climb_hrs"]))
            chart(mc.data_per_ride(cal))
        with row():
            chart(mc.coverage_fig(cal))
            with ui.card().classes("p-4 shadow-none border w-full lg:w-[calc(50%-0.5rem)]"):
                cov = coverage_curve(cal.oof, cal.selected)
                ui.label("Reading the plots").classes("font-semibold")
                ui.markdown("- **Coverage close to the diagonal** means the stated intervals are about as wide as they should be (for indoor riding).\n"
                            "- **Climb HR lines to the right of the histogram** mean the indoor data does not cover those efforts: the estimate is capped at the "
                            "edge of the data and flagged.\n- **Rides with a narrow HR box** (easy rides) teach the model little about hard efforts.\n"
                            + ("" if cov else "- Not enough rides yet to draw the coverage curve."))
    with panels["method"]:
        _method()


def _method():
    with ui.expansion("Method and limitations", icon="menu_book", value=True).classes("w-full bg-white border rounded"):
        ui.markdown("""
**Unit of analysis.** Indoor rides are cut into overlapping effort windows (2–30 min). Each window pairs the average power with the average HR measured a few seconds later. A climb is treated as one such effort.

**Models.** A: linear HR→power (baseline). B: spline HR→power (non-linear). C: duration-aware (HR, effort duration, recent HR history, HR drift, time into the ride). HR is never extrapolated beyond the indoor range: it is capped and the climb flagged.

**Validation.** Walk-forward by ride, never random splits. Intervals come from those out-of-sample indoor residuals. These describe **indoor** accuracy only. Outdoor accuracy is unknown: temperature, cooling, fatigue, hydration, position and terrain all shift the HR–power relationship, and no outdoor power exists to check against. No percentage accuracy is claimed for outdoor estimates.

**Physics check.** Gravity + rolling resistance + drag from speed and gradient with assumed Crr, CdA, wind and mass (editable in Settings). It is shown next to the HR estimate as an independent check and is not blended with it, because there is no outdoor ground truth to justify any weighting. If the ranges do not overlap, the climb is flagged as high uncertainty.

**Not modelled yet.** Cadence, recent training load/fatigue, and outdoor validation if you later add a power meter.
""")
