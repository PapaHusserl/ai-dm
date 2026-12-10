# Дикий облик друида (К5, П4, решение 1): облик -- ActiveEffect id "wild_shape", kind "form" на
# существе героя. params: monster (id зверя), name, ac, speed и Сил/Лов/Тел зверя -- их берут
# ability_mod, КД и скорость листа без реестра. Инт/Мдр/Хар, хиты, мастерство -- свои.
from ai_dm.state.creature import ActiveEffect, Expiry

FORM = "wild_shape"
# характеристики, которые облик берёт у зверя
BEAST_ABILITIES = ("str", "dex", "con")
HOUR_S = 3600


def form_effect(hero):
    for effect in hero.creature.active_effects:
        if effect.id == FORM and effect.kind == "form":
            return effect
    return None


def form_id(hero) -> str | None:
    effect = form_effect(hero)
    return None if effect is None else str(effect.params["monster"])


def ability_score(hero, ability: str) -> int:
    # Сил/Лов/Тел -- зверя в облике, остальное -- своё
    effect = form_effect(hero)
    if effect is not None and ability in BEAST_ABILITIES:
        return int(effect.params[ability])
    return hero.sheet.abilities[ability]


def make_form(hero, monster, now_s) -> ActiveEffect:
    # облик на ½ уровня друида часов (минимум час)
    hours = max(1, hero.sheet.class_level("druid") // 2)
    params = {
        "monster": monster.id, "name": monster.name, "ac": monster.ac, "speed": monster.speed_ft,
        **{a: monster.abilities[a] for a in BEAST_ABILITIES},
    }
    return ActiveEffect(
        id=FORM, source=hero.id, kind="form", params=params,
        expires=Expiry(kind="seconds", value=now_s + hours * HOUR_S),
    )


def drop_form(hero) -> None:
    effects = hero.creature.active_effects
    effects[:] = [e for e in effects if not (e.id == FORM and e.kind == "form")]
