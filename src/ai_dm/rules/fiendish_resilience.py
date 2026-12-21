from ai_dm.rules.creatures import is_hero
from ai_dm.rules.derived import hero_feature_ids

# Стойкость исчадия (Исчадие 10, К9.12, решение 29): сопротивление выбранному типу урона, кроме
# силового; первый выбор -- в меню уровня, смена -- на отдыхе (поле resilience_swap)
FEATURE = "fiendish_resilience"
PREFIX = "fiendish_"
LABEL = "Стойкость исчадия"


def resist_type(hero, registry) -> str | None:
    if FEATURE not in hero_feature_ids(hero, registry):
        return None
    picked = hero.sheet.feature_choices.get(FEATURE, [])
    return picked[0].removeprefix(PREFIX) if picked else None


def resistances(actor, registry) -> list[str]:
    # и в бою, и вне боя (apply_damage); у существа без листа пусто
    if not is_hero(actor):
        return []
    found = resist_type(actor, registry)
    return [] if found is None else [found]
