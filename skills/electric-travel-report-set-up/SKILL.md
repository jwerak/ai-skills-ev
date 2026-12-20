---
name: electric-travel-report-set-up
description: >-
  Interactive onboarding wizard to configure the electric-travel-report skill
  locally for a specific driver, electric vehicle (display name, accent color,
  optional local vehicle image), language/units/currency, charging data sources
  (Google Sheets, CSV, apps, dashboard photos), and publishing destination. Use
  when setting up electric-travel-report for a new person, EV, or dataset.
---

# Electric Travel Report — Setup Wizard

Onboard a new user, electric vehicle, charging dataset, or publishing target
while keeping the shared `electric-travel-report` skill repo clean and generic.
Personal configuration and any local vehicle picture are stored **outside** the
skill repo (in your workspace or `~/.config/`).

See [references/profile-schema.md](./references/profile-schema.md) for all
supported fields and validation rules.

## Workflow

1. **Check existing configuration**:
   Run `python3 ../electric-travel-report/scripts/render_trip.py --resolve-profile`
   to see whether a workspace or user-global profile already exists, and ask
   **where** to save this profile:
   - **`workspace` (recommended for repo-scoped setups):** `<repo_root>/.agents/electric-travel-report/`
   - **`user` (machine-wide outside any repo):** `~/.config/electric-travel-report/`
   - **`skill` (only for private forks):** inside the skill folder itself
2. **Collect electric vehicle details** (keep everything generic — no assumptions about EV type):
   - Display name, optional trim/range subtitle, battery capacity (`kWh`), and optional peak DC charging power (`maxChargeKw`) + route-planner defaults (`routing.defaultConsumptionKwh100`, `routing.defaultReserveSoc`, `routing.curatedHubsPath`) shared with `ev-route-planner`.
   - Accent color (`#RRGGBB`, used for subtle glow and the neutral fallback EV silhouette).
   - Charge port side (`"rear"` or `"front"`) for the charging indicator overlay.
   - **Local vehicle picture** (optional): ask if the user has a local `.svg`, `.png`, `.jpg`, `.jpeg`, or `.webp` side-profile image of their EV. If they upload a photo or describe it, you may create a clean local `vehicle.svg` right inside their profile directory and pass it via `--vehicle-image`. Keep the image strictly local — never commit personal vehicle pictures into `ai-skills-ev`.
   - Optional `imageFlipX` (`true` if facing left), `imageScale` (default `1.0`), and `cabinStatusText`.
3. **Collect locale, units, currency & home tariff**:
   - Report language (`"en"`, `"cs"`, or another language + custom `labels` overrides).
   - Number separators (`decimalSep`, `thousandsSep`).
   - Units (`km` / `km/h` / `kWh/100 km` / `m` / `°C`, or imperial `mi` / `mph` / `kWh/100 mi` / `ft` / `°F`).
   - Currency (`code`, `symbol`, `position`: `"prefix"` or `"suffix"`, `decimals`) and optional home charging rate (`homeRatePerKwh`, `homeStartKwhDefault`).
4. **Collect charging & telemetry data sources**:
   - Ask where charging sessions and trip metrics live (`google_sheet`, `csv`, `dashboard_photos`, `charging_app`, `abrp`, `manual`).
   - If the user shares a spreadsheet, CSV, or screenshot, inspect its headers to record exact `tab`, `columns` mapping, roaming/billing quirks (e.g., pending invoices), and dashboard trip-counter conventions (*Since start* vs. *Since charging*).
5. **Collect animation & publishing preferences**:
   - Default aspect ratio (`"16x9"` or `"9x16"`), pacing (`"relaxed"`, `"standard"`, or `"fast"`), and chill background music (`true`/`false`).
   - Publishing mode (`"local"`, `"static_site"`, `"windmill"`, or `"github_pages"`), `outputDir`, optional `siteTitle`, `baseUrl`, `navLinks`, and `footerLinks`.
6. **Apply the profile locally**: Write the JSON to a temporary file and run:
   ```bash
   python3 skills/electric-travel-report-set-up/scripts/apply_profile.py \
     --input /tmp/new_ev_profile.json \
     --scope workspace \
     --workspace /path/to/your/repo \
     --vehicle-image /path/to/local/vehicle.svg
   ```
   (Use `--scope user` to store in `~/.config/electric-travel-report/`, or omit `--vehicle-image` to use the built-in neutral EV silhouette. Add `--dry-run` first to preview.)
   This validates the JSON, copies any local vehicle image alongside `profile.json`, writes `PROFILE.md` (without touching `ai-skills-ev`), and validates via `render_trip.py --validate-only`.
7. **Offer a quick visual preview**: Generate a preview from `examples/sample_trip.json` (which automatically resolves the newly saved profile and embeds the local image if set):
   ```bash
   python3 skills/electric-travel-report/scripts/render_trip.py \
     --trip skills/electric-travel-report/examples/sample_trip.json \
     --cwd /path/to/your/repo \
     --output /tmp/ev-setup-preview.html
   ```
   Remove `/tmp/new_ev_profile.json` after applying.
