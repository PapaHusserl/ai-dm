# К4 П1: варвар и монах 1-5 -- данные классов (В1, М1), защита без доспехов (В2, М3), лист (О1),
# повышение уровня (О3), пулы ярости/фокуса/метаболизма через resources (О4).
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "content"))

from test_class_kits import barbarian_choices, monk_choices  # noqa: E402
from test_classes_1_20 import hero_at  # noqa: E402

from ai_dm.core.clock import GameClock  # noqa: E402
from ai_dm.core.rng import Rng  # noqa: E402
from ai_dm.game.commands import ac_text  # noqa: E402
from ai_dm.game.sheet_text import sheet_stat_lines  # noqa: E402
from ai_dm.rules import derived, rage  # noqa: E402
from ai_dm.rules.builder import build_character  # noqa: E402
from ai_dm.rules.derived import (  # noqa: E402
    armor_class,
    hero_sources,
    hero_speed,
    martial_arts_die,
    mastery_limit,
    resource_maxes,
    weapon_proficient,
)
from ai_dm.rules.progression import (  # noqa: E402
    choice_options,
    level_up,
    missing_choices,
    primal_errors,
    required_choices,
)
from ai_dm.rules.rests import long_rest, short_rest  # noqa: E402
from ai_dm.state.creature import ActiveEffect  # noqa: E402
from ai_dm.state.hero import HeroState, LevelChoices  # noqa: E402


def barbarian(registry):
    return build_character(barbarian_choices(), registry)


def monk(registry):
    return build_character(monk_choices(), registry)


def bare(hero):
    hero.equipped.armor = None
    hero.equipped.shield = None
    return hero


# В1, М1: данные классов


def test_barbarian_class_data_matches_srd(registry):
    c = registry.get("class", "barbarian")
    assert (c.hit_die, c.saving_throws) == (12, ["str", "con"])
    assert c.skill_choices.count == 2
    assert set(c.skill_choices.options) == {
        "animal_handling", "athletics", "intimidation", "nature", "perception", "survival",
    }
    assert c.armor_training == ["light", "medium", "shield"]
    assert c.weapon_training == ["simple", "martial"]


def test_monk_class_data_matches_srd(registry):
    c = registry.get("class", "monk")
    assert (c.hit_die, c.saving_throws) == (8, ["str", "dex"])
    assert c.skill_choices.count == 2
    assert set(c.skill_choices.options) == {
        "acrobatics", "athletics", "history", "insight", "religion", "stealth",
    }
    assert c.armor_training == []
    assert (c.weapon_training, c.weapon_training_properties) == (["simple"], ["light"])
    assert c.weapon_mastery_count == 0


def test_barbarian_and_monk_build(registry):
    assert isinstance(barbarian(registry), HeroState)
    assert isinstance(monk(registry), HeroState)


@pytest.mark.parametrize("weapon_id, ok", [
    ("spear", True), ("dagger", True), ("shortsword", True), ("scimitar", True),
    ("longsword", False), ("greataxe", False),
])
def test_monk_weapons_are_simple_and_light_martial(registry, weapon_id, ok):
    c = registry.get("class", "monk")
    assert weapon_proficient(c, registry.get("weapon", weapon_id)) is ok


def test_barbarian_is_proficient_with_martial_weapons(registry):
    c = registry.get("class", "barbarian")
    assert weapon_proficient(c, registry.get("weapon", "greataxe"))


@pytest.mark.parametrize("level, limit", [(1, 2), (3, 2), (4, 3), (9, 3), (10, 4)])
def test_barbarian_mastery_limit_by_level(registry, level, limit):
    hero = barbarian(registry)
    hero.sheet.primary.level = level
    assert mastery_limit(hero, registry) == limit


def test_barbarian_starts_with_two_masteries(registry):
    assert barbarian(registry).sheet.weapon_masteries == ["greataxe", "handaxe"]


