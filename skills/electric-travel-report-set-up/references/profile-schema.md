# Profile JSON Schema Reference (`profile.json`)

Used by `electric-travel-report-set-up/scripts/apply_profile.py` and resolved automatically by `electric-travel-report/scripts/render_trip.py`.

## Storage Scopes (Keep Personal Config Out of the Skill Repo)

`render_trip.py` checks profiles in this order:
1. Explicit `--profile <path>` flag
2. **Workspace**: `<repo_root>/.agents/electric-travel-report/profile.json`
3. **User-global**: `$XDG_CONFIG_HOME/electric-travel-report/profile.json` (default `~/.config/electric-travel-report/profile.json`)
4. **Bundled default**: `<skill_dir>/profile.json` (`"configured": false`)

Pass `--scope workspace` (default), `--scope user`, or `--scope skill` (private forks only) to `apply_profile.py`.

## Fields

```json
{
  "configured": true,
  "ownerName": "Driver or family name",
  "updatedAt": "2026-12-20",
  "vehicle": {
    "name": "My Electric Vehicle",
    "subtitle": "Optional trim or range note",
    "accentColor": "#38bdf8",
    "imagePath": "vehicle.svg",
    "imageFlipX": false,
    "imageScale": 1.0,
    "chargePortSide": "rear",
    "batteryKwh": 77,
    "cabinStatusText": "21.0 °C AUTO • ECO"
  },
  "locale": {
    "language": "en",
    "decimalSep": ".",
    "thousandsSep": ","
  },
  "currency": {
    "code": "EUR",
    "symbol": "€",
    "position": "suffix",
    "decimals": 2,
    "homeRatePerKwh": 0.28,
    "homeStartKwhDefault": 60
  },
  "units": {
    "distance": "km",
    "speed": "km/h",
    "consumption": "kWh/100 km",
    "elevation": "m",
    "temp": "°C"
  },
  "animation": {
    "defaultAspect": "16x9",
    "pacing": "relaxed",
    "musicEnabled": true
  },
  "dataSources": [
    {
      "type": "google_sheet",
      "name": "EV Charging Costs",
      "location": "https://docs.google.com/spreadsheets/d/<id>/edit",
      "tab": "charging_cost",
      "columns": {
        "date": "A",
        "location": "C",
        "operator": "D",
        "country": "E",
        "kwh": "G",
        "cost": "I"
      },
      "notes": "Pending roaming invoices are marked with a cell note"
    }
  ],
  "publishing": {
    "mode": "local",
    "outputDir": "./output",
    "siteTitle": "My EV Trips",
    "baseUrl": "",
    "navLinks": [],
    "footerLinks": []
  },
  "labels": {}
}
```

## Generic EV & Local Image Fields

- `vehicle.name`: non-empty display name for your electric vehicle.
- `vehicle.accentColor`: `#RRGGBB` 6-digit hex color used for subtle glow and the fallback generic EV silhouette.
- `vehicle.imagePath`: optional path (relative to `profile.json`, or absolute) to a local `.svg`, `.png`, `.jpg`, `.jpeg`, or `.webp` image of your EV. When rendering, `render_trip.py` embeds it as an inline `data:` URI so output HTML remains 100% offline and never leaks local file paths. Pass `--vehicle-image <path>` to `apply_profile.py` to copy your image locally into `<profile_dir>/vehicle.<ext>`.
- `vehicle.imageFlipX`: set `true` if your local image faces left instead of right.
- `vehicle.imageScale`: positive scale multiplier (default `1.0`) to fine-tune the local image size on the cockpit stage.
- `vehicle.chargePortSide`: `"rear"` or `"front"` (positions the charging bolt overlay).

## Other Validation Rules

- `locale.language`: BCP-47 / ISO-639 code (built-in dictionaries: `"en"`, `"cs"`; other languages work via `labels` overrides).
- `currency.position`: `"prefix"` (e.g., `$12.50`) or `"suffix"` (e.g., `12,50 €`).
- `animation.defaultAspect`: `"16x9"` or `"9x16"`.
- `animation.pacing`: `"relaxed"` (default), `"standard"`, or `"fast"`.
- `dataSources[].type`: recommended `"google_sheet"`, `"csv"`, `"dashboard_photos"`, `"charging_app"`, `"abrp"`, `"manual"`.
- `publishing.mode`: `"local"`, `"static_site"`, `"windmill"`, or `"github_pages"`.
- `publishing.navLinks[]` / `publishing.footerLinks[]`: `{ "label": "...", "url": "...", "external": false, "accent": false, "active": false }`.


## Optional Route Planner Fields (`ev-route-planner`)

The same local `profile.json` is automatically shared with `ev-route-planner`:

- `vehicle.maxChargeKw`: optional peak DC charging power in `kW` (default `150`).
- `vehicle.chargeCurve`: optional piecewise DC charging curve as `[[soc_lo, soc_hi, avg_kw], ...]`.
- `routing.defaultConsumptionKwh100`: optional default consumption in `kWh/100 km` (default `22.0`).
- `routing.defaultReserveSoc`: optional target arrival reserve buffer in `%` (default `15`).
- `routing.curatedHubsPath`: optional local path to a personal curated charging hubs JSON file (never commit personal data to `ai-skills-ev`).
