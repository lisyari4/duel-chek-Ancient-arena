from .models import AbilityTag, RotationStep

def build_protection_rotation(abilities, horizon=30.0):
    defensive = [a for a in abilities if a.has(AbilityTag.INVULNERABILITY) or a.has(AbilityTag.UNTARGETABLE)]
    defensive.sort(key=lambda a: (-(a.duration-a.cast_time), a.cooldown))
    ready = {a.id: 0.0 for a in defensive}
    steps, t = [], 0.0
    while t < horizon and defensive:
        available = [a for a in defensive if ready[a.id] <= t]
        if not available:
            t = min(ready.values())
            continue
        ability = max(available, key=lambda a: a.duration-a.cast_time)
        end = min(horizon, t+max(0.0, ability.duration-ability.cast_time))
        steps.append(RotationStep(ability.name, t, end, "защитное окно"))
        ready[ability.id] = t+max(0.1, ability.cooldown)
        t = end if end > t else t+0.1
    return steps
