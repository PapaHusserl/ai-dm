"""Уклонение (монах 7, плут 7): спасбросок Лов на половину урона -- успех 0, провал половина."""

from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.rage import incapacitated


def applies(hero, registry, ability) -> bool:
    # Уклонение есть, спасбросок Лов и герой дееспособен
    if hero is None or ability != "dex" or incapacitated(hero.creature):
        return False
    return "evasion" in hero_feature_ids(hero, registry)


def scale(hero, registry, ability, total, *outcome) -> int:
    # урон после спасброска; outcome = (saved, half_on_success); half_on_success=False -- эффект
    # без половины при успехе (mode none), но с половиной при провале, если есть Уклонение
    saved, half_on_success = outcome
    if applies(hero, registry, ability):
        return 0 if saved else total // 2
    if not saved:
        return total
    return total // 2 if half_on_success else 0


def in_combat(engine, ref, ability, total, *outcome) -> int:
    # то же в бою: outcome = (saved,) или (saved, half_on_success); монстры -- по-старому;
    # у героя с Уклонением -- строка лога
    hero = engine.heroes.get(ref)
    amount = scale(hero, engine.registry, ability, total, *(outcome + (True,))[:2])
    if applies(hero, engine.registry, ability):
        engine.log(f"  {engine.name(ref)}: Уклонение: {total} → {amount}")
    return amount
