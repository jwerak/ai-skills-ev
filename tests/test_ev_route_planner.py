import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "ev-route-planner"
SCRIPT_PATH = SKILL_DIR / "scripts" / "ev_route_planner.py"
SAMPLE_FIXTURE = SKILL_DIR / "examples" / "sample_route_fixture.json"
APPLY_PROFILE_PATH = REPO_ROOT / "skills" / "electric-travel-report-set-up" / "scripts" / "apply_profile.py"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestEvRoutePlanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_mod("ai_skills_ev_route_planner", SCRIPT_PATH)
        cls.apply_mod = _load_mod("ai_skills_ev_apply_profile", APPLY_PROFILE_PATH)

    def test_skill_md_is_generic_and_complete(self) -> None:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: ev-route-planner", text)
        self.assertIn("electric-travel-report-set-up", text)
        self.assertIn("Google Maps", text)
        self.assertNotIn("ID. Buzz", text)
        self.assertNotIn("veverak.net", text)

    def test_dc_charge_curve_scales_and_tapers(self) -> None:
        fast = self.mod.estimate_charge_minutes(20.0, 50.0, battery_kwh=75.0, station_max_kw=150.0, max_vehicle_kw=150.0)
        slow = self.mod.estimate_charge_minutes(65.0, 95.0, battery_kwh=75.0, station_max_kw=150.0, max_vehicle_kw=150.0)
        self.assertGreater(slow, fast * 2)
        self.assertEqual(self.mod.estimate_charge_minutes(60.0, 60.0), 0)

    def test_layered_profile_and_en_cs_rendering(self) -> None:
        fixture = json.loads(SAMPLE_FIXTURE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # English default fallback (no personal profile)
            plan_en = self.mod.build_route_plan(
                soc=42.0,
                cwd=tmp_path,
                state_dir=tmp_path / "state",
                input_fixture=fixture,
                lang="en",
            )
            self.assertEqual(plan_en["title"], "Munich → Bolzano")
            self.assertEqual(plan_en["language"], "en")
            self.assertGreater(plan_en["summary"]["total_climb_m"], 800)
            png_en = tmp_path / "en.png"
            self.mod.render_route_card_png(plan_en, png_en)
            with Image.open(png_en) as im:
                self.assertEqual(im.format, "PNG")
                self.assertEqual(im.width, 1080)
            summary_en = self.mod.format_text_summary(plan_en, png_en)
            self.assertIn("[Google Maps](https://maps.google.com/?q=", summary_en)
            self.assertIn("MEDIA:", summary_en)

            # Custom Czech profile with routing section
            custom_profile = tmp_path / "profile.json"
            custom_profile.write_text(
                json.dumps(
                    {
                        "configured": True,
                        "vehicle": {
                            "name": "Family EV 82",
                            "batteryKwh": 82,
                            "maxChargeKw": 175,
                            "accentColor": "#259b89",
                        },
                        "locale": {"language": "cs"},
                        "currency": {"symbol": "Kč", "position": "suffix"},
                        "units": {"distance": "km"},
                        "routing": {
                            "defaultConsumptionKwh100": 24.5,
                            "defaultReserveSoc": 12,
                        },
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(self.apply_mod.validate_profile(json.loads(custom_profile.read_text())), [])
            plan_cs = self.mod.build_route_plan(
                soc=42.0,
                profile_path=custom_profile,
                state_dir=tmp_path / "state",
                input_fixture=fixture,
            )
            self.assertEqual(plan_cs["language"], "cs")
            self.assertEqual(plan_cs["vehicle"]["name"], "Family EV 82")
            self.assertEqual(plan_cs["vehicle"]["battery_kwh"], 82.0)
            self.assertEqual(plan_cs["params"]["consumption_kwh_100"], 24.5)
            self.assertEqual(plan_cs["params"]["reserve_soc"], 12.0)
            png_cs = tmp_path / "cs.png"
            self.mod.render_route_card_png(plan_cs, png_cs)
            self.assertTrue(png_cs.is_file())


if __name__ == "__main__":
    unittest.main()
