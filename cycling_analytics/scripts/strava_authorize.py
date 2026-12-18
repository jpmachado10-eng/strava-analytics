"""One-time Strava OAuth helper. Prints the refresh token to put in .env (STRAVA_REFRESH_TOKEN).
In your Strava API app settings, set 'Authorization Callback Domain' to: localhost"""
import os, sys, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
import requests
from dotenv import load_dotenv

load_dotenv(override=True)
cid, secret = os.getenv("STRAVA_CLIENT_ID"), os.getenv("STRAVA_CLIENT_SECRET")
if not (cid and secret):
    sys.exit("Set STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET in .env first")
PORT, code = 8123, {}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        code.update({k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})
        self.send_response(200); self.end_headers()
        self.wfile.write(b"Authorized. You can close this tab.")
    def log_message(self, *a): pass


url = (f"https://www.strava.com/oauth/authorize?client_id={cid}&response_type=code&approval_prompt=force"
       f"&redirect_uri=http://localhost:{PORT}&scope=read,activity:read_all")
print("Opening browser:", url); webbrowser.open(url)
HTTPServer(("localhost", PORT), H).handle_request()
if "code" not in code:
    sys.exit(f"Authorization failed: {code}")
granted = code.get("scope", "")
print("Scope granted by Strava:", granted or "(none reported)")
if "activity" not in granted:
    sys.exit("The activities permission was NOT granted. Run again and tick 'View data about your activities'.")
r = requests.post("https://www.strava.com/oauth/token", timeout=30, data={
    "client_id": cid, "client_secret": secret, "code": code["code"], "grant_type": "authorization_code"})
r.raise_for_status()
print("\nAdd this line to .env:\nSTRAVA_REFRESH_TOKEN=" + r.json()["refresh_token"])
