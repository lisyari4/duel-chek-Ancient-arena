import unittest
from tools.update_ancientarena_wiki import parse_listing, image_candidates, parse_detail

ITEMS_HTML = '''
<html><body>
<h2>Consumables 2</h2>
<a href="/wiki/item/item_clarity">Clarity 60</a>
<a href="/wiki/item/item_book_of_paragon_2">Book of Paragon 2 25000</a>
<h2>Creeps 1</h2><a href="/wiki/item/unit_kobold">Kobold 6000</a>
<h2>Dota 2 items not in the game 1</h2><a href="/wiki/item/item_stout_shield">Stout Shield</a>
<h2>Neutral items</h2><a href="/wiki/item/item_pirate_hat_custom">Pirate Hat</a>
</body></html>
'''

ABILITIES_HTML = '''
<html><body>
<h2>Reworked 1</h2><a href="/wiki/ability/abaddon_borrowed_time">Borrowed Time Abaddon Ultimate</a>
<h2>As in Dota 2 1</h2><a href="/wiki/ability/sniper_shrapnel">Shrapnel Sniper</a>
</body></html>
'''

class AncientArenaWikiTests(unittest.TestCase):
    def test_item_catalog_parsing_and_filters(self):
        rows = parse_listing(ITEMS_HTML, "item")
        by_key = {x["key"]: x for x in rows}
        self.assertIn("item_clarity", by_key)
        self.assertEqual(by_key["item_clarity"]["price"], 60)
        self.assertEqual(by_key["item_book_of_paragon_2"]["price"], 25000)
        self.assertIn("item_pirate_hat_custom", by_key)
        self.assertIn("unit_kobold", by_key)
        self.assertNotIn("item_stout_shield", by_key)

    def test_detail_parser_extracts_descriptions_and_ability_meta(self):
        html = """<html><body><main><h1>Shrapnel</h1><p>Sniper</p><p>Deals damage over time.</p><h2>Statistics</h2><p>Opponents beaten 20.3%</p><p>Final build 0.2%</p><p>Strength #486 of 489</p><p>Picks 1,234</p><p>Picked on wave 3</p></main></body></html>"""
        record = {"key": "sniper_shrapnel", "name": "Shrapnel"}
        parsed = parse_detail(html, record, "ability")
        self.assertIn("Deals damage over time", parsed["details_text"])
        self.assertEqual(parsed["stats"]["opponents_beaten_pct"], 20.3)
        self.assertEqual(parsed["stats"]["strength_rank"], 486)
        self.assertEqual(parsed["stats"]["strength_total"], 489)
        self.assertEqual(parsed["stats"]["picks"], 1234)
        self.assertEqual(parsed["stats"]["picked_on_wave"], 3)

    def test_ability_catalog_and_image_paths(self):
        rows = parse_listing(ABILITIES_HTML, "ability")
        by_key = {x["key"]: x for x in rows}
        self.assertIn("abaddon_borrowed_time", by_key)
        self.assertEqual(by_key["abaddon_borrowed_time"]["category"], "Reworked 1")
        self.assertEqual(image_candidates(by_key["sniper_shrapnel"], "ability")[0],
                         "https://ancientarena.pro/images/abilities/webp/sniper_shrapnel.webp")
        item_rows = {x["key"]: x for x in parse_listing(ITEMS_HTML, "item")}
        self.assertEqual(image_candidates(item_rows["item_pirate_hat_custom"], "item")[0],
                         "https://ancientarena.pro/images/items/item_pirate_hat_custom.png")

if __name__ == "__main__":
    unittest.main()
