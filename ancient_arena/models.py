from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

class AbilityTag(str, Enum):
    INVULNERABILITY = "invulnerability"
    UNTARGETABLE = "untargetable"
    MOBILITY = "mobility"
    HARD_CONTROL = "hard_control"
    SOFT_CONTROL = "soft_control"
    DAMAGE = "damage"
    PERCENT_DAMAGE = "percent_damage"
    MAGIC_RESIST_REDUCTION = "magic_resist_reduction"
    REFLECT = "reflect"
    COOLDOWN = "cooldown"

@dataclass
class Ability:
    id: str
    name: str
    role: str
    tags: list[AbilityTag]
    cast_time: float = 0.0
    duration: float = 0.0
    cooldown: float = 0.0
    mana_cost: float = 0.0
    damage: float = 0.0
    damage_is_percent_max_hp: bool = False
    damage_is_percent_current_hp: bool = False
    magic_resistance_reduction_flat: float = 0.0
    magic_resistance_reduction_pct: float = 0.0
    control_targets: int = 0
    control_is_hard: bool = False
    pvp_score: float = 0.0
    pve_score: float = 0.0
    verified: bool = False
    notes: str = ""

    def has(self, tag: AbilityTag) -> bool:
        return tag in self.tags

@dataclass
class WaveState:
    wave_number: int
    creep_magic_resistance: float
    post_timer_seconds: float = 0.0
    attack_damage_multiplier: float = 1.0
    attack_speed_multiplier: float = 1.0
    bat_multiplier: float = 1.0
    creep_health: float = 100000.0

@dataclass
class BuildEvaluation:
    abilities: list[Ability]
    pvp_score: float
    pve_score: float
    total_score: float
    protection_coverage: float
    estimated_kill_time: Optional[float]
    warnings: list[str] = field(default_factory=list)

@dataclass
class RotationStep:
    ability_name: str
    start: float
    end: float
    purpose: str