@pytest.mark.parametrize("class_id, features", [
    ("barbarian", {1: {"rage", "unarmored_defense", "weapon_mastery"},
                   2: {"danger_sense", "reckless_attack"}, 3: {"primal_knowledge"},
                   4: {"ability_score_improvement"}, 5: {"extra_attack", "fast_movement"}}),
    ("monk", {1: {"martial_arts", "monk_unarmored_defense"},
              2: {"monks_focus", "unarmored_movement", "uncanny_metabolism"},
              3: {"deflect_attacks"}, 4: {"ability_score_improvement", "slow_fall"},
              5: {"extra_attack", "stunning_strike"}}),
])
def test_class_features_1_to_5(registry, class_id, features):
    rows = registry.get("class", class_id).features
    got = {lvl: {r.feature for r in rows if r.level == lvl} for lvl in range(1, 6)}
    assert got == features


@pytest.mark.parametrize("subclass_id, feature", [
    ("berserker", "frenzy"), ("open_hand", "open_hand_technique"),
])
def test_subclass_feature_on_level_3(registry, subclass_id, feature):
    rows = registry.get("subclass", subclass_id).features
    # К8: дальше идут умения 6+ (Берсерк -- 6 и 10)
    assert [(r.level, r.feature) for r in rows if r.level <= 5] == [(3, feature)]


# В2, М3: защита без доспехов


def test_barbarian_unarmored_ac_is_10_dex_con(registry):
    # Лов 13 (+1), Тел 15 (+2)
    assert armor_class(bare(barbarian(registry)), registry) == 10 + 1 + 2


def test_barbarian_unarmored_ac_allows_shield(registry):
    hero = bare(barbarian(registry))
    hero.equipped.shield = "shield"
    assert armor_class(hero, registry) == 10 + 1 + 2 + 2


def test_barbarian_in_armor_has_no_con(registry):
    hero = bare(barbarian(registry))
    hero.equipped.armor = "leather_armor"
    assert armor_class(hero, registry) == 11 + 1


def test_barbarian_ac_text_shows_con_part(registry):
    text = ac_text(bare(barbarian(registry)), registry, 0)
    assert text == "КД 13 = Без доспеха 10 + Лов 1 + Тел 2 (Защита без доспехов)"


def test_monk_unarmored_ac_is_10_dex_wis(registry):
    # Лов 17 (+3), Мдр 14 (+2)
    assert armor_class(bare(monk(registry)), registry) == 10 + 3 + 2


def test_monk_with_shield_loses_wis(registry):
    hero = bare(monk(registry))
    hero.equipped.shield = "shield"
    assert armor_class(hero, registry) == 10 + 3 + 2


def test_monk_in_armor_loses_wis(registry):
    hero = bare(monk(registry))
    hero.equipped.armor = "leather_armor"
    assert armor_class(hero, registry) == 11 + 3


def test_fighter_unarmored_ac_has_no_extra_part(registry):
    from test_builder import fighter_choices

    hero = bare(build_character(fighter_choices(), registry))
    text = ac_text(hero, registry, 0)
    assert "Защита без доспехов" not in text


# О4: пулы через resources


@pytest.mark.parametrize("level, rages", [(1, 2), (2, 2), (3, 3), (4, 3), (5, 3)])
def test_rage_pool_by_level(registry, level, rages):
    assert resource_maxes(hero_at(registry, "barbarian", level), registry)["rage"] == rages


@pytest.mark.parametrize("level", [2, 3, 4, 5])
def test_focus_pool_equals_monk_level(registry, level):
    hero = hero_at(registry, "monk", level)
    assert resource_maxes(hero, registry)["focus"] == level
    assert hero.creature.resources["focus"].max == level


def test_monk_level_1_has_no_focus(registry):
    assert "focus" not in resource_maxes(monk(registry), registry)


def test_uncanny_metabolism_is_one_per_long_rest(registry, cfg):
    hero = hero_at(registry, "monk", 2)
    pool = hero.creature.resources["uncanny_metabolism"]
    assert pool.max == 1
    pool.current = 0
    short_rest(hero, registry, Rng(1), GameClock(), cfg=cfg)
    assert pool.current == 0
    long_rest(hero, registry, GameClock(), cfg)
    assert pool.current == 1


def test_rage_short_rest_gives_one_long_rest_gives_all(registry, cfg):
    hero = hero_at(registry, "barbarian", 3)
    pool = hero.creature.resources["rage"]
    pool.current = 0
    short_rest(hero, registry, Rng(1), GameClock(), cfg=cfg)
    assert pool.current == 1
    long_rest(hero, registry, GameClock(), cfg)
    assert pool.current == 3


