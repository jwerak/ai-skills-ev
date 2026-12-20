#!/usr/bin/env python3
"""Render a self-contained offline EV road-trip animation HTML file.

Pure Python standard library implementation. Merges a user profile.json with
a trip.json dataset, validates geometry and telemetry consistency, derives
summary statistics (ride vs. charging time split, costs, temperatures), and
injects the payload safely into resources/trip_template.html.
"""

from __future__ import annotations

import argparse
import copy
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
VALID_BODY_STYLES = {"van", "suv", "sedan", "hatchback"}
VALID_PACING = {
    "relaxed": (6.0, 4.8, 5.8, 4.4, 8.0),
    "standard": (4.5, 3.4, 4.4, 3.2, 6.0),
    "fast": (3.2, 2.4, 3.2, 2.4, 4.5),
}

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE_PATH = SKILL_DIR / "profile.json"
DEFAULT_TEMPLATE_PATH = SKILL_DIR / "resources" / "trip_template.html"


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override values on top of a copy of base."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        elif value is not None:
            result[key] = copy.deepcopy(value)
    return result


def parse_clock_min(value: Any) -> int | None:
    """Convert 'HH:MM' or numeric minutes to minutes since midnight."""
    if isinstance(value, (int, float)):
        return int(round(value))
    if isinstance(value, str):
        m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", value)
        if m:
            h, mn = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= mn <= 59:
                return h * 60 + mn
    return None


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug[:64] or "ev-trip-report"


