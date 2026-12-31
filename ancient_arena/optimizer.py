from itertools import combinations
from .models import AbilityTag, BuildEvaluation

class BuildOptimizer:
    # Baseline-оценка. Веса будут откалиброваны на реальных матчах.
    def __init__(self, catalog):
        self.catalog = catalog

    def _synergy_bonus(self, build):
        tags = {tag for a in build for tag in a.tags}
        bonus = 0.0
        if AbilityTag.INVULNERABILITY in tags and AbilityTag.REFLECT in tags:
            bonus += 12.0
        if AbilityTag.MAGIC_RESIST_REDUCTION in tags and AbilityTag.PERCENT_DAMAGE in tags:
            bonus += 10.0
        if AbilityTag.COOLDOWN in tags and (AbilityTag.INVULNERABILITY in tags or AbilityTag.UNTARGETABLE in tags):
            bonus += 7.0
        return bonus

    def evaluate(self, build, pvp_weight=0.65):
        pvp = sum(a.pvp_score for a in build)
        pve = sum(a.pve_score for a in build) + self._synergy_bonus(build)
        protection = sum(max(0.0, a.duration-a.cast_time) for a in build
                         if a.has(AbilityTag.INVULNERABILITY) or a.has(AbilityTag.UNTARGETABLE))
        tags = {tag for a in build for tag in a.tags}
        warnings = []
        if AbilityTag.SOFT_CONTROL in tags:
            warnings.append("Мягкий контроль не засчитан как защита.")
        if protection == 0:
            warnings.append("Нет способности неуязвимости или недоступности для атак.")
        if AbilityTag.REFLECT not in tags:
            warnings.append("Нет источника отражения урона.")
        return BuildEvaluation(build, pvp, pve, pvp_weight*pvp+(1-pvp_weight)*pve, protection, None, warnings)

    def recommend_starting_build(self, count=5, pvp_weight=0.65):
        pool = self.catalog.all()
        if len(pool) < count:
            raise ValueError(f"В каталоге меньше {count} способностей")
        best = None
        for combo in combinations(pool, count):
            ev = self.evaluate(list(combo), pvp_weight)
            score = ev.total_score + (0 if ev.protection_coverage else -15)
            if best is None or score > best[0]:
                best = (score, ev)
        return best[1]

    def recommend_purchase(self, current_build, book_price):
        if book_price not in (13000, 25000):
            raise ValueError("Цена книги должна быть 13 000 или 25 000")
        owned = {a.id for a in current_build}
        candidates = [a for a in self.catalog.all() if a.id not in owned]
        if not candidates:
            raise ValueError("Нет дополнительных способностей в каталоге")
        baseline = self.evaluate(current_build).total_score
        return max(candidates, key=lambda a: self.evaluate(current_build+[a]).total_score-baseline)

    @staticmethod
    def effective_magic_damage(raw_damage, magic_resistance, flat_reduction=0.0, pct_reduction=0.0):
        # Упрощённая формула; порядок модификаторов проверим по игровым скриптам.
        mr = (magic_resistance-flat_reduction)*(1.0-pct_reduction)
        mr = max(-1.0, min(0.95, mr))
        return raw_damage*(1.0-mr)
