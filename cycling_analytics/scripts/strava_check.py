"""Diagnose the Strava connection step by step. Prints no secrets."""
import os, sys
import requests
from dotenv import load_dotenv

load_dotenv(override=True)
cid, sec, rt = (os.getenv(k) for k in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN"))
print("values present:", {"id": bool(cid), "secret": bool(sec), "refresh_token": bool(rt)},
      "| client id:", cid, "| refresh token length:", len(rt or ""), "| ends with:", (rt or "")[-4:])
if not (cid and sec and rt):
    sys.exit("Missing values in .env")

r = requests.post("https://www.strava.com/oauth/token", timeout=30, data={
    "client_id": cid, "client_secret": sec, "grant_type": "refresh_token", "refresh_token": rt})
print("\n1) refresh token ->", r.status_code, r.text[:200] if r.status_code != 200 else "ok")
if r.status_code != 200:
    sys.exit("The refresh token does not match this Client ID/Secret (or was revoked). Re-run strava_authorize.py.")
j = r.json()
print("   new access token expires_at:", j.get("expires_at"), "| athlete id:", (j.get("athlete") or {}).get("id"))
h = {"Authorization": "Bearer " + j["access_token"]}

a = requests.get("https://www.strava.com/api/v3/athlete", headers=h, timeout=30)
print("\n2) GET /athlete ->", a.status_code, a.text[:200] if a.status_code != 200 else "ok")
b = requests.get("https://www.strava.com/api/v3/athlete/activities", headers=h, params={"per_page": 1}, timeout=30)
print("3) GET /athlete/activities ->", b.status_code, b.text[:300] if b.status_code != 200 else "ok")
