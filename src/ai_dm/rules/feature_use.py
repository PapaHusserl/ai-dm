from ai_dm.core.dice import roll_dice
from ai_dm.rules.derived import effect_amount
from ai_dm.rules.healing import heal


def _effect(registry, feature_id, kind):
    # первый эффект нужного вида из данных умения
    return [e for e in registry.get("feature", feature_id).effects if e.type == kind][0]


def second_wind_heal(hero, registry, rng) -> int:
    # Второе дыхание: тратит заряд, лечит по данным умения; возвращает вылеченное
    hero.creature.resources["second_wind"].current -= 1
    effect = _effect(registry, "second_wind", "heal")
    amount = roll_dice(effect.dice, rng).total + effect_amount(effect, hero, registry)
    return heal(hero, amount)


def tireless_temp(hero, registry, rng) -> int:
    # Неутомимость: тратит заряд, временные HP не меньше 1 и не ниже имеющихся; возвращает итог
    hero.creature.resources["tireless"].current -= 1
    effect = _effect(registry, "tireless", "temp_hp")
    amount = roll_dice(effect.dice, rng).total
    amount = max(1, amount + effect_amount(effect, hero, registry))
    hero.creature.hp_temp = max(hero.creature.hp_temp, amount)
    return hero.creature.hp_temp
