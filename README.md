# Weather-Aware Truck Routing

A React + Django app that helps a truck driver pick the safest route for a trip. It compares
three truck routes using the forecast wind, rain and snow **at the hour the truck reaches
each checkpoint**, applies load-weight rules, and recommends a route.

**Live app:** https://weather-aware-truck-routing-neon.vercel.app

![Dallas to Atlanta: three routes, the recommended one coloured by risk, forecast heatmap at +6 h](docs/screenshots/overview.png)

## What it does

- **Input:** origin and destination (autocomplete or free text), departure date/time, load
  weight in lb, and checkpoint spacing (10, 25 or 50 miles).
- **Three route options** from a truck routing engine (Valhalla, `truck` costing with the
  truck's gross weight).
- **Weather checkpoints** at the start, every N miles and at the destination. Each one uses
  the hourly forecast for the truck's **estimated arrival time** at that point.
- **Risk per checkpoint** (Low / Moderate / High / Severe / No Travel), using the assignment's
  wind, rain and snow thresholds plus the load rules. Each checkpoint shows which rule
  triggered its level.
- **Recommendation:** fewest No Travel miles, then fewest Severe miles, then fewest High
  miles, then lowest average risk, then shortest travel time. The winning card says in plain
  English which criterion decided it.
- **Map:** all routes, with the selected one coloured by risk per stretch. Clickable
  checkpoints show ETA, wind and gusts, rain, snow, level and the rule that fired. There is
  also a legend and a checkpoint log table.
- **Heatmap** of the trip corridor for 0 to 48 h after departure, with a slider and a play
  button. Layers: overall risk (with load rules), wind, rain and snow. It loads once, then
  the slider runs entirely in the browser and blends smoothly between hours. A truck marker
  shows where the selected route would be at the slider time.

| Checkpoint detail | Wind layer | Mobile |
| --- | --- | --- |
| ![Checkpoint popup](docs/screenshots/checkpoint-popup.png) | ![Wind heatmap layer](docs/screenshots/wind-layer.png) | ![Mobile layout](docs/screenshots/mobile.png) |

## Architecture

```mermaid
flowchart LR
  subgraph Browser["React + TypeScript (Vite)"]
    Form[Trip form] -->|POST /api/routes| API
    Cards[Route cards + checkpoint log]
    Map[Leaflet map<br/>risk-coloured routes, checkpoints]
    Heat[Canvas heatmap layer<br/>slider + play, no refetch]
    Map --- Heat
    Form -->|after routes load:<br/>POST /api/heatmap| API
  end

  subgraph Django["Django + DRF"]
    API[api/views.py<br/>validation, errors] --> Planner[services/planner.py]
    Planner --> Alt[services/alternatives.py<br/>3 distinct routes]
    Planner --> CP[services/checkpoints.py<br/>spacing + ETAs]
    Planner --> Risk[services/risk.py<br/>thresholds + load rules]
    Planner --> Rec[services/recommendation.py<br/>miles by level, ranking, reason]
    API --> HM[services/heatmap.py<br/>corridor grid, 49 hourly frames]
    Alt --> Valhalla[(Valhalla truck router)]
    Alt -.fallback.-> OSRM[(OSRM)]
    Planner --> WX[providers/weather.py<br/>grid snap + cache]
    HM --> WX
    WX --> OM[(Open-Meteo)]
    API --> Photon[(Photon geocoder)]
  end
```

The backend has three layers:

- `trips/providers/`: thin clients for the external APIs (shared HTTP session with timeouts,
  retries and one `ProviderError` type).
- `trips/services/`: small, typed, mostly pure functions that hold all the logic.
- `trips/api/`: validation and HTTP.

The app is stateless (no database). In production one Django process serves the API and the
built React app (WhiteNoise), so it deploys as a single service.

## Risk rules

Per checkpoint, using the forecast hour nearest the truck's ETA:

| Level | Sustained wind | Rain | Snow |
| --- | --- | --- | --- |
| Low | < 25 mph | < 0.10 in/hr | < 0.5 in/hr |
| Moderate | 25 – < 35 | 0.10 – < 0.25 | 0.5 – < 1.0 |
| High | 35 – < 45 | 0.25 – < 0.50 | 1.0 – < 2.0 |
| Severe | 45 – < 55 | 0.50 – 1.00 | 2.0 – 3.0 |
| No Travel | ≥ 55 | > 1.00 | > 3.0 |

**Load rules**, applied to the wind level:

- ≥ 55 mph: No Travel for any load (the wind level already says so).
- 45–54 mph with load > 30,000 lb: No Travel.
- 35–44 mph with load > 40,000 lb: Severe.

**Checkpoint level** = the worst of wind (after load rules), rain and snow.

**Boundaries.** The spec writes bands as whole numbers ("25–34"), but forecasts are decimals.
So each band includes its lower bound and excludes the next one: 34.9 mph is Moderate, and
35.0 mph is High. A value exactly on a shared edge goes to the worse band (rain 0.25 is
High). The top band follows the spec's own symbols: wind uses "≥ 55", so 55 mph is No Travel.
Rain and snow use "> 1.00" and "> 3.0", so exactly 1.00 in/hr rain or 3.0 in/hr snow is
Severe. Every edge has a test.

## Route scoring and recommendation

- **Miles by level.** The stretch between two consecutive checkpoints takes the *worse* level
  of its two ends, and its length counts toward that level. This is conservative: weather
  between checkpoints is unknown, so we assume the worse of the two samples.
- **Average risk** is distance-weighted over those stretches, with Low=0, Moderate=1, High=2,
  Severe=3 and No Travel=4.
- **Ranking** (lower wins):
  1. **No Travel miles.** The spec ranks Severe first but never says where No Travel goes.
     A No Travel stretch means the truck should not drive it at all, so any No Travel miles
     rank worse than any amount of Severe miles.
  2. Severe miles
  3. High miles
  4. Average risk
  5. Travel time
- **Ties.** Miles are compared rounded to 0.1 mi and average risk to 0.01, so float noise
  never decides. If every criterion ties, the route listed first wins (routes are labelled
  A, B, C from fastest to slowest, and the sort is stable).
- The **reason** compares the winner with the best route that ranks differently and names
  the first criterion that separates them, for example: "Route C has the fewest No Travel
  miles (50.0 mi vs 75.0 mi on Route A)." If another route ties on every criterion, the
  reason says so too.

## How the pieces work

### Routes (three options)

1. Valhalla with `truck` costing and `alternates=2`. The truck weight is the gross weight:
   35,000 lb tare (tractor + 53 ft trailer) plus your load. Valhalla usually returns only one
   or two routes.
2. To reach three, the app asks for **detours through via points** pushed sideways from the
   straight origin→destination line. It tries the middle first, then the thirds, both sides
   at once, with an offset of 12% of the trip (8–60 mi).
3. Candidates are dropped if they are **near-duplicates** (85% or more of their length within
   about a mile of a chosen route) or **unreasonably slow** (more than 1.6× the fastest).
4. **Per-point ETAs** come from Valhalla's maneuvers: each maneuver's time is spread over its
   shape points in proportion to distance, so ETAs follow real road speeds rather than an
   average.

**Fallbacks.** The public Valhalla server rejects requests whose waypoints are more than
1,500 km apart in a straight line.

- When a detour can't fit under that cap, even with a smaller offset, the detour comes from
  OSRM instead. Its car times are scaled by the measured truck/car time ratio on the direct
  route, so all three options stay comparable.
- If Valhalla is down, or the trip is longer than the cap, all routes come from OSRM.

The UI flags both cases.

### Weather

- **Source:** Open-Meteo hourly `wind_speed_10m`, `wind_gusts_10m`, `rain`, `showers` and
  `snowfall`, in mph and inches, GMT. Rain per hour = `rain + showers`, since Open-Meteo
  splits large-scale and convective rain.
- **Grid and caching.** Points are snapped to a 0.1° grid (about 7 mi) and deduplicated; one
  multi-location request covers up to 100 cells, and chunks run in parallel. Each cell's
  24 hourly values for a UTC day are cached for 30 minutes.
- **Scoring** uses **sustained** wind, as the spec's thresholds are sustained speeds. Gusts
  are shown next to it in the UI.

### Heatmap

- **Separate endpoint.** It loads after the routes, so the route list appears first.
- **Corridor grid.** A regular lat/lon lattice covers everything within 12–45 mi of any route.
  The cell size grows until the grid fits in 150 points, because Open-Meteo counts each
  location as one call.
- **One response** carries all 49 hourly frames (hours 0–48) for every layer, gzipped. The
  slider and play button never refetch.
- **Rendering** uses a custom Leaflet canvas layer:
  - Grid points are projected only when the map moves.
  - Each animation frame only blends colours between the two neighbouring hours.
  - It paints about one canvas pixel per grid cell; CSS stretches the canvas, and the
    browser's bilinear scaling turns that into a smooth field.
  - Measured at a steady 60 fps (16.7 ms median frame) in Chrome on integrated Intel graphics.

## Assumptions and trade-offs

- **ETAs are continuous driving time** from the router. Hours-of-service breaks and loading
  time are not modelled; long trips would arrive later in reality.
- **Forecast hour:** each checkpoint uses the forecast hour nearest its ETA. Open-Meteo's rain
  and snow values are totals for the hour ending at that timestamp.
- **Departure window:** departure must be between now and 72 hours ahead, so the whole trip and
  the 48 h heatmap stay inside a reliable forecast.
- **Load weight** must be 1–80,000 lb. 80,000 lb is the US federal gross limit; heavier loads
  need permits that this app doesn't model. Origin and destination must be at least 1 mile
  apart.
- **Weather between checkpoints** is unknown, hence the worse-of-two-ends rule. Use 10-mile
  spacing when detail matters.
- **Missing forecast:** if a checkpoint has none (it shouldn't, inside the 72 h window), it is
  scored Low and the UI shows a warning instead of failing the whole trip.
- **The heatmap's "overall risk" layer** applies the same rules (including load) to every grid
  cell. Between hours, colours blend for a smooth animation, but every level is computed from
  real hourly data.
- **Free, keyless APIs** keep the project easy to run but come with rate limits. A rate limit
  returns a clear "wait a minute" message instead of hanging, and the heatmap retries once
  automatically. The weather cache is in-process: on Render or Docker it is shared by all
  requests (one gunicorn worker with 8 threads); on Vercel each warm instance has its own.
- **No database:** nothing needs to persist, so there are no migrations or user data.

## Run it locally

You need Python 3.11+ and Node 20.19+ (22 LTS recommended). No API keys.

```bash
# 1. Backend
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
cd backend
DJANGO_DEBUG=true python manage.py runserver 8000     # Windows PowerShell: $env:DJANGO_DEBUG="true"; python manage.py runserver 8000

# 2. Frontend (new terminal); Vite proxies /api to :8000
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

To run it as one service (exactly what production runs), build the frontend with
`cd frontend && npm run build`, then start Django and open http://localhost:8000.

Or use Docker:

```bash
docker build -t weather-routing .
docker run -p 8000:8000 -e DJANGO_SECRET_KEY=change-me weather-routing
```

Settings come from environment variables; see [.env.example](.env.example).

## Tests and checks

```bash
cd backend
pytest                    # 119 tests, external APIs are mocked or faked
ruff check . && ruff format --check .

cd ../frontend
npm run build             # tsc type-check (strict) + production build
npm run lint              # oxlint
```

The tests cover:

- every threshold boundary for wind, rain and snow;
- the load rules on both sides of 30,000 and 40,000 lb;
- worst-of-three and gusts not scoring;
- checkpoint spacing, merging of the last checkpoint, and ETA interpolation;
- miles by level and distance-weighted average risk;
- each ranking criterion, No Travel before Severe, float-noise ties, full ties, and the reason
  text;
- polyline decoding, Valhalla/OSRM parsing, and Open-Meteo parsing and caching;
- alternative routes: duplicates, the distance cap with calibrated fallback, and router
  outage;
- the heatmap grid budget and load rules;
- the API's validation and error responses.

## API

All endpoints return JSON. Errors are always `{"error": "...", "fields"?: {...}}`, with
status 400 for invalid input and 502 when a third-party API fails.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Liveness check |
| GET | `/api/geocode?q=denver` | Place search (Photon), for autocomplete |
| POST | `/api/routes` | Plan a trip: 3 routes, checkpoints, risk, recommendation |
| POST | `/api/heatmap` | 0–48 h corridor grid for the given route traces |

`POST /api/routes`:

```json
{
  "origin": { "lat": 41.8781, "lon": -87.6298, "label": "Chicago" },
  "destination": { "query": "Denver, CO" },
  "departure": "2026-12-05T14:00:00Z",
  "load_lb": 35000,
  "interval_miles": 25
}
```

The response has:

- `routes[]`, each with `distance_miles`, `duration_seconds`, `arrival`, `miles_by_level`,
  `average_risk`, `rank`, `recommended`, `checkpoints[]` (ETA, weather, level, reasons),
  `segments[]` (map polyline per stretch with its level) and `trace` (a coarse outline to
  send to `/api/heatmap`);
- `recommendation` (`route_id`, `reason`, `order`);
- `warnings`;
- `thresholds`, which the UI uses for the legend so the numbers never drift from the backend.

`POST /api/heatmap`:

```json
{ "traces": [[[41.87, -87.63], [41.6, -88.1]]], "departure": "2026-12-05T14:00:00Z", "load_lb": 35000 }
```

The response has `start`, `hours` (49), `points` (`[lat, lon]`), `lat_step`/`lon_step`, and
`frames.{risk,wind,gust,rain,snow}[hour][point]`.

## Project layout

```
backend/
  config/            settings (env-driven), urls, wsgi
  trips/
    domain.py        dataclasses + RiskLevel enum
    providers/       http.py, routing.py (Valhalla, OSRM), weather.py (Open-Meteo), geocoding.py (Photon)
    services/        geo, checkpoints, risk, recommendation, alternatives, planner, heatmap
    api/             serializers (validation), views, errors, urls
    tests/           pytest suite + factories/fakes
frontend/src/
  lib/               API client, types, risk colours/thresholds, formatting, animation clock
  components/        TripForm, PlaceInput (combobox), RouteCard, CheckpointLog, HeatmapControls, Legend
  map/               MapView, HeatCanvasLayer, truck position along the route
Dockerfile, render.yaml, vercel.json   deployment (see DEPLOY.md)
```

## Data sources

[Valhalla](https://valhalla.github.io/valhalla/) and [OSRM](https://project-osrm.org/)
on OpenStreetMap data, [Open-Meteo](https://open-meteo.com/) forecasts,
[Photon](https://photon.komoot.io/) geocoding, and the [Esri](https://www.esri.com/) Light
Gray Canvas basemap.
