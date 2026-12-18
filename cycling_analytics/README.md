# Cycling Analytics (local, NiceGUI)

A local web app that caches your Intervals.icu and Strava rides in SQLite and analyses them: dashboards for indoor, outdoor and combined
training, segmented ride profiles, climb detection, power-curve and efficiency statistics, and an audited estimate of outdoor climbing power.
Runs on your laptop without any AI agent.

## Install and run
```
uv venv
uv pip install -r requirements.txt
copy .env.example .env      # then fill in the keys (see below)
uv run python main.py       # opens http://localhost:8080
```
Press **Synchronize** on the dashboard. After that everything is read from `cycling.db`, so it works offline. Tests: `uv run python -m pytest`.

## Data access
An AI agent's Strava/Intervals connection is not available to a separately running app, so the app uses the official APIs itself.
- **Intervals.icu** (primary): `INTERVALS_ICU_API_KEY` and `INTERVALS_ICU_ATHLETE_ID` (Settings → Developer Settings).
- **Strava** (optional): your own API app (strava.com/settings/api), then run `python scripts/strava_authorize.py` once and put the printed
  `STRAVA_REFRESH_TOKEN` in `.env`. `python scripts/strava_check.py` diagnoses the connection.
Rides in both sources are deduplicated (linked Strava id first, then start time + distance/duration, never names).

## Pages
- **Dashboard**: Combined / Indoor / Outdoor views over 30–365 days. Volume and load (weekly hours, fitness/fatigue/form, calendar), indoor
  performance (power and HR trend, normalized power, efficiency factor and Pw:HR decoupling, best-power curve with critical-power fit, TSS vs IF,
  time in power and HR zones), outdoor performance (distance vs climbing, speed, terrain mix, VAM, HR by terrain). The last-10 tables are sortable and clickable.
- **Activity**: indoor rides are segmented into intensity sections (Coggan zones from FTP) with hard efforts flagged; outdoor rides into terrain
  sections and climbs. Both have time-series charts, zone distributions and stats (NP, IF, TSS, VI, EF, decoupling, kJ, VAM…).
- **Power model**: the methodology with plots: HR lag, averaging window, model comparison, predicted vs measured, residuals, learned curves,
  learning curve, interval coverage, and whether the indoor data actually covers your outdoor climbs.
- **Settings**: every threshold and assumption. Defaults: rider 82 kg, bike with components 8.5 kg.

## Outdoor climbing power: rules the estimator follows
No estimate for climbs shorter than the minimum segment or with >20% missing HR; heart rate outside the indoor range is capped and flagged;
reliability is never "High" because outdoor transfer is unverified; HR-based and physics estimates are shown side by side, never blended;
indoor intervals are labelled as indoor. If indoor data is insufficient the app says why and suggests a longer window.

## Notes
FTP and max HR drive zones and TSS. If left blank, FTP is estimated as 95% of your best 20-minute indoor power and max HR as the highest on record
(both labelled as estimates). The critical-power fit and the FTP estimate are only meaningful if those efforts were close to maximal.
The fitness curve uses Intervals.icu training load and starts from zero at the first ride in the period, so early values are low.

## Layout
`main.py` entry · `views/` pages · `services.py` DB handle and caches · `data/` connectors, SQLite, sync, cleaning ·
`analytics/` terrain, climbs, indoor segments, ride metrics, power curve, power model, validation · `visualization/` charts · `tests/`
