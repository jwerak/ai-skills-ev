#!/usr/bin/env python3
"""Automated tests for ai-skills-ev skills."""

from __future__ import annotations

import json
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


def make_czech_van_profile_and_trip() -> tuple[dict, dict]:
    profile = {
        "configured": True,
        "ownerName": "Test Family",
        "vehicle": {
            "name": "VW ID. Buzz LWB",
            "bodyStyle": "van",
            "primaryColor": "#259b89",
            "twoTone": True,
            "roofColor": "#f8fafc",
            "chargePortSide": "rear",
            "batteryKwh": 86,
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
        {"chip": "Start", "name": "Praha", "city": "CZ", "country": "CZ", "lat": 50.03, "lon": 14.20, "elev": 370, "timeStr": "04:14", "tempC": 1.0, "cumKm": 0, "cumMin": 0},
        {"chip": "1 Freistadt", "name": "Freistadt", "city": "AT", "country": "AT", "lat": 48.51, "lon": 14.50, "elev": 560, "timeStr": "06:52", "tempC": -1.5, "legKm": 224, "legMin": 156, "legSpeed": 85, "legCons": 28.4, "cumKm": 224, "cumMin": 156, "cumSpeed": 85, "cumCons": 28.4, "chargeKwh": 50.57, "chargeMin": 24, "avgKw": 126, "operator": "PRE · SMATRICS", "powerTag": "300 kW", "cost": 783.23, "estBadge": "~odhad", "note": "Test </script> escape"},
        {"chip": "2 Trieben", "name": "Trieben", "city": "AT", "country": "AT", "lat": 47.49, "lon": 14.49, "elev": 710, "timeStr": "08:57", "tempC": 7.5, "legKm": 161, "legMin": 109, "legSpeed": 89, "legCons": 25.8, "cumKm": 385, "cumMin": 265, "cumSpeed": 86, "cumCons": 27.3, "chargeKwh": 44.27, "chargeMin": 22, "chargeMinEst": True, "operator": "Elli · IONITY", "cost": 444.44, "altCostText": "18,15 €"},
        {"chip": "3 Maribor", "name": "Maribor", "city": "SI", "country": "SI", "lat": 46.61, "lon": 15.67, "elev": 275, "timeStr": "11:17", "tempC": 12.5, "legKm": 156, "legMin": 107, "legSpeed": 87, "legCons": 24.3, "cumKm": 541, "cumMin": 372, "cumSpeed": 87, "cumCons": 26.4, "chargeKwh": 50.13, "chargeMin": 24, "chargeMinEst": True, "operator": "Elli · IONITY", "cost": 540.19},
        {"chip": "4 Desinec", "name": "Donji Desinec", "city": "HR", "country": "HR", "lat": 45.69, "lon": 15.70, "elev": 140, "timeStr": "12:55", "tempC": 12.0, "legKm": 137, "legMin": 89, "legSpeed": 92, "legCons": 26.6, "cumKm": 678, "cumMin": 461, "cumSpeed": 88, "cumCons": 26.5, "chargeKwh": 32.0, "chargeMin": 18, "chargeMinEst": True, "operator": "Elli", "cost": 753.96},
        {"chip": "5 Gospić", "name": "Gospić", "city": "HR", "country": "HR", "lat": 44.55, "lon": 15.37, "elev": 565, "timeStr": "14:37", "tempC": 8.5, "legKm": 167, "legMin": 88, "legSpeed": 113, "legCons": 32.5, "cumKm": 845, "cumMin": 549, "cumSpeed": 92, "cumCons": 27.7, "chargeKwh": 70.39, "chargeMin": 38, "chargeMinEst": True, "operator": "Elli · IONITY", "cost": 723.84},
        {"chip": "6 Dugopolje", "name": "Dugopolje", "city": "HR", "country": "HR", "lat": 43.58, "lon": 16.60, "elev": 310, "timeStr": "17:29", "tempC": 14.0, "legKm": 203, "legMin": 105, "legSpeed": 115, "legCons": 29.5, "cumKm": 1048, "cumMin": 654, "cumSpeed": 96, "cumCons": 28.0, "chargeKwh": 70.94, "chargeMin": 38, "chargeMinEst": True, "operator": "Elli · IONITY", "cost": 729.47},
        {"chip": "Cíl", "name": "Orebić", "city": "HR", "country": "HR", "lat": 42.98, "lon": 17.18, "elev": 10, "timeStr": "19:44", "tempC": 15.0, "legKm": 183, "legMin": 120, "legSpeed": 91, "legCons": 24.5, "cumKm": 1231, "cumMin": 819, "cumSpeed": 89, "cumCons": 27.5},
    ]
    trip = {
        "title": "Praha → Orebić",
        "subtitle": "Zimní cesta do Chorvatska",
        "date": "2026-12-19",
        "countriesLine": "CZ → AT → SI → HR",
        "stops": stops,
    }
    return profile, trip


def make_direct_zero_stop_trip() -> tuple[dict, dict]:
    profile = {
        "configured": True,
        "vehicle": {
            "name": "Electric Sedan",
            "bodyStyle": "sedan",
            "primaryColor": "#dc2626",
            "twoTone": False,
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


class TestApplyProfile(unittest.TestCase):
    def test_apply_profile_updates_copy_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "electric-travel-report"
            shutil.copytree(REPORT_SKILL, target)
            orig_md = (target / "SKILL.md").read_text(encoding="utf-8")
            marker_tail = orig_md.split("<!-- PROFILE:END -->", 1)[1]

            custom_profile = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            custom_profile["vehicle"]["name"] = "Skoda Enyaq 85"
            custom_profile["vehicle"]["primaryColor"] = "#16a34a"
            custom_profile["vehicle"]["twoTone"] = True
            custom_profile["vehicle"]["roofColor"] = "#0f172a"
            custom_profile["dataSources"] = [
                {
                    "type": "google_sheet",
                    "name": "Family EV Sheet",
                    "location": "https://example.com/sheet",
                    "tab": "charges",
                    "columns": {"date": "A", "kwh": "D", "cost": "F"},
                }
            ]
            custom_profile["publishing"]["mode"] = "static_site"

            in_json = Path(tmp) / "input_profile.json"
            in_json.write_text(json.dumps(custom_profile), encoding="utf-8")

            r1 = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--target-skill-dir", str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            out1 = json.loads(r1.stdout)
            self.assertEqual(out1["render_validation"], "valid")

            written_profile = json.loads((target / "profile.json").read_text(encoding="utf-8"))
            self.assertTrue(written_profile["configured"])
            self.assertEqual(written_profile["vehicle"]["name"], "Skoda Enyaq 85")

            md1 = (target / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("Skoda Enyaq 85", md1)
            self.assertIn("#16a34a", md1)
            self.assertIn("Family EV Sheet", md1)
            self.assertIn("date=A, kwh=D, cost=F", md1)
            self.assertIn("static_site", md1)
            self.assertTrue(md1.endswith(marker_tail))

            # Run a second time to verify idempotency
            r2 = subprocess.run(
                [
                    sys.executable,
                    str(APPLY_SCRIPT),
                    "--input",
                    str(in_json),
                    "--target-skill-dir",
                    str(target),
                    "--preserve-timestamp",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            md2 = (target / "SKILL.md").read_text(encoding="utf-8")
            self.assertEqual(md1, md2)

    def test_rejects_invalid_body_style_and_hex_color(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = json.loads(SAMPLE_PROFILE.read_text(encoding="utf-8"))
            bad["vehicle"]["bodyStyle"] = "spaceship"
            bad["vehicle"]["primaryColor"] = "blue"
            in_json = Path(tmp) / "bad.json"
            in_json.write_text(json.dumps(bad), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(APPLY_SCRIPT), "--input", str(in_json), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("bodyStyle", proc.stderr)
            self.assertIn("primaryColor", proc.stderr)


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
            capture_output=True,
            text=True,
            check=False,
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
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(run.returncode, 0, f"{name} smoke test failed:\n{run.stderr}\n{run.stdout}")

    def test_sample_trip_default_profile_and_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            html_text, meta = self._render(tmp, REPORT_SKILL / "profile.json", SAMPLE_TRIP, "sample_default")
            self.assertEqual(meta["status"], "ok")
            self.assertEqual(meta["stops_count"], 4)
            self.assertAlmostEqual(meta["duration_sec"], 39.6, places=1)
            self._assert_no_external_cdns(html_text)
            self._smoke_test_js(tmp, html_text, "sample_default", meta["duration_sec"])

    def test_czech_two_tone_van_six_stops_and_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_s:
            tmp = Path(tmp_s)
            profile, trip = make_czech_van_profile_and_trip()
            html_text, meta = self._render(tmp, profile, trip, "czech_van")
            self.assertAlmostEqual(meta["duration_sec"], 82.0, places=1)
            self._assert_no_external_cdns(html_text)
            self.assertIn("<\\/script>", html_text)
            self.assertNotIn("Test </script> escape", html_text)
            self._smoke_test_js(tmp, html_text, "czech_van", meta["duration_sec"])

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
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("monotonically", proc.stderr)
            self.assertIn("lat out of range", proc.stderr)


if __name__ == "__main__":
    unittest.main()
