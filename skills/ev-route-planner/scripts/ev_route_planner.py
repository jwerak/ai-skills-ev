#!/usr/bin/env python3
"""Universal EV Route Planner & Visual Cockpit Card Generator.

Computes an EV route (OSRM road polyline + Open-Meteo elevation profile + OSM
Overpass CCS chargers + optional local curated hubs overlay), models
elevation-adjusted energy consumption and piecewise DC charging times using the
shared local EV profile (from electric-travel-report-set-up), and renders a
mobile-friendly dark cockpit PNG card with Google Maps navigation links.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "EvRoutePlannerSkill/1.0 (+https://github.com/ai-skills-ev)"

DEFAULT_VEHICLE_NAME = "Electric Vehicle"
DEFAULT_BATTERY_KWH = 75.0
DEFAULT_CONSUMPTION_KWH_100 = 22.0
DEFAULT_RESERVE_SOC = 15.0
DEFAULT_ACCENT_COLOR = "#38bdf8"
DEFAULT_MAX_VEHICLE_KW = 150.0
PROFILE_SUBDIR = "electric-travel-report"

# Elevation energy adjustment (~2.3 t loaded EV):
# +0.76 kWh / 100 m climb (with drivetrain loss), -0.40 kWh / 100 m descent (regen).
CLIMB_KWH_PER_100M = 0.76
DESCENT_REGEN_KWH_PER_100M = 0.40

# Normalized piecewise DC charging curve (SoC lo %, SoC hi %, fraction of vehicle max_charge_kw)
DEFAULT_NORMALIZED_CHARGE_CURVE: list[tuple[float, float, float]] = [
    (0.0, 10.0, 0.70),
    (10.0, 35.0, 1.00),
    (35.0, 55.0, 0.82),
    (55.0, 70.0, 0.58),
    (70.0, 80.0, 0.43),
    (80.0, 90.0, 0.26),
    (90.0, 100.0, 0.14),
]

CACHE_TTL_SECONDS = 7 * 86400
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
OPEN_METEO_ELEV_URL = "https://api.open-meteo.com/v1/elevation"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

I18N: dict[str, dict[str, str]] = {
    "en": {
        "dest_prefix": "Destination",
        "dest_op": "Destination",
        "no_charge": "No charge",
        "charge_to_opt": "Charge to {soc}%",
        "no_hub_in_reserve": "No hub within reserve",
        "subtitle": "{veh} ({batt:.0f} kWh)  •  Consumption {cons:.1f} kWh/100 km  •  Reserve {res:.0f}%",
        "kpi_soc": "CURRENT SoC",
        "kpi_dist": "DISTANCE",
        "kpi_range": "SAFE RANGE",
        "kpi_climb": "CLIMB / ENERGY",
        "panel_profile": "ROUTE ELEVATION & SoC PROJECTION",
        "leg_now": "SoC now",
        "leg_80": "After 80% charge",
        "leg_elev": "Elevation (m)",
        "reserve_lbl": "Reserve {res:.0f}%",
        "panel_stops": "CORRIDOR CHARGERS & CHARGE-TO-REACH",
        "target_res": "Target arrival reserve: {res:.0f}%",
        "elev_unit": "{elev} m",
        "bike_ok": "Rack OK",
        "bike_warn": "Tight rack!",
        "now_arr": "Now arrival: {pct}%",
        "now_short": "Now short: {pct}%",
        "reach_no_chg": "Reachable without charging ✓",
        "multi_stop": "Intermediate stop needed (req. {req:.0f}%)",
        "charge_action": "Charge to {to:.0f}% (+{kwh:.0f} kWh • ~{min} min)",
        "panel_opts": "HOW MUCH TO CHARGE NOW? (RANGE OPTIONS)",
        "range_lbl": "Range: ~{km} km",
        "footer": "OSRM • Open-Meteo Elevation • Curated ({cur}) + OSM ({osm}) • {batt:.0f} kWh DC curve",
        "txt_header": "🗺️ EV Route Planner: {title}",
        "txt_meta": "• {veh} ({batt:.0f} kWh) | Start SoC: {soc:.0f}% | Consumption: {cons:.1f} kWh/100 km",
        "txt_stats": "• Route: {km:.0f} km (~{h}h {m:02d}m) | Climb: +{climb} m | Energy: ~{kwh:.0f} kWh | Safe range: ~{rng} km",
        "txt_stops_hdr": "🔌 Stops & required charge (reserve {res:.0f}%):",
        "txt_reach_now": "reachable now (~{arr:.0f}%)",
        "txt_multi": "intermediate stop needed (req. {req:.0f}%)",
        "txt_chg": "charge to {to:.0f}% (+{kwh:.0f} kWh, ~{min} min)",
        "unknown_station": "Unknown station",
    },
    "cs": {
        "dest_prefix": "Cíl",
        "dest_op": "Cíl trasy",
        "no_charge": "Bez nabíjení",
        "charge_to_opt": "Nabít na {soc} %",
        "no_hub_in_reserve": "Žádný hub v rezervě",
        "subtitle": "{veh} ({batt:.0f} kWh)  •  Spotřeba {cons:.1f} kWh/100 km  •  Rezerva {res:.0f} %",
        "kpi_soc": "AKTUÁLNÍ SoC",
        "kpi_dist": "VZDÁLENOST",
        "kpi_range": "BEZPEČNÝ DOJEZD",
        "kpi_climb": "PŘEVÝŠENÍ / ENERGIE",
        "panel_profile": "PROFIL TRASY A PROJEKCE SoC",
        "leg_now": "SoC teď",
        "leg_80": "Po nabití na 80 %",
        "leg_elev": "Profil (m)",
        "reserve_lbl": "Rezerva {res:.0f} %",
        "panel_stops": "NABÍJEČKY PO TRASE A POTŘEBNÉ NABITÍ",
        "target_res": "Cílová rezerva při příjezdu: {res:.0f} %",
        "elev_unit": "{elev} m n.m.",
        "bike_ok": "Kola OK",
        "bike_warn": "Pozor nosič!",
        "now_arr": "Teď příjezd: {pct} %",
        "now_short": "Teď chybí: {pct} %",
        "reach_no_chg": "Dojedeš bez nabíjení ✓",
        "multi_stop": "Nutná mezizastávka (potřeba {req:.0f} %)",
        "charge_action": "Nabít na {to:.0f} % (+{kwh:.0f} kWh • ~{min} min)",
        "panel_opts": "KOLIK NABÍT TEĎ? (VARIANTY DOJEZDU)",
        "range_lbl": "Dojezd: ~{km} km",
        "footer": "OSRM • Open-Meteo Elevation • Curated ({cur}) + OSM ({osm}) • {batt:.0f} kWh DC křivka",
        "txt_header": "🗺️ EV plánovač trasy: {title}",
        "txt_meta": "• {veh} ({batt:.0f} kWh) | Start SoC: {soc:.0f} % | Spotřeba: {cons:.1f} kWh/100 km",
        "txt_stats": "• Trasa: {km:.0f} km (~{h}h {m:02d}m) | Převýšení: +{climb} m | Energie: ~{kwh:.0f} kWh | Bezpečný dojezd: ~{rng} km",
        "txt_stops_hdr": "🔌 Zastávky a potřebné nabití (rezerva {res:.0f} %):",
        "txt_reach_now": "dojedeš teď (~{arr:.0f} %)",
        "txt_multi": "nutná mezizastávka (potřeba {req:.0f} %)",
        "txt_chg": "nabít na {to:.0f} % (+{kwh:.0f} kWh, ~{min} min)",
        "unknown_station": "Neznámá stanice",
    },
}


def _labels(lang: str) -> dict[str, str]:
    key = (lang or "en").lower().split("-")[0]
    return I18N.get(key, I18N["en"])


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _slugify(text: str) -> str:
    ascii_map = str.maketrans(
        "áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽäöüßÄÖÜ",
        "acdeeinorstuuyzACDEEINORSTUUYZaousAOU",
    )
    cleaned = (text or "route").translate(ascii_map).lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
    return cleaned[:64] or "ev-route"


def _find_workspace_root(start: Path) -> Path:
    cur = start.expanduser().resolve()
    while True:
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            return start.expanduser().resolve()
        cur = cur.parent


def resolve_state_dir(explicit: str | None = None) -> Path:
    if explicit:
        path = Path(explicit)
    elif os.environ.get("EV_ROUTE_STATE_DIR"):
        path = Path(os.environ["EV_ROUTE_STATE_DIR"])
    elif os.environ.get("HERMES_HOME"):
        path = Path(os.environ["HERMES_HOME"]) / "state"
    else:
        xdg = os.environ.get("XDG_CACHE_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".cache")
        path = base / "ev-route-planner"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = Path("/tmp/ev-route-planner-state")
        path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_vehicle_profile(
    explicit_profile: Path | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Layered profile resolution shared with electric-travel-report-set-up."""
    candidates: list[tuple[str, Path]] = []
    if explicit_profile:
        candidates.append(("explicit", explicit_profile.expanduser().resolve()))

    ws_root = _find_workspace_root(cwd or Path.cwd())
    candidates.append(("workspace", ws_root / ".agents" / PROFILE_SUBDIR / "profile.json"))

    if os.environ.get("HERMES_HOME"):
        candidates.append(("hermes", Path(os.environ["HERMES_HOME"]) / ".config" / PROFILE_SUBDIR / "profile.json"))

    xdg = os.environ.get("XDG_CONFIG_HOME")
    cfg_base = Path(xdg) if xdg else (Path.home() / ".config")
    candidates.append(("user", cfg_base / PROFILE_SUBDIR / "profile.json"))

    # Sibling bundled electric-travel-report fallback
    candidates.append(("bundled", Path(__file__).resolve().parents[2] / PROFILE_SUBDIR / "profile.json"))

    for source, cand in candidates:
        if not cand.is_file():
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        veh = data.get("vehicle") or {}
        loc = data.get("locale") or {}
        routing = data.get("routing") or {}
        if source == "bundled" and not data.get("configured", False):
            continue
        return {
            "source": source,
            "path": str(cand),
            "name": str(veh.get("name") or DEFAULT_VEHICLE_NAME),
            "battery_kwh": float(veh.get("batteryKwh") or DEFAULT_BATTERY_KWH),
            "accent_color": str(veh.get("accentColor") or DEFAULT_ACCENT_COLOR),
            "max_charge_kw": float(veh.get("maxChargeKw") or DEFAULT_MAX_VEHICLE_KW),
            "charge_curve": veh.get("chargeCurve"),
            "language": str(loc.get("language") or "en"),
            "default_consumption": float(routing.get("defaultConsumptionKwh100") or DEFAULT_CONSUMPTION_KWH_100),
            "default_reserve_soc": float(routing.get("defaultReserveSoc") or DEFAULT_RESERVE_SOC),
            "curated_hubs_path": routing.get("curatedHubsPath"),
        }

    return {
        "source": "default",
        "path": None,
        "name": DEFAULT_VEHICLE_NAME,
        "battery_kwh": DEFAULT_BATTERY_KWH,
        "accent_color": DEFAULT_ACCENT_COLOR,
        "max_charge_kw": DEFAULT_MAX_VEHICLE_KW,
        "charge_curve": None,
        "language": "en",
        "default_consumption": DEFAULT_CONSUMPTION_KWH_100,
        "default_reserve_soc": DEFAULT_RESERVE_SOC,
        "curated_hubs_path": None,
    }


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _load_cache(state_dir: Path) -> dict[str, Any]:
    path = state_dir / "ev_route_cache.json"
    if not path.is_file():
        return {"geocode": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("geocode", {})
            return data
    except (OSError, ValueError):
        pass
    return {"geocode": {}}


def _save_cache(state_dir: Path, cache: dict[str, Any]) -> None:
    try:
        _atomic_write_json(state_dir / "ev_route_cache.json", cache)
    except OSError:
        pass


def _http_get_json(url: str, timeout: float = 15.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_form_json(url: str, data: dict[str, str], timeout: float = 20.0) -> Any:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def geocode_place(query: str, state_dir: Path, lang: str = "en", timeout: float = 12.0) -> dict[str, Any]:
    key = f"{lang}:{_norm(query)}"
    cache = _load_cache(state_dir)
    entry = cache.get("geocode", {}).get(key)
    if entry and (time.time() - float(entry.get("ts", 0))) < CACHE_TTL_SECONDS:
        return {
            "label": entry["label"],
            "lat": float(entry["lat"]),
            "lon": float(entry["lon"]),
            "source": "cache",
        }

    params = urllib.parse.urlencode({"q": query, "format": "json", "limit": "1", "accept-language": f"{lang},en"})
    results = _http_get_json(f"{NOMINATIM_URL}?{params}", timeout=timeout)
    if not results:
        raise ValueError(f"Could not geocode place '{query}'. Try a more specific name or coordinates.")
    top = results[0]
    display = str(top.get("display_name") or query).split(",")[0].strip() or query
    res = {"label": display, "lat": float(top["lat"]), "lon": float(top["lon"]), "source": "nominatim"}
    cache.setdefault("geocode", {})[key] = {**res, "ts": int(time.time())}
    _save_cache(state_dir, cache)
    return res


def fetch_osrm_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    timeout: float = 15.0,
) -> dict[str, Any]:
    coords = f"{start_lon:.5f},{start_lat:.5f};{end_lon:.5f},{end_lat:.5f}"
    url = f"{OSRM_ROUTE_URL}/{coords}?overview=full&geometries=geojson"
    try:
        payload = _http_get_json(url, timeout=timeout)
        routes = payload.get("routes") or []
        if routes:
            rt = routes[0]
            geom = rt.get("geometry", {}).get("coordinates") or []
            pts = [(float(lat), float(lon)) for lon, lat in geom]
            if len(pts) >= 2:
                return {
                    "points": pts,
                    "distance_km": round(float(rt.get("distance", 0.0)) / 1000.0, 1),
                    "duration_min": round(float(rt.get("duration", 0.0)) / 60.0),
                    "source": "osrm",
                }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        pass

    air = haversine_km(start_lat, start_lon, end_lat, end_lon)
    steps = max(20, min(80, int(air / 8)))
    pts = [
        (start_lat + (end_lat - start_lat) * (i / steps), start_lon + (end_lon - start_lon) * (i / steps))
        for i in range(steps + 1)
    ]
    road_km = round(air * 1.22, 1)
    return {
        "points": pts,
        "distance_km": road_km,
        "duration_min": round(road_km / 95.0 * 60.0),
        "source": "fallback",
    }


def sample_route_points(
    points: list[tuple[float, float]],
    total_distance_km: float,
    max_samples: int = 80,
) -> list[dict[str, float]]:
    if not points:
        return []
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + haversine_km(points[i - 1][0], points[i - 1][1], points[i][0], points[i][1]))
    raw_total = cum[-1] or 1.0
    scale = (total_distance_km / raw_total) if total_distance_km > 0 else 1.0

    if len(points) <= max_samples:
        return [
            {"km": round(cum[i] * scale, 2), "lat": points[i][0], "lon": points[i][1]}
            for i in range(len(points))
        ]

    sampled: list[dict[str, float]] = []
    step = raw_total / (max_samples - 1)
    idx = 0
    for s in range(max_samples):
        target = min(raw_total, s * step)
        while idx < len(cum) - 2 and cum[idx + 1] < target:
            idx += 1
        d0, d1 = cum[idx], cum[idx + 1]
        frac = 0.0 if d1 <= d0 else (target - d0) / (d1 - d0)
        lat = points[idx][0] + (points[idx + 1][0] - points[idx][0]) * frac
        lon = points[idx][1] + (points[idx + 1][1] - points[idx][1]) * frac
        sampled.append({"km": round(target * scale, 2), "lat": lat, "lon": lon})
    return sampled