def test_focus_short_rest_gives_all(registry, cfg):
    hero = hero_at(registry, "monk", 4)
    pool = hero.creature.resources["focus"]
    pool.current = 0
    short_rest(hero, registry, Rng(1), GameClock(), cfg=cfg)
    assert pool.current == 4


# О3: повышение уровня


def test_barbarian_level_3_requires_subclass_berserker(registry):
    hero = hero_at(registry, "barbarian", 3, apply_last=False)
    # К4 П2: лишний навык Первобытного знания -- выбор на 3-м уровне
    assert required_choices(hero, registry, 3) == {"subclass", "primal_skill"}
    assert choice_options(hero, registry, "subclass") == ["berserker"]


def test_missing_choices_names_primal_skill_until_chosen(registry):
    hero = hero_at(registry, "barbarian", 3, apply_last=False)
    word = "не выбран навык Первобытного знания"
    assert word in missing_choices(hero, registry, LevelChoices(level=3))
    chosen = LevelChoices(level=3, feature_choices={"primal_skill": ["nature"]})
    assert word not in missing_choices(hero, registry, chosen)


def test_monk_level_3_requires_subclass_open_hand(registry):
    hero = hero_at(registry, "monk", 3, apply_last=False)
    assert required_choices(hero, registry, 3) == {"subclass"}
    assert choice_options(hero, registry, "subclass") == ["open_hand"]


def test_barbarian_level_4_requires_asi_and_weapon_mastery(registry):
    hero = hero_at(registry, "barbarian", 4, apply_last=False)
    assert required_choices(hero, registry, 4) == {"asi_or_feat", "weapon_mastery"}


def test_monk_level_4_requires_only_asi(registry):
    hero = hero_at(registry, "monk", 4, apply_last=False)
    assert required_choices(hero, registry, 4) == {"asi_or_feat"}


def test_barbarian_has_three_masteries_after_level_4(registry):
    assert len(hero_at(registry, "barbarian", 4).sheet.weapon_masteries) == 3


def test_level_5_hero_has_subclass_and_extra_attack(registry):
    for class_id, subclass_id in (("barbarian", "berserker"), ("monk", "open_hand")):
        hero = hero_at(registry, class_id, 5)
        assert (hero.sheet.level, hero.sheet.subclass_id) == (5, subclass_id)


def test_barbarian_hp_grows_by_7_per_level(registry):
    hero = barbarian(registry)
    before = hero.creature.hp_max
    level_up(hero, registry)
    assert hero.creature.hp_max - before == 7 + 2


# О1: скорость и лист


def test_barbarian_5_speed_is_40_with_fast_movement(registry):
    hero = hero_at(registry, "barbarian", 5)
    assert hero_speed(hero, registry) == 40


def test_barbarian_4_speed_is_30(registry):
    assert hero_speed(hero_at(registry, "barbarian", 4), registry) == 30


def test_monk_2_unarmored_speed_is_40(registry):
    assert hero_speed(bare(hero_at(registry, "monk", 2)), registry) == 40


@pytest.mark.parametrize("slot, item", [("shield", "shield"), ("armor", "leather_armor")])
def test_monk_speed_bonus_needs_no_armor_and_shield(registry, slot, item):
    hero = bare(hero_at(registry, "monk", 2))
    setattr(hero.equipped, slot, item)
    assert hero_speed(hero, registry) == 30


def stat_text(hero, registry):
    return "\n".join(sheet_stat_lines(hero, registry, 200))


def test_sheet_shows_speed_bonus_and_rage(registry):
    text = stat_text(hero_at(registry, "barbarian", 5), registry)
    assert "Скорость 40 фт. (+10 Быстрое движение)" in text
    assert "Ярость 3/3" in text


def test_sheet_shows_focus_and_martial_arts_die(registry):
    text = stat_text(bare(hero_at(registry, "monk", 5)), registry)
    assert "Скорость 40 фт. (+10 Движение без доспехов)" in text
    assert "Фокус 5/5 · Кость боевых искусств d8" in text


def test_monk_1_sheet_has_die_but_no_focus(registry):
    text = stat_text(monk(registry), registry)
    assert "Кость боевых искусств d6" in text
    assert "Фокус" not in text


