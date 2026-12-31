import unittest
from pathlib import Path
from ancient_arena.icon_matcher import IconMatcher

APP = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "real_capture"

class RealCaptureIconRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = IconMatcher(APP / "data" / "icon_library")

    def test_reference_library_loaded(self):
        self.assertTrue(self.matcher.ready)
        self.assertGreaterEqual(len(self.matcher.entries), 300)

    def test_real_duel_capture_high_confidence_matches(self):
        expected = {
            "player_A_ability_0.png": ("ability", "juggernaut_blade_fury"),
            "player_B_ability_2.png": ("ability", "templar_assassin_psi_blades"),
            "player_A_item_0.png": ("item", "item_blade_mail"),
            "player_A_item_3.png": ("item", "shivas_guard_2"),
            "player_A_item_4.png": ("item", "kaya_2_lua"),
            "player_A_item_5.png": ("item", "torture_pipe_1_datadriven"),
            "player_A_item_7.png": ("item", "item_enhancement_feverish"),
            "player_B_item_0.png": ("item", "item_enhancement_feverish"),
            "player_B_item_2.png": ("item", "item_blade_mail"),
            "player_B_item_4.png": ("item", "kaya_2_lua"),
        }
        for filename, (kind, name) in expected.items():
            with self.subTest(filename=filename):
                result = self.matcher.match(FIXTURES / filename, kind)
                self.assertEqual(result.name, name, (result.confidence, result.runner_up, result.margin))
                self.assertGreaterEqual(result.margin, self.matcher.min_margin)

    def test_empty_or_unknown_visual_does_not_get_a_name(self):
        from PIL import Image
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            blank = Path(td) / "blank.png"
            Image.new("RGB", (28, 28), (18, 18, 18)).save(blank)
            result = self.matcher.match(blank, "ability")
            self.assertIsNone(result.name)

if __name__ == "__main__":
    unittest.main()
