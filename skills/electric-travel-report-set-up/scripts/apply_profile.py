#!/usr/bin/env python3
"""Validate and apply a generic EV profile locally without polluting the skill repo.

Supports three storage scopes:
- workspace (default): <workspace_root>/.agents/electric-travel-report/{profile.json,PROFILE.md}
- user:                $XDG_CONFIG_HOME/electric-travel-report/{profile.json,PROFILE.md}
- skill:               <target_skill_dir>/{profile.json,SKILL.md} (private forks only)

If --vehicle-image is provided, copies the local image next to profile.json as
vehicle.<ext> and records the relative filename in profile.json so personal
images never enter the generic skill repository.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
VALID_PACING = {"relaxed", "standard", "fast"}
VALID_ASPECTS = {"16x9", "9x16"}
VALID_PORT_SIDES = {"rear", "front"}
VALID_CURRENCY_POS = {"prefix", "suffix"}
VALID_PUB_MODES = {"local", "static_site", "windmill", "github_pages"}
VALID_SCOPES = ("workspace", "user", "skill")
VALID_IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}

MARKER_START = "<!-- PROFILE:START -->"
MARKER_END = "<!-- PROFILE:END -->"
PROFILE_SUBDIR = "electric-travel-report"

DEFAULT_TARGET_SKILL_DIR = Path(__file__).resolve().parents[2] / "electric-travel-report"


def find_workspace_root(start: Path) -> Path:
    resolved = start.expanduser().resolve()
    current = resolved
    while True:
        if (current / ".git").exists():
            return current
        parent = current.parent
        if parent == current:
            return resolved
        current = parent


def resolve_target_dir(scope: str, workspace: Path | None, target_skill_dir: Path) -> Path:
    if scope == "workspace":
        ws_root = find_workspace_root(workspace or Path.cwd())
        return ws_root / ".agents" / PROFILE_SUBDIR
    if scope == "user":
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".config")
        return base / PROFILE_SUBDIR
    return target_skill_dir.expanduser().resolve()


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
        accent = vehicle.get("accentColor")
        if accent is not None and accent != "" and not HEX_COLOR_RE.match(str(accent)):
            errors.append(f"vehicle.accentColor must be a #RRGGBB hex color, got {accent!r}")
        port = str(vehicle.get("chargePortSide") or "rear").lower()
        if port not in VALID_PORT_SIDES:
            errors.append(f"vehicle.chargePortSide must be 'rear' or 'front', got {port!r}")
        img_scale = vehicle.get("imageScale")
        if img_scale is not None:
            try:
                if float(img_scale) <= 0:
                    errors.append(f"vehicle.imageScale must be > 0, got {img_scale!r}")
            except (TypeError, ValueError):
                errors.append(f"vehicle.imageScale must be numeric, got {img_scale!r}")
        max_kw = vehicle.get("maxChargeKw")
        if max_kw is not None:
            try:
                if float(max_kw) <= 0:
                    errors.append(f"vehicle.maxChargeKw must be > 0, got {max_kw!r}")
            except (TypeError, ValueError):
                errors.append(f"vehicle.maxChargeKw must be numeric, got {max_kw!r}")

    routing = profile.get("routing")
    if routing is not None:
        if not isinstance(routing, dict):
            errors.append("routing must be a JSON object when provided")
        else:
            dc = routing.get("defaultConsumptionKwh100")
            if dc is not None:
                try:
                    if float(dc) <= 0:
                        errors.append(f"routing.defaultConsumptionKwh100 must be > 0, got {dc!r}")
                except (TypeError, ValueError):
                    errors.append(f"routing.defaultConsumptionKwh100 must be numeric, got {dc!r}")
            rs = routing.get("defaultReserveSoc")
            if rs is not None:
                try:
                    if not (0.0 <= float(rs) < 50.0):
                        errors.append(f"routing.defaultReserveSoc must be in [0, 50), got {rs!r}")
                except (TypeError, ValueError):
                    errors.append(f"routing.defaultReserveSoc must be numeric, got {rs!r}")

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
    out["vehicle"].setdefault("subtitle", "")
    out["vehicle"].setdefault("accentColor", "#38bdf8")
    out["vehicle"].setdefault("imagePath", "")
    out["vehicle"].setdefault("imageFlipX", False)
    out["vehicle"].setdefault("imageScale", 1.0)
    out["vehicle"].setdefault("chargePortSide", "rear")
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


def render_profile_markdown(profile: dict[str, Any], include_markers: bool = False) -> str:
    vehicle = profile["vehicle"]
    locale = profile["locale"]
    currency = profile["currency"]
    units = profile["units"]
    anim = profile["animation"]
    pub = profile["publishing"]
    sources = profile.get("dataSources") or []

    battery = f", {vehicle['batteryKwh']} kWh" if vehicle.get("batteryKwh") else ""
    subtitle = f" ({vehicle['subtitle']})" if vehicle.get("subtitle") else ""
    image_desc = f"`{vehicle['imagePath']}`" if vehicle.get("imagePath") else "generic EV silhouette"

    lines: list[str] = []
    if include_markers:
        lines.append(MARKER_START)
    lines.extend([
        "## Configured Profile",
        "",
        f"- **Status**: Configured ({profile.get('updatedAt', 'active')})"
        + (f" for **{profile['ownerName']}**" if profile.get("ownerName") else ""),
        f"- **Vehicle**: **{vehicle['name']}**{subtitle} — accent `{vehicle.get('accentColor', '#38bdf8')}`, image {image_desc}, port `{vehicle.get('chargePortSide', 'rear')}`{battery}",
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
    ])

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

    if include_markers:
        lines.append(MARKER_END)
    return "\n".join(lines) + "\n"


def update_skill_md(skill_md_path: Path, profile_block: str) -> str:
    content = skill_md_path.read_text(encoding="utf-8")
    start_idx = content.find(MARKER_START)
    end_idx = content.find(MARKER_END)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(
            f"{skill_md_path} is missing valid {MARKER_START} ... {MARKER_END} markers"
        )
    end_idx += len(MARKER_END)
    return content[:start_idx] + profile_block.rstrip("\n") + content[end_idx:]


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
    parser = argparse.ArgumentParser(description="Validate and save a local EV profile.")
    parser.add_argument("--input", required=True, type=Path, help="Path to new profile JSON")
    parser.add_argument(
        "--scope",
        choices=VALID_SCOPES,
        default="workspace",
        help="Where to save profile.json (default: workspace)",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Workspace directory for --scope workspace (defaults to cwd git root)",
    )
    parser.add_argument(
        "--vehicle-image",
        type=Path,
        default=None,
        help="Optional local EV image (.svg/.png/.jpg/.jpeg/.webp) to copy next to profile.json",
    )
    parser.add_argument(
        "--target-skill-dir",
        type=Path,
        default=DEFAULT_TARGET_SKILL_DIR,
        help="Path to electric-travel-report skill directory (used for --scope skill and validation)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files")
    parser.add_argument("--preserve-timestamp", action="store_true", help="Keep existing updatedAt if present")
    args = parser.parse_args(argv)

    raw_profile = json.loads(args.input.read_text(encoding="utf-8"))
    errors = validate_profile(raw_profile)
    if errors:
        print(json.dumps({"status": "error", "errors": errors}, indent=2), file=sys.stderr)
        return 1

    target_dir = resolve_target_dir(args.scope, args.workspace, args.target_skill_dir)
    profile = normalize_profile(raw_profile, preserve_timestamp=args.preserve_timestamp)

    image_src: Path | None = None
    image_dest: Path | None = None
    if args.vehicle_image is not None:
        image_src = args.vehicle_image.expanduser().resolve()
        if not image_src.is_file():
            print(json.dumps({"status": "error", "errors": [f"vehicle image not found: {image_src}"]}, indent=2), file=sys.stderr)
            return 1
        ext = image_src.suffix.lower()
        if ext not in VALID_IMAGE_EXTS:
            print(json.dumps({"status": "error", "errors": [f"unsupported image extension {ext!r}; expected {sorted(VALID_IMAGE_EXTS)}"]}, indent=2), file=sys.stderr)
            return 1
        image_dest = target_dir / f"vehicle{ext}"
        profile["vehicle"]["imagePath"] = image_dest.name

    profile_json_path = target_dir / "profile.json"
    summary_md_path = (target_dir / "SKILL.md") if args.scope == "skill" else (target_dir / "PROFILE.md")
    profile_md = render_profile_markdown(profile, include_markers=(args.scope == "skill"))
    updated_summary_text = (
        update_skill_md(summary_md_path, profile_md)
        if args.scope == "skill"
        else profile_md
    )

    if args.dry_run:
        print(json.dumps({
            "status": "dry-run",
            "scope": args.scope,
            "target_profile": str(profile_json_path),
            "target_summary_md": str(summary_md_path),
            "vehicle_image_dest": str(image_dest) if image_dest else None,
            "preview_markdown": profile_md,
        }, indent=2))
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    if image_src is not None and image_dest is not None:
        if image_src.resolve() != image_dest.resolve():
            shutil.copy2(image_src, image_dest)

    atomic_write(profile_json_path, json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
    atomic_write(summary_md_path, updated_summary_text)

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
        "scope": args.scope,
        "updated_profile": str(profile_json_path),
        "updated_summary_md": str(summary_md_path),
        "vehicle_image": str(image_dest) if image_dest else None,
        "render_validation": validation_status,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