def fetch_elevations(sampled: list[dict[str, float]], timeout: float = 15.0) -> list[float]:
    if not sampled:
        return []
    out: list[float] = []
    for i in range(0, len(sampled), 90):
        chunk = sampled[i : i + 90]
        lats = ",".join(f"{p['lat']:.4f}" for p in chunk)
        lons = ",".join(f"{p['lon']:.4f}" for p in chunk)
        try:
            data = _http_get_json(f"{OPEN_METEO_ELEV_URL}?latitude={lats}&longitude={lons}", timeout=timeout)
            elevs = data.get("elevation") or []
            if len(elevs) == len(chunk):
                out.extend(float(e) for e in elevs)
                continue
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            pass
        out.extend([300.0] * len(chunk))
    return out


def compute_energy_profile(
    profile_points: list[dict[str, float]],
    consumption_kwh_100: float,
    battery_kwh: float,
    start_soc: float,
) -> dict[str, Any]:
    if not profile_points:
        return {"points": [], "total_energy_kwh": 0.0, "total_climb_m": 0, "total_descent_m": 0, "peaks": []}

    enriched: list[dict[str, float]] = []
    cum_kwh = 0.0
    total_climb = 0.0
    total_descent = 0.0

    for i, pt in enumerate(profile_points):
        km = float(pt["km"])
        elev = float(pt["elev_m"])
        if i > 0:
            prev = profile_points[i - 1]
            dkm = max(0.0, km - float(prev["km"]))
            delev = elev - float(prev["elev_m"])
            base_kwh = (dkm / 100.0) * consumption_kwh_100
            if delev >= 0:
                total_climb += delev
                elev_kwh = (delev / 100.0) * CLIMB_KWH_PER_100M
            else:
                total_descent += abs(delev)
                elev_kwh = -(abs(delev) / 100.0) * DESCENT_REGEN_KWH_PER_100M
            cum_kwh += max(0.0, base_kwh + elev_kwh)

        soc_now = start_soc - (cum_kwh / battery_kwh) * 100.0
        enriched.append(
            {
                "km": round(km, 2),
                "lat": float(pt["lat"]),
                "lon": float(pt["lon"]),
                "elev_m": round(elev, 1),
                "cum_kwh": round(cum_kwh, 2),
                "soc_now": round(soc_now, 1),
                "cum_climb_m": round(total_climb, 0),
            }
        )

    total_km = enriched[-1]["km"] or 1.0
    min_gap_km = max(25.0, total_km * 0.18)
    peaks: list[dict[str, Any]] = []
    for i in range(1, len(enriched) - 1):
        e = enriched[i]["elev_m"]
        if e >= enriched[i - 1]["elev_m"] and e >= enriched[i + 1]["elev_m"] and e >= 420:
            local_min = min(enriched[max(0, i - 4)]["elev_m"], enriched[min(len(enriched) - 1, i + 4)]["elev_m"])
            prom = e - local_min
            if prom >= 80:
                peaks.append({"km": enriched[i]["km"], "elev_m": round(e), "prominence": round(prom)})
    peaks.sort(key=lambda p: p["elev_m"], reverse=True)
    selected_peaks: list[dict[str, Any]] = []
    for pk in peaks:
        if all(abs(pk["km"] - sp["km"]) >= min_gap_km for sp in selected_peaks):
            selected_peaks.append(pk)
        if len(selected_peaks) >= 3:
            break
    selected_peaks.sort(key=lambda p: p["km"])

    return {
        "points": enriched,
        "total_energy_kwh": round(cum_kwh, 1),
        "total_climb_m": round(total_climb),
        "total_descent_m": round(total_descent),
        "peaks": selected_peaks,
    }


