#!/usr/bin/env python3
"""Automated tests for generic ai-skills-ev skills."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
SETUP_SKILL = SKILLS_DIR / "electric-travel-report-set-up"
REPORT_SKILL = SKILLS_DIR / "electric-travel-report"
APPLY_SCRIPT = SETUP_SKILL / "scripts" / "apply_profile.py"
RENDER_SCRIPT = REPORT_SKILL / "scripts" / "render_trip.py"
SAMPLE_TRIP = REPORT_SKILL / "examples" / "sample_trip.json"
SAMPLE_PROFILE = REPORT_SKILL / "examples" / "sample_profile.json"

SIMPLE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 100">'
    '<rect x="20" y="30" width="200" height="44" rx="14" fill="#0ea5e9"/>'
    '<circle cx="66" cy="76" r="16" fill="#1e293b"/>'
    '<circle cx="174" cy="76" r="16" fill="#1e293b"/>'
    "</svg>"
)


def parse_frontmatter(md_path: Path) -> dict[str, str]:
    text = md_path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        raise AssertionError(f"Missing YAML frontmatter in {md_path}")
    block = m.group(1)
    name_m = re.search(r"^name:\s*(.+)$", block, re.MULTILINE)
    desc_m = re.search(r"^description:\s*(.*(?:\n[ \t]+.*)*)", block, re.MULTILINE)
    if not name_m or not desc_m:
        raise AssertionError(f"Frontmatter missing name/description in {md_path}")
    desc_raw = desc_m.group(1).strip()
    desc = " ".join(line.strip() for line in desc_raw.splitlines() if line.strip() not in (">-", ">", "|", "|-"))
    return {"name": name_m.group(1).strip(), "description": desc}


def extract_inline_script(html_text: str) -> str:
    m = re.search(r"<script>([\s\S]*)</script>", html_text)
    if not m:
        raise AssertionError("Rendered HTML has no inline <script> block")
    return m.group(1)


def make_czech_six_stop_profile_and_trip() -> tuple[dict, dict]:
    profile = {
        "configured": True,
        "ownerName": "Test Driver",
        "vehicle": {
            "name": "Rodinný elektromobil",
            "accentColor": "#259b89",
            "imagePath": "",
            "chargePortSide": "rear",
            "batteryKwh": 82,
            "cabinStatusText": "21,0 °C AUTO • ECO",
        },
        "locale": {"language": "cs", "decimalSep": ",", "thousandsSep": " "},
        "currency": {
            "code": "CZK",
            "symbol": "Kč",
            "position": "suffix",
            "decimals": 0,
            "homeRatePerKwh": 3.0,
            "homeStartKwhDefault": 70,
        },
        "units": {
            "distance": "km",
            "speed": "km/h",
            "consumption": "kWh/100 km",
            "elevation": "m",
            "temp": "°C",
        },
        "animation": {"defaultAspect": "16x9", "pacing": "relaxed", "musicEnabled": True},
        "publishing": {"mode": "local", "outputDir": "./output", "navLinks": [], "footerLinks": []},
    }
    stops = [
        {"chip": "Start", "name": "City A", "city": "CZ", "country": "CZ", "lat": 50.0, "lon": 14.2, "elev": 350, "timeStr": "04:15", "tempC": 1.0, "cumKm": 0, "cumMin": 0},
        {"chip": "1 Stop", "name": "Charger 1", "city": "AT", "country": "AT", "lat": 48.5, "lon": 14.5, "elev": 560, "timeStr": "06:50", "tempC": -1.5, "legKm": 220, "legMin": 155, "legSpeed": 85, "legCons": 28.0, "cumKm": 220, "cumMin": 155, "cumSpeed": 85, "cumCons": 28.0, "chargeKwh": 50.0, "chargeMin": 24, "avgKw": 125, "operator": "FastNet A", "powerTag": "300 kW", "cost": 780, "estBadge": "~odhad", "note": "Test </script> escape"},
        {"chip": "2 Stop", "name": "Charger 2", "city": "AT", "country": "AT", "lat": 47.5, "lon": 14.5, "elev": 710, "timeStr": "08:55", "tempC": 7.5, "legKm": 160, "legMin": 108, "legSpeed": 89, "legCons": 25.5, "cumKm": 380, "cumMin": 263, "cumSpeed": 87, "cumCons": 26.9, "chargeKwh": 44.0, "chargeMin": 22, "chargeMinEst": True, "operator": "FastNet B", "cost": 445, "altCostText": "18,15 €"},
        {"chip": "3 Stop", "name": "Charger 3", "city": "SI", "country": "SI", "lat": 46.6, "lon": 15.6, "elev": 275, "timeStr": "11:15", "tempC": 12.5, "legKm": 155, "legMin": 107, "legSpeed": 87, "legCons": 24.3, "cumKm": 535, "cumMin": 370, "cumSpeed": 87, "cumCons": 26.2, "chargeKwh": 50.0, "chargeMin": 24, "chargeMinEst": True, "operator": "FastNet B", "cost": 540},
        {"chip": "4 Stop", "name": "Charger 4", "city": "HR", "country": "HR", "lat": 45.7, "lon": 15.7, "elev": 140, "timeStr": "12:55", "tempC": 12.0, "legKm": 140, "legMin": 90, "legSpeed": 93, "legCons": 26.6, "cumKm": 675, "cumMin": 460, "cumSpeed": 88, "cumCons": 26.3, "chargeKwh": 32.0, "chargeMin": 18, "chargeMinEst": True, "operator": "FastNet C", "cost": 750},
        {"chip": "5 Stop", "name": "Charger 5", "city": "HR", "country": "HR", "lat": 44.5, "lon": 15.4, "elev": 565, "timeStr": "14:40", "tempC": 8.5, "legKm": 165, "legMin": 88, "legSpeed": 112, "legCons": 32.0, "cumKm": 840, "cumMin": 548, "cumSpeed": 92, "cumCons": 27.4, "chargeKwh": 70.0, "chargeMin": 38, "chargeMinEst": True, "operator": "FastNet B", "cost": 720},
        {"chip": "6 Stop", "name": "Charger 6", "city": "HR", "country": "HR", "lat": 43.6, "lon": 16.6, "elev": 310, "timeStr": "17:30", "tempC": 14.0, "legKm": 200, "legMin": 105, "legSpeed": 114, "legCons": 29.5, "cumKm": 1040, "cumMin": 653, "cumSpeed": 96, "cumCons": 27.8, "chargeKwh": 71.0, "chargeMin": 38, "chargeMinEst": True, "operator": "FastNet B", "cost": 730},
        {"chip": "Cíl", "name": "City B", "city": "HR", "country": "HR", "lat": 43.0, "lon": 17.2, "elev": 10, "timeStr": "19:45", "tempC": 15.0, "legKm": 180, "legMin": 120, "legSpeed": 90, "legCons": 24.5, "cumKm": 1220, "cumMin": 818, "cumSpeed": 89, "cumCons": 27.3},
    ]
    trip = {
        "title": "City A → City B",
        "subtitle": "Zimní cesta elektromobilem",
        "date": "2026-12-19",
        "countriesLine": "CZ → AT → SI → HR",
        "stops": stops,
    }
    return profile, trip


def make_direct_zero_stop_trip() -> tuple[dict, dict]:
    profile = {
        "configured": True,
        "vehicle": {
            "name": "Commuter EV",
            "accentColor": "#dc2626",
            "imagePath": "",
            "chargePortSide": "front",
        },
        "locale": {"language": "en", "decimalSep": ".", "thousandsSep": ","},
        "currency": {"code": "USD", "symbol": "$", "position": "prefix", "decimals": 2},
        "units": {"distance": "mi", "speed": "mph", "consumption": "kWh/100 mi", "elevation": "ft", "temp": "°F"},
        "animation": {"defaultAspect": "9x16", "pacing": "fast", "musicEnabled": False},
    }
    trip = {
        "title": "San Francisco → Monterey",
        "date": "2026-09-05",
        "stops": [
            {"name": "San Francisco", "country": "US", "lat": 37.7749, "lon": -122.4194, "elev": 52, "timeStr": "09:00", "tempC": 62, "cumKm": 0, "cumMin": 0},
            {"name": "Monterey", "country": "US", "lat": 36.6002, "lon": -121.8947, "elev": 26, "timeStr": "11:10", "tempC": 71, "legKm": 118, "legMin": 130, "legSpeed": 54, "legCons": 24.1, "cumKm": 118, "cumMin": 130, "cumSpeed": 54, "cumCons": 24.1},
        ],
    }
    return profile, trip


class TestSkillsStructure(unittest.TestCase):
    def test_skill_frontmatter_and_markers(self) -> None:
        for skill_dir in (SETUP_SKILL, REPORT_SKILL):
            md = skill_dir / "SKILL.md"
            self.assertTrue(md.is_file(), f"Missing {md}")
            fm = parse_frontmatter(md)
            self.assertEqual(fm["name"], skill_dir.name)
            self.assertTrue(len(fm["description"]) > 10)

        report_md = (REPORT_SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("<!-- PROFILE:START -->", report_md)
        self.assertIn("<!-- PROFILE:END -->", report_md)

    def test_default_profile_is_clean_unconfigured(self) -> None:
        profile = json.loads((REPORT_SKILL / "profile.json").read_text(encoding="utf-8"))
        self.assertFalse(profile["configured"])
        self.assertEqual(profile["dataSources"], [])
        self.assertNotIn("bodyStyle", profile["vehicle"])
        self.assertEqual(profile["vehicle"]["imagePath"], "")

    def test_skills_contain_no_car_types_or_brands(self) -> None:
        forbidden = re.compile(
            r"\b(bodyStyle|id\.?\s*buzz|volkswagen|skoda|enyaq|tesla|ionity|suv|sedan|hatchback|minivan)\b",
            re.IGNORECASE,
        )
        for path in SKILLS_DIR.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix in {".md", ".py", ".json", ".html"}:
                text = path.read_text(encoding="utf-8")
                match = forbidden.search(text)
                if match is not None:
                    self.fail(f"Found car-specific term {match.group(0)!r} in {path}")


class TestLayeredProfilesAndApply(unittest.TestCase):
    def test_workspace_scope_with_local_vehicle_image_keeps_skill_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "my-workspace"
            (ws / ".git").mkdir(parents=True)
            nested = ws / "sub" / "dir"
            nested.mkdir(parents=True)
            src_svg = tmp_path / "my_ev.svg"
            src_svg.write_text(SIMPLE_SVG, encoding="utf-8")

            custom_profile = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            custom_profile["vehicle"]["name"] = "My Generic EV"
            custom_profile["vehicle"]["accentColor"] = "#16a34a"
            custom_profile["dataSources"] = [
                {
                    "type": "google_sheet",
                    "name": "EV Cost Sheet",
                    "location": "https://example.com/sheet",
                    "tab": "charges",
                    "columns": {"date": "A", "kwh": "D", "cost": "F"},
                }
            ]
            in_json = tmp_path / "input_profile.json"
            in_json.write_text(json.dumps(custom_profile), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(APPLY_SCRIPT),
                    "--input", str(in_json),
                    "--scope", "workspace",
                    "--workspace", str(nested),
                    "--vehicle-image", str(src_svg),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["scope"], "workspace")
            self.assertEqual(out["render_validation"], "valid")

            ws_prof_dir = ws / ".agents" / "electric-travel-report"
            self.assertTrue((ws_prof_dir / "profile.json").is_file())
            self.assertTrue((ws_prof_dir / "PROFILE.md").is_file())
            self.assertTrue((ws_prof_dir / "vehicle.svg").is_file())
            ws_prof = json.loads((ws_prof_dir / "profile.json").read_text(encoding="utf-8"))
            self.assertEqual(ws_prof["vehicle"]["imagePath"], "vehicle.svg")

            # Repo's bundled profile remains untouched/unconfigured
            bundled = json.loads((REPORT_SKILL / "profile.json").read_text(encoding="utf-8"))
            self.assertFalse(bundled["configured"])

            # Layered lookup from nested dir resolves workspace profile
            res = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--resolve-profile", "--cwd", str(nested)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            resolved = json.loads(res.stdout)
            self.assertEqual(resolved["scope"], "workspace")
            self.assertEqual(Path(resolved["profile_path"]).resolve(), (ws_prof_dir / "profile.json").resolve())
            self.assertTrue(resolved["configured"])

    def test_user_scope_and_lookup_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            xdg = tmp_path / "xdg"
            empty_ws = tmp_path / "empty-ws"
            (empty_ws / ".git").mkdir(parents=True)
            in_json = tmp_path / "input.json"
            in_json.write_text(SAMPLE_PROFILE.read_text(encoding="utf-8"), encoding="utf-8")

            env = os.environ.copy()
            env["XDG_CONFIG_HOME"] = str(xdg)

            # Without user or workspace profile -> falls back to bundled
            r_bundled = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--resolve-profile", "--cwd", str(empty_ws)],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(r_bundled.returncode, 0, r_bundled.stderr)
            self.assertEqual(json.loads(r_bundled.stdout)["scope"], "bundled")

            # Apply to user scope
            p_user = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--scope", "user"],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(p_user.returncode, 0, p_user.stderr)
            self.assertTrue((xdg / "electric-travel-report" / "profile.json").is_file())
            self.assertTrue((xdg / "electric-travel-report" / "PROFILE.md").is_file())

            # Now empty_ws resolves user scope
            r_user = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--resolve-profile", "--cwd", str(empty_ws)],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(json.loads(r_user.stdout)["scope"], "user")

            # Explicit flag overrides user scope
            r_exp = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--resolve-profile", "--cwd", str(empty_ws), "--profile", str(in_json)],
                capture_output=True, text=True, env=env, check=False,
            )
            self.assertEqual(json.loads(r_exp.stdout)["scope"], "explicit")

    def test_skill_scope_on_temp_copy_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "electric-travel-report"
            shutil.copytree(REPORT_SKILL, target)
            orig_md = (target / "SKILL.md").read_text(encoding="utf-8")
            marker_tail = orig_md.split("<!-- PROFILE:END -->", 1)[1]

            in_json = Path(tmp) / "input.json"
            in_json.write_text(SAMPLE_PROFILE.read_text(encoding="utf-8"), encoding="utf-8")

            r1 = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--scope", "skill", "--target-skill-dir", str(target)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            md1 = (target / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("Sample Electric Vehicle", md1)
            self.assertTrue(md1.endswith(marker_tail))

            r2 = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--scope", "skill", "--target-skill-dir", str(target), "--preserve-timestamp"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(md1, (target / "SKILL.md").read_text(encoding="utf-8"))

    def test_rejects_invalid_accent_and_port_side(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            bad["vehicle"]["accentColor"] = "blue"
            bad["vehicle"]["chargePortSide"] = "roof"
            in_json = Path(tmp) / "bad.json"
            in_json.write_text(json.dumps(bad), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--dry-run"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("accentColor", proc.stderr)
            self.assertIn("chargePortSide", proc.stderr)


class TestRenderTrip(unittest.TestCase):
    def _render(self, tmp: Path, profile: dict | Path, trip: dict | Path, name: str) -> tuple[str, dict]:
        prof_path = profile if isinstance(profile, Path) else tmp / f"{name}_profile.json"
        if not isinstance(profile, Path):
            prof_path.write_text(json.dumps(profile), encoding="utf-8")
        trip_path = trip if isinstance(trip, Path) else tmp / f"{name}_trip.json"
        if not isinstance(trip, Path):
            trip_path.write_text(json.dumps(trip), encoding="utf-8")
        out_path = tmp / f"{name}.html"
        proc = subprocess.run(
            [sys.executable, str(RENDER_SCRIPT), "--trip", str(trip_path), "--profile", str(prof_path), "--output", str(out_path)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return out_path.read_text(encoding="utf-8"), json.loads(proc.stdout)

    def _assert_no_external_cdns(self, html_text: str) -> None:
        self.assertNotRegex(html_text, r'<script[^>]+src=["\']https?://')
        self.assertNotRegex(html_text, r'<link[^>]+href=["\']https?://')
        self.assertNotRegex(html_text, r'@import\s+url\(["\']?https?://')

    def _smoke_test_js(self, tmp: Path, html_text: str, name: str, expected_duration: float) -> None:
        js = extract_inline_script(html_text)
        js_path = tmp / f"{name}.js"
        js_path.write_text(js, encoding="utf-8")

        chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        harness = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
const expectedDur = Number(process.argv[2]);

function makeMockCtx() {
  const grad = { addColorStop() {} };
  const fn = () => {};
  return new Proxy({}, {
    get(_, prop) {
      if (prop === "createLinearGradient" || prop === "createRadialGradient") return () => grad;
      if (prop === "measureText") return (s) => ({ width: String(s).length * 8 });
      if (prop === "canvas") return { width: 1280, height: 720 };
      if (prop === "getLineDash") return () => [];
      return fn;
    },
    set(obj, prop, val) {
      if (typeof val === "number" && Number.isNaN(val)) {
        throw new Error(`NaN assigned to ctx.${String(prop)}`);
      }
      obj[prop] = val;
      return true;
    }
  });
}

function makeEl(id) {
  const listeners = {};
  return {
    id, value: "0", textContent: "", innerHTML: "", disabled: false, style: {}, dataset: {}, width: 1280, height: 720,
    options: [{ text: "" }, { text: "" }, { text: "" }],
    classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
    addEventListener(ev, cb) { (listeners[ev] ||= []).push(cb); },
    appendChild() {}, setAttribute() {}, removeAttribute() {},
    querySelectorAll() { return []; },
    getContext() { return makeMockCtx(); },
    captureStream() { return { getTracks: () => [], getVideoTracks: () => [] }; }
  };
}

const els = new Map();
const getEl = (id) => { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); };
const chips = [];
const sandbox = {
  console, Math, Number, String, Array, Object, Map, Set, Date, JSON, RegExp, parseInt, parseFloat, isFinite, isNaN,
  requestAnimationFrame: () => 1, cancelAnimationFrame: () => {}, setInterval: () => 1, clearInterval: () => {},
  performance: { now: () => 0 },
  document: {
    getElementById: getEl,
    createElement: (tag) => { const el = makeEl(tag); if (tag === "button") chips.push(el); return el; },
    querySelectorAll: (sel) => sel === ".chip-btn" ? chips : [],
    addEventListener() {}
  },
  window: { addEventListener() {}, devicePixelRatio: 1 }
};
sandbox.globalThis = sandbox;
vm.runInNewContext(code, sandbox);

const api = sandbox.window.tripPlayer;
if (!api) throw new Error("window.tripPlayer missing");
if (Math.abs(api.duration - expectedDur) > 0.05) {
  throw new Error(`Expected duration ${expectedDur}, got ${api.duration}`);
}

const times = new Set();
for (let t = 0; t <= api.duration; t += 1.0) times.add(Number(t.toFixed(2)));
for (const seg of api.segments || []) {
  times.add(seg.start);
  times.add(Math.max(0, Number((seg.end - 0.05).toFixed(2))));
  times.add(seg.end);
}
times.add(api.duration);

for (const aspect of ["16x9", "9x16"]) {
  api.setAspect(aspect);
  for (const t of times) {
    api.seekTo(t);
  }
}
console.log("SMOKE_OK", times.size, api.duration);
"""
        run = subprocess.run(
            ["node", "-e", harness, str(js_path), str(expected_duration)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(run.returncode, 0, f"{name} smoke test failed:\n{run.stderr}\n{run.stdout}")

    def test_embeds_local_svg_and_strips_image_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            svg_path = tmp / "vehicle.svg"
            svg_path.write_text(SIMPLE_SVG, encoding="utf-8")
            profile = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            profile["vehicle"]["imagePath"] = "vehicle.svg"
            html_text, meta = self._render(tmp, profile, SAMPLE_TRIP, "with_img")
            self.assertEqual(meta["status"], "ok")
            self.assertIn("data:image/svg+xml;base64,", html_text)
            self.assertNotIn('"imagePath"', html_text)
            self._assert_no_external_cdns(html_text)
            self._smoke_test_js(tmp, html_text, "with_img", meta["duration_sec"])

    def test_missing_local_image_fails_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            profile = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            profile["vehicle"]["imagePath"] = "does-not-exist.png"
            prof_path = tmp / "bad_img_prof.json"
            prof_path.write_text(json.dumps(profile), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--trip", str(SAMPLE_TRIP), "--profile", str(prof_path), "--validate-only"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("imagePath does not exist", proc.stderr)

    def test_czech_six_stops_and_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            profile, trip = make_czech_six_stop_profile_and_trip()
            html_text, meta = self._render(tmp, profile, trip, "czech_six")
            self.assertAlmostEqual(meta["duration_sec"], 82.0, places=1)
            self._assert_no_external_cdns(html_text)
            self.assertIn("<\\/script>", html_text)
            self.assertNotIn("Test </script> escape", html_text)
            self._smoke_test_js(tmp, html_text, "czech_six", meta["duration_sec"])

    def test_direct_zero_charging_stop_imperial_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            profile, trip = make_direct_zero_stop_trip()
            html_text, meta = self._render(tmp, profile, trip, "direct_mi")
            self.assertEqual(meta["stops_count"], 2)
            self._assert_no_external_cdns(html_text)
            self._smoke_test_js(tmp, html_text, "direct_mi", meta["duration_sec"])

    def test_rejects_non_monotonic_km_and_bad_coords(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            trip = json.loads(SAMPLE_TRIP.read_text(encoding="utf-8"))
            trip["stops"][2]["cumKm"] = 50
            trip["stops"][1]["lat"] = 123.0
            trip_path = tmp / "bad_trip.json"
            trip_path.write_text(json.dumps(trip), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(RENDER_SCRIPT), "--trip", str(trip_path), "--validate-only"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("monotonically", proc.stderr)
            self.assertIn("lat out of range", proc.stderr)


if __name__ == "__main__":
    unittest.main()
