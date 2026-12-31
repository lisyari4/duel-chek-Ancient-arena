import math
import unittest
import numpy as np
from ancient_arena.duel_model import train_model, HistoricalDuelModel, train_file

class DuelModelTests(unittest.TestCase):
    def test_trains_on_aggregated_duel_outcomes_and_compares_builds(self):
        rng = np.random.default_rng(7)
        samples = []
        for i in range(240):
            rating = int(rng.normal(3200, 500))
            good = bool(i % 2)
            logit = (rating - 3200) / 800 + (1.0 if good else -0.8)
            p = 1.0 / (1.0 + math.exp(-logit))
            duels = 5
            wins = int(rng.binomial(duels, p))
            samples.append({
                "match_id": f"m{i // 4}",
                "player_name": f"p{i}",
                "hero_name": "Pudge" if i % 3 else "Spectre",
                "rating": rating,
                "wave": 60,
                "duel_wins": wins,
                "duel_losses": duels - wins,
                "abilities": ["test_good_ability"] if good else ["test_bad_ability"],
                "items": ["item_blade_mail"] if good else ["item_boots"],
            })
        data = train_model(samples, min_feature_count=3)
        self.assertIn("test_auc", data["metrics"])
        self.assertGreater(data["metrics"]["test_auc"], 0.57)
        self.assertGreater(data["metrics"]["build_lift"], 0.0)
        model = HistoricalDuelModel(data)
        self.assertTrue(model.ready)
        strong = {"rating": 3800, "wave": 60, "hero_name": "Pudge", "abilities": ["test_good_ability"], "items": ["item_blade_mail"]}
        weak = {"rating": 2600, "wave": 60, "hero_name": "Spectre", "abilities": ["test_bad_ability"], "items": ["item_boots"]}
        prediction = model.predict(strong, weak)
        self.assertIsNotNone(prediction)
        self.assertGreater(prediction.probability_a, 0.5)

    def test_model_not_ready_returns_no_prediction(self):
        model = HistoricalDuelModel({"ready": False})
        self.assertIsNone(model.predict({}, {}))

    def test_failed_retraining_does_not_overwrite_valid_model(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            input_path = root / "empty.jsonl"
            input_path.write_text("", encoding="utf-8")
            model_path = root / "duel_model.json"
            original = {"ready": True, "sentinel": "previous-good-model"}
            model_path.write_text(json.dumps(original), encoding="utf-8")
            result = train_file(input_path, model_path)
            self.assertFalse(result["ready"])
            self.assertTrue(result["previous_valid_model_preserved"])
            self.assertEqual(json.loads(model_path.read_text(encoding="utf-8"))["sentinel"], "previous-good-model")
            self.assertTrue(Path(result["saved_path"]).exists())

if __name__ == "__main__":
    unittest.main()
