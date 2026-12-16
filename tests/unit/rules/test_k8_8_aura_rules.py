# Шаг К8.8 (docs/plan-k8.md, «Тестовые сценарии» К8.8; решение 16): ауры паладина, правила вне боя.
#   * умения: aura_of_protection (6), aura_of_courage (10), aura_of_devotion (Преданность 7);
#   * ai_dm.rules.paladin_aura: protection_bonus (мод. Хар, не меньше 1; 0 без умения,
#     недееспособному и на 0 HP), party_bonus (наибольший по партии, не складывается),
#     warded_conditions;
#   * /sheet: rules/derived.saving_throw_parts паладина 6+ несёт слагаемое ("аура", n);
#   * вне боя: rules/checks.saving_throw(..., party=[...]) даёт ("аура", n) партии (сценарий 8).
import pytest
from protocol_kit import ScriptedRng

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.checks import saving_throw
from ai_dm.rules.derived import hero_feature_ids, saving_throw_bonus, saving_throw_parts
from ai_dm.state.creature import AppliedCondition

ABILITY = "wis"
DC = 15
FACE = 10
NEW_FEATURES = ("aura_of_protection", "aura_of_courage", "aura_of_devotion")


def paladin_at(registry, level, cha=16, subclass="keep"):
    hero = build_hero("paladin", level, registry)
    hero.sheet.abilities["cha"] = cha
    if subclass != "keep":
        hero.sheet.primary.subclass_id = subclass
    return hero


def fighter(registry):
    hero = build_hero("fighter", 5, registry)
    hero.id = "fighter"
    return hero


def aura_part(hero, registry):
    return [p for p in saving_throw_parts(hero, registry, ABILITY) if p[0] == "аура"]


def new_module():
    from ai_dm.rules import paladin_aura

    return paladin_aura


# --- 1: умения в данных ---

def test_hero_ten_has_the_aura_features(registry):
    ids = hero_feature_ids(build_hero("paladin", 10, registry), registry)
    for wanted in NEW_FEATURES:
        assert wanted in ids


def test_hero_five_has_none_of_the_aura_features(registry):
    ids = hero_feature_ids(build_hero("paladin", 5, registry), registry)
    for absent in NEW_FEATURES:
        assert absent not in ids


def test_aura_features_exist_in_the_registry(registry):
    for feature_id in NEW_FEATURES:
        assert registry.get("feature", feature_id).id == feature_id


def test_protection_comes_at_six_and_courage_at_ten(registry):
    five = hero_feature_ids(paladin_at(registry, 5), registry)
    six = hero_feature_ids(paladin_at(registry, 6), registry)
    nine = hero_feature_ids(paladin_at(registry, 9), registry)
    ten = hero_feature_ids(paladin_at(registry, 10), registry)
    assert "aura_of_protection" not in five and "aura_of_protection" in six
    assert "aura_of_courage" not in nine and "aura_of_courage" in ten


def test_devotion_aura_comes_at_seven_with_the_oath(registry):
    six = hero_feature_ids(paladin_at(registry, 6), registry)
    seven = hero_feature_ids(paladin_at(registry, 7), registry)
    assert "aura_of_devotion" not in six and "aura_of_devotion" in seven


def test_devotion_aura_is_devotion_only(registry):
    ids = hero_feature_ids(paladin_at(registry, 10, subclass=None), registry)
    assert "aura_of_devotion" not in ids
    assert "aura_of_courage" in ids


# --- 1: /sheet, спасброски паладина ---

def test_sheet_paladin_six_with_cha_sixteen_has_aura_plus_three(registry):
    assert aura_part(paladin_at(registry, 6, cha=16), registry) == [("аура", 3)]


def test_sheet_paladin_six_with_cha_eight_has_aura_plus_one(registry):
    assert aura_part(paladin_at(registry, 6, cha=8), registry) == [("аура", 1)]


def test_sheet_paladin_five_has_no_aura_part(registry):
    assert aura_part(paladin_at(registry, 5, cha=16), registry) == []


