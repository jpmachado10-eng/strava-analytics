from __future__ import annotations
import calendar
from datetime import datetime, timedelta
from nicegui import run, ui
from config import Settings
from data.connectors.intervals import IntervalsConnector
from data.connectors.strava import StravaConnector
from data.synchronization import refresh_profile
from services import athlete_profile, athlete_settings, effective_ftp, effective_max_hr, get_db
from views.kit import frame, tab_set

PHYSICS = [("crr", "Rolling resistance Crr", 0.0005), ("cda", "CdA (m²)", 0.01), ("drivetrain_eff", "Drivetrain efficiency", 0.005),
           ("wind_ms", "Headwind (m/s, + head / − tail)", 0.5), ("air_density", "Air density (kg/m³)", 0.01)]


def _profile_age_ok(prof: dict, hours: int = 6) -> bool:
    try:
        return datetime.now() - datetime.strptime(prof["fetched_at"], "%Y-%m-%d %H:%M") < timedelta(hours=hours)
    except (KeyError, ValueError):
        return False


@ui.page("/settings")
async def settings():
    db = get_db()
    s = db.load_settings()
    icu = IntervalsConnector()
    prof = athlete_profile(db)
    if icu.configured() and not _profile_age_ok(prof):
        try:
            await run.io_bound(refresh_profile, db)
        except Exception as e:                                   # offline or bad key: keep the cached value
            ui.notify(f"Could not read FTP / max HR from Intervals.icu: {e}", type="warning", multi_line=True)
        prof = athlete_profile(db)
    state = {"tab": "athlete"}
    with frame("Settings"):
        ui.label("Settings").classes("text-2xl font-bold")
        ui.label("Segmentation of terrain and climbs is adjusted per ride in the Activities sidebar. Optional values can stay empty.").classes("text-slate-600 -mt-3")
        panels = tab_set([("athlete", "Athlete", "person"), ("model", "Power model", "query_stats"), ("physics", "Physics assumptions", "science"),
                          ("data", "Data sources", "cloud_sync")], state)
        with panels["athlete"]:
            with ui.card().classes("w-full shadow-none border"):
                ui.label("Athlete").classes("font-semibold")
                ui.label("Used for W/kg, the physics check, training zones and TSS.").classes("text-xs text-slate-500 -mt-2")
                with ui.row().classes("w-full gap-4"):
                    rider = ui.number("Rider weight (kg)", value=s.rider_weight_kg, step=0.5, format="%g").classes("w-64").props("outlined dense clearable")
                    bike = ui.number("Bike + equipment (kg)", value=(s.bike_weight_kg or 0) + (s.equipment_weight_kg or 0) or None, step=0.1, format="%g").classes("w-64").props(
                        "outlined dense clearable")
                    ftp = ui.number("FTP (W)", value=s.ftp_w or prof.get("ftp"), step=1, format="%g").classes("w-64").props("outlined dense clearable")
                    max_hr = ui.number("Maximum HR (bpm)", value=s.max_hr or prof.get("max_hr"), step=1, format="%g").classes("w-64").props("outlined dense clearable")
                    season = ui.select({m: ("January (calendar year)" if m == 1 else calendar.month_name[m]) for m in range(1, 13)}, value=s.season_start_month,
                                       label="A season starts in").classes("w-64").props("outlined dense")
                if prof.get("ftp") or prof.get("max_hr"):
                    ui.label(f"Intervals.icu: FTP {prof.get('ftp') or '–'} W, max HR {prof.get('max_hr') or '–'} bpm (read {prof.get('fetched_at', 'never')}). "
                             "Leave the values as they are to keep following Intervals.icu; type a different value to override it.").classes("text-sm text-slate-500")
                else:
                    ui.label("FTP and max HR are not available from Intervals.icu yet (add the API key to .env and press Synchronize). Until then FTP is estimated from your "
                             "indoor rides and max HR is the highest on record.").classes("text-sm text-amber-700")
                ftp_now, ftp_src = effective_ftp(db, s)
                hr_now, hr_src = effective_max_hr(db, s)
                ui.label(f"Currently used: FTP {round(ftp_now) if ftp_now else 'unknown'} W ({ftp_src}); max HR {round(hr_now) if hr_now else 'unknown'} bpm ({hr_src}).").classes(
                    "text-sm text-slate-500")
        with panels["model"]:
            with ui.card().classes("w-full shadow-none border"):
                ui.label("Outdoor power estimate").classes("font-semibold")
                with ui.row().classes("gap-4"):
                    model = ui.select({"auto": "auto (best validated)", "linear": "A · Linear", "spline": "B · Spline", "duration_aware": "C · Duration-aware"}, value=s.model,
                                      label="Estimation model").classes("w-64").props("outlined dense")
                    days = ui.select([14, 30, 60, 90], value=s.calibration_days if s.calibration_days in (14, 30, 60, 90) else 30, label="Calibration window (days)").classes(
                        "w-64").props("outlined dense")
                    hrs = ui.select([30, 60, 120, 180], value=s.hr_smooth_s if s.hr_smooth_s in (30, 60, 120, 180) else 60, label="HR smoothing (s)").classes("w-64").props("outlined dense")
                    pws = ui.select([30, 60, 120, 180], value=s.power_smooth_s if s.power_smooth_s in (30, 60, 120, 180) else 60, label="Power smoothing (s)").classes(
                        "w-64").props("outlined dense")
                    min_seg = ui.number("Minimum climb duration for an estimate (s)", value=s.min_segment_s, step=15, format="%g").classes("w-64").props("outlined dense")
            with ui.card().classes("w-full shadow-none border"):
                ui.label("Climb ranking (Records)").classes("font-semibold")
                ui.label("Only detected climbs at least this long are ranked.").classes("text-xs text-slate-500 -mt-2")
                with ui.row().classes("gap-4"):
                    rank_in = ui.number("Smallest indoor climb ranked (km)", value=s.rank_min_len_indoor_m / 1000, step=0.1, min=0.1, format="%g").classes("w-64").props("outlined dense")
                    rank_out = ui.number("Smallest outdoor climb ranked (km)", value=s.rank_min_len_outdoor_m / 1000, step=0.1, min=0.1, format="%g").classes("w-64").props("outlined dense")
        phys = {}
        with panels["physics"]:
            with ui.card().classes("w-full shadow-none border"):
                ui.label("Physics assumptions (assumed, not measured)").classes("font-semibold")
                with ui.row().classes("w-full gap-4"):
                    for key, label, step in PHYSICS:
                        phys[key] = ui.number(label, value=getattr(s, key), step=step, format="%g").classes("w-64").props("outlined dense")
        with panels["data"]:
            _data_sources(db, icu, prof)

        def save():
            d = athlete_settings(s, athlete_profile(db), rider.value, bike.value, ftp.value, max_hr.value)
            d.update({k: float(w.value if w.value is not None else d[k]) for k, w in phys.items()})
            d.update(model=model.value, calibration_days=int(days.value), hr_smooth_s=int(hrs.value), power_smooth_s=int(pws.value),
                     min_segment_s=int(min_seg.value if min_seg.value is not None else d["min_segment_s"]), season_start_month=int(season.value or 1),
                     rank_min_len_indoor_m=float(rank_in.value or d["rank_min_len_indoor_m"] / 1000) * 1000, rank_min_len_outdoor_m=float(rank_out.value or d["rank_min_len_outdoor_m"] / 1000) * 1000)
            db.save_settings(Settings.from_dict(d))
            ui.notify("Settings saved", type="positive")
        ui.button("Save settings", icon="save", on_click=save).props("no-caps")


