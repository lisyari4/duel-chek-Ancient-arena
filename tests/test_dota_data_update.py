import unittest
from tools.update_dota_data import normalize_ability_ids

class DotaNumericIdTests(unittest.TestCase):
    def test_normalizes_ids_used_by_match_history(self):
        mapping = normalize_ability_ids({
            "5003": "antimage_mana_break",
            "5072": "puck_phase_shift",
            "5200": "necronomicon_warrior_last_will",
            "200": "custom_small_id",
        })
        self.assertEqual(mapping["3"], "antimage_mana_break")
        self.assertEqual(mapping["5003"], "antimage_mana_break")
        self.assertEqual(mapping["72"], "puck_phase_shift")
        self.assertEqual(mapping["200"], "custom_small_id")
        self.assertEqual(mapping["5200"], "necronomicon_warrior_last_will")

if __name__ == "__main__":
    unittest.main()