def interpolate_at_km(enriched_points: list[dict[str, float]], target_km: float) -> dict[str, float]:
    if not enriched_points:
        return {"km": target_km, "elev_m": 0.0, "cum_kwh": 0.0, "soc_now": 0.0, "cum_climb_m": 0.0}
    if target_km <= enriched_points[0]["km"]:
        return dict(enriched_points[0])
    if target_km >= enriched_points[-1]["km"]:
        return dict(enriched_points[-1])

    for i in range(1, len(enriched_points)):
        p0, p1 = enriched_points[i - 1], enriched_points[i]
        if p1["km"] >= target_km:
            span = p1["km"] - p0["km"]
            frac = 0.0 if span <= 0 else (target_km - p0["km"]) / span
            return {
                "km": round(target_km, 1),
                "elev_m": round(p0["elev_m"] + (p1["elev_m"] - p0["elev_m"]) * frac, 1),
                "cum_kwh": round(p0["cum_kwh"] + (p1["cum_kwh"] - p0["cum_kwh"]) * frac, 2),
                "soc_now": round(p0["soc_now"] + (p1["soc_now"] - p0["soc_now"]) * frac, 1),
                "cum_climb_m": round(p0["cum_climb_m"] + (p1["cum_climb_m"] - p0["cum_climb_m"]) * frac, 0),
            }
    return dict(enriched_points[-1])


def build_charge_curve(
    max_vehicle_kw: float = DEFAULT_MAX_VEHICLE_KW,
    custom_curve: list[list[float]] | None = None,
) -> list[tuple[float, float, float]]:
    if custom_curve:
        parsed = []
        for seg in custom_curve:
            if isinstance(seg, (list, tuple)) and len(seg) == 3:
                parsed.append((float(seg[0]), float(seg[1]), float(seg[2])))
        if parsed:
            return parsed
    peak = max(30.0, float(max_vehicle_kw or DEFAULT_MAX_VEHICLE_KW))
    return [(lo, hi, round(peak * frac, 1)) for lo, hi, frac in DEFAULT_NORMALIZED_CHARGE_CURVE]


def estimate_charge_minutes(
    from_soc: float,
    to_soc: float,
    battery_kwh: float = DEFAULT_BATTERY_KWH,
    station_max_kw: float = DEFAULT_MAX_VEHICLE_KW,
    max_vehicle_kw: float = DEFAULT_MAX_VEHICLE_KW,
    custom_curve: list[list[float]] | None = None,
) -> int:
    start = max(0.0, min(100.0, float(from_soc)))
    end = max(0.0, min(100.0, float(to_soc)))
    if end <= start:
        return 0
    curve = build_charge_curve(max_vehicle_kw, custom_curve)
    cap_kw = max(11.0, min(float(station_max_kw or max_vehicle_kw), float(max_vehicle_kw or DEFAULT_MAX_VEHICLE_KW)))
    total_hours = 0.0
    for seg_lo, seg_hi, seg_kw in curve:
        lo = max(start, seg_lo)
        hi = min(end, seg_hi)
        if hi > lo:
            kwh = ((hi - lo) / 100.0) * battery_kwh
            eff_kw = min(seg_kw, cap_kw)
            total_hours += kwh / eff_kw
    return max(1, int(round(total_hours * 60.0)))


def _project_onto_route(lat: float, lon: float, enriched_points: list[dict[str, float]]) -> tuple[float, float]:
    best_dist = float("inf")
    best_km = 0.0
    for pt in enriched_points:
        d = haversine_km(lat, lon, pt["lat"], pt["lon"])
        if d < best_dist:
            best_dist = d
            best_km = pt["km"]
    return best_km, best_dist


