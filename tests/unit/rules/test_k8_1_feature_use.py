# К8.1: общие правила умений вне/в бою -- rules/feature_use.py (docs/plan-k8.md, К8.1).
# Ожидание: second_wind_heal(hero, registry, rng) тратит заряд, лечит 1d10 + уровень воина, не выше
# максимума, возвращает вылеченное; tireless_temp(...) тратит заряд, ставит hp_temp = max(старое,
# 1d8 + мод. Мдр, 1), возвращает итоговый hp_temp.
from types import SimpleNamespace

from combat_kit import ScriptedRng
from ranger_kit import ranger_at

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.progression import sync_resources
from ai_dm.state.creature import AppliedCondition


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


# --- К8.12: добивание мутантов rules/feature_use (wholeness_heal, lay_on_hands_*) ---

def wounded_monk(registry, level=10, wis=16, missing=50):
    hero = build_hero("monk", level, registry)
    hero.sheet.abilities["wis"] = wis
    hero.creature.hp_max = 100
    hero.creature.hp_current = 100 - missing
    hero.creature.resources["wholeness_of_body"].current = 3
    return hero


def test_wholeness_heal_returns_die_plus_wisdom(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    # монах 10: к8, Мдр 16 -> +3
    assert wholeness_heal(wounded_monk(registry), registry, ScriptedRng(d8=[5])) == 8


def test_wholeness_heal_raises_hp(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    hero = wounded_monk(registry)
    wholeness_heal(hero, registry, ScriptedRng(d8=[5]))
    assert hero.creature.hp_current == 58


def test_wholeness_heal_spends_exactly_one_charge(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    hero = wounded_monk(registry)
    wholeness_heal(hero, registry, ScriptedRng(d8=[5]))
    assert hero.creature.resources["wholeness_of_body"].current == 2


def test_wholeness_heal_uses_the_martial_arts_die_of_the_level(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    # монах 11: к10
    assert wholeness_heal(wounded_monk(registry, 11), registry, ScriptedRng(d10=[9])) == 12


def test_wholeness_heal_is_at_least_one(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    # Мдр 8 -> -1; бросок 1 -> 0 -> 1
    hero = wounded_monk(registry, wis=8)
    assert wholeness_heal(hero, registry, ScriptedRng(d8=[1])) == 1


def test_wholeness_heal_negative_wisdom_lowers_the_result(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    # Мдр 8 -> -1; бросок 5 -> 4
    hero = wounded_monk(registry, wis=8)
    assert wholeness_heal(hero, registry, ScriptedRng(d8=[5])) == 4


def test_lay_on_hands_heal_returns_amount_and_raises_hp(registry):
    from ai_dm.rules.feature_use import lay_on_hands_heal

    hero = wounded_fighter(registry, missing=30)
    pool = SimpleNamespace(current=25)
    assert lay_on_hands_heal(pool, hero.creature, 10) == 10
    assert hero.creature.hp_current == 80


def test_lay_on_hands_heal_spends_the_pool_by_healed_amount(registry):
    from ai_dm.rules.feature_use import lay_on_hands_heal

    hero = wounded_fighter(registry, missing=30)
    pool = SimpleNamespace(current=25)
    lay_on_hands_heal(pool, hero.creature, 10)
    assert pool.current == 15


def test_lay_on_hands_heal_is_capped_by_missing_hp(registry):
    from ai_dm.rules.feature_use import lay_on_hands_heal

    hero = wounded_fighter(registry, missing=4)
    pool = SimpleNamespace(current=25)
    assert lay_on_hands_heal(pool, hero.creature, 10) == 4
    assert pool.current == 21


def test_lay_on_hands_cure_spends_five_points(registry):
    from ai_dm.rules.feature_use import lay_on_hands_cure

    hero = wounded_fighter(registry)
    pool = SimpleNamespace(current=25)
    lay_on_hands_cure(pool, hero.creature)
    assert pool.current == 20


def test_lay_on_hands_cure_removes_only_poison(registry):
    from ai_dm.rules.feature_use import lay_on_hands_cure

    hero = wounded_fighter(registry)
    hero.creature.conditions = [
        AppliedCondition(id="poisoned", source="test"),
        AppliedCondition(id="prone", source="test"),
    ]
    lay_on_hands_cure(SimpleNamespace(current=25), hero.creature)
    assert [c.id for c in hero.creature.conditions] == ["prone"]