def test_sheet_aura_is_in_every_ability_save(registry):
    hero = paladin_at(registry, 6, cha=16)
    for ability in ("str", "dex", "con", "int", "wis", "cha"):
        parts = [p for p in saving_throw_parts(hero, registry, ability) if p[0] == "аура"]
        assert parts == [("аура", 3)]


def test_sheet_save_bonus_includes_the_aura(registry):
    hero = paladin_at(registry, 6, cha=16)
    parts = saving_throw_parts(hero, registry, ABILITY)
    assert saving_throw_bonus(hero, registry, ABILITY) == sum(value for _, value in parts)


def test_sheet_aura_is_the_only_difference_with_level_five_shape(registry):
    hero = paladin_at(registry, 6, cha=16)
    names = [name for name, _ in saving_throw_parts(hero, registry, ABILITY)]
    assert names.count("аура") == 1


# --- protection_bonus ---

@pytest.mark.parametrize("cha, bonus", [(16, 3), (20, 5), (10, 1), (8, 1)])
def test_protection_bonus_is_charisma_modifier_at_least_one(registry, cha, bonus):
    assert new_module().protection_bonus(paladin_at(registry, 6, cha=cha), registry) == bonus


def test_protection_bonus_is_zero_without_the_feature(registry):
    assert new_module().protection_bonus(paladin_at(registry, 5), registry) == 0


def test_protection_bonus_is_zero_when_incapacitated(registry):
    hero = paladin_at(registry, 6)
    hero.creature.conditions.append(AppliedCondition(id="incapacitated", source="x"))
    assert new_module().protection_bonus(hero, registry) == 0


def test_protection_bonus_is_zero_when_unconscious(registry):
    hero = paladin_at(registry, 6)
    hero.creature.conditions.append(AppliedCondition(id="unconscious", source="0_hp"))
    assert new_module().protection_bonus(hero, registry) == 0


def test_protection_bonus_is_zero_at_zero_hp(registry):
    hero = paladin_at(registry, 6)
    hero.creature.hp_current = 0
    assert new_module().protection_bonus(hero, registry) == 0


def test_protection_bonus_works_at_one_hp(registry):
    hero = paladin_at(registry, 6)
    hero.creature.hp_current = 1
    assert new_module().protection_bonus(hero, registry) == 3


def test_protection_bonus_of_a_non_paladin_is_zero(registry):
    assert new_module().protection_bonus(fighter(registry), registry) == 0


# --- party_bonus ---

def test_party_bonus_takes_the_best_paladin_without_summing(registry):
    weak = paladin_at(registry, 6, cha=14)
    strong = paladin_at(registry, 6, cha=18)
    weak.id, strong.id = "weak", "strong"
    party = [weak, strong, fighter(registry)]
    assert new_module().party_bonus(fighter(registry), party, registry) == 4


def test_party_bonus_reaches_a_hero_without_aura(registry):
    pal = paladin_at(registry, 6, cha=16)
    assert new_module().party_bonus(fighter(registry), [pal, fighter(registry)], registry) == 3


def test_party_bonus_includes_the_paladin_himself(registry):
    pal = paladin_at(registry, 6, cha=16)
    assert new_module().party_bonus(pal, [pal], registry) == 3


def test_party_bonus_is_zero_without_paladins(registry):
    assert new_module().party_bonus(fighter(registry), [fighter(registry)], registry) == 0


def test_party_bonus_skips_the_incapacitated_paladin(registry):
    strong = paladin_at(registry, 6, cha=20)
    strong.creature.conditions.append(AppliedCondition(id="incapacitated", source="x"))
    weak = paladin_at(registry, 6, cha=14)
    assert new_module().party_bonus(fighter(registry), [strong, weak], registry) == 2


def test_party_bonus_skips_a_paladin_at_zero_hp(registry):
    strong = paladin_at(registry, 6, cha=20)
    strong.creature.hp_current = 0
    assert new_module().party_bonus(fighter(registry), [strong], registry) == 0


# --- warded_conditions ---

def test_warded_devotion_seven_is_charm_only(registry):
    assert new_module().warded_conditions(paladin_at(registry, 7), registry) == {"charmed"}


