# Cycling Analytics (local, NiceGUI)

A local web app that caches your Intervals.icu and Strava rides in SQLite and analyses them: dashboards for indoor, outdoor and combined
training, segmented ride profiles, climb detection, power-curve and efficiency statistics, and an audited estimate of outdoor climbing power.
Runs on your laptop without any AI agent.

## Install and run
```
uv venv
uv pip install -r requirements.txt
copy .env.example .env      # then fill in the keys (see below)
uv run python main.py       # opens http://localhost:8081
```
Press **Synchronize** on the dashboard. After that everything is read from `cycling.db`, so it works offline. Tests: `uv run python -m pytest`.

## Data access
An AI agent's Strava/Intervals connection is not available to a separately running app, so the app uses the official APIs itself.
- **Intervals.icu** (primary): `INTERVALS_ICU_API_KEY` and `INTERVALS_ICU_ATHLETE_ID` (Settings → Developer Settings).
- **Strava** (optional): your own API app (strava.com/settings/api), then run `python scripts/strava_authorize.py` once and put the printed
  `STRAVA_REFRESH_TOKEN` in `.env`. `python scripts/strava_check.py` diagnoses the connection.
Rides in both sources are deduplicated (linked Strava id first, then start time + distance/duration, never names).

## Pages
- **Calendar** (home): month view of past rides and planned items from your Intervals.icu calendar (planned workouts, races, targets, notes, holidays,
  illness), with weekly totals and what is still planned. Click a ride to open it, or a planned item for its details. The **Agenda** tab lists the next
  90 days and a countdown to your next race. Planned items need the Intervals.icu key and a **Synchronize**.
- **Dashboard**: Combined / Indoor / Outdoor views over 30–365 days, organised in sub-tabs: Overview (volume, time split, ride lengths), Fitness & load,
  Indoor performance (power and HR trend, normalized power, efficiency factor and Pw:HR decoupling, best-power curve with critical-power fit, TSS vs IF),
  Intensity zones, Outdoor performance, Terrain & climbing, and Recent rides (sortable, clickable tables).
- **Training load**: per week, planned (Intervals.icu workouts and races) against actual load and hours with the share of the plan done; per session, each
  ride next to its planned workout (as planned, replaced by another ride, missed, unplanned) and its load per hour; fitness (CTL), fatigue (ATL) and form
  (TSB) with a projection that follows the plan to your next race, weekly ramp rate, monotony and strain; and fitness markers (estimated FTP from the
  best 20 min of the last 42 days, efficiency factor, weekly intensity distribution).
- **Records**: personal records for 5, 15 and 30 s and 1, 2, 5, 10, 15, 20, 30, 45 and 60 min, as all-time cards (a gold NEW PR badge for records set in the
  last 30 days), per season (a season is a calendar year unless you set another start month in Settings) and for any custom date range; plus the power
  curve of every season against the all-time curve (watts, W/kg or % of 20 min), a comparison of a chosen period with your records and with the previous
  period (with plain-language findings on where to improve), the shape of the curve per season, and record progression. Records need the power
  time-series: the page says how many rides are covered and can download them and fetch older history. The **Climb ranking** tab ranks your detected climbs,
  indoor (from 1 km) and outdoor (from 2 km) separately (limits adjustable in Settings), by power per kg: measured when the ride has power, otherwise
  calculated from the climb's average speed and gradient with the physics assumptions (marked as an estimate; wind and drafting are ignored). VAM is
  available as the alternative ranking but favours steep climbs. Click a climb to open its activity with that climb selected; the activity's climbs table
  shows each climb's rank.
- **Activities**: a table of every ride (date, weekday, type, sport, distance, duration, elevation, speeds, HR, power, load, source, time-series cached)
  with search, indoor/outdoor and period filters. Open a ride for its analysis in sub-tabs. Indoor: Intensity profile (Coggan zones from FTP, hard efforts
  flagged), Route profile, Climbs and Terrain & zones (the same terrain and climb analysis as outdoor, with measured power per climb), Zones & stats (NP, IF,
  TSS, VI, EF, decoupling, kJ, ride power curve), Time-series. Outdoor: Profile & segments, Climbs, Terrain & zones (including a gradient distribution),
  Time-series. Selecting a climb cuts it per km: elevation at every km mark and the average gradient of each km (as in a climb profile chart), with time,
  speed, VAM, HR and measured power per km.
  The **sidebar** on a ride holds the intensity-section, terrain profile and climb-detection parameters (lengths in km). Press **Apply** to re-segment that
  ride on the fly, **Reset** to go back, or **Save as default** to make them the default for all rides.
  The ride name is the one of the activity that was actually done: a generic default ("Morning Ride") or the name of a planned workout loses against the
  real title from the other source, and a ride that only carries its planned workout's name takes the name of the race scheduled that day. A past planned
  workout on a day with another ride (for example a race) is not shown in the Calendar as planned.
- **Power model**: the methodology with plots in sub-tabs: HR lag and averaging window, model comparison and residuals, learned curves and learning curve,
  interval coverage and whether the indoor data covers your outdoor climbs, and the method and its limits.
- **Settings**: rider weight, **Bike + equipment** (one value, kg), FTP and maximum HR, power-model choice and physics assumptions. FTP and maximum HR are
  read from Intervals.icu (at each sync and when Settings opens) and prefilled; type a different value to override, leave it to keep following
  Intervals.icu. Defaults: rider 82 kg, bike with components 8.5 kg.

## Outdoor climbing power: rules the estimator follows
No estimate for climbs shorter than the minimum segment or with >20% missing HR; heart rate outside the indoor range is capped and flagged;
reliability is never "High" because outdoor transfer is unverified; HR-based and physics estimates are shown side by side, never blended;
indoor intervals are labelled as indoor. If indoor data is insufficient the app says why and suggests a longer window.

## Notes
FTP and max HR drive zones and TSS. They come from Intervals.icu (Settings → Athlete shows the values in use). Without an Intervals.icu connection, FTP
is estimated as 95% of your best 20-minute indoor power and max HR as the highest on record (both labelled as estimates). The critical-power fit and the
FTP estimate are only meaningful if those efforts were close to maximal.
The fitness curve uses Intervals.icu training load and starts from zero at the first ride in the period, so early values are low.

## Layout
`main.py` entry · `views/` pages · `services.py` DB handle and caches · `data/` connectors, SQLite, sync, cleaning ·
`analytics/` terrain, climbs, indoor segments, ride metrics, power curve, power model, validation · `visualization/` charts · `tests/`
