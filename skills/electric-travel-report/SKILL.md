---
name: electric-travel-report
description: >-
  Generate a self-contained, offline HTML5 Canvas + Web Audio Morphing Cockpit
  road-trip animation (16:9 and 9:16 with video export, chill lo-fi music,
  unified leg vs. cumulative EV telemetry, ride vs. charging time split, and
  KPI table). Use when a user asks to create, render, visualize, or export an
  EV road-trip report or charging animation from dashboard screenshots,
  charging spreadsheets, CSVs, or route notes.
---

# Electric Travel Report

Generate a polished, zero-CDN offline HTML road-trip animation using the
parameterized renderer at [scripts/render_trip.py](./scripts/render_trip.py) and
[resources/trip_template.html](./resources/trip_template.html).

<!-- PROFILE:START -->
## Configured Profile

- **Status**: Not configured yet (using generic defaults). Run `electric-travel-report-set-up` to onboard your car, units, data sources, and output destination.
<!-- PROFILE:END -->

## Workflow

1. **Check the profile**: Read [profile.json](./profile.json). If `"configured"` is `false`, either recommend running `electric-travel-report-set-up` first or confirm quick one-off details (vehicle name/colors, language, currency, units, output path) before continuing.
2. **Collect trip data** from the user's configured data sources (or attachments provided in chat):
   - Dashboard screenshots (start navigation/ETA, each charging stop, finish)
   - Charging logs / spreadsheets / CSVs / invoices (kWh, duration, cost, operator, roaming notes)
   - Route notes (origin, destination, approximate timestamps if a photo was taken late)
3. **Unify telemetry** across every checkpoint using the formulas in [references/trip-schema.md](./references/trip-schema.md):
   - Ensure every stop has both **leg** (*Since charging*) and **cumulative** (*Since start*) values for distance, driving time, average speed, and consumption.
   - Flag estimated/pending values clearly using `estBadge`, `chargeMinEst`, and `sourceCls` (`badge-photo`, `badge-calc`, `badge-est`, `badge-ok`).
   - Verify time balance: `elapsedMin = arrival - start`, `totalChargeMin = sum(chargeMin)`, `pureDriveMin = elapsedMin - totalChargeMin` (note any difference versus on-board computer time).
4. **Build `trip.json`** following [references/trip-schema.md](./references/trip-schema.md) (see [examples/sample_trip.json](./examples/sample_trip.json) for a complete example):
   - Include WGS84 `lat`/`lon` for every stop; add optional `elevationProfile`, `elevationPeaks`, and lightweight `map` overlays (`borders`, `waterPolygons`, `regionLabels`) where helpful.
   - Keep numbers in the profile's active `units` (`km` or `mi`, `°C` or `°F`).
5. **Render the offline HTML**:
   ```bash
   python3 skills/electric-travel-report/scripts/render_trip.py \
     --trip /path/to/trip.json \
     --output /path/to/output.html
   ```
   Use `--profile /path/to/custom_profile.json` for a one-off car, or `--validate-only` to check the JSON before rendering.
6. **Verify & deliver**:
   - Confirm `render_trip.py` exits `0` and prints `"status": "ok"`.
   - Optionally extract the inline `<script>` and run `node --check` to confirm zero syntax issues.
   - Publish or copy the HTML to the destination configured in `profile.json` (`publishing.mode`), and share the file path or live URL with the user.
