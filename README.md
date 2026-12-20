# ai-skills-ev

A collection of generic, shareable Antigravity agent skills for electric vehicle (EV) owners and road-trip storytelling.

No specific car brand, body type, or personal data is baked into this repository. Personal EV profiles and local vehicle images live outside this repo (in your workspace `.agents/electric-travel-report/` or `~/.config/electric-travel-report/`).

## Included Skills

| Skill | Purpose |
| :--- | :--- |
| [`electric-travel-report-set-up`](./skills/electric-travel-report-set-up/SKILL.md) | Interactive onboarding wizard that collects your EV display name, optional local vehicle image (`.svg`/`.png`/`.jpg`/`.webp`), language/units/currency, charging data sources, and publishing target, saving them locally outside this repo. |
| [`electric-travel-report`](./skills/electric-travel-report/SKILL.md) | Generates a fully self-contained, zero-CDN offline HTML5 Canvas + Web Audio **Morphing Cockpit** road-trip animation (`16:9` & `9:16`, in-browser video export, chill lo-fi audio, unified "Since charging" vs. "Since start" telemetry, ride vs. charging time split, KPI cards, and telemetry table). |
| [`ev-route-planner`](./skills/ev-route-planner/SKILL.md) | Universal EV route planner that generates dark cockpit PNG cards with elevation + SoC projections, corridor fast CCS chargers, charge-to-reach timing, and Google Maps links (reuses the local EV profile from `electric-travel-report-set-up`). |

## Installation

Symlink both skills into your global Antigravity skills directory (`~/.agents/skills/`), or copy them into a project's `.agents/skills/`:

```bash
ln -sfn ~/git/ai-skills-ev/skills/electric-travel-report-set-up ~/.agents/skills/electric-travel-report-set-up
ln -sfn ~/git/ai-skills-ev/skills/electric-travel-report ~/.agents/skills/electric-travel-report
ln -sfn ~/git/ai-skills-ev/skills/ev-route-planner ~/.agents/skills/ev-route-planner
```

## Layered Profile Resolution

`render_trip.py` keeps this repository clean by looking up `profile.json` in priority order:

1. Explicit `--profile <path>`
2. Workspace: `<repo_root>/.agents/electric-travel-report/profile.json`
3. User-global: `$XDG_CONFIG_HOME/electric-travel-report/profile.json` (default `~/.config/electric-travel-report/profile.json`)
4. Bundled generic fallback: `skills/electric-travel-report/profile.json` (`"configured": false`)

If your profile defines `vehicle.imagePath`, `render_trip.py` embeds that local file as an inline `data:` URI so the generated HTML remains 100% offline.

## Quickstart

1. **Onboard your EV & data sources locally**:
   Ask your agent to run `electric-travel-report-set-up` and choose `workspace` or `user` storage (optionally attaching a local image of your EV).

2. **Generate a trip animation**:
   Share your dashboard screenshots, charging log rows, or route notes and ask for an electric travel report.

3. **Try the offline sample trip from the CLI**:

```bash
python3 skills/electric-travel-report/scripts/render_trip.py \
  --trip skills/electric-travel-report/examples/sample_trip.json \
  --profile skills/electric-travel-report/examples/sample_profile.json \
  --output output/sample-trip.html
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

Requires Python 3 (stdlib only) and optionally Node.js (`node`) for the automated JS syntax and headless Canvas 2D smoke tests.
