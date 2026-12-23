"""Central configuration: environment + user-editable settings (stored in SQLite)."""
from __future__ import annotations
import os
from dataclasses import dataclass, fields, asdict
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)  # .env wins over stale OS environment variables
DB_PATH = Path(os.getenv("CYCLING_DB_PATH", "cycling.db"))


@dataclass
class Settings:
    # athlete (all optional)
    rider_weight_kg: float | None = 82.0
    bike_weight_kg: float | None = 8.5     # bike and all components
    equipment_weight_kg: float | None = None
    ftp_w: float | None = None
    max_hr: float | None = None
    rest_hr: float | None = None
    # model configuration (used from Phase 3)
    calibration_days: int = 30
    hr_smooth_s: int = 60
    power_smooth_s: int = 60
    min_segment_s: int = 120
    model: str = "auto"            # auto | linear | spline | duration_aware
    # terrain
    asc_thr: float = 2.0           # gradient > this = Ascending
    desc_thr: float = -2.0         # gradient < this = Descending
    false_flat_min: float = 0.5    # [false_flat_min, asc_thr] = False flat
    grad_window_m: float = 50.0
    elev_smooth_m: float = 150.0
    # climbs
    climb_min_len_m: float = 300.0
    climb_min_grad: float = 2.0
    climb_min_gain_m: float = 10.0
    climb_merge_gap_m: float = 150.0
    # climb ranking (Records): a detected climb only takes part when it is at least this long
    rank_min_len_indoor_m: float = 1000.0
    rank_min_len_outdoor_m: float = 2000.0
    # physics assumptions (used from Phase 3, never treated as measured)
    crr: float = 0.005
    cda: float = 0.32
    drivetrain_eff: float = 0.97
    wind_ms: float = 0.0           # headwind positive
    air_density: float = 1.2
    indoor_min_section_s: float = 90.0     # shorter indoor intensity sections are merged into their longer neighbour
    terrain_min_section_m: float = 200.0   # shorter terrain runs are merged into their longer neighbour
    season_start_month: int = 1            # 1 = seasons are calendar years; 11 = a season runs from November to October

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        known = {f.name: f for f in fields(cls)}
        base = cls()
        # a stored null never overrides a non-null default (e.g. weights saved as empty before defaults existed)
        return cls(**{k: v for k, v in (d or {}).items()
                      if k in known and not (v is None and getattr(base, k) is not None)})

    def to_dict(self) -> dict:
        return asdict(self)
