# К8.1: общие правила умений вне/в бою -- rules/feature_use.py (docs/plan-k8.md, К8.1).
# Ожидание: second_wind_heal(hero, registry, rng) тратит заряд, лечит 1d10 + уровень воина, не выше
# максимума, возвращает вылеченное; tireless_temp(...) тратит заряд, ставит hp_temp = max(старое,
# 1d8 + мод. Мдр, 1), возвращает итоговый hp_temp.
from combat_kit import ScriptedRng
from ranger_kit import ranger_at

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.progression import sync_resources


def wounded_fighter(registry, missing=30):
    hero = build_hero("fighter", 5, registry)
    hero.creature.hp_max = 100
    hero.creature.hp_current = 100 - missing
    return hero


def wise_ranger(registry, wis=16):
    hero = ranger_at(registry, 10)
    hero.sheet.abilities["wis"] = wis
    sync_resources(hero, registry)
    return hero


def test_second_wind_heal_returns_healed_amount(registry):
    from ai_dm.rules.feature_use import second_wind_heal

    hero = wounded_fighter(registry)
    assert second_wind_heal(hero, registry, ScriptedRng(d10=[7])) == 12


def test_second_wind_heal_raises_hp(registry):
    from ai_dm.rules.feature_use import second_wind_heal

    hero = wounded_fighter(registry)
    second_wind_heal(hero, registry, ScriptedRng(d10=[7]))
    assert hero.creature.hp_current == 82


def test_second_wind_heal_returns_only_real_healing_near_max(registry):
    from ai_dm.rules.feature_use import second_wind_heal

    hero = wounded_fighter(registry, missing=4)
    assert second_wind_heal(hero, registry, ScriptedRng(d10=[10])) == 4


def test_second_wind_heal_does_not_exceed_max(registry):
    from ai_dm.rules.feature_use import second_wind_heal

    hero = wounded_fighter(registry, missing=4)
    second_wind_heal(hero, registry, ScriptedRng(d10=[10]))
    assert hero.creature.hp_current == 100


def test_second_wind_heal_spends_one_charge(registry):
    from ai_dm.rules.feature_use import second_wind_heal

    hero = wounded_fighter(registry)
    before = hero.creature.resources["second_wind"].current
    second_wind_heal(hero, registry, ScriptedRng(d10=[7]))
    assert hero.creature.resources["second_wind"].current == before - 1


def test_tireless_temp_returns_new_temp_hp(registry):
    from ai_dm.rules.feature_use import tireless_temp

    assert tireless_temp(wise_ranger(registry), registry, ScriptedRng(d8=[5])) == 8


def test_tireless_temp_sets_hp_temp(registry):
    from ai_dm.rules.feature_use import tireless_temp

    hero = wise_ranger(registry)
    tireless_temp(hero, registry, ScriptedRng(d8=[5]))
    assert hero.creature.hp_temp == 8


def test_tireless_temp_does_not_lower_existing_temp_hp(registry):
    from ai_dm.rules.feature_use import tireless_temp

    hero = wise_ranger(registry)
    hero.creature.hp_temp = 12
    assert tireless_temp(hero, registry, ScriptedRng(d8=[5])) == 12
    assert hero.creature.hp_temp == 12


def test_tireless_temp_is_at_least_one(registry):
    from ai_dm.rules.feature_use import tireless_temp

    # Мдр 8 -> мод. -1; бросок 1 -> итог 0 -> 1
    hero = wise_ranger(registry, wis=8)
    assert tireless_temp(hero, registry, ScriptedRng(d8=[1])) == 1


def test_tireless_temp_spends_one_charge(registry):
    from ai_dm.rules.feature_use import tireless_temp

    hero = wise_ranger(registry)
    before = hero.creature.resources["tireless"].current
    tireless_temp(hero, registry, ScriptedRng(d8=[5]))
    assert hero.creature.resources["tireless"].current == before - 1