def test_fighter_sheet_has_no_class_pools(registry):
    from test_builder import fighter_choices

    text = stat_text(build_character(fighter_choices(), registry), registry)
    assert "Ярость" not in text and "Фокус" not in text
    assert "Скорость 30 фт. ·" in text


@pytest.mark.parametrize("level, die", [(1, 6), (4, 6), (5, 8), (11, 10), (17, 12)])
def test_martial_arts_die_by_level(registry, level, die):
    hero = monk(registry)
    hero.sheet.primary.level = level
    assert martial_arts_die(hero, registry) == die


# разбор выживших мутантов


def test_primal_errors_skill_not_chosen_on_this_level(registry):
    hero = hero_at(registry, "barbarian", 2)
    choices = LevelChoices(level=2, feature_choices={"primal_skill": ["nature"]})
    assert primal_errors(hero, registry, choices, set()) == [
        ("option_invalid", "навык Первобытного знания на этом уровне не выбирается"),
    ]


def test_primal_errors_lists_rejected_skills(registry):
    hero = hero_at(registry, "barbarian", 3, apply_last=False)
    choices = LevelChoices(level=3, feature_choices={"primal_skill": ["nature", "arcana"]})
    needed = required_choices(hero, registry, 3)
    assert primal_errors(hero, registry, choices, needed) == [
        ("option_invalid", "навык Первобытного знания недоступен: nature, arcana"),
    ]


def test_primal_knowledge_works_in_leather_armor(registry):
    hero = hero_at(registry, "barbarian", 3)
    hero.equipped.armor = "leather_armor"
    hero.creature.active_effects.append(ActiveEffect(id="rage", source="hero", kind="flag"))
    assert rage.skill_ability(hero, registry, "stealth", "dex") == "str"


def test_hero_sources_include_feats(registry):
    hero = monk(registry)
    assert hero.sheet.feats
    ids = {source.id for source in hero_sources(hero, registry)}
    assert set(hero.sheet.feats) <= ids


class FakeRegistry:
    def __init__(self, features):
        self.features = features

    def get(self, kind, feature_id):
        return self.features[feature_id]


def effect(type_, target, ability=None, when=None, value=None):
    return SimpleNamespace(type=type_, target=target, ability=ability, when=when, value=value)


def unarmored_with(monkeypatch, registry, effects):
    feature = SimpleNamespace(name="Умение", effects=effects)
    hero = bare(barbarian(registry))
    monkeypatch.setattr(derived, "hero_feature_ids", lambda hero, reg: ["f"])
    return derived.unarmored_parts(hero, FakeRegistry({"f": feature}))


def test_unarmored_parts_skip_unfit_effect_and_read_the_next(monkeypatch, registry):
    effects = [effect("modifier", "speed"), effect("modifier", "ac", "con", "no_armor")]
    assert [p[0] for p in unarmored_with(monkeypatch, registry, effects)] == ["Тел"]


def test_unarmored_parts_skip_other_target_with_ability(monkeypatch, registry):
    effects = [effect("modifier", "speed", "con", "no_armor")]
    assert unarmored_with(monkeypatch, registry, effects) == []


def test_unarmored_parts_skip_other_type_on_ac(monkeypatch, registry):
    effects = [effect("other", "ac", "con", "no_armor")]
    assert unarmored_with(monkeypatch, registry, effects) == []


def speed_with(monkeypatch, registry, effects):
    source = SimpleNamespace(name="Умение", effects=effects)
    hero = bare(barbarian(registry))
    monkeypatch.setattr(derived, "hero_sources", lambda hero, reg: [source])
    return derived.speed_bonuses(hero, registry)


def test_speed_bonuses_ignore_ac_modifier(monkeypatch, registry):
    assert speed_with(monkeypatch, registry, [effect("modifier", "ac", value=3)]) == []


def test_speed_bonuses_read_effect_after_unrelated_one(monkeypatch, registry):
    effects = [effect("modifier", "ac"), effect("modifier", "speed", value=10)]
    assert speed_with(monkeypatch, registry, effects) == [("Умение", 10)]


def test_speed_bonus_without_value_is_zero(monkeypatch, registry):
    assert speed_with(monkeypatch, registry, [effect("modifier", "speed")]) == [("Умение", 0)]
