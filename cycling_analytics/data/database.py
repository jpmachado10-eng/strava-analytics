"""SQLite cache. Everything the UI shows is read from here, so the app works offline."""
from __future__ import annotations
import gzip, io, json, sqlite3
from contextlib import contextmanager
from pathlib import Path
import pandas as pd
from config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS activities(
  uid TEXT PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL,
  name TEXT, start_local TEXT, sport TEXT, is_indoor INTEGER,
  duration_s REAL, distance_m REAL, elevation_gain_m REAL,
  avg_hr REAL, max_hr REAL, avg_power REAL, np_power REAL,
  avg_speed_ms REAL, max_speed_ms REAL, training_load REAL,
  has_streams INTEGER DEFAULT 0, duplicate_of TEXT, raw TEXT, display_name TEXT);
CREATE TABLE IF NOT EXISTS streams(uid TEXT PRIMARY KEY, data BLOB);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events(
  uid TEXT PRIMARY KEY, start_local TEXT NOT NULL, end_local TEXT, category TEXT, type TEXT, name TEXT, description TEXT,
  duration_s REAL, distance_m REAL, load REAL, indoor INTEGER, paired_activity TEXT);
"""
EVENT_COLS = ["start_local", "end_local", "category", "type", "name", "description", "duration_s", "distance_m", "load", "indoor", "paired_activity"]
UPSERT_COLS = ["source", "source_id", "name", "start_local", "sport", "is_indoor", "duration_s",
               "distance_m", "elevation_gain_m", "avg_hr", "max_hr", "avg_power", "np_power",
               "avg_speed_ms", "max_speed_ms", "training_load", "raw"]


class Database:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.parent != Path("."):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            if "display_name" not in {r["name"] for r in c.execute("PRAGMA table_info(activities)")}:   # databases created before display names existed
                c.execute("ALTER TABLE activities ADD COLUMN display_name TEXT")

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    @staticmethod
    def _activity(r) -> dict:
        """`name` is the name of the activity that was actually done (see data.naming); the source's own name is kept in `source_name`."""
        d = dict(r)
        d["source_name"] = d["name"]
        d["name"] = d.pop("display_name", None) or d["name"]
        return d

    # activities -------------------------------------------------------------
    def upsert_activity(self, a: dict) -> None:
        vals = [a.get(k) for k in UPSERT_COLS]
        sets = ", ".join(f"{k}=excluded.{k}" for k in UPSERT_COLS)
        sql = (f"INSERT INTO activities(uid,{','.join(UPSERT_COLS)}) "
               f"VALUES(?,{','.join('?' * len(UPSERT_COLS))}) ON CONFLICT(uid) DO UPDATE SET {sets}")
        with self._conn() as c:
            c.execute(sql, [a["uid"], *vals])

    def all_activities(self) -> list[dict]:
        with self._conn() as c:
            return [self._activity(r) for r in c.execute("SELECT * FROM activities")]

    def set_display_names(self, names: dict[str, str | None]) -> None:
        with self._conn() as c:
            c.executemany("UPDATE activities SET display_name=? WHERE uid=?", [(n, u) for u, n in names.items()])

    def list_activities(self, indoor: bool, limit: int = 10, include_duplicates: bool = False) -> pd.DataFrame:
        q = "SELECT * FROM activities WHERE is_indoor=?"
        if not include_duplicates:
            q += " AND duplicate_of IS NULL"
        q += " ORDER BY start_local DESC LIMIT ?"
        with self._conn() as c:
            rows = [self._activity(r) for r in c.execute(q, (int(indoor), limit))]
        return pd.DataFrame(rows)

    def indoor_with_streams(self, since: str, until: str) -> list[dict]:
        with self._conn() as c:
            q = ("SELECT uid,start_local FROM activities WHERE is_indoor=1 AND duplicate_of IS NULL AND has_streams=1 "
                 "AND start_local>=? AND start_local<=? ORDER BY start_local")
            return [dict(r) for r in c.execute(q, (since, until))]

    def indoor_without_streams(self, since: str, until: str) -> list[dict]:
        with self._conn() as c:
            q = ("SELECT uid,source,source_id,start_local FROM activities WHERE is_indoor=1 AND duplicate_of IS NULL "
                 "AND has_streams=0 AND start_local>=? AND start_local<=? ORDER BY start_local")
            return [dict(r) for r in c.execute(q, (since, until))]

    def get_activity(self, uid: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM activities WHERE uid=?", (uid,)).fetchone()
        return self._activity(r) if r else None

    def set_duplicates(self, mapping: dict[str, str]) -> None:
        with self._conn() as c:
            c.execute("UPDATE activities SET duplicate_of=NULL")
            c.executemany("UPDATE activities SET duplicate_of=? WHERE uid=?",
                          [(primary, dup) for dup, primary in mapping.items()])

    # streams ----------------------------------------------------------------
    def save_streams(self, uid: str, df: pd.DataFrame) -> None:
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
            gz.write(df.to_csv(index=False).encode())
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO streams(uid,data) VALUES(?,?)", (uid, buf.getvalue()))
            c.execute("UPDATE activities SET has_streams=1 WHERE uid=?", (uid,))

    def load_streams(self, uid: str) -> pd.DataFrame | None:
        with self._conn() as c:
            r = c.execute("SELECT data FROM streams WHERE uid=?", (uid,)).fetchone()
        if not r:
            return None
        return pd.read_csv(io.BytesIO(gzip.decompress(r["data"])))

    # calendar events --------------------------------------------------------------------------------------------
    def replace_events(self, events: list[dict], oldest: str, newest: str) -> None:
        """Replace every cached event that starts in [oldest, newest] so events deleted upstream disappear too."""
        with self._conn() as c:
            c.execute("DELETE FROM events WHERE start_local>=? AND start_local<=?", (oldest, newest))
            c.executemany(f"INSERT OR REPLACE INTO events(uid,{','.join(EVENT_COLS)}) VALUES(?,{','.join('?' * len(EVENT_COLS))})",
                          [[e["uid"], *[e.get(k) for k in EVENT_COLS]] for e in events])

    def list_events(self, oldest: str, newest: str) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM events WHERE start_local>=? AND start_local<=? ORDER BY start_local", (oldest, newest))]

    # meta / settings ----------------------------------------------------------
    def get_meta(self, key: str, default=None):
        with self._conn() as c:
            r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

    def set_meta(self, key: str, value: str) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, value))

    def load_settings(self) -> Settings:
        raw = self.get_meta("settings")
        return Settings.from_dict(json.loads(raw)) if raw else Settings()

    def save_settings(self, s: Settings) -> None:
        self.set_meta("settings", json.dumps(s.to_dict()))
