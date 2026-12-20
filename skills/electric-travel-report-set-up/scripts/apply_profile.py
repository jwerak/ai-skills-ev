#!/usr/bin/env python3
"""Apply an onboarded EV profile to the electric-travel-report skill.

Validates the input profile JSON, writes <target_skill_dir>/profile.json
atomically, updates the managed <!-- PROFILE:START --> ... <!-- PROFILE:END -->
section of <target_skill_dir>/SKILL.md, and validates the result against the
sibling render_trip.py script.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
VALID_BODY_STYLES = {"van", "suv", "sedan", "hatchback"}
VALID_PACING = {"relaxed", "standard", "fast"}
VALID_ASPECTS = {"16x9", "9x16"}
VALID_PORT_SIDES = {"rear", "front"}
VALID_CURRENCY_POS = {"prefix", "suffix"}
VALID_PUB_MODES = {"local", "static_site", "windmill", "github_pages"}

MARKER_START = "<!-- PROFILE:START -->"
MARKER_END = "<!-- PROFILE:END -->"

DEFAULT_TARGET_SKILL_DIR = Path(__file__).resolve().parents[2] / "electric-travel-report"


def validate_profile(profile: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    if not isinstance(profile, dict):
        return ["profile root must be a JSON object"]

    vehicle = profile.get("vehicle")
    if not isinstance(vehicle, dict):
        errors.append("vehicle object is required")
    else:
        if not str(vehicle.get("name") or "").strip():
            errors.append("vehicle.name is required and must be non-empty")
        body = str(vehicle.get("bodyStyle") or "").lower()
        if body not in VALID_BODY_STYLES:
            errors.append(f"vehicle.bodyStyle must be one of {sorted(VALID_BODY_STYLES)}, got {body!r}")
        for key in ("primaryColor", "roofColor"):
            val = vehicle.get(key)
            if key == "primaryColor" and not val:
                errors.append("vehicle.primaryColor is required (#RRGGBB)")
            elif val is not None and val != "" and not HEX_COLOR_RE.match(str(val)):
                errors.append(f"vehicle.{key} must be a #RRGGBB hex color, got {val!r}")
        port = str(vehicle.get("chargePortSide") or "rear").lower()
        if port not in VALID_PORT_SIDES:
            errors.append(f"vehicle.chargePortSide must be 'rear' or 'front', got {port!r}")

    locale = profile.get("locale")
    if not isinstance(locale, dict) or not str(locale.get("language") or "").strip():
        errors.append("locale.language is required")

    currency = profile.get("currency")
    if not isinstance(currency, dict) or not str(currency.get("symbol") or "").strip():
        errors.append("currency.symbol is required")
    else:
        pos = str(currency.get("position") or "suffix")
        if pos not in VALID_CURRENCY_POS:
            errors.append(f"currency.position must be 'prefix' or 'suffix', got {pos!r}")

    units = profile.get("units")
    if not isinstance(units, dict) or not str(units.get("distance") or "").strip():
        errors.append("units.distance is required")

    anim = profile.get("animation") or {}
    pacing = str(anim.get("pacing") or "relaxed")
    if pacing not in VALID_PACING:
        errors.append(f"animation.pacing must be one of {sorted(VALID_PACING)}, got {pacing!r}")
    aspect = str(anim.get("defaultAspect") or "16x9")
    if aspect not in VALID_ASPECTS:
        errors.append(f"animation.defaultAspect must be one of {sorted(VALID_ASPECTS)}, got {aspect!r}")

    pub = profile.get("publishing") or {}
    mode = str(pub.get("mode") or "local")
    if mode not in VALID_PUB_MODES:
        errors.append(f"publishing.mode must be one of {sorted(VALID_PUB_MODES)}, got {mode!r}")

    ds = profile.get("dataSources")
    if ds is not None and not isinstance(ds, list):
        errors.append("dataSources must be a list")

    return errors


def normalize_profile(profile: dict[str, Any], preserve_timestamp: bool = False) -> dict[str, Any]:
    out = copy.deepcopy(profile)
    out["configured"] = True
    if not preserve_timestamp or not out.get("updatedAt"):
        out["updatedAt"] = dt.datetime.now(dt.timezone.utc).date().isoformat()
    out.setdefault("ownerName", "")
    out.setdefault("dataSources", [])
    out.setdefault("labels", {})
    out.setdefault("animation", {})
    out["animation"].setdefault("defaultAspect", "16x9")
    out["animation"].setdefault("pacing", "relaxed")
    out["animation"].setdefault("musicEnabled", True)
    out.setdefault("publishing", {})
    out["publishing"].setdefault("mode", "local")
    out["publishing"].setdefault("outputDir", "./output")
    out["publishing"].setdefault("navLinks", [])
    out["publishing"].setdefault("footerLinks", [])
    return out


def render_profile_markdown(profile: dict[str, Any]) -> str:
    vehicle = profile["vehicle"]
    locale = profile["locale"]
    currency = profile["currency"]
    units = profile["units"]
    anim = profile["animation"]
    pub = profile["publishing"]
    sources = profile.get("dataSources") or []

    color_desc = f"`{vehicle['primaryColor']}`"
    if vehicle.get("twoTone"):
        color_desc = f"two-tone (`{vehicle['primaryColor']}` lower / `{vehicle.get('roofColor', '#f8fafc')}` roof)"
    battery = f", {vehicle['batteryKwh']} kWh" if vehicle.get("batteryKwh") else ""
    subtitle = f" ({vehicle['subtitle']})" if vehicle.get("subtitle") else ""

    lines = [
        MARKER_START,
        "## Configured Profile",
        "",
        f"- **Status**: Configured ({profile.get('updatedAt', 'active')})"
        + (f" for **{profile['ownerName']}**" if profile.get("ownerName") else ""),
        f"- **Vehicle**: **{vehicle['name']}**{subtitle} — body `{vehicle['bodyStyle']}`, paint {color_desc}, port `{vehicle.get('chargePortSide', 'rear')}`{battery}",
        f"- **Locale & Units**: `{locale['language']}`, `{units.get('distance', 'km')}` / `{units.get('speed', 'km/h')}` / `{units.get('consumption', 'kWh/100 km')}` / `{units.get('temp', '°C')}`",
        f"- **Currency**: `{currency.get('code', '')}` (`{currency['symbol']}`, `{currency.get('position', 'suffix')}`)"
        + (
            f", home rate `{currency['homeRatePerKwh']} {currency['symbol']}/kWh`"
            if currency.get("homeRatePerKwh") is not None
            else ""
        ),
        f"- **Animation Defaults**: `{anim.get('defaultAspect', '16x9')}`, pacing `{anim.get('pacing', 'relaxed')}`, chill music `{'on' if anim.get('musicEnabled', True) else 'off'}`",
        f"- **Publishing**: mode `{pub.get('mode', 'local')}`, output `{pub.get('outputDir', './output')}`"
        + (f", base URL `{pub['baseUrl']}`" if pub.get("baseUrl") else ""),
    ]

    if sources:
        lines.append("- **Data Sources**:")
        for src in sources:
            src_type = src.get("type", "manual")
            src_name = src.get("name", src_type)
            details: list[str] = []
            if src.get("location"):
                details.append(f"`{src['location']}`")
            if src.get("tab"):
                details.append(f"tab `{src['tab']}`")
            if isinstance(src.get("columns"), dict) and src["columns"]:
                cols = ", ".join(f"{k}={v}" for k, v in src["columns"].items())
                details.append(f"columns: {cols}")
            if src.get("notes"):
                details.append(str(src["notes"]))
            suffix = f" — {'; '.join(details)}" if details else ""
            lines.append(f"  - `{src_type}` **{src_name}**{suffix}")
    else:
        lines.append("- **Data Sources**: Manual / chat uploads")

    lines.append(MARKER_END)
    return "\n".join(lines)


def update_skill_md(skill_md_path: Path, profile_block: str) -> str:
    content = skill_md_path.read_text(encoding="utf-8")
    start_idx = content.find(MARKER_START)
    end_idx = content.find(MARKER_END)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(
            f"{skill_md_path} is missing valid {MARKER_START} ... {MARKER_END} markers"
        )
    end_idx += len(MARKER_END)
    return content[:start_idx] + profile_block + content[end_idx:]


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and apply a profile to electric-travel-report.")
    parser.add_argument("--input", required=True, type=Path, help="Path to new profile JSON")
    parser.add_argument(
        "--target-skill-dir",
        type=Path,
        default=DEFAULT_TARGET_SKILL_DIR,
        help="Path to electric-travel-report skill directory",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files")
    parser.add_argument("--preserve-timestamp", action="store_true", help="Keep existing updatedAt if present")
    args = parser.parse_args(argv)

    raw_profile = json.loads(args.input.read_text(encoding="utf-8"))
    errors = validate_profile(raw_profile)
    if errors:
        print(json.dumps({"status": "error", "errors": errors}, indent=2), file=sys.stderr)
        return 1

    profile = normalize_profile(raw_profile, preserve_timestamp=args.preserve_timestamp)
    profile_json_path = args.target_skill_dir / "profile.json"
    skill_md_path = args.target_skill_dir / "SKILL.md"
    profile_md = render_profile_markdown(profile)
    updated_skill_md = update_skill_md(skill_md_path, profile_md)

    if args.dry_run:
        print(json.dumps({
            "status": "dry-run",
            "target_profile": str(profile_json_path),
            "target_skill_md": str(skill_md_path),
            "preview_markdown": profile_md,
        }, indent=2))
        return 0

    atomic_write(profile_json_path, json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
    atomic_write(skill_md_path, updated_skill_md)

    # Validate newly written profile against render_trip.py + sample_trip.json if present
    render_script = args.target_skill_dir / "scripts" / "render_trip.py"
    sample_trip = args.target_skill_dir / "examples" / "sample_trip.json"
    validation_status = "skipped"
    if render_script.exists() and sample_trip.exists():
        proc = subprocess.run(
            [
                sys.executable,
                str(render_script),
                "--trip",
                str(sample_trip),
                "--profile",
                str(profile_json_path),
                "--validate-only",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print(json.dumps({
                "status": "error",
                "message": "render_trip.py validation failed after applying profile",
                "stderr": proc.stderr,
            }, indent=2), file=sys.stderr)
            return 1
        validation_status = "valid"

    print(json.dumps({
        "status": "ok",
        "updated_profile": str(profile_json_path),
        "updated_skill_md": str(skill_md_path),
        "render_validation": validation_status,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
