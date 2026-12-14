from ai_dm.core.dice import roll_dice
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.roll_pipeline import OUTCOME_WORDS, RollLogEntry

POOL = "indomitable"


def apply(hero, registry, rng, result):
    # Несгибаемость (воин 9, решение 11 К8): проваленный спасбросок перебрасывается с прибавкой
    # уровня воина, новый результат итоговый; заряд тратится, только если переброс может спасти
    pool = hero.creature.resources.get(POOL)
    if result.outcome != "fail" or result.dc is None or result.natural is None:
        return result
    if pool is None or pool.current <= 0 or "indomitable" not in hero_feature_ids(hero, registry):
        return result
    level = hero.sheet.class_level("fighter")
    extra = result.total - result.natural
    if 20 + extra + level < result.dc:
        return result
    pool.current -= 1
    rolled = roll_dice("1d20", rng).total
    total = rolled + extra + level
    outcome = "success" if total >= result.dc else "fail"
    note = f"Несгибаемость: переброс {rolled} + {extra} + {level} = {total}"
    note += f" → {OUTCOME_WORDS[outcome]}"
    return result.model_copy(
        update={
            "total": total, "natural": rolled, "outcome": outcome,
            "log": RollLogEntry(text=f"{result.log.text}; {note}"),
        }
    )