def validate_config(config: dict[str, Any]) -> list[str]:
    """Validate merged profile + trip configuration; return list of errors."""
    errors: list[str] = []

    vehicle = config.get("vehicle") or {}
    body_style = str(vehicle.get("bodyStyle") or "suv").lower()
    if body_style not in VALID_BODY_STYLES:
        errors.append(
            f"vehicle.bodyStyle must be one of {sorted(VALID_BODY_STYLES)}, got {body_style!r}"
        )
    for color_key in ("primaryColor", "roofColor"):
        val = vehicle.get(color_key)
        if val is not None and val != "" and not HEX_COLOR_RE.match(str(val)):
            errors.append(f"vehicle.{color_key} must be a #RRGGBB hex color, got {val!r}")

    anim = config.get("animation") or {}
    pacing = anim.get("pacing", "relaxed")
    if pacing not in VALID_PACING:
        errors.append(f"animation.pacing must be one of {sorted(VALID_PACING)}, got {pacing!r}")

    trip = config.get("trip") or {}
    for req in ("title", "date"):
        if not str(trip.get(req) or "").strip():
            errors.append(f"trip.{req} is required and must be non-empty")

    stops = trip.get("stops")
    if not isinstance(stops, list) or len(stops) < 2:
        errors.append("trip.stops must be a list with at least 2 entries (start and finish)")
        return errors

    prev_cum_km = -1.0
    for idx, stop in enumerate(stops):
        if not isinstance(stop, dict):
            errors.append(f"trip.stops[{idx}] must be an object")
            continue
        if not str(stop.get("name") or "").strip():
            errors.append(f"trip.stops[{idx}].name is required")
        try:
            lat = float(stop["lat"])
            lon = float(stop["lon"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"trip.stops[{idx}] must have numeric 'lat' and 'lon'")
            continue
        if not (-90.0 <= lat <= 90.0):
            errors.append(f"trip.stops[{idx}].lat out of range (-90..90): {lat}")
        if not (-180.0 <= lon <= 180.0):
            errors.append(f"trip.stops[{idx}].lon out of range (-180..180): {lon}")

        try:
            cum_km = float(stop.get("cumKm", 0))
        except (TypeError, ValueError):
            errors.append(f"trip.stops[{idx}].cumKm must be numeric")
            continue
        if cum_km < 0:
            errors.append(f"trip.stops[{idx}].cumKm cannot be negative: {cum_km}")
        if cum_km < prev_cum_km:
            errors.append(
                f"trip.stops[{idx}].cumKm ({cum_km}) must be monotonically non-decreasing (prev {prev_cum_km})"
            )
        prev_cum_km = cum_km

        for field in ("chargeKwh", "chargeMin", "cost", "legKm", "legMin", "cumMin"):
            raw = stop.get(field)
            if raw is None:
                continue
            try:
                num = float(raw)
            except (TypeError, ValueError):
                errors.append(f"trip.stops[{idx}].{field} must be numeric, got {raw!r}")
                continue
            if num < 0:
                errors.append(f"trip.stops[{idx}].{field} cannot be negative: {num}")

    return errors


def normalize_stops(stops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign ids, clockMin, and fill missing leg/cumulative values cleanly."""
    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(stops):
        stop = copy.deepcopy(raw)
        stop["id"] = idx
        stop.setdefault("cumKm", 0)
        stop.setdefault("cumMin", 0)
        stop.setdefault("cumSpeed", 0)
        stop.setdefault("cumCons", 0)
        stop.setdefault("legKm", 0)
        stop.setdefault("legMin", 0)
        stop.setdefault("legSpeed", 0)
        stop.setdefault("legCons", 0)
        stop.setdefault("chargeKwh", 0)
        stop.setdefault("chargeMin", 0)
        stop.setdefault("cost", 0)
        stop.setdefault("tempC", 0)
        stop.setdefault("country", "")
        if stop.get("clockMin") is None:
            parsed = parse_clock_min(stop.get("timeStr"))
            stop["clockMin"] = parsed if parsed is not None else 0
        if not stop.get("timeStr") and stop.get("clockMin"):
            cm = int(stop["clockMin"]) % 1440
            stop["timeStr"] = f"{cm // 60:02d}:{cm % 60:02d}"
        if idx > 0 and stop["legKm"] == 0 and float(stop["cumKm"]) > float(normalized[-1]["cumKm"]):
            stop["legKm"] = round(float(stop["cumKm"]) - float(normalized[-1]["cumKm"]), 1)
        if idx > 0 and stop["legMin"] == 0 and float(stop["cumMin"]) > float(normalized[-1]["cumMin"]):
            stop["legMin"] = round(float(stop["cumMin"]) - float(normalized[-1]["cumMin"]))
        normalized.append(stop)
    return normalized


def compute_summary(config: dict[str, Any]) -> dict[str, Any]:
    """Compute derived trip summary metrics (overridable via trip.summary)."""
    trip = config["trip"]
    stops = trip["stops"]
    first, last = stops[0], stops[-1]
    overrides = trip.get("summary") or {}

    total_km = float(last.get("cumKm", 0))
    charging_stops = [
        s for s in stops[1:-1] if float(s.get("chargeKwh", 0)) > 0 or bool(s.get("operator"))
    ]
    total_charge_kwh = sum(float(s.get("chargeKwh", 0)) for s in stops)
    total_charge_min = sum(float(s.get("chargeMin", 0)) for s in stops)
    total_cost = sum(float(s.get("cost", 0)) for s in stops)

    start_clk = int(first.get("clockMin", 0))
    end_clk = int(last.get("clockMin", 0))
    if end_clk >= start_clk:
        elapsed_min = end_clk - start_clk
    else:
        elapsed_min = (1440 - start_clk) + end_clk
    if elapsed_min <= 0:
        elapsed_min = int(round(float(last.get("cumMin", 0)) + total_charge_min))

    onboard_drive_min = float(last.get("cumMin", 0)) or max(0.0, elapsed_min - total_charge_min)
    pure_drive_min = max(0.0, elapsed_min - total_charge_min)
    ride_pct = round((pure_drive_min / elapsed_min) * 100) if elapsed_min > 0 else 100

    temps = [float(s.get("tempC", 0)) for s in stops]
    min_temp = min(temps) if temps else 0.0
    max_temp = max(temps) if temps else 0.0
    avg_cons = float(last.get("cumCons", 0))
    cost_per_unit = (total_cost / total_km) if total_km > 0 else 0.0

    cur_cfg = config.get("currency") or {}
    home_rate = cur_cfg.get("homeRatePerKwh")
    home_kwh = trip.get("homeStartKwh")
    if home_kwh is None:
        home_kwh = cur_cfg.get("homeStartKwhDefault")
    home_adjusted_cost = None
    if home_rate is not None and home_kwh is not None:
        home_adjusted_cost = round(total_cost + float(home_rate) * float(home_kwh), 2)

    computed: dict[str, Any] = {
        "totalKm": round(total_km, 1),
        "chargingStopsCount": len(charging_stops),
        "totalChargeKwh": round(total_charge_kwh, 2),
        "totalChargeMin": round(total_charge_min),
        "totalCost": round(total_cost, 2),
        "elapsedMin": round(elapsed_min),
        "onboardDriveMin": round(onboard_drive_min),
        "pureDriveMin": round(pure_drive_min),
        "ridePct": ride_pct,
        "minTempC": round(min_temp, 1),
        "maxTempC": round(max_temp, 1),
        "avgCons": round(avg_cons, 1),
        "costPerUnit": round(cost_per_unit, 3),
        "homeAdjustedCost": home_adjusted_cost,
    }
    computed.update({k: v for k, v in overrides.items() if v is not None})
    return computed


def compute_duration_sec(pacing: str, stops: list[dict[str, Any]]) -> float:
    intro, drive, charge, final_drive, finale = VALID_PACING[pacing]
    charging_mid_stops = max(0, len(stops) - 2)
    return round(intro + charging_mid_stops * (drive + charge) + final_drive + finale, 2)


def build_config(profile: dict[str, Any], trip_data: dict[str, Any]) -> dict[str, Any]:
    """Merge profile defaults with trip overrides and normalize telemetry."""
    trip_section = trip_data.get("trip") if isinstance(trip_data.get("trip"), dict) else trip_data
    merged: dict[str, Any] = {
        "vehicle": copy.deepcopy(profile.get("vehicle") or {}),
        "locale": copy.deepcopy(profile.get("locale") or {}),
        "currency": copy.deepcopy(profile.get("currency") or {}),
        "units": copy.deepcopy(profile.get("units") or {}),
        "animation": copy.deepcopy(profile.get("animation") or {}),
        "publishing": copy.deepcopy(profile.get("publishing") or {}),
        "labels": copy.deepcopy(profile.get("labels") or {}),
        "trip": copy.deepcopy(trip_section),
    }
    for key in ("vehicle", "locale", "currency", "units", "animation", "publishing", "labels"):
        if isinstance(trip_data.get(key), dict):
            merged[key] = deep_merge(merged[key], trip_data[key])

    if isinstance(merged["trip"].get("stops"), list):
        merged["trip"]["stops"] = normalize_stops(merged["trip"]["stops"])

    merged["exportFilename"] = str(
        trip_data.get("exportFilename")
        or f"{merged['trip'].get('date', 'trip')}-{slugify(merged['trip'].get('title', 'ev-trip'))}"
    )
    return merged


def render_html(config: dict[str, Any], template_path: Path = DEFAULT_TEMPLATE_PATH) -> tuple[str, float]:
    """Validate config, compute summary, and render standalone HTML string."""
    errors = validate_config(config)
    if errors:
        raise ValueError("Invalid trip configuration:\n- " + "\n- ".join(errors))

    config = copy.deepcopy(config)
    config["summary"] = compute_summary(config)
    pacing = str((config.get("animation") or {}).get("pacing") or "relaxed")
    duration = compute_duration_sec(pacing, config["trip"]["stops"])

    lang = str((config.get("locale") or {}).get("language") or "en")
    html_lang = "cs" if lang.lower().startswith("cs") else lang[:5]
    trip = config["trip"]
    summary = config["summary"]
    vehicle = config.get("vehicle") or {}
    units = config.get("units") or {}
    currency = config.get("currency") or {}
    sym = currency.get("symbol", "€")
    dist_unit = units.get("distance", "km")

    title = str(trip.get("title") or "EV Trip Report")
    date_str = str(trip.get("date") or "")
    badge = str(vehicle.get("name") or "EV")
    page_title = f"{title} — {badge}" if badge else title
    cost_str = f"{sym}{summary['totalCost']:.0f}" if currency.get("position") == "prefix" else f"{summary['totalCost']:.0f} {sym}"
    meta_summary = (
        f"{summary['totalKm']:.0f} {dist_unit} · {summary['chargingStopsCount']} stops · "
        f"{summary['totalChargeKwh']:.1f} kWh · {cost_str} · {summary['avgCons']:.1f} kWh/100 {dist_unit}"
    )

    payload_json = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")

    template = template_path.read_text(encoding="utf-8")
    rendered = (
        template
        .replace("__HTML_LANG__", html.escape(html_lang, quote=True))
        .replace("__META_TITLE__", html.escape(title, quote=True))
        .replace("__META_DATE__", html.escape(date_str, quote=True))
        .replace("__META_SUMMARY__", html.escape(meta_summary, quote=True))
        .replace("__META_BADGE__", html.escape(badge, quote=True))
        .replace("__PAGE_TITLE__", html.escape(page_title, quote=False))
        .replace("__TRIP_CONFIG_JSON__", payload_json)
    )
    return rendered, duration


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render an offline EV road-trip animation HTML page.")
    parser.add_argument("--trip", required=True, type=Path, help="Path to trip JSON file")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE_PATH, help="Path to profile JSON file")
    parser.add_argument("--output", type=Path, default=None, help="Output HTML path (defaults to publishing.outputDir/<slug>.html)")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE_PATH, help="Optional HTML template override")
    parser.add_argument("--validate-only", action="store_true", help="Validate inputs without writing output HTML")
    args = parser.parse_args(argv)

    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    trip_data = json.loads(args.trip.read_text(encoding="utf-8"))
    config = build_config(profile, trip_data)

    errors = validate_config(config)
    if errors:
        print(json.dumps({"status": "error", "errors": errors}, indent=2), file=sys.stderr)
        return 1

    summary = compute_summary(config)
    pacing = str((config.get("animation") or {}).get("pacing") or "relaxed")
    duration = compute_duration_sec(pacing, config["trip"]["stops"])

    if args.validate_only:
        print(json.dumps({
            "status": "valid",
            "duration_sec": duration,
            "stops_count": len(config["trip"]["stops"]),
            "total_km": summary["totalKm"],
        }, indent=2))
        return 0

    rendered, duration = render_html(config, template_path=args.template)
    if args.output is None:
        out_dir = Path((config.get("publishing") or {}).get("outputDir") or "./output")
        output_path = out_dir / f"{config['exportFilename']}.html"
    else:
        output_path = args.output

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered, encoding="utf-8")

    print(json.dumps({
        "status": "ok",
        "output_path": str(output_path),
        "bytes": len(rendered.encode("utf-8")),
        "duration_sec": duration,
        "stops_count": len(config["trip"]["stops"]),
        "total_km": summary["totalKm"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
