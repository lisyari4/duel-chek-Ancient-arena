import tempfile
import unittest
from pathlib import Path
from PIL import Image
from ancient_arena.icon_matcher import IconMatcher

class IconMatcherSourceTests(unittest.TestCase):
    def test_loads_official_wiki_ability_and_item_folders(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "wiki_abilities").mkdir()
            (root / "wiki_items").mkdir()
            Image.new("RGB", (64, 64), (20, 90, 140)).save(root / "wiki_abilities" / "sniper_shrapnel.png")
            Image.new("RGB", (64, 64), (150, 100, 20)).save(root / "wiki_items" / "item_pirate_hat_custom.png")
            matcher = IconMatcher(root)
            self.assertTrue(any(x[0] == "sniper_shrapnel" and x[1] == "ability" for x in matcher.entries))
            self.assertTrue(any(x[0] == "item_pirate_hat_custom" and x[1] == "item" for x in matcher.entries))

if __name__ == "__main__":
    unittest.main()
