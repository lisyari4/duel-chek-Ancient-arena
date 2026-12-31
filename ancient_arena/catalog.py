import json
from pathlib import Path
from .models import Ability, AbilityTag

class AbilityCatalog:
    def __init__(self, abilities: list[Ability]):
        self.abilities = abilities
        self.by_id = {a.id: a for a in abilities}

    @classmethod
    def load(cls, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        abilities = []
        for item in raw:
            item = dict(item)
            item["tags"] = [AbilityTag(tag) for tag in item.get("tags", [])]
            abilities.append(Ability(**item))
        return cls(abilities)

    def all(self):
        return list(self.abilities)
