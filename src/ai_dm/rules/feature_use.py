from ai_dm.core.dice import roll_dice
from ai_dm.rules.derived import ability_mod, effect_amount, martial_arts_die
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


def wholeness_heal(hero, registry, rng) -> int:
    # Целостность тела: тратит заряд, лечит кость боевых искусств + Мдр (не меньше 1)
    hero.creature.resources["wholeness_of_body"].current -= 1
    die = martial_arts_die(hero, registry)
    amount = roll_dice(f"1d{die}", rng).total + ability_mod(hero, "wis")
    return heal(hero, max(1, amount))


LAY_CURE_COST = 5


def lay_on_hands_heal(pool, creature, amount) -> int:
    # Наложение рук: лечит не больше недостающего, запас тратится на вылеченное
    healed = heal(creature, min(amount, creature.hp_max - creature.hp_current))
    pool.current -= healed
    return healed


def lay_on_hands_cure(pool, creature) -> None:
    # Наложение рук: 5 очков запаса снимают отравление
    pool.current -= LAY_CURE_COST
    creature.conditions = [c for c in creature.conditions if c.id != "poisoned"]
