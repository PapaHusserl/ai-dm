# Божественное вмешательство жреца 10 (К9.9, решения 4 и 23): заклинание жреца 1–5 круга за
# действие, без ячейки, на своём круге; раз до длинного отдыха. В бою -- из подготовленных,
# вне боя -- любое заклинание жреца.
from ai_dm.rules.derived import always_prepared, hero_feature_ids

FEATURE = "divine_intervention"
POOL = "divine_intervention"
MAX_CIRCLE = 5


def has(hero, registry) -> bool:
    return FEATURE in hero_feature_ids(hero, registry)


def left(hero) -> bool:
    pool = hero.creature.resources.get(POOL)
    return pool is not None and pool.current > 0


def fits(spell) -> bool:
    # заклинание жреца 1–5 круга, которое тратит действие
    return (
        "cleric" in spell.classes and 1 <= spell.level <= MAX_CIRCLE
        and spell.casting_time == "action"
    )


def prepared(hero, registry) -> list[str]:
    # подменю боя: подготовленные жреца и всегда подготовленные (решение 4)
    ids = hero.sheet.spells_prepared.get("cleric", []) + always_prepared(hero, registry)
    return list(dict.fromkeys(ids))


def problem(hero, spell, circle, registry):
    # почему вмешательство невозможно: (код, сообщение) или None
    if not has(hero, registry):
        return ("no_feature", f"у {hero.name} нет Божественного вмешательства")
    if not left(hero):
        return ("no_intervention", "Божественное вмешательство уже было — до длинного отдыха")
    if not fits(spell):
        return (
            "bad_spell",
            f"{spell.name}: вмешательство — заклинание жреца 1–5 круга за действие",
        )
    if circle != spell.level:
        return ("bad_circle", f"{spell.name}: вмешательство — только кругом {spell.level}")
    return None


def spend(hero) -> None:
    hero.creature.resources[POOL].current -= 1
