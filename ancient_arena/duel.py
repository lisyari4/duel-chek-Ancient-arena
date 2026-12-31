"""Duel prediction adapter for screen observations."""
from __future__ import annotations

from pathlib import Path

from ancient_arena.duel_model import HistoricalDuelModel, DuelPrediction


class DuelAnalyzer:
    def __init__(self, model_path: str | Path, source_db=None):
        self.model = HistoricalDuelModel.load(model_path)
        self.source_db = source_db

    @property
    def ready(self) -> bool:
        return bool(self.model and self.model.ready)

    def _player_features(self, player) -> dict:
        abilities = [slot.matched_name for slot in player.abilities if slot.occupied and slot.matched_name]
        if self.source_db:
            expanded = []
            for name in abilities:
                expanded.append(name)
                canonical = self.source_db.canonical_ability_key(name)
                if canonical and canonical != name:
                    expanded.append(canonical)
            abilities = expanded
        items = [slot.matched_name for slot in player.items if slot.occupied and slot.matched_name]
        if player.innate and player.innate.occupied and player.innate.matched_name:
            innate_name = player.innate.matched_name
            abilities.append(innate_name)
            if self.source_db:
                canonical = self.source_db.canonical_ability_key(innate_name)
                if canonical and canonical != innate_name:
                    abilities.append(canonical)
        for extra in (player.neutral_item, player.smoke_item):
            if extra and extra.occupied and extra.matched_name:
                items.append(extra.matched_name)
        return {
            "hero_name": player.hero_name,
            "rating": player.rating,
            "wave": None,
            "abilities": abilities,
            "items": items,
            "ability_count": sum(1 for slot in player.abilities if slot.occupied) + int(bool(player.innate and player.innate.occupied)),
            "item_count": sum(1 for slot in player.items if slot.occupied) + int(bool(player.neutral_item and player.neutral_item.occupied)) + int(bool(player.smoke_item and player.smoke_item.occupied)),
        }

    def predict(self, player_a, player_b) -> DuelPrediction | None:
        if not self.ready:
            return None
        features_a = self._player_features(player_a)
        features_b = self._player_features(player_b)
        if not features_a["hero_name"] or not features_b["hero_name"]:
            return None
        if features_a["rating"] is None or features_b["rating"] is None:
            return None
        prediction = self.model.predict(features_a, features_b)
        if prediction is None or min(prediction.coverage_a, prediction.coverage_b) < 0.30 or prediction.confidence < 0.10:
            return None
        return prediction