def _data_sources(db, icu: IntervalsConnector, prof: dict):
    strava = StravaConnector(db)
    with ui.card().classes("w-full shadow-none border"):
        ui.label("Connections").classes("font-semibold")
        for name, ok, hint in (("Intervals.icu", icu.configured(), "INTERVALS_ICU_API_KEY and INTERVALS_ICU_ATHLETE_ID in .env"),
                               ("Strava", strava.configured(), "STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET and STRAVA_REFRESH_TOKEN in .env")):
            with ui.row().classes("items-center gap-2"):
                ui.icon("check_circle" if ok else "radio_button_unchecked", color="positive" if ok else "grey")
                ui.label(f"{name}: " + ("connected" if ok else f"not configured ({hint})"))
        ui.label(f"Last synchronized: {db.get_meta('last_sync', 'never')}").classes("text-sm text-slate-500")
        if icu.configured():
            async def refresh():
                try:
                    await run.io_bound(refresh_profile, db)
                    ui.notify("FTP and max HR updated from Intervals.icu. Reload the page to see them.", type="positive")
                except Exception as e:
                    ui.notify(f"Intervals.icu: {e}", type="negative", multi_line=True)
            ui.button("Refresh FTP & max HR from Intervals.icu", icon="sync", on_click=refresh).props("no-caps outline")
