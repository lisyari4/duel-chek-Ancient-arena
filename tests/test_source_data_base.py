import json
import shutil
import tempfile
import unittest
from pathlib import Path
from ancient_arena.source_data import SourceDatabase

APP = Path(__file__).resolve().parents[1]

class BaseDataMergeTests(unittest.TestCase):
    def test_base_data_merges_with_ancient_arena_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = root / "source_db"
            shutil.copytree(APP / "data" / "source_db", data)
            base = root / "dota2_base"
            base.mkdir()
            (base / "abilities.json").write_text(json.dumps({
                "juggernaut_blade_fury": {"AbilityCooldown": "42", "AbilityDamage": "100"},
                "base_only_ability": {"AbilityCooldown": "10"},
            }), encoding="utf-8")
            (base / "items.json").write_text(json.dumps({
                "blade_mail": {"dname": "Blade Mail", "cost": 2100},
                "kaya": {"dname": "Kaya", "cost": 2050},
            }), encoding="utf-8")
            (base / "heroes.json").write_text(json.dumps({
                "1": {"name": "npc_dota_hero_spectre", "localized_name": "Spectre", "base_agi": 23},
            }), encoding="utf-8")
            (base / "ability_id_to_name.json").write_text(json.dumps({"3": "antimage_mana_break", "5003": "antimage_mana_break"}), encoding="utf-8")
            (base / "item_id_to_name.json").write_text(json.dumps({"3": "broadsword"}), encoding="utf-8")
            (data / "abilities.json").write_text(json.dumps({"records": {
                "abaddon_borrowed_time_custom": {"AbilityTextureName": "abaddon_borrowed_time"}
            }}), encoding="utf-8")
            wiki = root / "wiki_catalog"
            wiki.mkdir()
            (wiki / "abilities.json").write_text(json.dumps([
                {"key": "abaddon_borrowed_time", "name": "Borrowed Time", "category": "Reworked"}
            ]), encoding="utf-8")
            (wiki / "items.json").write_text(json.dumps([
                {"key": "item_pirate_hat_custom", "name": "Pirate Hat", "price": None}
            ]), encoding="utf-8")

            db = SourceDatabase(data)
            self.assertEqual(db.get_ability("base_only_ability")["AbilityCooldown"], "10")
            self.assertEqual(db.get_item("blade_mail")["dname"], "Blade Mail")
            self.assertEqual(db.get_hero("spectre")["localized_name"], "Spectre")
            self.assertEqual(db.ability_from_numeric_id(3), "antimage_mana_break")
            self.assertEqual(db.item_from_numeric_id(3), "broadsword")
            self.assertEqual(db.get_ability("abaddon_borrowed_time")["name"], "Borrowed Time")
            self.assertEqual(db.get_item("item_pirate_hat_custom")["name"], "Pirate Hat")
            self.assertEqual(db.canonical_ability_key("abaddon_borrowed_time_custom"), "abaddon_borrowed_time")

if __name__ == "__main__":
    unittest.main()
