import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from ancient_arena.duel import DuelAnalyzer

class DuelAnalyzerIntegrationTests(unittest.TestCase):
    def test_builds_player_features_and_predicts_when_model_is_ready(self):
        data = {
            "ready": True,
            "feature_names": [
                "numeric:rating", "numeric:wave", "numeric:ability_count", "numeric:item_count",
                "hero:spectre", "hero:ogre_magi", "ability:juggernaut_blade_fury", "item:item_blade_mail",
            ],
            "weights": [0.2, 0.0, 0.0, 0.0, 0.5, -0.5, 0.7, 0.4],
            "intercept": 0.0,
            "rating_mean": 2500,
            "rating_std": 500,
            "wave_mean": 50,
            "wave_std": 20,
            "metrics": {"test_auc": 0.66, "samples": 900, "duels": 1800},
        }
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "model.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            analyzer = DuelAnalyzer(path)
            slot_a = SimpleNamespace(occupied=True, matched_name="juggernaut_blade_fury")
            item_a = SimpleNamespace(occupied=True, matched_name="item_blade_mail")
            slot_b = SimpleNamespace(occupied=True, matched_name="")
            item_b = SimpleNamespace(occupied=True, matched_name="")
            player_a = SimpleNamespace(hero_name="Spectre", rating=3000, abilities=[slot_a], items=[item_a], innate=None, neutral_item=None, smoke_item=None)
            player_b = SimpleNamespace(hero_name="Ogre Magi", rating=2500, abilities=[slot_b], items=[item_b], innate=None, neutral_item=None, smoke_item=None)
            result = analyzer.predict(player_a, player_b)
            self.assertIsNotNone(result)
            self.assertGreater(result.probability_a, 0.5)
            self.assertEqual(result.model_quality, "usable")

if __name__ == "__main__":
    unittest.main()
