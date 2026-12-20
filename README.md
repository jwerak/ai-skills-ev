# ai-skills-ev

A collection of reusable Antigravity agent skills for electric vehicle (EV) owners and road-trip storytelling.

## Included Skills

| Skill | Purpose |
| :--- | :--- |
| [`electric-travel-report-set-up`](./skills/electric-travel-report-set-up/SKILL.md) | Interactive onboarding wizard that collects your EV model, body style, paint colors, language/units/currency, charging data sources, and publishing target, then updates `electric-travel-report` (`profile.json` + the managed `PROFILE` block in `SKILL.md`). |
| [`electric-travel-report`](./skills/electric-travel-report/SKILL.md) | Generates a fully self-contained, zero-CDN offline HTML5 Canvas + Web Audio **Morphing Cockpit** road-trip animation (`16:9` & `9:16`, in-browser video export, chill lo-fi audio, unified "Since charging" vs. "Since start" telemetry, ride vs. charging time split, KPI cards, and telemetry table). |

## Installation

Symlink both skills into your global Antigravity skills directory (`~/.agents/skills/`), or copy them into a project's `.agents/skills/`:

```bash
ln -sfn ~/git/ai-skills-ev/skills/electric-travel-report-set-up ~/.agents/skills/electric-travel-report-set-up
ln -sfn ~/git/ai-skills-ev/skills/electric-travel-report ~/.agents/skills/electric-travel-report
```

## Quickstart

1. **Onboard your EV & data sources** (updates `electric-travel-report` in place):
   Ask your agent:
   > "Set up electric-travel-report for my car and charging spreadsheet"
   (or invoke `electric-travel-report-set-up` directly).

2. **Generate a trip animation**:
   Share your dashboard screenshots, charging log rows, or route notes and ask:
   > "Create an electric travel report for my trip from Munich to Lake Garda"

3. **Try the offline sample trip from the CLI** (no onboarding required):

```bash
python3 skills/electric-travel-report/scripts/render_trip.py \
  --trip skills/electric-travel-report/examples/sample_trip.json \
  --profile skills/electric-travel-report/examples/sample_profile.json \
  --output output/sample-trip.html
```

Open `output/sample-trip.html` in any modern browser (Chrome/Edge recommended for direct MP4/WebM export).

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

Requires Python 3 (stdlib only) and optionally Node.js (`node`) for the automated JS syntax and headless Canvas 2D smoke tests.

## Repo Layout

```text
ai-skills-ev/
├── .gitignore
├── README.md
├── skills/
│   ├── electric-travel-report-set-up/
│   │   ├── SKILL.md
│   │   ├── references/profile-schema.md
│   │   └── scripts/apply_profile.py
│   └── electric-travel-report/
│       ├── SKILL.md
│       ├── profile.json                  # Clean unconfigured defaults
│       ├── references/trip-schema.md
│       ├── resources/trip_template.html
│       ├── scripts/render_trip.py
│       └── examples/
│           ├── sample_profile.json
│           └── sample_trip.json
└── tests/
    └── test_skills.py
```

The default `skills/electric-travel-report/profile.json` stays unconfigured (`"configured": false`) in Git so the repository can be shared cleanly. Onboarding updates `profile.json` and the `<!-- PROFILE:START --> ... <!-- PROFILE:END -->` block in `SKILL.md`.