def load_curated_hubs_along_route(
    enriched_points: list[dict[str, float]],
    corridor_km: float = 8.0,
    guide_path: Path | None = None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    if not guide_path or not guide_path.is_file():
        return []
    try:
        guide = json.loads(guide_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []

    lbl = _labels(lang)
    hubs: list[dict[str, Any]] = []
    if isinstance(guide, list):
        raw_items = guide
    else:
        raw_items = list(guide.get("route_hubs") or []) + list(guide.get("peljesac_stations") or []) + list(guide.get("hubs") or [])

    for item in raw_items:
        if "lat" not in item or "lon" not in item:
            continue
        lat, lon = float(item["lat"]), float(item["lon"])
        route_km, off_km = _project_onto_route(lat, lon, enriched_points)
        if off_km > corridor_km:
            continue
        stalls = str(item.get("stalls") or item.get("power") or "")
        kw_matches = [int(m) for m in re.findall(r"(\d{2,3})\s*kW", stalls, re.IGNORECASE)]
        max_kw = int(item.get("max_kw") or (max(kw_matches) if kw_matches else 150))
        raw_name = str(item.get("name") or item.get("title") or item.get("address") or lbl["unknown_station"]).strip()
        clean_name = re.sub(r"^\d+\.\s+", "", raw_name)
        bike = str(item.get("bike_rating") or "")
        hubs.append(
            {
                "id": str(item.get("id") or _slugify(clean_name)),
                "name": clean_name,
                "operator": str(item.get("operator") or item.get("payment") or "Curated").split("(")[0].strip()[:32],
                "lat": lat,
                "lon": lon,
                "route_km": round(route_km, 1),
                "off_route_km": round(off_km, 1),
                "max_kw": max_kw,
                "stalls": stalls,
                "payment": str(item.get("payment") or ""),
                "bike_rating": bike,
                "is_top": bool(item.get("is_top")),
                "source": "curated",
            }
        )
    return hubs


def _parse_osm_kw(tags: dict[str, Any]) -> int:
    for key in ("socket:type2_combo:output", "socket:ccs:output", "charging_station:output", "output", "power"):
        raw = str(tags.get(key) or "")
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kW)?", raw, re.IGNORECASE)
        if m:
            val = float(m.group(1))
            if val >= 20:
                return int(round(val))
    return 0


def fetch_osm_chargers_along_route(
    enriched_points: list[dict[str, float]],
    corridor_km: float = 6.0,
    min_kw: int = 100,
    timeout: float = 22.0,
) -> list[dict[str, Any]]:
    if len(enriched_points) < 2:
        return []
    total_km = enriched_points[-1]["km"]
    step_km = max(35.0, total_km / 14.0)
    query_pts: list[tuple[float, float]] = []
    next_km = min(25.0, total_km * 0.15)
    for pt in enriched_points:
        if pt["km"] >= next_km:
            query_pts.append((pt["lat"], pt["lon"]))
            next_km = pt["km"] + step_km
    if not query_pts:
        query_pts.append((enriched_points[-1]["lat"], enriched_points[-1]["lon"]))

    radius_m = int(max(3000, min(15000, corridor_km * 1000)))
    clauses = [
        f'nwr(around:{radius_m},{lat:.4f},{lon:.4f})["amenity"="charging_station"]["socket:type2_combo"];'
        for lat, lon in query_pts[:16]
    ]
    ql = "[out:json][timeout:18];(" + "".join(clauses) + ");out center tags;"

    elements: list[dict[str, Any]] = []
    for endpoint in OVERPASS_URLS:
        try:
            payload = _http_post_form_json(endpoint, {"data": ql}, timeout=timeout)
            elements = payload.get("elements") or []
            if elements:
                break
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            continue

    found: list[dict[str, Any]] = []
    for el in elements:
        tags = el.get("tags") or {}
        lat = el.get("lat") if "lat" in el else (el.get("center") or {}).get("lat")
        lon = el.get("lon") if "lon" in el else (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        max_kw = _parse_osm_kw(tags)
        operator = str(tags.get("operator") or tags.get("network") or tags.get("brand") or "").strip()
        name = str(tags.get("name") or operator or "CCS Fast Charger").strip()
        if max_kw < min_kw:
            continue

        route_km, off_km = _project_onto_route(float(lat), float(lon), enriched_points)
        if off_km > corridor_km:
            continue

        cap = str(tags.get("capacity") or tags.get("socket:type2_combo") or "")
        stalls = f"{cap}x CCS {max_kw} kW" if cap.isdigit() else f"CCS {max_kw} kW"
        found.append(
            {
                "id": f"osm-{el.get('type', 'n')}-{el.get('id', 0)}",
                "name": name,
                "operator": operator or "CCS",
                "lat": float(lat),
                "lon": float(lon),
                "route_km": round(route_km, 1),
                "off_route_km": round(off_km, 1),
                "max_kw": max_kw,
                "stalls": stalls,
                "payment": operator or "Card / Roaming",
                "bike_rating": "",
                "is_top": max_kw >= 250,
                "source": "osm",
            }
        )
    return found


def merge_and_select_chargers(
    curated: list[dict[str, Any]],
    osm: list[dict[str, Any]],
    total_km: float,
    max_stops: int = 6,
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for st in sorted(curated, key=lambda x: x["route_km"]):
        if 8.0 <= st["route_km"] <= max(10.0, total_km - 5.0):
            merged.append(st)

    for st in sorted(osm, key=lambda x: (-int(x.get("is_top", False)), -int(x.get("max_kw", 0)), x["route_km"])):
        if not (8.0 <= st["route_km"] <= max(10.0, total_km - 5.0)):
            continue
        if any(haversine_km(st["lat"], st["lon"], ex["lat"], ex["lon"]) < 2.5 for ex in merged):
            continue
        if any(abs(st["route_km"] - ex["route_km"]) < 12.0 and ex["source"] == "curated" for ex in merged):
            continue
        merged.append(st)

    merged.sort(key=lambda x: x["route_km"])
    if len(merged) <= max_stops:
        return merged

    bucket_size = total_km / max_stops
    selected: list[dict[str, Any]] = []
    for b in range(max_stops):
        lo, hi = b * bucket_size, (b + 1) * bucket_size
        in_bucket = [s for s in merged if lo <= s["route_km"] < hi]
        if not in_bucket:
            continue
        in_bucket.sort(
            key=lambda s: (
                1 if s["source"] == "curated" else 0,
                1 if s.get("is_top") else 0,
                int(s.get("max_kw") or 0),
                -float(s.get("off_route_km") or 0.0),
            ),
            reverse=True,
        )
        selected.append(in_bucket[0])
    return sorted(selected, key=lambda x: x["route_km"])


def evaluate_stops_and_options(
    enriched_points: list[dict[str, float]],
    chargers: list[dict[str, Any]],
    dest_label: str,
    dest_lat: float,
    dest_lon: float,
    start_soc: float,
    reserve_soc: float,
    battery_kwh: float,
    max_vehicle_kw: float = DEFAULT_MAX_VEHICLE_KW,
    custom_curve: list[list[float]] | None = None,
    lang: str = "en",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lbl = _labels(lang)
    total_km = enriched_points[-1]["km"] if enriched_points else 0.0
    candidates = list(chargers)
    candidates.append(
        {
            "id": "destination",
            "name": f"{lbl['dest_prefix']}: {dest_label}",
            "operator": lbl["dest_op"],
            "lat": dest_lat,
            "lon": dest_lon,
            "route_km": round(total_km, 1),
            "off_route_km": 0.0,
            "max_kw": 0,
            "stalls": "",
            "payment": "",
            "bike_rating": "",
            "is_top": False,
            "is_destination": True,
            "source": "destination",
        }
    )

    evaluated: list[dict[str, Any]] = []
    for idx, st in enumerate(candidates, start=1):
        interp = interpolate_at_km(enriched_points, float(st["route_km"]))
        energy_kwh = float(interp["cum_kwh"])
        soc_needed_pct = (energy_kwh / battery_kwh) * 100.0
        arrival_soc_now = round(start_soc - soc_needed_pct, 1)
        req_start_soc = round(soc_needed_pct + reserve_soc, 1)

        if arrival_soc_now >= reserve_soc:
            status = "reachable"
            charge_to_soc = round(start_soc, 1)
            add_kwh = 0.0
            charge_min: int | None = 0
        elif arrival_soc_now >= 5.0:
            status = "tight"
            charge_to_soc = min(100.0, math.ceil(req_start_soc))
            add_kwh = round(((charge_to_soc - start_soc) / 100.0) * battery_kwh, 1)
            charge_min = estimate_charge_minutes(start_soc, charge_to_soc, battery_kwh, max_vehicle_kw, max_vehicle_kw, custom_curve)
        elif req_start_soc <= 95.0:
            status = "charge_needed"
            charge_to_soc = math.ceil(req_start_soc)
            add_kwh = round(((charge_to_soc - start_soc) / 100.0) * battery_kwh, 1)
            charge_min = estimate_charge_minutes(start_soc, charge_to_soc, battery_kwh, max_vehicle_kw, max_vehicle_kw, custom_curve)
        else:
            status = "multi_stop"
            charge_to_soc = round(req_start_soc, 1)
            add_kwh = round(((max(0.0, req_start_soc - start_soc)) / 100.0) * battery_kwh, 1)
            charge_min = None

        evaluated.append(
            {
                **st,
                "index": idx,
                "elev_m": round(float(interp["elev_m"])),
                "cum_climb_m": round(float(interp["cum_climb_m"])),
                "energy_kwh": round(energy_kwh, 1),
                "arrival_soc_now": arrival_soc_now,
                "req_start_soc": req_start_soc,
                "charge_to_soc": charge_to_soc,
                "add_kwh": max(0.0, add_kwh),
                "charge_min": charge_min,
                "status": status,
                "maps_url": f"https://maps.google.com/?q={st['lat']:.5f},{st['lon']:.5f}",
            }
        )

    targets: list[tuple[str, float]] = [(lbl["no_charge"], start_soc)]
    for cand_soc in (60.0, 75.0, 80.0, 90.0):
        if cand_soc >= start_soc + 8.0:
            targets.append((lbl["charge_to_opt"].format(soc=int(cand_soc)), cand_soc))
        if len(targets) >= 4:
            break
    if len(targets) < 4 and start_soc < 95.0:
        targets.append((lbl["charge_to_opt"].format(soc=95), 95.0))

    options: list[dict[str, Any]] = []
    for label, target_soc in targets[:4]:
        usable_kwh = max(0.0, ((target_soc - reserve_soc) / 100.0) * battery_kwh)
        reach_km = 0.0
        for i, pt in enumerate(enriched_points):
            if pt["cum_kwh"] <= usable_kwh:
                reach_km = pt["km"]
            else:
                if i > 0:
                    prev = enriched_points[i - 1]
                    dkwh = pt["cum_kwh"] - prev["cum_kwh"]
                    if dkwh > 0:
                        frac = max(0.0, min(1.0, (usable_kwh - prev["cum_kwh"]) / dkwh))
                        reach_km = prev["km"] + (pt["km"] - prev["km"]) * frac
                break
        unlocked = [s for s in evaluated if not s.get("is_destination") and s["req_start_soc"] <= target_soc]
        dest_item = next((s for s in evaluated if s.get("is_destination")), None)
        reaches_dest = bool(dest_item and dest_item["req_start_soc"] <= target_soc)
        furthest_name = (
            dest_item["name"]
            if reaches_dest and dest_item
            else (unlocked[-1]["name"] if unlocked else lbl["no_hub_in_reserve"])
        )
        add_kwh = round(max(0.0, ((target_soc - start_soc) / 100.0) * battery_kwh), 1)
        chg_min = estimate_charge_minutes(start_soc, target_soc, battery_kwh, max_vehicle_kw, max_vehicle_kw, custom_curve)
        options.append(
            {
                "label": label,
                "target_soc": round(target_soc, 1),
                "add_kwh": add_kwh,
                "charge_min": chg_min,
                "safe_range_km": round(reach_km),
                "reaches_dest": reaches_dest,
                "furthest_stop": furthest_name,
            }
        )

    return evaluated, options


def build_route_plan(
    *,
    from_place: str | None = None,
    from_lat: float | None = None,
    from_lon: float | None = None,
    to_place: str | None = None,
    to_lat: float | None = None,
    to_lon: float | None = None,
    soc: float = 50.0,
    consumption: float | None = None,
    reserve_soc: float | None = None,
    battery_kwh: float | None = None,
    max_charge_kw: float | None = None,
    corridor_km: float = 8.0,
    min_kw: int = 100,
    max_stops: int = 6,
    offline: bool = False,
    lang: str | None = None,
    profile_path: Path | None = None,
    cwd: Path | None = None,
    state_dir: Path | None = None,
    curated_hubs_path: Path | None = None,
    input_fixture: dict[str, Any] | None = None,
) -> dict[str, Any]:
    profile = resolve_vehicle_profile(explicit_profile=profile_path, cwd=cwd)
    eff_lang = (lang or profile["language"] or "en").lower().split("-")[0]
    batt = float(battery_kwh or profile["battery_kwh"])
    max_kw = float(max_charge_kw or profile["max_charge_kw"])
    cons = float(consumption if consumption is not None else profile["default_consumption"])
    res_soc = float(reserve_soc if reserve_soc is not None else profile["default_reserve_soc"])
    sdir = state_dir or resolve_state_dir()
    hubs_file = curated_hubs_path or (Path(profile["curated_hubs_path"]).expanduser() if profile.get("curated_hubs_path") else None)

    if input_fixture is not None:
        start = input_fixture["start"]
        end = input_fixture["end"]
        raw_profile = input_fixture["profile_points"]
        total_km = float(input_fixture.get("distance_km") or raw_profile[-1]["km"])
        duration_min = int(input_fixture.get("duration_min") or round(total_km / 95.0 * 60.0))
        route_source = str(input_fixture.get("route_source") or "fixture")
        energy = compute_energy_profile(raw_profile, cons, batt, soc)
        curated = input_fixture.get("curated_chargers")
        if curated is None:
            curated = load_curated_hubs_along_route(energy["points"], corridor_km=corridor_km, guide_path=hubs_file, lang=eff_lang)
        osm = input_fixture.get("osm_chargers") or []
    else:
        if from_lat is not None and from_lon is not None:
            start = {"label": from_place or f"{from_lat:.4f}, {from_lon:.4f}", "lat": float(from_lat), "lon": float(from_lon), "source": "gps"}
        elif from_place:
            start = geocode_place(from_place, sdir, lang=eff_lang)
        else:
            raise ValueError("Provide --from <place> or --from-lat/--from-lon.")

        if to_lat is not None and to_lon is not None:
            end = {"label": to_place or f"{to_lat:.4f}, {to_lon:.4f}", "lat": float(to_lat), "lon": float(to_lon), "source": "gps"}
        elif to_place:
            end = geocode_place(to_place, sdir, lang=eff_lang)
        else:
            raise ValueError("Provide --to <place> or --to-lat/--to-lon.")

        route = fetch_osrm_route(start["lat"], start["lon"], end["lat"], end["lon"])
        total_km = float(route["distance_km"])
        duration_min = int(route["duration_min"])
        route_source = route["source"]
        sampled = sample_route_points(route["points"], total_km, max_samples=80)
        elevs = [300.0] * len(sampled) if offline else fetch_elevations(sampled)
        raw_profile = [{**pt, "elev_m": elevs[i]} for i, pt in enumerate(sampled)]
        energy = compute_energy_profile(raw_profile, cons, batt, soc)
        curated = load_curated_hubs_along_route(energy["points"], corridor_km=corridor_km, guide_path=hubs_file, lang=eff_lang)
        osm = [] if offline else fetch_osm_chargers_along_route(energy["points"], corridor_km=corridor_km, min_kw=min_kw)

    selected = merge_and_select_chargers(curated, osm, total_km, max_stops=max_stops)
    stops, options = evaluate_stops_and_options(
        energy["points"],
        selected,
        end["label"],
        float(end["lat"]),
        float(end["lon"]),
        start_soc=soc,
        reserve_soc=res_soc,
        battery_kwh=batt,
        max_vehicle_kw=max_kw,
        custom_curve=profile.get("charge_curve"),
        lang=eff_lang,
    )

    safe_range_km = options[0]["safe_range_km"] if options else 0
    dest_stop = next((s for s in stops if s.get("is_destination")), None)

    return {
        "title": f"{start['label']} → {end['label']}",
        "slug": _slugify(f"{start['label']}-{end['label']}"),
        "language": eff_lang,
        "profile_source": profile["source"],
        "vehicle": {
            "name": profile["name"],
            "battery_kwh": batt,
            "max_charge_kw": max_kw,
            "accent_color": profile["accent_color"],
        },
        "params": {
            "start_soc": round(soc, 1),
            "reserve_soc": round(res_soc, 1),
            "consumption_kwh_100": round(cons, 1),
            "corridor_km": corridor_km,
            "min_kw": min_kw,
        },
        "start": start,
        "end": end,
        "summary": {
            "distance_km": round(total_km, 1),
            "duration_min": duration_min,
            "total_energy_kwh": energy["total_energy_kwh"],
            "total_climb_m": energy["total_climb_m"],
            "total_descent_m": energy["total_descent_m"],
            "safe_range_km": safe_range_km,
            "dest_arrival_soc_now": dest_stop["arrival_soc_now"] if dest_stop else None,
            "dest_req_start_soc": dest_stop["req_start_soc"] if dest_stop else None,
            "route_source": route_source,
            "curated_count": sum(1 for s in stops if s.get("source") == "curated"),
            "osm_count": sum(1 for s in stops if s.get("source") == "osm"),
        },
        "peaks": energy["peaks"],
        "profile_points": energy["points"],
        "stops": stops,
        "charge_options": options,
    }


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (56, 189, 248)) -> tuple[int, int, int]:
    h = (hex_color or "").lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            pass
    return fallback


def _load_fonts() -> dict[str, Any]:
    from PIL import ImageFont

    regular_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Regular.ttf",
    ]
    bold_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Bold.ttf",
    ]
    reg = next((p for p in regular_paths if Path(p).is_file()), None)
    bold = next((p for p in bold_paths if Path(p).is_file()), None) or reg

    def _f(path: str | None, size: int) -> Any:
        return ImageFont.truetype(path, size=size) if path else ImageFont.load_default()

    return {
        "title": _f(bold, 38),
        "subtitle": _f(reg, 21),
        "h2": _f(bold, 24),
        "kpi_val": _f(bold, 28),
        "body": _f(reg, 20),
        "body_b": _f(bold, 20),
        "small": _f(reg, 17),
        "small_b": _f(bold, 17),
        "tiny": _f(reg, 15),
        "tiny_b": _f(bold, 15),
    }


def _clean_text(text: str) -> str:
    cleaned = "".join(ch for ch in (text or "") if ord(ch) < 0x2600 or (0x2600 <= ord(ch) <= 0x27BF and ch in "★✓▲"))
    return re.sub(r"\s+", " ", cleaned).strip()


def _truncate(text: str, max_chars: int) -> str:
    clean = _clean_text(text)
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1].rstrip() + "…"


