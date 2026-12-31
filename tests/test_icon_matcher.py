import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
from ancient_arena.icon_matcher import IconMatcher

class IconMatcherTests(unittest.TestCase):
    def test_exact_visual_reference_matches(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'abilities').mkdir()
            (root / 'items').mkdir()
            ref = Image.new('RGB', (64, 64), '#172b55')
            draw = ImageDraw.Draw(ref)
            draw.ellipse((14, 14, 50, 50), fill='#e7b13d')
            draw.line((16, 48, 48, 16), fill='#f4f4f4', width=5)
            ref.save(root / 'abilities' / 'test_spell.png')
            # Crop passed by the screen reader has a thin frame around the icon.
            crop = Image.new('RGB', (80, 80), '#111111')
            crop.paste(ref, (8, 8))
            crop_path = root / 'crop.png'
            crop.save(crop_path)
            matcher = IconMatcher(root, min_ability_score=0.60, min_margin=0.01)
            result = matcher.match(crop_path, 'ability')
            self.assertEqual(result.name, 'test_spell')

    def test_empty_library_does_not_guess(self):
        with tempfile.TemporaryDirectory() as td:
            matcher = IconMatcher(td)
            result = matcher.match(None, 'ability')
            self.assertIsNone(result.name)

if __name__ == '__main__':
    unittest.main()
