---
name: ev-route-planner
description: >-
  Universal EV route planner that computes road elevation profiles, elevation-adjusted
  energy consumption, fast CCS corridor chargers, and charge-to-reach decision cards
  (PNG + Google Maps links) for chat/Telegram or CLI. Shares the local EV profile
  configured by electric-travel-report-set-up.
---

# Universal EV Route Planner (`ev-route-planner`)

Plan any electric vehicle route with a **visual elevation + SoC projection**, fast DC CCS chargers along the corridor, exact **charge-to-reach % and charging time** per stop (using a piecewise DC taper curve), and clickable **Google Maps** links — rendered as a mobile-friendly dark cockpit PNG card.

No vehicle brand or personal data is hardcoded in this skill. It automatically resolves your local EV profile created by [`electric-travel-report-set-up`](../electric-travel-report-set-up/SKILL.md) (workspace `.agents/electric-travel-report/profile.json` or `~/.config/electric-travel-report/profile.json`), falling back to a neutral generic EV (`75 kWh`, `150 kW` DC peak, `en`).

## Prerequisites

- Python 3 + `Pillow` (`PIL`) and TrueType sans-serif fonts (e.g., `DejaVuSans` or `LiberationSans`) for PNG rendering.
- Network access to public zero-key APIs: Nominatim (geocoding), OSRM (road polyline), Open-Meteo Elevation (altitude profile), and OSM Overpass (fast CCS chargers). Works offline with `--input-json` fixtures.

## How to Run

```bash
python3 skills/ev-route-planner/scripts/ev_route_planner.py plan \
  --from "<start place>" \
  --to "<destination>" \
  --soc <current_percent> \
  [--consumption 22.0] \
  [--reserve-soc 15] \
  [--min-kw 100] \
  [--output-png output/route-card.png]
```

With GPS coordinates (e.g., from a Telegram location pin):

```bash
python3 skills/ev-route-planner/scripts/ev_route_planner.py plan \
  --from-lat <lat> --from-lon <lon> \
  --to "<destination>" \
  --soc <current_percent>
```

Offline preview using the bundled sample fixture:

```bash
python3 skills/ev-route-planner/scripts/ev_route_planner.py plan \
  --soc 42 \
  --input-json skills/ev-route-planner/examples/sample_route_fixture.json \
  --output-png /tmp/sample-route-card.png
```

### Key Flags

| Flag | Default | Description |
|---|---|---|
| `--profile` | auto-resolved | Explicit path to `profile.json` |
| `--lang` | from profile (`en`/`cs`) | UI language for the PNG card and text summary |
| `--consumption` | profile or `22.0` | Base consumption in `kWh/100 km` |
| `--reserve-soc` | profile or `15` | Target arrival reserve buffer in `%` |
| `--battery-kwh` | profile or `75` | Usable battery capacity (`kWh`) |
| `--max-charge-kw` | profile or `150` | Vehicle peak DC charging power (`kW`) |
| `--min-kw` | `100` | Minimum DC charger power when querying OSM Overpass |
| `--corridor-km` | `8` | Max off-route detour distance for candidate chargers (`km`) |
| `--curated-hubs` | profile `routing.curatedHubsPath` | Optional local JSON file with curated charging hubs |
| `--json` | off | Output structured JSON (including `image_path` and `maps_url`) |

## Agent Workflow

1. **Resolve inputs**: Extract start (place name or GPS coordinates), destination, and current `% SoC`. Adjust `--consumption` when the user mentions winter, headwind, roof box, or bike rack.
2. **Run `ev_route_planner.py plan`**: Generates the cockpit PNG card and prints a concise summary with clickable Google Maps links (`maps_url`) plus a `MEDIA:<path>` line.
3. **Deliver to user**:
   - Attach or reference the generated PNG (`MEDIA:<path>` for Telegram/Hermes gateways).
   - Keep the text concise: highlight the best next stop, required target `%` and charging minutes, any notable mountain climb, and **always include the clickable Google Maps links** for the listed stops.
   - Re-run with updated `--consumption`, `--reserve-soc`, or `--min-kw` when the user asks "what-if" follow-ups.
