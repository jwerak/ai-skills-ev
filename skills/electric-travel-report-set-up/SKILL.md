---
name: electric-travel-report-set-up
description: >-
  Interactive onboarding wizard to configure the electric-travel-report skill
  for a specific driver, electric vehicle (model, body style, paint colors),
  language/units/currency, charging data sources (Google Sheets, CSV, apps,
  dashboard photos), and publishing destination. Use when setting up
  electric-travel-report for a new person, car, or dataset.
---

# Electric Travel Report — Setup Wizard

Onboard a new user, EV, charging dataset, or publishing target by gathering a
clean profile and applying it to the sibling `electric-travel-report` skill via
[scripts/apply_profile.py](./scripts/apply_profile.py).

See [references/profile-schema.md](./references/profile-schema.md) for all
supported fields and validation rules.

## Workflow

1. **Inspect current state**: Read `../electric-travel-report/profile.json` to see whether this is a first-time setup (`"configured": false`) or an update to an existing profile.
2. **Collect vehicle details** (ask concisely or inspect an uploaded car photo):
   - Model / display name (e.g., `"Skoda Enyaq 85"`, `"Tesla Model Y"`, `"VW ID. Buzz LWB"`), optional trim subtitle & battery capacity (`kWh`).
   - Body style: `"van"`, `"suv"`, `"sedan"`, or `"hatchback"`.
   - Paint color(s): exact `#RRGGBB` hex (`primaryColor`), optional `twoTone: true` + `roofColor`. If the user uploads a photo of their car, sample/estimate the real-world hex shades and match the closest silhouette and charge-port side (`"rear"` or `"front"`).
   - Optional cabin status line shown in the cockpit header (e.g., `"21.0 °C AUTO • ECO"`).
3. **Collect locale, units, currency & home tariff**:
   - Report language (`"en"`, `"cs"`, or another language + custom `labels` overrides).
   - Number separators (`decimalSep`, `thousandsSep`).
   - Units (`km` / `km/h` / `kWh/100 km` / `m` / `°C`, or imperial `mi` / `mph` / `kWh/100 mi` / `ft` / `°F`).
   - Currency (`code`, `symbol`, `position`: `"prefix"` or `"suffix"`, `decimals`) and optional home charging rate (`homeRatePerKwh`, `homeStartKwhDefault`).
4. **Collect charging & telemetry data sources**:
   - Ask where charging sessions and trip metrics live (`google_sheet`, `csv`, `dashboard_photos`, `charging_app`, `abrp`, `manual`).
   - If the user shares a spreadsheet, CSV, or screenshot, inspect its headers to record exact `tab`, `columns` mapping, roaming/billing quirks (e.g., delayed invoices), and dashboard trip-counter habits (*Since start* vs. *Since charging*).
5. **Collect animation & publishing preferences**:
   - Default aspect ratio (`"16x9"` or `"9x16"`), pacing (`"relaxed"`, `"standard"`, or `"fast"`), and chill background music (`true`/`false`).
   - Publishing mode (`"local"`, `"static_site"`, `"windmill"`, or `"github_pages"`), `outputDir`, optional `siteTitle`, `baseUrl`, `navLinks`, and `footerLinks`.
6. **Apply the profile**: Write the completed JSON to a temporary file (never edit `SKILL.md` manually) and run:
   ```bash
   python3 skills/electric-travel-report-set-up/scripts/apply_profile.py \
     --input /tmp/new_ev_profile.json
   ```
   This validates the JSON, atomically updates `../electric-travel-report/profile.json`, updates the `<!-- PROFILE:START --> ... <!-- PROFILE:END -->` block in `../electric-travel-report/SKILL.md`, and runs `render_trip.py --validate-only` against `examples/sample_trip.json`.
   (Use `--dry-run` first if the user wants to review the Markdown summary before writing.)
7. **Offer a quick visual preview**: Generate a preview from `examples/sample_trip.json` using the newly saved profile so the user can immediately verify their car silhouette, colors, language, and currency before creating their first real trip report:
   ```bash
   python3 skills/electric-travel-report/scripts/render_trip.py \
     --trip skills/electric-travel-report/examples/sample_trip.json \
     --output /tmp/ev-setup-preview.html
   ```
   Remove `/tmp/new_ev_profile.json` after applying.
