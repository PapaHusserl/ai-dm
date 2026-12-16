# Шаг К8.4 (docs/plan-k8.md, «Тестовые сценарии» К8.4; решение 11): воин 6-10, правила вне боя.
#   * умения в данных: Дополнительный боевой стиль (Чемпион 7), Несгибаемость (9, пул indomitable 1,
#     длинный отдых), Мастер тактики (9), Героический воин (Чемпион 10);
#   * Чемпион 7 выбирает второй боевой стиль (required_choices содержит fighting_style);
#   * Несгибаемость: rules/indomitable.apply(hero, registry, rng, result) -> result, зовёт
#     rules/checks.saving_throw -- переброс проваленного спасброска с прибавкой уровня воина.
from protocol_kit import ScriptedRng, fighter_choices

from ai_dm.core.clock import GameClock
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.builder import build_character
from ai_dm.rules.checks import saving_throw
from ai_dm.rules.derived import armor_class, hero_feature_ids, saving_throw_bonus
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_options,
    level_up,
    required_choices,
    sync_resources,
)
from ai_dm.rules.rests import long_rest
from ai_dm.state.hero import LevelChoices

DC = 15
ABILITY = "wis"
NEW_FEATURES = ("additional_fighting_style", "indomitable", "tactical_master", "heroic_warrior")


def fighter_at(registry, level, subclass=None):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.primary.level = level
    hero.sheet.primary.subclass_id = subclass
    sync_resources(hero, registry)
    return hero


def pool(hero):
    return hero.creature.resources["indomitable"]


# --- умения в данных ---

def test_hero_ten_has_the_new_features(registry):
    ids = hero_feature_ids(build_hero("fighter", 10, registry), registry)
    for wanted in NEW_FEATURES:
        assert wanted in ids


def test_hero_five_has_none_of_the_new_features(registry):
    ids = hero_feature_ids(build_hero("fighter", 5, registry), registry)
    for absent in NEW_FEATURES:
        assert absent not in ids


def test_new_features_exist_in_the_registry(registry):
    for feature_id in NEW_FEATURES:
        assert registry.get("feature", feature_id).id == feature_id


def test_class_features_come_at_nine(registry):
    eight = hero_feature_ids(fighter_at(registry, 8), registry)
    nine = hero_feature_ids(fighter_at(registry, 9), registry)
    assert not {"indomitable", "tactical_master"} & set(eight)
    assert {"indomitable", "tactical_master"} <= set(nine)


def test_champion_features_come_at_seven_and_ten(registry):
    six = hero_feature_ids(fighter_at(registry, 6, "champion"), registry)
    seven = hero_feature_ids(fighter_at(registry, 7, "champion"), registry)
    nine = hero_feature_ids(fighter_at(registry, 9, "champion"), registry)
    ten = hero_feature_ids(fighter_at(registry, 10, "champion"), registry)
    assert "additional_fighting_style" not in six and "additional_fighting_style" in seven
    assert "heroic_warrior" not in nine and "heroic_warrior" in ten


def test_heroic_warrior_is_champion_only(registry):
    assert "heroic_warrior" not in hero_feature_ids(fighter_at(registry, 10), registry)


def test_indomitable_pool_is_one_at_nine(registry):
    assert (pool(fighter_at(registry, 9)).current, pool(fighter_at(registry, 9)).max) == (1, 1)


def test_no_indomitable_pool_at_eight(registry):
    assert "indomitable" not in fighter_at(registry, 8).creature.resources


# --- 1-2: второй боевой стиль Чемпиона 7 ---

def champion_six(registry):
    return build_hero("fighter", 6, registry)


def test_champion_seven_must_choose_a_second_fighting_style(registry):
    hero = champion_six(registry)
    assert hero.sheet.primary.subclass_id == "champion"
    assert "fighting_style" in required_choices(hero, registry, 7)


def test_second_style_options_skip_the_taken_one(registry):
    hero = champion_six(registry)
    taken = [f for f in hero.sheet.feats if registry.get("feat", f).category == "fighting_style"]
    assert taken
    level_up(hero, registry)
    options = choice_options(hero, registry, "fighting_style")
    assert options
    assert not set(taken) & set(options)


def test_second_style_is_in_the_sheet_and_works(registry):
    hero = champion_six(registry)
    hero.sheet.feats = [
        f for f in hero.sheet.feats if registry.get("feat", f).category != "fighting_style"
    ] + ["archery"]
    before = armor_class(hero, registry)
    level_up(hero, registry)
    result = apply_level_choices(hero, registry, LevelChoices(level=7, fighting_style="defense"))
    assert result is None
    assert "archery" in hero.sheet.feats and "defense" in hero.sheet.feats
    assert armor_class(hero, registry) == before + 1


def test_plain_fighter_seven_has_no_style_choice(registry):
    hero = fighter_at(registry, 6)
    assert "fighting_style" not in required_choices(hero, registry, 7)


def test_champion_six_has_no_style_choice(registry):
    assert "fighting_style" not in required_choices(champion_six(registry), registry, 6)


# --- 3-5: Несгибаемость вне боя ---

def save(registry, hero, total, *more, dc=DC):
    # первая кость подбирается так, чтобы итог до Несгибаемости был total; more -- кости переброса
    face = total - saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[face, *more])
    return saving_throw(hero, registry, rng, ABILITY, dc=dc), rng


