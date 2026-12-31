import unittest
from pathlib import Path
from tools.build_icon_library import collect_jobs

class IconLibraryBuilderTests(unittest.TestCase):
    def test_includes_base_game_pickable_abilities(self):
        jobs, ability_map, _ = collect_jobs()
        keys = {key for kind, key, texture in jobs if kind == "ability"}
        self.assertIn("antimage_blink", keys)
        self.assertIn("juggernaut_blade_fury", keys)

    def test_uses_custom_ability_texture_alias(self):
        _, ability_map, _ = collect_jobs()
        self.assertEqual(ability_map.get("abaddon_borrowed_time_custom"), "abaddon_borrowed_time")

    def test_includes_custom_item_textures(self):
        jobs, _, item_map = collect_jobs()
        self.assertIn("item_kaya_2_lua", item_map)
        self.assertEqual(item_map["item_kaya_2_lua"], "kaya_2_lua")
        self.assertTrue(any(kind == "item" and key == "item_shivas_guard_2" for kind, key, _ in jobs))

if __name__ == "__main__":
    unittest.main()
