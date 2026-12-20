# К9.10 (docs/plan-k9.md, «К9.10 — критерии и тестовые сценарии», решения 5, 24–26): друид 6–10.
#   * Естественное восстановление (Земля 6): два пула -- `natural_recovery` (заклинание
#     местности без ячейки) и `natural_recovery_slots` (ячейки на коротком отдыхе); длинный
#     отдых возвращает оба;
#   * rules/natural_recovery.py: recover(hero, registry) -> строки лога, образец
#     arcane_recovery.recover: ячейки суммой кругов до ⌈уровень друида / 2⌉, не выше 5 круга,
#     старшие первыми;
#   * Ярость стихий (7): выбор из двух в меню 7-го уровня (`elemental_fury`), в feature_choices;
#   * Защита природы (Земля 10): умение есть с 10 уровня.
from ai_dm.core.clock import GameClock
from ai_dm.devtools.grid_heroes import build_hero, fitting, pick
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
)
from ai_dm.rules.rests import long_rest
from ai_dm.state.hero import LevelChoices

FURY = "elemental_fury"
CAST_POOL = "natural_recovery"
SLOT_POOL = "natural_recovery_slots"


def druid_at(registry, level):
    return build_hero("druid", level, registry)


def empty_slots(hero, circles=None):
    for name, pool in hero.creature.resources.items():
        if name.startswith("spell_slot:") and (circles is None or int(name[-1]) in circles):
            pool.current = 0


def slots(hero):
    pools = hero.creature.resources
    return {n: pools[f"spell_slot:{n}"].current for n in range(1, 6) if f"spell_slot:{n}" in pools}


def recover(hero, registry):
    from ai_dm.rules import natural_recovery

    return natural_recovery.recover(hero, registry)


# --- Естественное восстановление: пулы ---

def test_land_druid_six_has_both_pools(registry):
    pools = druid_at(registry, 6).creature.resources
    assert pools[CAST_POOL].max == 1
    assert pools[SLOT_POOL].max == 1


def test_land_druid_five_has_no_natural_recovery(registry):
    pools = druid_at(registry, 5).creature.resources
    assert CAST_POOL not in pools
    assert SLOT_POOL not in pools


def test_natural_recovery_is_in_the_features_from_six(registry):
    assert "natural_recovery" in hero_feature_ids(druid_at(registry, 6), registry)
    assert "natural_recovery" not in hero_feature_ids(druid_at(registry, 5), registry)


# --- Естественное восстановление: ячейки на коротком отдыхе ---

def test_level_6_recovers_one_third_circle_slot(registry):
    hero = druid_at(registry, 6)
    empty_slots(hero)
    log = recover(hero, registry)
    assert slots(hero) == {1: 0, 2: 0, 3: 1}
    assert log == ["Естественное восстановление: ячейка 3 круга"]


def test_level_6_restores_first_circle_slots_up_to_the_budget(registry):
    hero = druid_at(registry, 6)
    empty_slots(hero, circles={1})
    recover(hero, registry)
    # 3 очка: три ячейки 1 круга (их всего 4 -- одна остаётся пустой)
    assert slots(hero)[1] == 3


def test_older_circles_come_first(registry):
    hero = druid_at(registry, 7)
    empty_slots(hero, circles={1, 2, 3})
    recover(hero, registry)
    # 4 очка: ячейка 3 круга, остаток -- ячейка 1 круга
    assert slots(hero) == {1: 1, 2: 0, 3: 1, 4: 1}


def test_level_10_budget_is_five_and_the_fifth_circle_is_the_cap(registry):
    hero = druid_at(registry, 10)
    empty_slots(hero)
    log = recover(hero, registry)
    assert [n for n, left in slots(hero).items() if left] == [5]
    assert log == ["Естественное восстановление: ячейка 5 круга"]


def test_the_recovery_is_logged_for_several_slots(registry):
    hero = druid_at(registry, 6)
    empty_slots(hero, circles={1})
    assert recover(hero, registry) == ["Естественное восстановление: ячейки 1 круга ×3"]


def test_recovery_spends_the_slots_pool_only(registry):
    hero = druid_at(registry, 6)
    empty_slots(hero)
    recover(hero, registry)
    pools = hero.creature.resources
    assert pools[SLOT_POOL].current == 0
    assert pools[CAST_POOL].current == 1


def test_second_recovery_before_a_long_rest_gives_nothing(registry):
    hero = druid_at(registry, 6)
    empty_slots(hero)
    recover(hero, registry)
    before = slots(hero)
    assert recover(hero, registry) == []
    assert slots(hero) == before