def test_failed_save_is_rerolled_with_the_fighter_level(registry):
    hero = fighter_at(registry, 9)
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    result, _ = save(registry, hero, 10, 8)
    assert (result.outcome, result.total) == ("success", 8 + bonus + 9)


def test_rescued_save_spends_the_charge(registry):
    hero = fighter_at(registry, 9)
    save(registry, hero, 10, 8)
    assert pool(hero).current == 0


def test_rescued_save_log_names_indomitable(registry):
    result, _ = save(registry, fighter_at(registry, 9), 10, 8)
    assert "Несгибаемость" in result.log.text


def test_new_result_is_final_even_if_it_fails_again(registry):
    hero = fighter_at(registry, 9)
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    result, _ = save(registry, hero, 10, 2)
    assert (result.outcome, result.total) == ("fail", 2 + bonus + 9)
    assert pool(hero).current == 0


def test_hopeless_save_does_not_spend_the_charge(registry):
    # даже 20 на перебросе не дотянет: СЛ > 20 + бонус + уровень
    hero = fighter_at(registry, 9)
    dc = 20 + saving_throw_bonus(hero, registry, ABILITY) + 9 + 1
    result, rng = save(registry, hero, 10, 20, dc=dc)
    assert result.outcome == "fail"
    assert (pool(hero).current, rng.left("d20")) == (1, 1)


def test_successful_save_does_not_use_indomitable(registry):
    hero = fighter_at(registry, 9)
    result, rng = save(registry, hero, 16, 20)
    assert (result.outcome, pool(hero).current, rng.left("d20")) == ("success", 1, 1)


def test_empty_pool_means_no_reroll(registry):
    hero = fighter_at(registry, 9)
    pool(hero).current = 0
    result, rng = save(registry, hero, 10, 20)
    assert (result.outcome, rng.left("d20")) == ("fail", 1)


def test_long_rest_restores_the_charge(registry, cfg):
    hero = fighter_at(registry, 9)
    pool(hero).current = 0
    long_rest(hero, registry, GameClock(), cfg)
    assert pool(hero).current == 1


def test_fighter_eight_has_no_reroll(registry):
    hero = fighter_at(registry, 8)
    result, rng = save(registry, hero, 10, 20)
    assert (result.outcome, rng.left("d20")) == ("fail", 1)


# --- К8.12: добивание мутантов Несгибаемости (спасбросок Сил: бонус не нулевой) ---

def str_save(registry, hero, first, reroll, dc):
    rng = ScriptedRng(d20=[first, reroll])
    return saving_throw(hero, registry, rng, "str", dc=dc), rng


def test_reroll_adds_the_save_bonus_and_level_to_the_new_die(registry):
    hero = fighter_at(registry, 9)
    bonus = saving_throw_bonus(hero, registry, "str")
    result, _ = str_save(registry, hero, 1, 8, dc=15)
    assert (result.total, result.natural) == (8 + bonus + 9, 8)


def test_reroll_total_equal_to_dc_is_a_success(registry):
    hero = fighter_at(registry, 9)
    dc = 8 + saving_throw_bonus(hero, registry, "str") + 9
    result, _ = str_save(registry, hero, 1, 8, dc=dc)
    assert result.outcome == "success"


def test_reroll_that_can_only_just_reach_the_dc_is_made(registry):
    # 20 на перебросе даёт ровно СЛ: переброс возможен и заряд тратится
    hero = fighter_at(registry, 9)
    dc = 20 + saving_throw_bonus(hero, registry, "str") + 9
    result, _ = str_save(registry, hero, 1, 20, dc=dc)
    assert (result.outcome, pool(hero).current) == ("success", 0)


def test_result_without_dc_is_returned_untouched(registry):
    from types import SimpleNamespace

    from ai_dm.rules.indomitable import apply

    hero = fighter_at(registry, 9)
    result = SimpleNamespace(outcome="fail", dc=None, natural=5, total=5)
    assert apply(hero, registry, ScriptedRng(d20=[20]), result) is result
    assert pool(hero).current == 1


def test_result_without_natural_is_returned_untouched(registry):
    from types import SimpleNamespace

    from ai_dm.rules.indomitable import apply

    hero = fighter_at(registry, 9)
    result = SimpleNamespace(outcome="fail", dc=15, natural=None, total=5)
    assert apply(hero, registry, ScriptedRng(d20=[20]), result) is result
    assert pool(hero).current == 1


# --- 7: порядок с вдохновением ---

def test_inspiration_goes_first_and_saves_indomitable(registry):
    hero = fighter_at(registry, 9)
    hero.heroic_inspiration = True
    result, rng = save(registry, hero, 10, 20, 20)
    assert result.outcome == "success"
    assert (hero.heroic_inspiration, pool(hero).current, rng.left("d20")) == (False, 1, 1)


def test_indomitable_follows_a_failed_inspiration_reroll(registry):
    hero = fighter_at(registry, 9)
    hero.heroic_inspiration = True
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    result, rng = save(registry, hero, 10, 5, 12)
    assert (result.outcome, result.total) == ("success", 12 + bonus + 9)
    assert (hero.heroic_inspiration, pool(hero).current, rng.left("d20")) == (False, 0, 0)