def _draw_dashed_polyline(
    draw: Any,
    pts: list[tuple[float, float]],
    fill: tuple[int, ...],
    width: int = 3,
    dash_px: float = 12.0,
    gap_px: float = 8.0,
) -> None:
    if len(pts) < 2:
        return
    draw_on = True
    rem = dash_px
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len <= 0.1:
            continue
        pos = 0.0
        while pos < seg_len:
            step = min(rem, seg_len - pos)
            t0, t1 = pos / seg_len, (pos + step) / seg_len
            if draw_on:
                draw.line(
                    [(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0), (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)],
                    fill=fill,
                    width=width,
                )
            pos += step
            rem -= step
            if rem <= 0.01:
                draw_on = not draw_on
                rem = dash_px if draw_on else gap_px


def render_route_card_png(plan: dict[str, Any], output_path: Path) -> Path:
    from PIL import Image, ImageDraw

    lbl = _labels(plan.get("language", "en"))
    stops = plan.get("stops") or []
    options = plan.get("charge_options") or []
    profile_pts = plan.get("profile_points") or []
    summary = plan["summary"]
    params = plan["params"]
    veh = plan["vehicle"]

    row_h = 84
    stops_h = max(1, len(stops)) * row_h + 68
    W = 1080
    H = 225 + 420 + 24 + stops_h + 24 + 215 + 64

    bg = (11, 17, 32)
    panel = (19, 28, 49)
    panel_alt = (24, 36, 61)
    border = (42, 58, 90)
    text_main = (241, 245, 249)
    text_muted = (148, 163, 184)
    accent = _hex_to_rgb(veh.get("accent_color", DEFAULT_ACCENT_COLOR))
    cyan = (56, 189, 248)
    green = (34, 197, 94)
    amber = (245, 158, 11)
    red = (239, 68, 68)
    blue = (96, 165, 250)

    img = Image.new("RGBA", (W, H), bg + (255,))
    draw = ImageDraw.Draw(img, "RGBA")
    fonts = _load_fonts()
    pad = 36

    draw.rectangle([0, 0, W, 8], fill=accent + (255,))
    draw.text((pad, 26), _truncate(plan["title"], 44), font=fonts["title"], fill=text_main)
    sub = lbl["subtitle"].format(
        veh=veh["name"],
        batt=veh["battery_kwh"],
        cons=params["consumption_kwh_100"],
        res=params["reserve_soc"],
    )
    draw.text((pad, 74), sub, font=fonts["subtitle"], fill=text_muted)

    kpi_y, kpi_h, kpi_gap = 114, 88, 16
    kpi_w = (W - 2 * pad - 3 * kpi_gap) // 4
    dur_h, dur_m = divmod(int(summary["duration_min"]), 60)
    kpis = [
        (lbl["kpi_soc"], f"{params['start_soc']:.0f}%", cyan),
        (lbl["kpi_dist"], f"{summary['distance_km']:.0f} km ({dur_h}h {dur_m:02d}m)", text_main),
        (lbl["kpi_range"], f"~{summary['safe_range_km']:.0f} km", green if summary["safe_range_km"] >= summary["distance_km"] else amber),
        (lbl["kpi_climb"], f"+{summary['total_climb_m']} m • {summary['total_energy_kwh']:.0f} kWh", accent),
    ]
    for i, (k_lbl, val, col) in enumerate(kpis):
        x0 = pad + i * (kpi_w + kpi_gap)
        draw.rounded_rectangle([x0, kpi_y, x0 + kpi_w, kpi_y + kpi_h], radius=14, fill=panel, outline=border, width=1)
        draw.text((x0 + 16, kpi_y + 14), k_lbl, font=fonts["tiny_b"], fill=text_muted)
        draw.text((x0 + 16, kpi_y + 42), _truncate(val, 22), font=fonts["kpi_val"] if len(val) <= 12 else fonts["body_b"], fill=col)

    chart_y, chart_h = 224, 420
    draw.rounded_rectangle([pad, chart_y, W - pad, chart_y + chart_h], radius=18, fill=panel, outline=border, width=1)
    draw.text((pad + 20, chart_y + 16), lbl["panel_profile"], font=fonts["h2"], fill=text_main)

    leg_x, leg_y = W - pad - 420, chart_y + 22
    draw.rectangle([leg_x, leg_y + 6, leg_x + 18, leg_y + 12], fill=cyan)
    draw.text((leg_x + 24, leg_y), lbl["leg_now"], font=fonts["tiny"], fill=text_muted)
    draw.rectangle([leg_x + 108, leg_y + 6, leg_x + 126, leg_y + 12], fill=(accent[0], accent[1], accent[2], 180))
    draw.text((leg_x + 132, leg_y), lbl["leg_80"], font=fonts["tiny"], fill=text_muted)
    draw.rectangle([leg_x + 286, leg_y + 4, leg_x + 304, leg_y + 14], fill=(100, 116, 139, 140))
    draw.text((leg_x + 310, leg_y), lbl["leg_elev"], font=fonts["tiny"], fill=text_muted)

    px0, py0 = pad + 64, chart_y + 64
    px1, py1 = W - pad - 72, chart_y + chart_h - 54
    pw, ph = px1 - px0, py1 - py0

    total_km = max(1.0, float(summary["distance_km"]))
    elevs = [p["elev_m"] for p in profile_pts] or [0.0, 500.0]
    min_elev = max(0.0, min(elevs) - 60.0)
    max_elev = max(min_elev + 200.0, max(elevs) + 120.0)

    def x_of_km(km: float) -> float:
        return px0 + (max(0.0, min(total_km, km)) / total_km) * pw

    def y_of_soc(s: float) -> float:
        return py1 - (max(0.0, min(100.0, s)) / 100.0) * ph

    def y_of_elev(e: float) -> float:
        return py1 - max(0.0, min(1.0, (e - min_elev) / (max_elev - min_elev))) * (ph * 0.72)

    for pct in (0, 25, 50, 75, 100):
        yy = y_of_soc(pct)
        draw.line([(px0, yy), (px1, yy)], fill=(42, 58, 90, 140), width=1)
        draw.text((pad + 14, yy - 9), f"{pct:>3}%", font=fonts["tiny"], fill=text_muted)

    for frac, e_val in [(0.0, min_elev), (0.5, (min_elev + max_elev) / 2), (1.0, max_elev)]:
        yy = py1 - frac * (ph * 0.72)
        draw.text((px1 + 8, yy - 8), f"{int(round(e_val))}m", font=fonts["tiny"], fill=(100, 116, 139))

    if len(profile_pts) >= 2:
        poly = [(px0, py1)] + [(x_of_km(pt["km"]), y_of_elev(pt["elev_m"])) for pt in profile_pts] + [(px1, py1)]
        draw.polygon(poly, fill=(71, 85, 105, 85))
        draw.line(poly[1:-1], fill=(148, 163, 184, 150), width=2)

    res_y = y_of_soc(float(params["reserve_soc"]))
    for x in range(int(px0), int(px1), 16):
        draw.line([(x, res_y), (min(int(px1), x + 9), res_y)], fill=(245, 158, 11, 200), width=2)
    draw.text((px0 + 6, res_y - 20), lbl["reserve_lbl"].format(res=params["reserve_soc"]), font=fonts["tiny_b"], fill=amber)

    if float(params["start_soc"]) < 75.0 and len(profile_pts) >= 2:
        batt = float(veh["battery_kwh"])
        ghost_pts: list[tuple[float, float]] = []
        for i, pt in enumerate(profile_pts):
            s80 = 80.0 - (pt["cum_kwh"] / batt) * 100.0
            if s80 >= 0.0:
                ghost_pts.append((x_of_km(pt["km"]), y_of_soc(s80)))
            else:
                if i > 0:
                    prev = profile_pts[i - 1]
                    prev_s80 = 80.0 - (prev["cum_kwh"] / batt) * 100.0
                    if prev_s80 > 0.0:
                        frac = prev_s80 / (prev_s80 - s80)
                        zero_km = prev["km"] + (pt["km"] - prev["km"]) * frac
                        ghost_pts.append((x_of_km(zero_km), y_of_soc(0.0)))
                break
        _draw_dashed_polyline(draw, ghost_pts, fill=(accent[0], accent[1], accent[2], 210), width=3)

    if len(profile_pts) >= 2:
        for i in range(1, len(profile_pts)):
            p0, p1 = profile_pts[i - 1], profile_pts[i]
            if p0["soc_now"] <= 0 and p1["soc_now"] <= 0:
                continue
            col = cyan if p1["soc_now"] >= float(params["reserve_soc"]) else (amber if p1["soc_now"] >= 5.0 else red)
            draw.line(
                [(x_of_km(p0["km"]), y_of_soc(p0["soc_now"])), (x_of_km(p1["km"]), y_of_soc(p1["soc_now"]))],
                fill=col,
                width=4,
            )

    for pk in plan.get("peaks") or []:
        pkx, pky = x_of_km(float(pk["km"])), y_of_elev(float(pk["elev_m"]))
        draw.ellipse([pkx - 4, pky - 4, pkx + 4, pky + 4], fill=amber)
        draw.text((pkx - 24, pky - 22), f"▲{pk['elev_m']}m", font=fonts["tiny"], fill=(253, 224, 71))

    status_color = {"reachable": green, "tight": amber, "charge_needed": blue, "multi_stop": red}
    for st in stops:
        sx = x_of_km(float(st["route_km"]))
        col = status_color.get(st["status"], cyan)
        draw.line([(sx, py0 + 8), (sx, py1)], fill=col + (90,), width=2)
        badge_y, r = py1 + 14, 13
        draw.ellipse([sx - r, badge_y - r, sx + r, badge_y + r], fill=col, outline=bg, width=2)
        tag = "★" if st.get("is_destination") else str(st["index"])
        draw.text((sx - (5 if len(tag) == 1 else 9), badge_y - 9), tag, font=fonts["tiny_b"], fill=bg)

    for i in range(6):
        km_val = total_km * (i / 5)
        draw.text((x_of_km(km_val) - 18, py1 + 31), f"{int(round(km_val))} km", font=fonts["tiny"], fill=text_muted)

    tbl_y = chart_y + chart_h + 24
    draw.rounded_rectangle([pad, tbl_y, W - pad, tbl_y + stops_h], radius=18, fill=panel, outline=border, width=1)
    draw.text((pad + 20, tbl_y + 16), lbl["panel_stops"], font=fonts["h2"], fill=text_main)
    draw.text((W - pad - 310, tbl_y + 22), lbl["target_res"].format(res=params["reserve_soc"]), font=fonts["tiny"], fill=text_muted)

    ry = tbl_y + 56
    for i, st in enumerate(stops):
        row_bg = panel_alt if i % 2 == 0 else panel
        col = status_color.get(st["status"], cyan)
        draw.rounded_rectangle([pad + 16, ry, W - pad - 16, ry + row_h - 8], radius=12, fill=row_bg, outline=border, width=1)

        bx, by = pad + 42, ry + (row_h - 8) // 2
        draw.ellipse([bx - 16, by - 16, bx + 16, by + 16], fill=col)
        tag = "★" if st.get("is_destination") else str(st["index"])
        draw.text((bx - (6 if len(tag) == 1 else 10), by - 10), tag, font=fonts["small_b"], fill=bg)

        draw.text((pad + 72, ry + 10), _truncate(st["name"], 34), font=fonts["body_b"], fill=text_main)
        meta_parts = [f"{st['route_km']:.0f} km", lbl["elev_unit"].format(elev=st["elev_m"])]
        if st.get("max_kw"):
            meta_parts.append(f"{st['max_kw']} kW")
        if st.get("payment"):
            meta_parts.append(_truncate(st["payment"], 20))
        if st.get("bike_rating") == "green":
            meta_parts.append(lbl["bike_ok"])
        elif st.get("bike_rating") == "red":
            meta_parts.append(lbl["bike_warn"])
        draw.text((pad + 72, ry + 40), _truncate(" • ".join(meta_parts), 52), font=fonts["small"], fill=text_muted)

        rx = W - pad - 365
        arr = float(st["arrival_soc_now"])
        arr_txt = lbl["now_arr"].format(pct=max(0, round(arr))) if arr > -0.5 else lbl["now_short"].format(pct=abs(round(arr)))
        draw.text((rx, ry + 11), arr_txt, font=fonts["small_b"], fill=col)

        if st["status"] == "reachable":
            act_txt, act_col = lbl["reach_no_chg"], green
        elif st["status"] == "multi_stop":
            act_txt, act_col = lbl["multi_stop"].format(req=st["req_start_soc"]), red
        else:
            act_txt = lbl["charge_action"].format(to=st["charge_to_soc"], kwh=st["add_kwh"], min=st["charge_min"])
            act_col = text_main
        draw.text((rx, ry + 39), act_txt, font=fonts["small"], fill=act_col)
        ry += row_h

    opt_y, opt_h = tbl_y + stops_h + 24, 215
    draw.rounded_rectangle([pad, opt_y, W - pad, opt_y + opt_h], radius=18, fill=panel, outline=border, width=1)
    draw.text((pad + 20, opt_y + 16), lbl["panel_opts"], font=fonts["h2"], fill=text_main)

    if options:
        gap = 14
        card_w = (W - 2 * pad - 40 - (len(options) - 1) * gap) // len(options)
        cy, ch = opt_y + 58, 138
        for i, opt in enumerate(options):
            cx = pad + 20 + i * (card_w + gap)
            hi_border = accent if opt.get("reaches_dest") else border
            draw.rounded_rectangle([cx, cy, cx + card_w, cy + ch], radius=12, fill=panel_alt, outline=hi_border, width=2 if opt.get("reaches_dest") else 1)
            draw.text((cx + 14, cy + 12), opt["label"], font=fonts["body_b"], fill=cyan if i == 0 else text_main)
            time_line = "0 min • +0 kWh" if opt["charge_min"] == 0 else f"~{opt['charge_min']} min • +{opt['add_kwh']:.0f} kWh"
            draw.text((cx + 14, cy + 42), time_line, font=fonts["small"], fill=amber if opt["charge_min"] > 25 else green)
            draw.text((cx + 14, cy + 70), lbl["range_lbl"].format(km=opt["safe_range_km"]), font=fonts["small_b"], fill=text_main)
            draw.text((cx + 14, cy + 100), _truncate(f"→ {opt['furthest_stop']}", 24), font=fonts["tiny"], fill=text_muted)

    fy = opt_y + opt_h + 18
    footer = lbl["footer"].format(cur=summary["curated_count"], osm=summary["osm_count"], batt=veh["battery_kwh"])
    draw.text((pad, fy), footer, font=fonts["tiny"], fill=text_muted)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(output_path, format="PNG", optimize=True)
    return output_path


