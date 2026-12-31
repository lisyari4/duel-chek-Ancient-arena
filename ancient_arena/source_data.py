"""Read-only access to the structured dump generated from the supplied source ZIP."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any


class SourceDatabase:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.report = self._load("import_report.json")
        self.mechanics = self._load("mechanics.json")
        self.custom_abilities = self._records("abilities.json")
        self.custom_items = self._records("items.json")
        self.base_dir = self.data_dir.parent / "dota2_base"
        self.wiki_dir = self.data_dir.parent / "wiki_catalog"
        self.base_abilities = self._load_optional_base("abilities.json")
        raw_base_items = self._load_optional_base("items.json")
        self.base_items = {
            (key if key.startswith("item_") else f"item_{key}"): value
            for key, value in raw_base_items.items()
        }
        raw_heroes = self._load_optional_base("heroes.json")
        self.base_heroes = {
            value.get("name", str(key)): value
            for key, value in raw_heroes.items() if isinstance(value, dict) and value.get("name")
        }
        self.ability_ids = self._load_optional_base("ability_id_to_name.json")
        self.item_ids = self._load_optional_base("item_id_to_name.json")
        self.wiki_abilities = self._load_wiki_list("abilities.json")
        self.wiki_items = self._load_wiki_list("items.json")
        from tools.import_source_archive import merge_dicts
        self.abilities = merge_dicts(self.base_abilities, self.custom_abilities)
        self.abilities = merge_dicts(self.abilities, self.wiki_abilities)
        self.items = merge_dicts(self.base_items, self.custom_items)
        self.items = merge_dicts(self.items, self.wiki_items)
        self.custom_heroes = self._records("heroes_custom.json")
        self.heroes = merge_dicts(self.base_heroes, self.custom_heroes)
        self.units = self._records("units.json")
        self.hero_pool = self._load("hero_ability_pool.json").get("heroes", {})
        self.waves_data = self._load("waves.json")
        self.waves = self.waves_data.get("rounds", [])

    def _load(self, filename: str) -> dict[str, Any]:
        path = self.data_dir / filename
        return json.loads(path.read_text(encoding="utf-8"))

    def _records(self, filename: str) -> dict[str, Any]:
        return self._load(filename).get("records", {})

    def _load_optional_base(self, filename: str) -> dict[str, Any]:
        path = self.base_dir / filename
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    def _load_wiki_list(self, filename: str) -> dict[str, Any]:
        path = self.wiki_dir / filename
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                return {str(row.get("key")): row for row in value if isinstance(row, dict) and row.get("key")}
            if isinstance(value, dict):
                return value
        except Exception:
            pass
        return {}

    def ability_from_numeric_id(self, value: int | str) -> str | None:
        return self.ability_ids.get(str(value))

    def item_from_numeric_id(self, value: int | str) -> str | None:
        return self.item_ids.get(str(value))

    def get_ability(self, key: str) -> dict[str, Any]:
        value = self.abilities.get(key, {})
        return value if isinstance(value, dict) else {}

    def canonical_ability_key(self, key: str) -> str:
        record = self.get_ability(key)
        texture = record.get("AbilityTextureName") if isinstance(record, dict) else None
        if not texture:
            return key
        normalized = str(texture).replace("\\", "/").split("/")[-1]
        return normalized or key

    def get_item(self, key: str) -> dict[str, Any]:
        normalized = key if key.startswith("item_") else f"item_{key}"
        value = self.items.get(normalized, self.items.get(key, {}))
        return value if isinstance(value, dict) else {}

    def get_hero(self, key: str) -> dict[str, Any]:
        import re
        raw = str(key).strip()
        if raw.startswith("npc_dota_hero_"):
            normalized = raw.casefold()
        else:
            slug = re.sub(r"[^a-z0-9]+", "_", raw.casefold()).strip("_")
            normalized = f"npc_dota_hero_{slug}"
        value = self.heroes.get(normalized, {})
        return value if isinstance(value, dict) else {}

    @property
    def summary(self) -> dict[str, Any]:
        return self.report.get("counts", {})

    @staticmethod
    def _summary(record: Any) -> str:
        if not isinstance(record, dict):
            return str(record)[:180]
        preferred = (
            "BaseClass", "AbilityType", "AbilityBehavior", "AbilityCooldown",
            "AbilityCastPoint", "AbilityManaCost", "AbilityDamage", "AbilityUnitDamageType",
            "ItemCost", "ItemShopTags", "StatusHealth", "StatusHealthRegen",
            "AttackDamage", "AttackRate", "Armor", "MovementSpeed",
        )
        pairs = [(key, record[key]) for key in preferred if key in record]
        if not pairs:
            pairs = list(record.items())[:3]
        return " | ".join(f"{k}: {v}" for k, v in pairs)[:220]

    def search(self, category: str, query: str = "", limit: int = 400) -> list[tuple[str, str, Any]]:
        q = query.casefold().strip()
        rows: list[tuple[str, str, Any]] = []
        if category == "abilities":
            source = self.abilities
        elif category == "items":
            source = self.items
        elif category == "creeps":
            source = self.units
        elif category == "heroes":
            source = self.hero_pool or self.heroes
        elif category == "waves":
            source = {str(x.get("round")): x for x in self.waves}
        else:
            source = {}
        for key, value in source.items():
            text = f"{key} {self._summary(value)} {json.dumps(value, ensure_ascii=False, default=str)}".casefold()
            if not q or q in text:
                rows.append((key, self._summary(value), value))
                if len(rows) >= limit:
                    break
        return rows

    def describe_counts(self) -> list[str]:
        c = self.summary
        return [
            f"Способностей: {len(self.abilities)} (кастомных записей: {c.get('ability_records', 0)})",
            f"Предметов: {len(self.items)} (кастомных записей: {c.get('item_records', 0)})",
            f"Героев: {len(self.heroes)}",
            f"Записей юнитов/крипов: {c.get('unit_records', 0)}",
            f"Кастомных записей героев: {c.get('custom_hero_records', 0)}",
            f"Героев в списке способностей: {c.get('hero_entries_in_pick_list', 0)}",
            f"Волн: {c.get('waves_extracted', 0)}",
            f"Уникальных типов крипов в волнах: {c.get('unique_wave_creep_types', 0)}",
        ]
