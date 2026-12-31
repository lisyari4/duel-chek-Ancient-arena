import unittest
from PIL import Image, ImageDraw

from ancient_arena.screen_analysis import detect_betting_screen_fast, _slot_stats, _occupied


class LiveScreenTests(unittest.TestCase):
    def test_betting_detector_requires_both_green_confirm_buttons(self):
        image = Image.new("RGB", (1920, 1080), (25, 25, 25))
        draw = ImageDraw.Draw(image)
        draw.rectangle((420, 399, 622, 435), fill=(95, 155, 95))
        draw.rectangle((420, 711, 622, 747), fill=(95, 155, 95))
        detected, ratios = detect_betting_screen_fast(image)
        self.assertTrue(detected)
        self.assertGreater(ratios[0], 0.52)
        self.assertGreater(ratios[1], 0.52)

    def test_betting_detector_rejects_missing_second_panel(self):
        image = Image.new("RGB", (1920, 1080), (25, 25, 25))
        draw = ImageDraw.Draw(image)
        draw.rectangle((420, 399, 622, 435), fill=(95, 155, 95))
        detected, _ = detect_betting_screen_fast(image)
        self.assertFalse(detected)

    def test_empty_slot_not_classified_as_item(self):
        empty = Image.new("RGB", (32, 23), (25, 25, 25))
        variance, saturation = _slot_stats(empty)
        self.assertFalse(_occupied(variance, saturation))

    def test_colorful_slot_classified_as_item(self):
        filled = Image.new("RGB", (32, 23), (25, 25, 25))
        draw = ImageDraw.Draw(filled)
        draw.ellipse((2, 1, 29, 22), fill=(220, 100, 25))
        variance, saturation = _slot_stats(filled)
        self.assertTrue(_occupied(variance, saturation))


if __name__ == "__main__":
    unittest.main()