def test_full_slots_waste_nothing_and_keep_the_pool(registry):
    hero = druid_at(registry, 6)
    assert recover(hero, registry) == []
    assert hero.creature.resources[SLOT_POOL].current == 1


def test_druid_without_the_feature_recovers_nothing(registry):
    hero = druid_at(registry, 5)
    empty_slots(hero)
    assert recover(hero, registry) == []
    assert sum(slots(hero).values()) == 0


def test_long_rest_returns_both_pools(registry, cfg):
    hero = druid_at(registry, 6)
    empty_slots(hero)
    recover(hero, registry)
    hero.creature.resources[CAST_POOL].current = 0
    long_rest(hero, registry, GameClock(), cfg)
    pools = hero.creature.resources
    assert (pools[CAST_POOL].current, pools[SLOT_POOL].current) == (1, 1)


# --- Ярость стихий: выбор на 7 уровне ---

def druid_leveling_to(registry, level):
    hero = build_hero("druid", level - 1, registry)
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def fill(hero, registry, choices, stop=None):
    # первые варианты до шага stop (не включая) или до конца; возвращает остановивший шаг
    key = next_choice(hero, registry, choices)
    while key is not None and key != stop:
        options = choice_options(hero, registry, key, choices)
        pick(choices, key, fitting(hero, key, options, registry))
        key = next_choice(hero, registry, choices)
    return key


def test_druid_seven_is_asked_for_elemental_fury(registry):
    hero, choices = druid_leveling_to(registry, 7)
    assert fill(hero, registry, choices, stop=FURY) == FURY
    assert any(FURY in m for m in missing_choices(hero, registry, choices))


def test_elemental_fury_options_are_the_two_furies(registry):
    hero, choices = druid_leveling_to(registry, 7)
    assert sorted(choice_options(hero, registry, FURY, choices)) == [
        "potent_spellcasting", "primal_strike",
    ]


def test_elemental_fury_pick_lands_in_feature_choices(registry):
    hero, choices = druid_leveling_to(registry, 7)
    fill(hero, registry, choices, stop=FURY)
    choices.feature_choices[FURY] = ["primal_strike"]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices[FURY] == ["primal_strike"]


def test_foreign_option_is_rejected_for_elemental_fury(registry):
    hero, choices = druid_leveling_to(registry, 7)
    fill(hero, registry, choices, stop=FURY)
    choices.feature_choices[FURY] = ["divine_strike"]
    assert any(code == "option_invalid" for code, _ in choice_errors(hero, registry, choices))


def test_druid_six_is_not_asked_for_elemental_fury(registry):
    hero, choices = druid_leveling_to(registry, 6)
    assert fill(hero, registry, choices, stop=FURY) is None


# --- Защита природы ---

def land_druid(registry, level=6):
    hero = druid_at(registry, level)
    hero.sheet.feature_choices["circle_of_the_land_spells"] = ["land_arid"]
    return hero


def problem_code(registry, hero, spell_id="burning_hands", circle=1):
    from ai_dm.rules import natural_recovery

    result = natural_recovery.problem(hero, registry.get("spell", spell_id), circle, registry)
    return None if result is None else result[0]


def test_druid_without_a_land_has_no_land_spells(registry):
    from ai_dm.rules import natural_recovery

    hero = druid_at(registry, 6)
    hero.sheet.feature_choices.pop("circle_of_the_land_spells", None)
    assert natural_recovery.land_spells(hero, registry) == []


def test_problem_is_none_for_a_land_spell_at_its_circle(registry):
    assert problem_code(registry, land_druid(registry)) is None


def test_problem_without_the_feature_is_no_feature(registry):
    assert problem_code(registry, land_druid(registry, level=5)) == "no_feature"


def test_problem_after_the_charge_is_no_natural_recovery(registry):
    hero = land_druid(registry)
    hero.creature.resources[CAST_POOL].current = 0
    assert problem_code(registry, hero) == "no_natural_recovery"


def test_problem_for_an_ordinary_spell_is_bad_spell(registry):
    assert problem_code(registry, land_druid(registry), "cure_wounds") == "bad_spell"


def test_problem_for_a_wrong_circle_is_bad_circle(registry):
    assert problem_code(registry, land_druid(registry), circle=2) == "bad_circle"


def test_natures_ward_comes_at_ten(registry):
    assert "natures_ward" in hero_feature_ids(druid_at(registry, 10), registry)
    assert "natures_ward" not in hero_feature_ids(druid_at(registry, 9), registry)
