from data.database import Database
from data.connectors.strava import StravaConnector


def test_new_env_token_overrides_stale_saved_token(tmp_path, monkeypatch):
    db = Database(tmp_path / "t.db")
    monkeypatch.setenv("STRAVA_REFRESH_TOKEN", "old")
    db.set_meta("strava_refresh_token", "rotated-from-old")
    db.set_meta("strava_token_origin", "old")
    assert StravaConnector(db)._refresh_token() == "rotated-from-old"   # same lineage: use the rotated one
    monkeypatch.setenv("STRAVA_REFRESH_TOKEN", "new-with-right-scope")
    assert StravaConnector(db)._refresh_token() == "new-with-right-scope"  # user re-authorized: .env wins
