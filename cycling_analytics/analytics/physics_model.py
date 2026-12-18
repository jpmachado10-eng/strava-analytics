"""Simplified cycling physics. Used as an INDEPENDENT plausibility check, never as ground truth.
Unknown inputs (wind, CdA, rolling resistance, mass) are assumptions with explicit ranges."""
from __future__ import annotations
import itertools
import math
from config import Settings

G = 9.80665
# plausible ranges used only to show how much the unknowns move the physics result
CRR_RANGE, CDA_RANGE, WIND_RANGE, MASS_PM, EFF_RANGE = (0.004, 0.008), (0.28, 0.40), (-2.0, 2.0), 1.5, (0.95, 0.98)


def total_mass(cfg: Settings) -> tuple[float | None, list[str]]:
    notes = []
    if not cfg.rider_weight_kg:
        return None, ["rider weight not set"]
    for name, v in (("bike weight", cfg.bike_weight_kg), ("equipment weight", cfg.equipment_weight_kg)):
        if not v:
            notes.append(f"{name} not set (counted as 0 kg, so power is underestimated)")
    return cfg.rider_weight_kg + (cfg.bike_weight_kg or 0) + (cfg.equipment_weight_kg or 0), notes


def crank_power(v_ms: float, grade_pct: float, mass: float, crr: float, cda: float, rho: float,
                wind_ms: float, eff: float) -> float:
    """Steady-state crank power (W) at constant speed (acceleration term ignored for climb averages)."""
    th = math.atan(grade_pct / 100)
    v_air = v_ms + wind_ms
    p_wheel = (mass * G * v_ms * (math.sin(th) + crr * math.cos(th))
               + 0.5 * rho * cda * v_air * abs(v_air) * v_ms)
    return max(p_wheel, 0.0) / eff


def physics_estimate(v_kmh: float | None, grade_pct: float, cfg: Settings) -> dict | None:
    mass, notes = total_mass(cfg)
    if mass is None or not v_kmh or v_kmh <= 0:
        return None
    v = v_kmh / 3.6
    central = crank_power(v, grade_pct, mass, cfg.crr, cfg.cda, cfg.air_density, cfg.wind_ms, cfg.drivetrain_eff)
    vals = [central]
    for crr, cda, wind, dm, eff in itertools.product(CRR_RANGE, CDA_RANGE, WIND_RANGE, (-MASS_PM, MASS_PM), EFF_RANGE):
        vals.append(crank_power(v, grade_pct, mass + dm, crr, cda, cfg.air_density, wind, eff))
    return {"watts": central, "low": min(vals), "high": max(vals), "notes": notes,
            "assumptions": f"Crr {cfg.crr}, CdA {cfg.cda} m², efficiency {cfg.drivetrain_eff}, wind {cfg.wind_ms} m/s, "
                           f"mass {mass:.1f} kg, air density {cfg.air_density}"}
