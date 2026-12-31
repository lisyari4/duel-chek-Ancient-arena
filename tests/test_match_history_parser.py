import unittest
from pathlib import Path
from ancient_arena.match_history import parse_history_page, parse_match_page

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "match_history_sample.html"

class MatchHistoryParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = FIXTURE.read_text(encoding="utf-8")

    def test_history_page_maps_player_to_hero_and_match(self):
        refs = parse_history_page(self.html)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0].match_id, "981000025730")
        self.assertEqual(refs[0].player_name, "Genocide")
        self.assertEqual(refs[0].hero_name, "Pudge")

    def test_current_live_match_layout_extracts_embedded_duel_histories(self):
        actual = (FIXTURE.parent / "match_977778910487_actual.html").read_text(encoding="utf-8")
        samples = parse_match_page(actual, "977778910487")
        self.assertEqual(len(samples), 8)
        self.assertEqual(sum(x.duel_wins + x.duel_losses for x in samples), 140)
        self.assertEqual(sum(x.duel_wins for x in samples), 70)
        self.assertEqual(sum(x.duel_losses for x in samples), 70)
        first = next(x for x in samples if x.player_name == "good boy")
        self.assertEqual((first.hero_name, first.rating), ("Tiny", 2699))
        self.assertEqual((first.duel_wins, first.duel_losses), (16, 6))
        self.assertGreaterEqual(len(first.abilities), 5)
        self.assertGreaterEqual(len(first.items), 5)

    def test_current_history_layout_finds_player_in_second_column(self):
        current = (FIXTURE.parent / "history_current_layout.html").read_text(encoding="utf-8")
        refs = parse_history_page(current)
        self.assertEqual(len(refs), 1)
        self.assertEqual((refs[0].match_id, refs[0].player_name, refs[0].hero_name),
                         ("977778910487", "memoza", "Alchemist"))

    def test_match_page_extracts_duel_records_build_and_rating(self):
        ids = {
            "3": "antimage_mana_break",
            "9": "axe_counter_helix",
            "6": "antimage_mana_void",
            "200": "necronomicon_warrior_last_will",
            "202": "necronomicon_warrior_mana_burn",
            "1": "default_attack",
            "20": "drow_ranger_silence",
        }
        samples = parse_match_page(self.html, "981000025730", {"Genocide": "Pudge"}, ids)
        self.assertEqual(len(samples), 2)
        first = samples[0]
        self.assertEqual(first.player_name, "Genocide")
        self.assertEqual(first.hero_name, "Pudge")
        self.assertEqual(first.rating, 2708)
        self.assertEqual((first.duel_wins, first.duel_losses), (3, 1))
        self.assertEqual(first.abilities[0], "antimage_mana_break")
        self.assertIn("necronomicon_warrior_last_will", first.abilities)
        self.assertIn("item_ghost_custom", first.items)
        second = samples[1]
        self.assertEqual((second.duel_wins, second.duel_losses), (1, 3))
        self.assertEqual(second.hero_name, None)

if __name__ == "__main__":
    unittest.main()
