from ai_dm.rules.creatures import is_hero
from ai_dm.rules.derived import ability_mod, hero_feature_ids

# Родство со стихией (Драконье чародейство 6, К9.11): выбранный тип -- сопротивление ему и
# + мод. Харизмы к одному броску урона заклинания этого типа.
AFFINITY = "elemental_affinity"
PREFIX = "affinity_"
LABEL = "Родство со стихией"


def affinity_type(hero, registry) -> str | None:
    if AFFINITY not in hero_feature_ids(hero, registry):
        return None
    picked = hero.sheet.feature_choices.get(AFFINITY, [])
    return picked[0].removeprefix(PREFIX) if picked else None


def resistances(actor, registry) -> list[str]:
    # и в бою, и вне боя (apply_damage); у существа без листа пусто
    if not is_hero(actor):
        return []
    found = affinity_type(actor, registry)
    return [] if found is None else [found]


def bonus(hero, registry, damage_type) -> list[tuple[str, int]]:
    # часть броска урона заклинания: тип совпал с выбранным
    if damage_type is None or affinity_type(hero, registry) != damage_type:
        return []
    return [(LABEL, ability_mod(hero, "cha"))]
