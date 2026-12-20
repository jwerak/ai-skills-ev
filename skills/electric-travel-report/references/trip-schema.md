# Trip JSON Schema Reference (`trip.json`)

`scripts/render_trip.py` merges `profile.json` defaults with a trip dataset (`trip.json`). All numeric values in `stops[]` must already be expressed in the active `units` (default `km`, `km/h`, `kWh/100 km`, `m`, `°C`; or `mi`, `mph`, `kWh/100 mi`, `ft`, `°F` if overridden).

## Top-Level Structure

```json
{
  "title": "Munich → Lake Garda",
  "subtitle": "Alpine EV road trip",
  "date": "2026-07-14",
  "displayDate": "Jul 14, 2026",
  "originLabel": "Munich",
  "destinationLabel": "Riva del Garda",
  "countriesLine": "DE → AT → IT",
  "etaCalloutTitle": "Navigation ETA (07:30): 13:15",
  "etaCalloutValue": "Arrived: 13:12 — 3 min ahead of plan",
  "summaryTitle": "Alpine Crossing Summary",
  "tempNote": "Cool morning pass to warm lakeside",
  "finaleNote": "All costs confirmed from charging receipts",
  "homeStartKwh": 62,
  "stops": [],
  "elevationProfile": [],
  "elevationPeaks": [],
  "map": {},
  "methodologyNotes": []
}
```

Optional top-level overrides: `vehicle`, `locale`, `currency`, `units`, `animation`, `publishing`, `labels`, `exportFilename`, and `summary`.

## `stops[]` Entries

`stops` must contain **at least 2 items**: `stops[0]` is **Start**, `stops[-1]` is **Finish**, and intermediate entries are **DC/AC charging stops** (0 charging stops is supported for direct point-to-point trips).

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `name` | string | yes | Display name of location or station |
| `shortName` | string | no | Short label shown on the route map |
| `chip` | string | no | Quick-jump chip button text (e.g., `"1 Brenner"`) |
| `city` | string | no | Secondary location line (e.g., `"Brenner, AT"`) |
| `country` | string | no | 2-letter code (`"DE"`, `"AT"`, `"IT"`, `"CZ"`, `"US"`, ...) |
| `lat`, `lon` | number | yes | Decimal WGS84 coordinates (`-90..90`, `-180..180`) |
| `elev` | number | no | Elevation (in `units.elevation`) for auto-fallback profile |
| `timeStr` | string | no | Clock time `"HH:MM"` (auto-parsed into `clockMin`) |
| `clockMin` | number | no | Minutes since midnight (`0..1439`) |
| `tempC` | number | no | Outside temperature (displayed with `units.temp`) |
| `legKm` | number | no | Distance since previous stop (auto-derived if omitted) |
| `legMin` | number | no | Driving minutes since previous stop (auto-derived if omitted) |
| `legSpeed` | number | no | Average leg speed |
| `legCons` | number | no | Average leg consumption |
| `cumKm` | number | yes | Cumulative distance from start (**must be monotonically non-decreasing**) |
| `cumMin` | number | no | Cumulative driving minutes from start |
| `cumSpeed` | number | no | Cumulative average speed |
| `cumCons` | number | no | Cumulative average consumption |
| `chargeKwh` | number | no | Energy added at this stop (`0` for Start/Finish) |
| `chargeMin` | number | no | Charging duration in minutes |
| `chargeMinEst` | boolean | no | Mark duration as estimated (`~`) |
| `avgKw` | number | no | Average charging power in kW |
| `operator` | string | no | Network / operator pill (e.g., `"IONITY"`, `"Tesla SC"`) |
| `powerTag` | string | no | Charger max power pill (e.g., `"350 kW HPC"`) |
| `cost` | number | no | Charging cost in profile currency |
| `altCostText` | string | no | Secondary cost label (e.g., foreign currency `"18.15 €"` or tariff note) |
| `estBadge` | string | no | Amber pill for estimated/pending invoice (e.g., `"~est · invoice pending"`) |
| `note` | string | no | Short note at bottom of stop card |
| `sourceTag` | string | no | Table badge label (e.g., `"Photo: Trip A"`, `"Calculated"`, `"Estimated"`) |
| `sourceCls` | string | no | One of `"badge-photo"`, `"badge-calc"`, `"badge-est"`, `"badge-ok"` |

## Telemetry Unification Formulas

Car dashboards typically show **either** "Since start" (cumulative) **or** "Since charging" (current leg) at a given stop. Always populate both:

- **Have cumulative (`Since start`), need leg (`Since charging`)**:
  - `legKm = cumKm[i] - cumKm[i-1]`
  - `legMin = cumMin[i] - cumMin[i-1]`
  - `legSpeed = legKm / (legMin / 60)`
  - `legKwh = (cumKm[i] * cumCons[i] - cumKm[i-1] * cumCons[i-1]) / 100`
  - `legCons = (legKwh / legKm) * 100`
- **Have leg (`Since charging`), need cumulative (`Since start`)**:
  - `cumKm[i] = cumKm[i-1] + legKm`
  - `cumMin[i] = cumMin[i-1] + legMin`
  - `cumSpeed = cumKm[i] / (cumMin[i] / 60)`
  - `cumKwh = prevCumKwh + (legKm * legCons) / 100`
  - `cumCons = (cumKwh / cumKm[i]) * 100`
- **Time split**:
  - `elapsedMin = arrivalClockMin - startClockMin` (handles midnight wrap)
  - `totalChargeMin = sum(stop.chargeMin)`
  - `pureDriveMin = elapsedMin - totalChargeMin`
  - Note: on-board trip computer driving time (`onboardDriveMin = last.cumMin`) is often slightly higher than `pureDriveMin` when cabin HVAC stays on during charging stops.

## Map Overlays (`map`)

Map bounds auto-fit all stop coordinates with ~14–16% padding and `cos(midLat)` longitude aspect correction. Optional overlays:

```json
"map": {
  "bounds": { "minLon": 10.2, "maxLon": 12.2, "minLat": 45.6, "maxLat": 48.4 },
  "waterPolygons": [[[10.78, 45.88], [10.88, 45.88], [10.84, 45.75]]],
  "borders": [[[10.4, 47.4], [11.6, 47.6], [12.3, 47.6]]],
  "regionLabels": [
    { "text": "DE", "lon": 11.4, "lat": 48.0 },
    { "text": "GARDA", "lon": 10.82, "lat": 45.78, "sea": true }
  ]
}
```

## Elevation Profile (`elevationProfile` & `elevationPeaks`)

```json
"elevationProfile": [
  { "km": 0, "elev": 520 },
  { "km": 175, "elev": 1370 },
  { "km": 405, "elev": 65 }
],
"elevationPeaks": [
  { "km": 175, "elev": 1370, "label": "Brenner Pass 1,370 m", "shortLabel": "Brenner 1,370 m" }
]
```

If omitted, the renderer interpolates linearly across `stops[].elev`.