def test_warded_devotion_ten_is_charm_and_fear(registry):
    assert new_module().warded_conditions(paladin_at(registry, 10), registry) == {
        "charmed", "frightened",
    }


def test_warded_non_devotion_ten_is_fear_only(registry):
    hero = paladin_at(registry, 10, subclass=None)
    assert new_module().warded_conditions(hero, registry) == {"frightened"}


def test_warded_devotion_six_is_empty(registry):
    assert new_module().warded_conditions(paladin_at(registry, 6), registry) == set()


def test_warded_nine_has_no_fear_ward(registry):
    assert "frightened" not in new_module().warded_conditions(paladin_at(registry, 9), registry)


def test_warded_is_empty_when_incapacitated(registry):
    hero = paladin_at(registry, 10)
    hero.creature.conditions.append(AppliedCondition(id="stunned", source="x"))
    assert new_module().warded_conditions(hero, registry) == set()


def test_warded_is_empty_at_zero_hp(registry):
    hero = paladin_at(registry, 10)
    hero.creature.hp_current = 0
    assert new_module().warded_conditions(hero, registry) == set()


# --- 8: вне боя, rules/checks.saving_throw ---

def throw(registry, hero, **kwargs):
    rng = ScriptedRng(d20=[FACE])
    return saving_throw(hero, registry, rng, ABILITY, dc=DC, **kwargs)


def test_out_of_combat_party_hero_gets_the_aura(registry):
    ally = fighter(registry)
    base = FACE + saving_throw_bonus(ally, registry, ABILITY)
    result = throw(registry, ally, party=[paladin_at(registry, 6, cha=16), ally])
    assert result.total == base + 3


def test_out_of_combat_aura_is_a_named_part_in_the_log(registry):
    ally = fighter(registry)
    result = throw(registry, ally, party=[paladin_at(registry, 6, cha=16), ally])
    assert "аура" in result.log.text


def test_out_of_combat_without_party_a_non_paladin_gets_nothing(registry):
    ally = fighter(registry)
    result = throw(registry, ally)
    assert result.total == FACE + saving_throw_bonus(ally, registry, ABILITY)
    assert "аура" not in result.log.text


def test_out_of_combat_without_party_the_paladin_has_his_own_aura_once(registry):
    pal = paladin_at(registry, 6, cha=16)
    result = throw(registry, pal)
    assert result.total == FACE + saving_throw_bonus(pal, registry, ABILITY)
    assert result.log.text.count("аура") == 1


def test_out_of_combat_paladin_in_party_gets_the_aura_once(registry):
    pal = paladin_at(registry, 6, cha=16)
    result = throw(registry, pal, party=[pal, fighter(registry)])
    assert result.total == FACE + saving_throw_bonus(pal, registry, ABILITY)
    assert result.log.text.count("аура") == 1


def test_out_of_combat_two_paladins_give_the_larger_aura_only(registry):
    ally = fighter(registry)
    weak = paladin_at(registry, 6, cha=14)
    strong = paladin_at(registry, 6, cha=18)
    weak.id, strong.id = "weak", "strong"
    result = throw(registry, ally, party=[weak, strong, ally])
    assert result.total == FACE + saving_throw_bonus(ally, registry, ABILITY) + 4


def test_out_of_combat_party_without_a_paladin_adds_nothing(registry):
    ally = fighter(registry)
    result = throw(registry, ally, party=[ally])
    assert result.total == FACE + saving_throw_bonus(ally, registry, ABILITY)


def test_out_of_combat_party_with_a_level_five_paladin_adds_nothing(registry):
    ally = fighter(registry)
    result = throw(registry, ally, party=[paladin_at(registry, 5), ally])
    assert result.total == FACE + saving_throw_bonus(ally, registry, ABILITY)


def test_out_of_combat_downed_paladin_gives_nothing(registry):
    ally = fighter(registry)
    pal = paladin_at(registry, 6, cha=16)
    pal.creature.hp_current = 0
    result = throw(registry, ally, party=[pal, ally])
    assert result.total == FACE + saving_throw_bonus(ally, registry, ABILITY)
