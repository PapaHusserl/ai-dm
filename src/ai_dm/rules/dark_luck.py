from ai_dm.core.dice import roll_dice
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.roll_pipeline import OUTCOME_WORDS, RollLogEntry

# Удача Тёмного (Исчадие 6, К9.12, решение 28): проваленная проверка или спасбросок получает
# +1d10, если десятка может спасти; заряд тратится и тогда, когда бросок не спасён (как в SRD)
FEATURE = "dark_ones_own_luck"
POOL = FEATURE
DIE = "1d10"


def apply(hero, registry, rng, result):
    pool = hero.creature.resources.get(POOL)
    if result.outcome != "fail" or result.dc is None or pool is None or pool.current <= 0:
        return result
    if result.total + 10 < result.dc or FEATURE not in hero_feature_ids(hero, registry):
        return result
    pool.current -= 1
    rolled = roll_dice(DIE, rng)
    total = result.total + rolled.total
    outcome = "success" if total >= result.dc else "fail"
    note = f"Удача Тёмного: +{rolled.expr} ({rolled.total}) = {total} → {OUTCOME_WORDS[outcome]}"
    return result.model_copy(
        update={
            "total": total, "outcome": outcome,
            "log": RollLogEntry(text=f"{result.log.text}; {note}"),
        }
    )
