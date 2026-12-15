# Шаг К8.10 (docs/plan-k8.md, «Тестовые сценарии» К8.10, п. 1-2): Охотник 7, Тактика защиты,
# правила вне боя.
#   * feature defensive_tactics (Тактика защиты) с вариантами escape_the_horde (Ускользание от
#     орды) и multiattack_defense (Защита от мультиатаки) -- умения-варианты с этими id и именами;
#     строка level 7 в subclass hunter;
#   * build_hero(ranger, 10) (Охотник) умение имеет и вариант записан в лист, 5-го -- нет;
#   * рост Охотника до 7: required_choices содержит defensive_tactics, choice_options -- оба
#     варианта, apply_level_choices пишет выбранный в sheet.feature_choices;
#   * Охотник 6, Повелитель зверей 7 -- выбора нет.
from ai_dm.devtools.grid_heroes import auto_level, build_hero
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_options,
    level_up,
    missing_choices,
    required_choices,
)
from ai_dm.state.hero import LevelChoices

KEY = "defensive_tactics"
ESCAPE = "escape_the_horde"
MULTI = "multiattack_defense"


def hunter_at(level, registry):
    # build_hero даёт следопыту первый подкласс (Повелитель зверей): Охотник -- выбором на 3-м
    hero = build_hero("ranger", 2, registry)
    level_up(hero, registry)
    apply_level_choices(
        hero, registry,
        LevelChoices(
            level=3, subclass_id="hunter", feature_choices={"hunters_prey": ["colossus_slayer"]}
        ),
    )
    auto_level(hero, registry, level)
    return hero


def hunter_six(registry):
    hero = build_hero("ranger", 6, registry)
    hero.sheet.primary.subclass_id = "hunter"
    return hero


# --- данные ---

def test_defensive_tactics_is_a_feature_with_two_options(registry):
    feature = registry.get("feature", KEY)
    assert feature.name == "Тактика защиты"
    assert sorted(feature.options) == sorted([ESCAPE, MULTI])


def test_option_features_have_their_russian_names(registry):
    assert registry.get("feature", ESCAPE).name == "Ускользание от орды"
    assert registry.get("feature", MULTI).name == "Защита от мультиатаки"


def test_hunter_has_defensive_tactics_at_level_7(registry):
    rows = {(r.level, r.feature) for r in registry.get("subclass", "hunter").features}
    assert (7, KEY) in rows


def test_hero_ten_hunter_has_defensive_tactics(registry):
    hero = hunter_at(10, registry)
    assert hero.sheet.primary.subclass_id == "hunter"
    assert KEY in hero_feature_ids(hero, registry)


def test_hero_ten_has_a_recorded_tactics_option(registry):
    hero = hunter_at(10, registry)
    assert hero.sheet.feature_choices[KEY][0] in (ESCAPE, MULTI)
    assert len(hero.sheet.feature_choices[KEY]) == 1


def test_hero_five_has_no_defensive_tactics(registry):
    hero = build_hero("ranger", 5, registry)
    assert KEY not in hero_feature_ids(hero, registry)
    assert KEY not in hero.sheet.feature_choices


def test_hunter_six_has_no_defensive_tactics(registry):
    assert KEY not in hero_feature_ids(hunter_six(registry), registry)


def test_beast_master_seven_has_no_defensive_tactics(registry):
    hero = build_hero("ranger", 7, registry)
    hero.sheet.primary.subclass_id = "beast_master"
    assert KEY not in hero_feature_ids(hero, registry)


# --- 1-2: выбор при росте до 7 ---

def test_hunter_seven_must_choose_defensive_tactics(registry):
    assert KEY in required_choices(hunter_six(registry), registry, 7)


def test_hunter_six_does_not_choose_it_at_level_six(registry):
    assert KEY not in required_choices(hunter_six(registry), registry, 6)


def test_beast_master_seven_has_no_tactics_choice(registry):
    hero = build_hero("ranger", 6, registry)
    hero.sheet.primary.subclass_id = "beast_master"
    assert KEY not in required_choices(hero, registry, 7)


def test_the_menu_offers_both_options(registry):
    hero = hunter_six(registry)
    level_up(hero, registry)
    assert sorted(choice_options(hero, registry, KEY)) == sorted([ESCAPE, MULTI])


def test_chosen_option_is_in_the_sheet(registry):
    hero = hunter_six(registry)
    level_up(hero, registry)
    result = apply_level_choices(
        hero, registry, LevelChoices(level=7, feature_choices={KEY: [MULTI]})
    )
    assert result is None
    assert hero.sheet.feature_choices[KEY] == [MULTI]


def test_the_other_option_is_recorded_too(registry):
    hero = hunter_six(registry)
    level_up(hero, registry)
    apply_level_choices(hero, registry, LevelChoices(level=7, feature_choices={KEY: [ESCAPE]}))
    assert hero.sheet.feature_choices[KEY] == [ESCAPE]


def test_level_up_without_the_choice_is_missing(registry):
    hero = hunter_six(registry)
    level_up(hero, registry)
    # обязательность выбора -- missing_choices (apply_level_choices её не проверяет)
    missing = missing_choices(hero, registry, LevelChoices(level=7))
    assert f"не выбран вариант умения {KEY}" in missing
