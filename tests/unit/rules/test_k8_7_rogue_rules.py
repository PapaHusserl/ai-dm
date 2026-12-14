# Шаг К8.7 (docs/plan-k8.md, «Тестовые сценарии» К8.7; решение 15): плут 6-10, правила вне боя.
#   * умения в данных: Экспертиза (6, вторая строка expertise), Надёжный талант reliable_talent (7),
#     Уклонение evasion (7), Скрытное мастерство supreme_sneak (Вор 9);
#   * Экспертиза 6: expertise_total плута 6 = 4, плута 5 = 2; при росте до 6 -- выбор двух навыков;
#   * Надёжный талант (контракт): rules/roll_pipeline.roll для kind="check" со skill, которым
#     герой владеет, плут 7+: к20 меньше 10 считается 10; строка броска содержит «Надёжный талант»;
#     без владения навыком, плут 6, спасбросок и атака -- без изменений;
#   * Уклонение плута 7 -- общий rules/evasion.scale (код К8.5).
import pytest
from protocol_kit import ScriptedRng

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.checks import saving_throw, skill_check
from ai_dm.rules.derived import hero_feature_ids, skill_bonus
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_options,
    expertise_total,
    level_up,
    required_choices,
)
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.state.hero import LevelChoices

NEW_FEATURES = ("reliable_talent", "supreme_sneak")
TALENT = "Надёжный талант"
DC = 15


def rogue_at(registry, level):
    return build_hero("rogue", level, registry)


def proficient_skill(hero):
    return hero.sheet.skill_proficiencies[0]


def unproficient_skill(hero):
    for skill in ("arcana", "medicine", "religion", "animal_handling", "history", "nature"):
        if skill not in hero.sheet.skill_proficiencies:
            return skill
    raise AssertionError("у плута не нашлось навыка без владения")


def check(registry, hero, skill, *faces, **kwargs):
    return skill_check(hero, registry, ScriptedRng(d20=list(faces)), skill, dc=DC, **kwargs)


# --- умения в данных ---

def test_new_features_exist_in_the_registry(registry):
    for feature_id in NEW_FEATURES:
        assert registry.get("feature", feature_id).id == feature_id


def test_thief_ten_has_the_new_features_and_evasion(registry):
    hero = rogue_at(registry, 10)
    assert hero.sheet.primary.subclass_id == "thief"
    ids = hero_feature_ids(hero, registry)
    for wanted in (*NEW_FEATURES, "evasion"):
        assert wanted in ids


def test_rogue_five_has_none_of_the_new_features(registry):
    ids = hero_feature_ids(rogue_at(registry, 5), registry)
    for absent in (*NEW_FEATURES, "evasion"):
        assert absent not in ids


def test_reliable_talent_and_evasion_come_at_seven(registry):
    six = hero_feature_ids(rogue_at(registry, 6), registry)
    seven = hero_feature_ids(rogue_at(registry, 7), registry)
    assert not {"reliable_talent", "evasion"} & set(six)
    assert {"reliable_talent", "evasion"} <= set(seven)


def test_supreme_sneak_comes_at_nine_for_the_thief(registry):
    eight = hero_feature_ids(rogue_at(registry, 8), registry)
    nine = hero_feature_ids(rogue_at(registry, 9), registry)
    assert "supreme_sneak" not in eight and "supreme_sneak" in nine


def test_supreme_sneak_is_thief_only(registry):
    hero = rogue_at(registry, 9)
    hero.sheet.primary.subclass_id = None
    assert "supreme_sneak" not in hero_feature_ids(hero, registry)


# --- 1: Экспертиза 6 ---

def test_expertise_total_of_rogue_six_is_four(registry):
    assert expertise_total(registry, registry.get("class", "rogue"), 6) == 4


def test_expertise_total_of_rogue_five_is_two(registry):
    assert expertise_total(registry, registry.get("class", "rogue"), 5) == 2


def test_rogue_six_must_choose_expertise(registry):
    hero = rogue_at(registry, 5)
    assert "expertise" in required_choices(hero, registry, 6)


def test_rogue_five_has_no_expertise_choice_at_five(registry):
    hero = rogue_at(registry, 4)
    assert "expertise" not in required_choices(hero, registry, 5)


def test_expertise_options_are_proficient_skills_without_expertise(registry):
    hero = rogue_at(registry, 5)
    taken = set(hero.sheet.skill_expertise)
    level_up(hero, registry)
    options = choice_options(hero, registry, "expertise")
    assert options
    assert not taken & set(options)
    assert set(options) <= set(hero.sheet.skill_proficiencies)


def test_level_six_choice_adds_two_expertise_skills(registry):
    hero = rogue_at(registry, 5)
    before = list(hero.sheet.skill_expertise)
    level_up(hero, registry)
    picked = choice_options(hero, registry, "expertise")[:2]
    result = apply_level_choices(hero, registry, LevelChoices(level=6, expertise=picked))
    assert result is None
    assert hero.sheet.skill_expertise == before + picked


def test_built_rogue_six_has_four_expertise_skills(registry):
    assert len(rogue_at(registry, 6).sheet.skill_expertise) == 4


# --- 2: Надёжный талант ---

def test_reliable_talent_raises_a_low_die_to_ten(registry):
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    result = check(registry, hero, skill, 3)
    assert result.total == 10 + skill_bonus(hero, registry, skill)


