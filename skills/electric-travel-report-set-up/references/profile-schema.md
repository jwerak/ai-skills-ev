# Profile JSON Schema Reference (`profile.json`)

Used by `electric-travel-report-set-up/scripts/apply_profile.py` and read by `electric-travel-report/scripts/render_trip.py`.

## Fields

```json
{
  "configured": true,
  "ownerName": "Driver or family name",
  "updatedAt": "2026-12-20",
  "vehicle": {
    "name": "VW ID. Buzz LWB",
    "subtitle": "Pro 86 kWh",
    "bodyStyle": "van",
    "primaryColor": "#259b89",
    "twoTone": true,
    "roofColor": "#f8fafc",
    "wheelStyle": "aero-5",
    "chargePortSide": "rear",
    "batteryKwh": 86,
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

## Validation Rules

- `vehicle.name`: non-empty string.
- `vehicle.bodyStyle`: one of `"van"`, `"suv"`, `"sedan"`, `"hatchback"`.
- `vehicle.primaryColor` / `vehicle.roofColor`: `#RRGGBB` 6-digit hex color.
- `vehicle.chargePortSide`: `"rear"` or `"front"`.
- `locale.language`: BCP-47 / ISO-639 code (built-in dictionaries: `"en"`, `"cs"`; other languages work by supplying overrides in `labels`).
- `currency.position`: `"prefix"` (e.g., `$12.50`) or `"suffix"` (e.g., `12,50 €`).
- `animation.defaultAspect`: `"16x9"` or `"9x16"`.
- `animation.pacing`: `"relaxed"` (default, ~`82 s` for 6 stops), `"standard"` (~`61 s`), or `"fast"` (~`44 s`).
- `dataSources[].type`: recommended values `"google_sheet"`, `"csv"`, `"dashboard_photos"`, `"charging_app"`, `"abrp"`, `"manual"`.
- `publishing.mode`: `"local"`, `"static_site"`, `"windmill"`, or `"github_pages"`.
- `publishing.navLinks[]` / `publishing.footerLinks[]`: `{ "label": "...", "url": "...", "external": false, "accent": false, "active": false }`.
