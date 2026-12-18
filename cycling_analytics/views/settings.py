from __future__ import annotations
from nicegui import ui
from config import Settings
from services import effective_ftp, effective_max_hr, get_db
from views.kit import frame

FIELDS = {
    "Athlete (optional, used for W/kg, physics and zones)": [
        ("rider_weight_kg", "Rider weight (kg)", 0.5), ("bike_weight_kg", "Bike incl. all components (kg)", 0.1), ("equipment_weight_kg", "Extra equipment (kg)", 0.1),
        ("ftp_w", "FTP (W), blank = estimate from indoor data", 1), ("max_hr", "Maximum HR (bpm), blank = highest on record", 1), ("rest_hr", "Resting HR (bpm)", 1)],
    "Terrain profile": [
        ("asc_thr", "Ascending above (%)", 0.1), ("desc_thr", "Descending below (%)", 0.1), ("false_flat_min", "False flat from (%)", 0.1),
        ("grad_window_m", "Gradient window (m)", 10), ("elev_smooth_m", "Elevation smoothing (m)", 10), ("terrain_min_section_m", "Merge terrain sections shorter than (m)", 50)],
    "Climb detection": [
        ("climb_min_len_m", "Minimum length (m)", 50), ("climb_min_grad", "Minimum average gradient (%)", 0.1),
        ("climb_min_gain_m", "Minimum elevation gain (m)", 1), ("climb_merge_gap_m", "Merge gaps up to (m)", 25)],
    "Indoor profile": [("indoor_min_section_s", "Merge intensity sections shorter than (s)", 15)],
    "Power model": [("min_segment_s", "Minimum climb duration for an estimate (s)", 15)],
    "Physics assumptions (assumed, not measured)": [
        ("crr", "Rolling resistance Crr", 0.0005), ("cda", "CdA (m²)", 0.01), ("drivetrain_eff", "Drivetrain efficiency", 0.005),
        ("wind_ms", "Headwind (m/s, + head / − tail)", 0.5), ("air_density", "Air density (kg/m³)", 0.01)],
}
OPTIONAL = {"rider_weight_kg", "bike_weight_kg", "equipment_weight_kg", "ftp_w", "max_hr", "rest_hr"}


@ui.page("/settings")
def settings():
    db = get_db()
    s = db.load_settings()
    inputs = {}
    with frame("Settings"):
        ui.label("Settings").classes("text-2xl font-bold")
        ui.label("Every assumption is editable. Optional athlete values can stay empty.").classes("text-slate-600 -mt-3")
        for title, fields in FIELDS.items():
            with ui.card().classes("w-full shadow-none border"):
                ui.label(title).classes("font-semibold")
                with ui.row().classes("w-full gap-4"):
                    for key, label, step in fields:
                        inputs[key] = ui.number(label, value=getattr(s, key), step=step, format="%g").classes("w-64").props("outlined dense clearable" if key in OPTIONAL else "outlined dense")
        with ui.card().classes("w-full shadow-none border"):
            ui.label("Power model choice").classes("font-semibold")
            with ui.row().classes("gap-4"):
                model = ui.select({"auto": "auto (best validated)", "linear": "A · Linear", "spline": "B · Spline", "duration_aware": "C · Duration-aware"}, value=s.model, label="Estimation model").classes("w-64").props("outlined dense")
                days = ui.select([14, 30, 60, 90], value=s.calibration_days if s.calibration_days in (14, 30, 60, 90) else 30, label="Calibration window (days)").classes("w-64").props("outlined dense")
                hrs = ui.select([30, 60, 120, 180], value=s.hr_smooth_s if s.hr_smooth_s in (30, 60, 120, 180) else 60, label="HR smoothing (s)").classes("w-64").props("outlined dense")
                pws = ui.select([30, 60, 120, 180], value=s.power_smooth_s if s.power_smooth_s in (30, 60, 120, 180) else 60, label="Power smoothing (s)").classes("w-64").props("outlined dense")
        ftp, ftp_src = effective_ftp(db, s)
        hrm, hr_src = effective_max_hr(db, s)
        ui.label(f"Currently used: FTP {ftp or 'unknown'} W ({ftp_src}); max HR {round(hrm) if hrm else 'unknown'} bpm ({hr_src}).").classes("text-sm text-slate-500")

        def save():
            d = s.to_dict()
            for k, w in inputs.items():
                v = w.value
                d[k] = (float(v) if v not in (None, "", 0) else None) if k in OPTIONAL else float(v if v is not None else d[k])
            d.update(model=model.value, calibration_days=int(days.value), hr_smooth_s=int(hrs.value), power_smooth_s=int(pws.value), min_segment_s=int(d["min_segment_s"]))
            db.save_settings(Settings.from_dict(d))
            ui.notify("Settings saved", type="positive")
        ui.button("Save settings", icon="save", on_click=save).props("no-caps")