def test_reliable_talent_is_named_in_the_log(registry):
    hero = rogue_at(registry, 7)
    assert TALENT in check(registry, hero, proficient_skill(hero), 3).log.text


def test_reliable_talent_raises_nine_to_ten(registry):
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    assert check(registry, hero, skill, 9).total == 10 + skill_bonus(hero, registry, skill)


def test_reliable_talent_leaves_ten_alone_without_a_log_line(registry):
    hero = rogue_at(registry, 7)
    assert TALENT not in check(registry, hero, proficient_skill(hero), 10).log.text


def test_reliable_talent_leaves_a_high_die_alone(registry):
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    result = check(registry, hero, skill, 12)
    assert result.total == 12 + skill_bonus(hero, registry, skill)
    assert TALENT not in result.log.text


def test_reliable_talent_can_turn_a_failure_into_a_success(registry):
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    dc = 10 + skill_bonus(hero, registry, skill)
    result = skill_check(hero, registry, ScriptedRng(d20=[2]), skill, dc=dc)
    assert result.outcome == "success"


def test_no_reliable_talent_without_proficiency(registry):
    hero = rogue_at(registry, 7)
    skill = unproficient_skill(hero)
    result = check(registry, hero, skill, 3)
    assert result.total == 3 + skill_bonus(hero, registry, skill)
    assert TALENT not in result.log.text


def test_no_reliable_talent_at_level_six(registry):
    hero = rogue_at(registry, 6)
    skill = proficient_skill(hero)
    result = check(registry, hero, skill, 3)
    assert result.total == 3 + skill_bonus(hero, registry, skill)
    assert TALENT not in result.log.text


def test_non_rogue_with_proficiency_has_no_reliable_talent(registry):
    hero = build_hero("fighter", 7, registry)
    skill = proficient_skill(hero)
    # СЛ 1: Тактический ум воина (d10 при провале) не вмешивается
    result = skill_check(hero, registry, ScriptedRng(d20=[3, 3]), skill, dc=1)
    assert result.total == 3 + skill_bonus(hero, registry, skill)


def test_reliable_talent_works_after_the_advantage_pick(registry):
    # помеха: берётся меньшая кость (3), и уже она поднимается до 10
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    result = check(registry, hero, skill, 15, 3, base_adv="disadvantage")
    assert result.total == 10 + skill_bonus(hero, registry, skill)


def test_reliable_talent_does_not_lift_the_unpicked_high_die(registry):
    # помеха, обе кости выше 10: итог по меньшей, талант молчит
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    result = check(registry, hero, skill, 15, 12, base_adv="disadvantage")
    assert result.total == 12 + skill_bonus(hero, registry, skill)
    assert TALENT not in result.log.text


def test_reliable_talent_ignores_a_saving_throw(registry):
    hero = rogue_at(registry, 7)
    result = saving_throw(hero, registry, ScriptedRng(d20=[3]), "dex", dc=DC)
    assert result.natural == 3
    assert TALENT not in result.log.text


def test_reliable_talent_ignores_an_attack_roll(registry):
    hero = rogue_at(registry, 7)
    request = RollRequest(
        kind="attack", actor=hero, actor_id=hero.id, ability="dex", bonus=5,
        bonus_parts=[("Лов", 5)], dc=DC,
    )
    result = roll(request, ScriptedRng(d20=[3]), registry)
    assert result.total == 3 + 5
    assert TALENT not in result.log.text


def test_reliable_talent_works_in_the_shared_pipeline_for_a_check(registry):
    # конвейер напрямую: kind="check" со skill, которым герой владеет
    hero = rogue_at(registry, 7)
    skill = proficient_skill(hero)
    request = RollRequest(
        kind="check", actor=hero, actor_id=hero.id, ability="dex", skill=skill, bonus=2,
        bonus_parts=[("бонус", 2)], dc=DC,
    )
    assert roll(request, ScriptedRng(d20=[4]), registry).total == 10 + 2


def test_reliable_talent_ignores_a_check_without_a_skill(registry):
    # «чистая» проверка характеристики -- не проверка навыка
    hero = rogue_at(registry, 7)
    request = RollRequest(
        kind="check", actor=hero, actor_id=hero.id, ability="dex", bonus=2,
        bonus_parts=[("Лов", 2)], dc=DC,
    )
    assert roll(request, ScriptedRng(d20=[4]), registry).total == 4 + 2


# --- 4: Уклонение плута 7 (общий код К8.5) ---

def evade(registry, level, saved, half=True, ability="dex", total=24):
    from ai_dm.rules.evasion import scale

    return scale(rogue_at(registry, level), registry, ability, total, saved, half)


def test_rogue_seven_saved_dex_takes_nothing(registry):
    assert evade(registry, 7, saved=True) == 0


def test_rogue_seven_failed_dex_takes_half(registry):
    assert evade(registry, 7, saved=False) == 12


def test_rogue_six_saved_dex_takes_half(registry):
    assert evade(registry, 6, saved=True) == 12


def test_rogue_six_failed_dex_takes_full(registry):
    assert evade(registry, 6, saved=False) == 24


@pytest.mark.parametrize("ability", ["wis", "con"])
def test_rogue_seven_other_ability_failed_takes_full(registry, ability):
    assert evade(registry, 7, saved=False, ability=ability) == 24