def format_text_summary(plan: dict[str, Any], image_path: Path | None = None) -> str:
    lbl = _labels(plan.get("language", "en"))
    s, p = plan["summary"], plan["params"]
    dur_h, dur_m = divmod(int(s["duration_min"]), 60)
    lines = [
        lbl["txt_header"].format(title=plan["title"]),
        lbl["txt_meta"].format(veh=plan["vehicle"]["name"], batt=plan["vehicle"]["battery_kwh"], soc=p["start_soc"], cons=p["consumption_kwh_100"]),
        lbl["txt_stats"].format(km=s["distance_km"], h=dur_h, m=dur_m, climb=s["total_climb_m"], kwh=s["total_energy_kwh"], rng=s["safe_range_km"]),
        "",
        lbl["txt_stops_hdr"].format(res=p["reserve_soc"]),
    ]
    for st in plan["stops"]:
        icon = {"reachable": "🟢", "tight": "🟡", "charge_needed": "🔵", "multi_stop": "🔴"}.get(st["status"], "⚪")
        if st["status"] == "reachable":
            req = lbl["txt_reach_now"].format(arr=st["arrival_soc_now"])
        elif st["status"] == "multi_stop":
            req = lbl["txt_multi"].format(req=st["req_start_soc"])
        else:
            req = lbl["txt_chg"].format(to=st["charge_to_soc"], kwh=st["add_kwh"], min=st["charge_min"])
        lines.append(
            f"{icon} #{st['index']} {st['name']} ({st['route_km']:.0f} km, {st['elev_m']} m) — {req}\n"
            f"   📍 [Google Maps]({st['maps_url']})"
        )
    if image_path is not None:
        lines.append("")
        lines.append(f"MEDIA:{image_path}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Universal EV Route Planner & Cockpit PNG Generator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", help="Plan an EV route and render a visual cockpit PNG card")
    p_plan.add_argument("--from", dest="from_place", help="Start place name")
    p_plan.add_argument("--from-lat", type=float, help="Start latitude")
    p_plan.add_argument("--from-lon", type=float, help="Start longitude")
    p_plan.add_argument("--to", dest="to_place", help="Destination place name")
    p_plan.add_argument("--to-lat", type=float, help="Destination latitude")
    p_plan.add_argument("--to-lon", type=float, help="Destination longitude")
    p_plan.add_argument("--soc", type=float, required=True, help="Current battery SoC in percent (1-100)")
    p_plan.add_argument("--consumption", type=float, help="Base consumption kWh/100 km")
    p_plan.add_argument("--reserve-soc", type=float, help="Arrival reserve buffer SoC %%")
    p_plan.add_argument("--battery-kwh", type=float, help="Override usable battery kWh")
    p_plan.add_argument("--max-charge-kw", type=float, help="Override vehicle peak DC charging power kW")
    p_plan.add_argument("--corridor-km", type=float, default=8.0, help="Max off-route distance for chargers (km)")
    p_plan.add_argument("--min-kw", type=int, default=100, help="Minimum DC charger power in kW")
    p_plan.add_argument("--max-stops", type=int, default=6, help="Maximum charger stops to display")
    p_plan.add_argument("--lang", help="UI language override (en, cs)")
    p_plan.add_argument("--profile", help="Explicit path to profile.json")
    p_plan.add_argument("--cwd", help="Workspace directory for layered profile lookup")
    p_plan.add_argument("--curated-hubs", help="Optional local curated hubs JSON file")
    p_plan.add_argument("--output-png", help="Output PNG file path")
    p_plan.add_argument("--no-png", action="store_true", help="Skip PNG rendering")
    p_plan.add_argument("--offline", action="store_true", help="Do not call external elevation/Overpass APIs")
    p_plan.add_argument("--input-json", help="Load route fixture JSON instead of calling live APIs")
    p_plan.add_argument("--state-dir", help="Override state/cache directory")
    p_plan.add_argument("--json", action="store_true", help="Output JSON instead of text summary")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "plan":
        if not (1.0 <= args.soc <= 100.0):
            print("Error: --soc must be between 1 and 100.", file=sys.stderr)
            return 2
        if args.reserve_soc is not None and not (0.0 <= args.reserve_soc < 50.0):
            print("Error: --reserve-soc must be between 0 and 49.", file=sys.stderr)
            return 2

        state_dir = resolve_state_dir(args.state_dir)
        fixture = json.loads(Path(args.input_json).read_text(encoding="utf-8")) if args.input_json else None
        plan = build_route_plan(
            from_place=args.from_place,
            from_lat=args.from_lat,
            from_lon=args.from_lon,
            to_place=args.to_place,
            to_lat=args.to_lat,
            to_lon=args.to_lon,
            soc=args.soc,
            consumption=args.consumption,
            reserve_soc=args.reserve_soc,
            battery_kwh=args.battery_kwh,
            max_charge_kw=args.max_charge_kw,
            corridor_km=args.corridor_km,
            min_kw=args.min_kw,
            max_stops=args.max_stops,
            offline=args.offline,
            lang=args.lang,
            profile_path=Path(args.profile) if args.profile else None,
            cwd=Path(args.cwd) if args.cwd else None,
            state_dir=state_dir,
            curated_hubs_path=Path(args.curated_hubs) if args.curated_hubs else None,
            input_fixture=fixture,
        )

        img_path: Path | None = None
        if not args.no_png:
            if args.output_png:
                img_path = Path(args.output_png)
            else:
                ts_hash = hashlib.sha1(f"{plan['slug']}-{args.soc}-{plan['params']['consumption_kwh_100']}".encode()).hexdigest()[:6]
                img_path = state_dir / "ev_routes" / f"{plan['slug']}-{ts_hash}.png"
            render_route_card_png(plan, img_path)
            plan["image_path"] = str(img_path)

        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print(format_text_summary(plan, img_path))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
