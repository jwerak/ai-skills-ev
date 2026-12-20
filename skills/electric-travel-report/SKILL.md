---
name: electric-travel-report
description: >-
  Generate a self-contained, offline HTML5 Canvas + Web Audio Morphing Cockpit
  road-trip animation (16:9 and 9:16 with video export, chill lo-fi music,
  unified leg vs. cumulative EV telemetry, ride vs. charging time split, and
  KPI table). Use when a user asks to create, render, visualize, or export an
  electric vehicle road-trip report or charging animation from dashboard
  screenshots, charging spreadsheets, CSVs, or route notes.
---

# Electric Travel Report

Generate a polished, zero-CDN offline HTML electric vehicle road-trip animation
using [scripts/render_trip.py](./scripts/render_trip.py) and
[resources/trip_template.html](./resources/trip_template.html). This skill is
completely generic (no vehicle model, brand, or personal data is bundled).

<!-- PROFILE:START -->
## Configured Profile

- **Status**: Using layered local lookup. Run `scripts/render_trip.py --resolve-profile` to inspect the active profile (workspace `.agents/electric-travel-report/profile.json` → `~/.config/electric-travel-report/profile.json` → bundled default). Run `electric-travel-report-set-up` to onboard your EV, local vehicle picture, units, data sources, and output destination.
<!-- PROFILE:END -->

## Workflow

1. **Resolve the active profile**:
   ```bash
   python3 skills/electric-travel-report/scripts/render_trip.py --resolve-profile
   ```
   Read the returned `profile_path` (and sibling `PROFILE.md` if present). Lookup order:
   1. Explicit `--profile <path>`
   2. Workspace: `<repo_root>/.agents/electric-travel-report/profile.json`
   3. User-global: `~/.config/electric-travel-report/profile.json`
   4. Bundled generic fallback: [profile.json](./profile.json)

   If `"configured"` is `false`, recommend running `electric-travel-report-set-up` (which saves your profile and local vehicle picture outside this skill repo) or confirm one-off details before continuing.
2. **Collect trip data** from the configured data sources (or chat attachments):
   - Dashboard screenshots (start navigation/ETA, each charging stop, finish)
   - Charging logs / spreadsheets / CSVs / invoices (kWh, duration, cost, operator, roaming notes)
   - Route notes (origin, destination, approximate timestamps if a photo was taken late)
3. **Unify telemetry** across every checkpoint using the formulas in [references/trip-schema.md](./references/trip-schema.md):
   - Ensure every stop has both **leg** (*Since charging*) and **cumulative** (*Since start*) values for distance, driving time, average speed, and consumption.
   - Flag estimated/pending values clearly using `estBadge`, `chargeMinEst`, and `sourceCls` (`badge-photo`, `badge-calc`, `badge-est`, `badge-ok`).
   - Verify time balance: `elapsedMin = arrival - start`, `totalChargeMin = sum(chargeMin)`, `pureDriveMin = elapsedMin - totalChargeMin` (note any difference versus on-board computer time).
4. **Build `trip.json`** following [references/trip-schema.md](./references/trip-schema.md) (see [examples/sample_trip.json](./examples/sample_trip.json) for a generic example):
   - Include WGS84 `lat`/`lon` for every stop; add optional `elevationProfile`, `elevationPeaks`, and lightweight `map` overlays (`borders`, `waterPolygons`, `regionLabels`) where helpful.
   - Keep numbers in the profile's active `units` (`km` or `mi`, `°C` or `°F`).
5. **Render the offline HTML**:
   ```bash
   python3 skills/electric-travel-report/scripts/render_trip.py \
     --trip /path/to/trip.json \
     --output /path/to/output.html
   ```
   Any local `vehicle.imagePath` configured in your profile is automatically embedded as an inline `data:` URI so the generated HTML remains 100% offline. Use `--profile <path>` to override or `--validate-only` to check JSON first.
6. **Verify & deliver**:
   - Confirm `render_trip.py` exits `0` and prints `"status": "ok"`.
   - Optionally extract the inline `<script>` and run `node --check` to confirm zero syntax issues.
   - Publish or copy the HTML to the destination configured in `profile.json` (`publishing.mode`), and share the file path or live URL with the user.
