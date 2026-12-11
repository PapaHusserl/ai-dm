# К5 П1: бард, друид, чародей 1-5 -- данные классов и подклассов (Б1, Д1, Ч1), заклинательство
# по таблицам (Б2, Д2, Ч2), пулы вдохновения/облика/очков (Б3, Б6, Д4, Ч3, Ч4, Ч7), Мастер
# на все руки и компетентность (Б4), Коллегия знаний (Б5), Первобытный порядок (Д3), Круг земли
# (Д6), Дикое возрождение (Д7), метамагия (Ч5), Драконья устойчивость (Ч6), лист (О1),
# повышение (О3), сейв (О4).
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_dm.config.settings import load_rules_config  # noqa: E402
from ai_dm.core.clock import GameClock  # noqa: E402
from ai_dm.core.rng import Rng  # noqa: E402
from ai_dm.devtools.grid_heroes import (  # noqa: E402
    bard_choices,
    build_hero,
    druid_choices,
    sorcerer_choices,
)
from ai_dm.game.sheet_text import class_choice_texts, class_pool_texts  # noqa: E402
from ai_dm.rules.builder import ValidationErrors, build_character, class_tools  # noqa: E402
from ai_dm.rules.derived import (  # noqa: E402
    always_prepared,
    armor_allowed,
    armor_class,
    bardic_die,
    cantrip_limit,
    hp_per_level,
    prepared_limit,
    resource_maxes,
    skill_bonus,
    skill_parts,
    spell_slots,
    weapon_proficient,
)
from ai_dm.rules.hero_options import (  # noqa: E402
    level1_option_feature,
    order_choices,
    order_value,
)
from ai_dm.rules.picks import (  # noqa: E402
    list_count,
    list_due,
    list_errors,
    list_options,
    pending_features,
    wild_shape_beasts,
)
from ai_dm.rules.progression import (  # noqa: E402
    apply_level_choices,
    choice_errors,
    choice_options,
    feature_swap_problem,
    level_up,
    missing_choices,
    needed_choices,
    next_choice,
    option_features_at,
    required_choices,
)
from ai_dm.rules.rests import long_rest, short_rest  # noqa: E402
from ai_dm.state.hero import LevelChoices  # noqa: E402

CFG = load_rules_config()
FULL_PREPARED = [4, 5, 6, 7, 9, 10, 11, 12, 14, 15, 16, 16, 17, 17, 18, 18, 19, 20, 21, 22]
SORCERER_PREPARED = [2, 4, 6, 7, 9, 10, 11, 12, 14, 15, 16, 16, 17, 17, 18, 18, 19, 20, 21, 22]
MAKERS = {"bard": bard_choices, "druid": druid_choices, "sorcerer": sorcerer_choices}


def build(registry, class_id, **changes):
    return build_character(MAKERS[class_id]().model_copy(update=changes), registry)


def bare(hero):
    hero.equipped.armor = None
    hero.equipped.shield = None
    return hero


def up(hero, registry, **choices):
    # level_up + выборы уровня (без проверки обязательности)
    level_up(hero, registry, hp_method="average")
    result = apply_level_choices(hero, registry, LevelChoices(level=hero.sheet.level, **choices))
    assert result is None, result.messages
    return hero


def rest_short(hero, registry):
    short_rest(hero, registry, Rng(seed=1), GameClock(), CFG)


def rest_long(hero, registry):
    long_rest(hero, registry, GameClock(), CFG)


# Б1, Д1, Ч1: данные классов


@pytest.mark.parametrize("class_id, die, saves, count, armor, tools", [
    ("bard", 8, ["dex", "cha"], 3, ["light"], ["lute", "flute", "drum"]),
    ("druid", 8, ["int", "wis"], 2, ["light", "shield"], ["herbalism_kit"]),
    ("sorcerer", 6, ["con", "cha"], 2, [], []),
])
def test_class_data_matches_srd(registry, class_id, die, saves, count, armor, tools):
    c = registry.get("class", class_id)
    assert (c.hit_die, c.saving_throws, c.skill_choices.count) == (die, saves, count)
    assert (c.armor_training, c.weapon_training, c.tool_training) == (armor, ["simple"], tools)
    assert c.weapon_mastery_count == 0


def test_bard_chooses_any_three_skills(registry):
    options = registry.get("class", "bard").skill_choices.options
    assert len(options) == 18 and len(set(options)) == 18


def test_druid_skills_are_srd_list(registry):
    assert registry.get("class", "druid").skill_choices.options == [
        "arcana", "animal_handling", "insight", "medicine", "nature", "perception", "religion",
        "survival",
    ]


def test_sorcerer_skills_are_srd_list(registry):
    assert registry.get("class", "sorcerer").skill_choices.options == [
        "arcana", "deception", "insight", "intimidation", "persuasion", "religion",
    ]


@pytest.mark.parametrize("class_id, items, equip, gold_a, gold_b", [
    ("bard", ["leather_armor", "dagger", "dagger", "lute", "entertainers_pack"],
     ["leather_armor", "dagger"], 1900, 9000),
    ("druid", ["leather_armor", "shield", "sickle", "druidic_focus", "explorers_pack",
               "herbalism_kit"], ["leather_armor", "shield", "sickle"], 900, 5000),
    ("sorcerer", ["spear", "dagger", "dagger", "arcane_focus", "dungeoneers_pack"], ["spear"],
     2800, 5000),
])
def test_starting_kits_are_srd(registry, class_id, items, equip, gold_a, gold_b):
    a, b = registry.get("class", class_id).starting_kits
    assert (sorted(a.items), a.equip, a.gold_cp) == (sorted(items), equip, gold_a)
    assert (b.id, b.items, b.gold_cp) == ("b", [], gold_b)


@pytest.mark.parametrize("class_id", ["bard", "druid", "sorcerer"])
def test_class_builds_with_kit_a(registry, class_id):
    hero = build(registry, class_id)
    assert hero.sheet.class_id == class_id and hero.sheet.level == 1


def test_class_tools_are_added_without_repeats(registry):
    druid = registry.get("class", "druid")
    assert class_tools(["herbalism_kit", "lute"], druid) == ["herbalism_kit", "lute"]
    assert class_tools(["lute"], druid) == ["lute", "herbalism_kit"]


def test_built_druid_and_bard_know_class_tools(registry):
    assert "herbalism_kit" in build(registry, "druid").sheet.tool_proficiencies
    assert {"lute", "flute", "drum"} <= set(build(registry, "bard").sheet.tool_proficiencies)


def test_druid_level_1_has_druidic_and_speak_with_animals(registry):
    hero = build(registry, "druid")
    features = [r.feature for r in registry.get("class", "druid").features if r.level == 1]
    assert "druidic" in features
    assert "speak_with_animals" in always_prepared(hero, registry)


def test_level_1_hit_points_are_die_plus_con(registry):
    assert build(registry, "sorcerer").creature.hp_max == 6 + 2
    assert build(registry, "bard").creature.hp_max == 8 + 2


# Б2, Д2, Ч2: заклинательство по таблицам SRD


@pytest.mark.parametrize(
    "class_id, ability", [("bard", "cha"), ("druid", "wis"), ("sorcerer", "cha")],
)
def test_full_caster_ability(registry, class_id, ability):
    sc = registry.get("class", class_id).spellcasting
    assert (sc.ability, sc.progression) == (ability, "full")


@pytest.mark.parametrize("class_id, table", [
    ("bard", FULL_PREPARED), ("druid", FULL_PREPARED), ("sorcerer", SORCERER_PREPARED),
])
def test_prepared_table_is_srd(registry, class_id, table):
    sc = registry.get("class", class_id).spellcasting
    assert [sc.prepared_by_level[level] for level in range(1, 21)] == table


@pytest.mark.parametrize("class_id, cantrips", [
    ("bard", {1: 2, 4: 3, 10: 4}), ("druid", {1: 2, 4: 3, 10: 4}),
    ("sorcerer", {1: 4, 4: 5, 10: 6}),
])
def test_cantrips_by_level(registry, class_id, cantrips):
    assert registry.get("class", class_id).spellcasting.cantrips_by_level == cantrips


def test_sorcerer_level_5_has_full_caster_slots(registry):
    hero = build_hero("sorcerer", 5, registry)
    assert spell_slots(hero, registry) == {1: 4, 2: 3, 3: 2}
    assert prepared_limit(hero, registry) == 9


def test_druid_swaps_all_prepared_and_bard_none(registry):
    assert registry.get("class", "druid").spellcasting.prepared_swap == "all"
    assert registry.get("class", "bard").spellcasting.prepared_swap is None
    assert registry.get("class", "sorcerer").spellcasting.prepared_swap is None


# Б3, Б6: Вдохновение барда


def test_bardic_inspiration_uses_are_charisma_modifier(registry):
    hero = build(registry, "bard")
    assert resource_maxes(hero, registry)["bardic_inspiration"] == 2


def test_bardic_inspiration_is_at_least_one(registry):
    scores = {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8}
    hero = build(registry, "bard", ability_scores=scores)
    assert resource_maxes(hero, registry)["bardic_inspiration"] == 1


def test_bardic_die_d6_then_d8_on_5(registry):
    assert bardic_die(build_hero("bard", 4, registry), registry) == 6
    assert bardic_die(build_hero("bard", 5, registry), registry) == 8


def test_bardic_die_table_is_srd(registry):
    rows = registry.get("table", "bardic_inspiration").rows
    assert rows == {"1": 6, "5": 8, "10": 10, "15": 12}


def test_bardic_inspiration_comes_back_on_long_rest_only_before_5(registry):
    hero = build_hero("bard", 4, registry)
    hero.creature.resources["bardic_inspiration"].current = 0
    rest_short(hero, registry)
    assert hero.creature.resources["bardic_inspiration"].current == 0
    rest_long(hero, registry)
    assert hero.creature.resources["bardic_inspiration"].current == 2


def test_font_of_inspiration_restores_on_short_rest(registry):
    hero = build_hero("bard", 5, registry)
    hero.creature.resources["bardic_inspiration"].current = 0
    rest_short(hero, registry)
    assert hero.creature.resources["bardic_inspiration"].current == 2


# Б4: компетентность и Мастер на все руки


def test_bard_level_2_requires_two_expertise(registry):
    hero = build(registry, "bard")
    level_up(hero, registry, hp_method="average")
    assert "expertise" in required_choices(hero, registry, 2)
    choices = LevelChoices(level=2, expertise=["performance", "persuasion"])
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.skill_expertise == ["performance", "persuasion"]


def test_jack_of_all_trades_adds_half_proficiency_to_unproficient_skill(registry):
    hero = build(registry, "bard")
    before = skill_bonus(hero, registry, "nature")
    level_up(hero, registry, hp_method="average")
    assert skill_bonus(hero, registry, "nature") == before + 1
    assert ("Мастер на все руки", 1) in skill_parts(hero, registry, "nature")


def test_jack_of_all_trades_skips_proficient_skill(registry):
    hero = build(registry, "bard")
    level_up(hero, registry, hp_method="average")
    names = [name for name, _ in skill_parts(hero, registry, "performance")]
    assert "Мастер на все руки" not in names


def test_jack_of_all_trades_rounds_half_down(registry):
    hero = build_hero("bard", 5, registry)
    assert ("Мастер на все руки", 1) in skill_parts(hero, registry, "nature")


# Б5: Коллегия знаний


def bard_at_3(registry):
    hero = build_hero("bard", 2, registry)
    level_up(hero, registry, hp_method="average")
    return hero


def test_lore_skills_needed_with_college_of_lore(registry):
    hero = bard_at_3(registry)
    choices = LevelChoices(level=3, subclass_id="college_of_lore")
    assert "lore_skills" in needed_choices(hero, registry, choices)
    assert list_count(hero, registry, "lore_skills", "college_of_lore") == 3
    assert next_choice(hero, registry, choices) == "lore_skills"
    assert "не выбрано: навык Коллегии знаний" in missing_choices(hero, registry, choices)


def test_lore_skills_become_proficiencies(registry):
    hero = bard_at_3(registry)
    picks = ["nature", "religion", "stealth"]
    choices = LevelChoices(
        level=3, subclass_id="college_of_lore", feature_choices={"lore_skills": picks},
    )
    assert apply_level_choices(hero, registry, choices) is None
    assert set(picks) <= set(hero.sheet.skill_proficiencies)
    assert "lore_skills" not in hero.sheet.feature_choices


def test_lore_skills_options_skip_proficient(registry):
    hero = bard_at_3(registry)
    options = list_options(hero, registry, "lore_skills")
    assert "performance" not in options and "nature" in options


@pytest.mark.parametrize("picks", [
    ["nature", "religion", "stealth", "survival"],
    ["nature", "nature", "stealth"],
    ["performance", "religion", "stealth"],
])
def test_lore_skills_errors(registry, picks):
    hero = bard_at_3(registry)
    choices = LevelChoices(
        level=3, subclass_id="college_of_lore", feature_choices={"lore_skills": picks},
    )
    assert any(code == "option_invalid" for code, _ in list_errors(hero, registry, choices))


def test_lore_skills_not_chosen_without_subclass(registry):
    hero = build_hero("bard", 4, registry)
    choices = LevelChoices(level=4, feature_choices={"lore_skills": ["nature"]})
    errors = list_errors(hero, registry, choices)
    assert errors == [("option_invalid", "навык Коллегии знаний: на этом уровне не выбирается")]


def test_cutting_words_is_a_lore_reaction(registry):
    features = [r.feature for r in registry.get("subclass", "college_of_lore").features]
    assert features == ["bonus_proficiencies", "cutting_words"]
    assert registry.get("feature", "cutting_words").activation == "reaction"


# Д3: Первобытный порядок


def test_druid_must_choose_primal_order(registry):
    result = build(registry, "druid", feature_choices={})
    assert isinstance(result, ValidationErrors)
    assert "feature_choice_invalid" in result.codes


def test_druid_primal_order_options(registry):
    feature = level1_option_feature(registry, registry.get("class", "druid"))
    assert (feature.id, feature.options) == ("primal_order", ["magician", "warden"])


def test_magician_knows_one_more_cantrip(registry):
    magician = build(registry, "druid", feature_choices={"primal_order": ["magician"]})
    warden = build(registry, "druid")
    assert cantrip_limit(magician, registry) == cantrip_limit(warden, registry) + 1 == 3


def test_magician_adds_wisdom_to_arcana_and_nature(registry):
    hero = build(registry, "druid", feature_choices={"primal_order": ["magician"]})
    names = [name for name, _ in skill_parts(hero, registry, "arcana")]
    assert "Маг" in names
    assert ("Маг", 2) in skill_parts(hero, registry, "nature")


def test_warden_wields_martial_weapons_and_medium_armor(registry):
    hero = build(registry, "druid")
    longsword = registry.get("weapon", "longsword")
    extras = {"martial_weapons"}
    assert weapon_proficient(registry.get("class", "druid"), longsword, extras)
    assert armor_allowed(hero, registry, registry.get("armor", "chain_shirt"))
    assert not armor_allowed(hero, registry, registry.get("armor", "chain_mail"))


def test_magician_has_no_medium_armor(registry):
    hero = build(registry, "druid", feature_choices={"primal_order": ["magician"]})
    assert not armor_allowed(hero, registry, registry.get("armor", "chain_shirt"))


def test_order_choices_key_by_class(registry):
    assert order_choices(registry, "druid", "warden") == {"primal_order": ["warden"]}
    assert order_choices(registry, "cleric", "protector") == {"divine_order": ["protector"]}
    assert order_choices(registry, "fighter", "warden") == {"divine_order": ["warden"]}
    assert order_choices(registry, "druid", "") == {}
    assert order_choices(registry, "nobody", "warden") == {}


def test_order_value_reads_first_choice():
    assert order_value({"primal_order": ["warden"]}) == "warden"
    assert order_value({"primal_order": []}) == ""
    assert order_value({}) == ""


# Д4: Дикий облик -- заряды и известные формы


def test_wild_shape_two_uses_at_level_2(registry):
    assert "wild_shape" not in resource_maxes(build(registry, "druid"), registry)
    assert resource_maxes(build_hero("druid", 2, registry), registry)["wild_shape"] == 2


def test_wild_shape_one_back_on_short_rest_all_on_long(registry):
    hero = build_hero("druid", 2, registry)
    hero.creature.resources["wild_shape"].current = 0
    rest_short(hero, registry)
    assert hero.creature.resources["wild_shape"].current == 1
    rest_long(hero, registry)
    assert hero.creature.resources["wild_shape"].current == 2


def test_wild_shape_beasts_at_2_are_quarter_cr_without_fly_or_swarm(registry):
    hero = build_hero("druid", 2, registry)
    beasts = wild_shape_beasts(hero, registry)
    assert beasts == [
        "boar", "cat", "constrictor_snake", "elk", "giant_badger", "giant_rat",
        "giant_venomous_snake", "giant_wolf_spider", "mastiff", "panther", "wolf",
    ]


def test_wild_shape_beasts_at_4_add_half_cr(registry):
    beasts = wild_shape_beasts(build_hero("druid", 4, registry), registry)
    assert "black_bear" in beasts and "dire_wolf" not in beasts and "hawk" not in beasts


def test_wild_shape_beasts_at_8_may_fly(registry):
    hero = build_hero("druid", 7, registry)
    hero.sheet.primary.level = 8
    beasts = wild_shape_beasts(hero, registry)
    assert {"hawk", "dire_wolf"} <= set(beasts)


def test_druid_level_2_picks_four_forms(registry):
    hero = build(registry, "druid")
    level_up(hero, registry, hp_method="average")
    assert "wild_shape_forms" in required_choices(hero, registry, 2)
    picks = ["wolf", "boar", "panther", "mastiff"]
    choices = LevelChoices(level=2, feature_choices={"wild_shape_forms": picks})
    assert next_choice(hero, registry, LevelChoices(level=2)) == "wild_shape_forms"
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices["wild_shape_forms"] == picks


def test_druid_level_4_adds_two_forms(registry):
    hero = build_hero("druid", 3, registry)
    level_up(hero, registry, hp_method="average")
    assert list_due(hero, registry, "wild_shape_forms") == 2
    options = choice_options(hero, registry, "wild_shape_forms")
    assert "black_bear" in options
    assert not set(options) & set(hero.sheet.feature_choices["wild_shape_forms"])


def test_druid_level_3_has_no_new_forms(registry):
    hero = build_hero("druid", 2, registry)
    level_up(hero, registry, hp_method="average")
    assert list_due(hero, registry, "wild_shape_forms") == 0
    assert "wild_shape_forms" not in required_choices(hero, registry, 3)


def test_unknown_form_is_an_error(registry):
    hero = build(registry, "druid")
    level_up(hero, registry, hp_method="average")
    picks = ["wolf", "boar", "panther", "hawk"]
    choices = LevelChoices(level=2, feature_choices={"wild_shape_forms": picks})
    codes = [code for code, _ in choice_errors(hero, registry, choices)]
    assert codes == ["option_invalid"]


def test_forms_do_not_become_features(registry):
    hero = build_hero("druid", 2, registry)
    assert not set(hero.sheet.feature_choices["wild_shape_forms"]) & set(
        f.id for f in registry.all("feature")
    )


# Д5, Д6, Д7: спутник, Круг земли, возрождение


def test_wild_companion_is_a_druid_feature_at_2(registry):
    refs = [(r.level, r.feature) for r in registry.get("class", "druid").features]
    assert (2, "wild_companion") in refs and (5, "wild_resurgence") in refs


def druid_at_3(registry, land="land_arid"):
    hero = build_hero("druid", 2, registry)
    level_up(hero, registry, hp_method="average")
    choices = LevelChoices(
        level=3, subclass_id="circle_of_the_land",
        feature_choices={"circle_of_the_land_spells": [land]},
    )
    assert apply_level_choices(hero, registry, choices) is None
    return hero


def test_circle_of_the_land_requires_land(registry):
    hero = build_hero("druid", 2, registry)
    level_up(hero, registry, hp_method="average")
    choices = LevelChoices(level=3, subclass_id="circle_of_the_land")
    assert "circle_of_the_land_spells" in needed_choices(hero, registry, choices)


@pytest.mark.parametrize("land, spells", [
    ("land_arid", ["blur", "burning_hands", "fire_bolt"]),
    ("land_polar", ["fog_cloud", "hold_person", "ray_of_frost"]),
    ("land_temperate", ["misty_step", "shocking_grasp", "sleep"]),
    ("land_tropical", ["acid_splash", "ray_of_sickness", "web"]),
])
def test_land_spells_always_prepared_at_3(registry, land, spells):
    hero = druid_at_3(registry, land)
    assert set(spells) <= set(always_prepared(hero, registry))


@pytest.mark.parametrize("land, spell", [
    ("land_arid", "fireball"), ("land_polar", "sleet_storm"),
    ("land_temperate", "lightning_bolt"), ("land_tropical", "stinking_cloud"),
])
def test_land_spell_of_level_5(registry, land, spell):
    hero = druid_at_3(registry, land)
    assert spell not in always_prepared(hero, registry)
    up(hero, registry, asi={"wis": 2})
    up(hero, registry)
    assert spell in always_prepared(hero, registry)


def test_land_can_be_swapped(registry):
    hero = druid_at_3(registry)
    assert feature_swap_problem(hero, registry, "circle_of_the_land_spells", "land_polar") is None


def test_lands_aid_uses_wild_shape_and_is_an_action(registry):
    feature = registry.get("feature", "lands_aid")
    assert feature.activation == "action" and "Дикого облика" in feature.description


def test_wild_resurgence_once_per_long_rest_at_5(registry):
    assert "wild_resurgence" not in resource_maxes(build_hero("druid", 4, registry), registry)
    hero = build_hero("druid", 5, registry)
    assert resource_maxes(hero, registry)["wild_resurgence"] == 1


# Ч3, Ч4, Ч5, Ч7: чародей


def test_innate_sorcery_two_uses_long_rest(registry):
    hero = build(registry, "sorcerer")
    assert resource_maxes(hero, registry)["innate_sorcery"] == 2
    hero.creature.resources["innate_sorcery"].current = 0
    rest_short(hero, registry)
    assert hero.creature.resources["innate_sorcery"].current == 0
    rest_long(hero, registry)
    assert hero.creature.resources["innate_sorcery"].current == 2


@pytest.mark.parametrize("level, points", [(2, 2), (3, 3), (5, 5)])
def test_sorcery_points_equal_level(registry, level, points):
    hero = build_hero("sorcerer", level, registry)
    assert resource_maxes(hero, registry)["sorcery_points"] == points


def test_no_sorcery_points_at_level_1(registry):
    assert "sorcery_points" not in resource_maxes(build(registry, "sorcerer"), registry)


def test_sorcery_slot_tables_are_srd(registry):
    assert registry.get("table", "sorcery_slots").rows == {"1": 2, "2": 3, "3": 5, "4": 6, "5": 7}
    rows = registry.get("table", "sorcery_slot_level").rows
    assert rows == {"1": 2, "2": 3, "3": 5, "4": 7, "5": 9}


def test_metamagic_costs_are_srd(registry):
    rows = registry.get("table", "metamagic_cost").rows
    assert set(rows) == set(registry.get("feature", "metamagic").options)
    assert {k for k, v in rows.items() if v == 2} == {"heightened_spell", "quickened_spell"}


def sorcerer_at_2(registry):
    hero = build(registry, "sorcerer")
    level_up(hero, registry, hp_method="average")
    return hero


def test_metamagic_two_picks_at_level_2(registry):
    hero = sorcerer_at_2(registry)
    assert "metamagic" in required_choices(hero, registry, 2)
    refs = registry.get("class", "sorcerer").features
    assert "metamagic" not in option_features_at(registry, refs, 2)
    picks = ["quickened_spell", "twinned_spell"]
    choices = LevelChoices(level=2, feature_choices={"metamagic": picks})
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices["metamagic"] == ["quickened_spell", "twinned_spell"]


def test_metamagic_options_become_features(registry):
    hero = build_hero("sorcerer", 2, registry)
    from ai_dm.rules.derived import hero_feature_ids

    assert set(hero.sheet.feature_choices["metamagic"]) <= set(hero_feature_ids(hero, registry))


def test_three_metamagic_picks_are_an_error(registry):
    hero = sorcerer_at_2(registry)
    picks = ["quickened_spell", "twinned_spell", "subtle_spell"]
    choices = LevelChoices(level=2, feature_choices={"metamagic": picks})
    assert [c for c, _ in choice_errors(hero, registry, choices)] == ["option_invalid"]


def test_unknown_metamagic_is_an_error(registry):
    hero = sorcerer_at_2(registry)
    choices = LevelChoices(level=2, feature_choices={"metamagic": ["quickened_spell", "rage"]})
    assert [c for c, _ in choice_errors(hero, registry, choices)] == ["option_invalid"]


def test_metamagic_missing_message(registry):
    hero = sorcerer_at_2(registry)
    choices = LevelChoices(level=2, feature_choices={"metamagic": ["quickened_spell"]})
    assert "не выбрано: вариант Метамагии" in missing_choices(hero, registry, choices)


def test_metamagic_grows_at_10_and_keeps_known(registry):
    hero = build_hero("sorcerer", 9, registry)
    known = list(hero.sheet.feature_choices["metamagic"])
    level_up(hero, registry, hp_method="average")
    assert list_due(hero, registry, "metamagic") == 2
    options = list_options(hero, registry, "metamagic")
    assert not set(options) & set(known)
    picks = options[:2]
    up_choices = LevelChoices(level=10, feature_choices={"metamagic": picks})
    assert apply_level_choices(hero, registry, up_choices) is None
    assert hero.sheet.feature_choices["metamagic"] == known + picks


def test_metamagic_not_chosen_at_3(registry):
    hero = build_hero("sorcerer", 2, registry)
    level_up(hero, registry, hp_method="average")
    assert "metamagic" not in required_choices(hero, registry, 3)


def test_sorcerous_restoration_at_5(registry):
    at4 = resource_maxes(build_hero("sorcerer", 4, registry), registry)
    at5 = resource_maxes(build_hero("sorcerer", 5, registry), registry)
    assert "sorcerous_restoration" not in at4
    assert at5["sorcerous_restoration"] == 1


# Ч6: Драконья устойчивость


def test_draconic_ac_is_ten_dex_cha_without_armor(registry):
    hero = bare(build_hero("sorcerer", 3, registry))
    assert armor_class(hero, registry) == 10 + 3 + 2


def test_draconic_ac_allows_shield_but_not_armor(registry):
    hero = bare(build_hero("sorcerer", 3, registry))
    hero.equipped.shield = "shield"
    assert armor_class(hero, registry) == 10 + 3 + 2 + 2
    hero.equipped.shield = None
    hero.equipped.armor = "leather_armor"
    assert armor_class(hero, registry) == 11 + 3


def test_sorcerer_without_subclass_has_plain_ac(registry):
    hero = bare(build_hero("sorcerer", 2, registry))
    assert armor_class(hero, registry) == 10 + 3


def test_draconic_resilience_adds_three_hp_at_3(registry):
    hero = build_hero("sorcerer", 2, registry)
    before = hero.creature.hp_max
    level_up(hero, registry, hp_method="average")
    gained = hero.creature.hp_max - before
    choices = LevelChoices(level=3, subclass_id="draconic_sorcery")
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.creature.hp_max == before + gained + 3
    assert hero.creature.hp_current == hero.creature.hp_max


def test_draconic_resilience_adds_one_hp_per_level_after_3(registry):
    hero = build_hero("sorcerer", 3, registry)
    before = hero.creature.hp_max
    level_up(hero, registry, hp_method="average")
    assert hero.creature.hp_max == before + 4 + 2 + 1


def test_hp_per_level_is_zero_for_other_classes(registry):
    assert hp_per_level(build_hero("bard", 5, registry), registry) == 0
    assert hp_per_level(build_hero("sorcerer", 5, registry), registry) == 1


def test_draconic_spells_at_3_and_5(registry):
    at3 = always_prepared(build_hero("sorcerer", 3, registry), registry)
    assert {"alter_self", "chromatic_orb", "command", "dragons_breath"} <= set(at3)
    assert "fly" not in at3
    at5 = always_prepared(build_hero("sorcerer", 5, registry), registry)
    assert {"fear", "fly"} <= set(at5)


# О1: лист


def test_bard_sheet_pools(registry):
    texts = class_pool_texts(build_hero("bard", 5, registry), registry)
    assert "Вдохновение 2/2" in texts and "Кость вдохновения d8" in texts


def test_druid_sheet_pools_and_choices(registry):
    hero = build_hero("druid", 3, registry)
    assert "Дикий облик 2/2" in class_pool_texts(hero, registry)
    texts = dict(class_choice_texts(hero, registry))
    assert texts["Порядок"] == ["Страж"]
    assert texts["Местность"] == ["Пустыня"]
    assert "Волк" in texts["Формы облика"] or "Кабан" in texts["Формы облика"]


def test_sorcerer_sheet_pools_and_metamagic(registry):
    hero = build_hero("sorcerer", 2, registry)
    texts = class_pool_texts(hero, registry)
    assert "Очки чародейства 2/2" in texts and "Врождённое чародейство 2/2" in texts
    assert dict(class_choice_texts(hero, registry))["Метамагия"] == [
        "Осторожное заклинание", "Далёкое заклинание",
    ]


def test_sheet_choice_unknown_id_is_shown_raw(registry):
    hero = build_hero("druid", 2, registry)
    hero.sheet.feature_choices["wild_shape_forms"] = ["owlbear_x"]
    assert dict(class_choice_texts(hero, registry))["Формы облика"] == ["owlbear_x"]


def test_fighter_sheet_has_no_k5_lines(registry):
    hero = build_hero("fighter", 3, registry)
    assert class_choice_texts(hero, registry) == []


# О3: повышение 1-5 и 1-20 без ошибок


@pytest.mark.parametrize("class_id", ["bard", "druid", "sorcerer"])
def test_auto_level_to_20_has_no_errors(registry, class_id):
    hero = build_hero(class_id, 20, registry)
    assert hero.sheet.level == 20 and hero.sheet.subclass_id is not None


@pytest.mark.parametrize("class_id, subclass", [
    ("bard", "college_of_lore"), ("druid", "circle_of_the_land"), ("sorcerer", "draconic_sorcery"),
])
def test_subclass_on_3(registry, class_id, subclass):
    hero = build_hero(class_id, 2, registry)
    level_up(hero, registry, hp_method="average")
    assert "subclass" in required_choices(hero, registry, 3)
    assert choice_options(hero, registry, "subclass") == [subclass]


@pytest.mark.parametrize("class_id", ["bard", "druid", "sorcerer"])
def test_asi_on_4(registry, class_id):
    hero = build_hero(class_id, 3, registry)
    level_up(hero, registry, hp_method="average")
    assert "asi_or_feat" in required_choices(hero, registry, 4)


def test_pending_features_add_chosen_subclass(registry):
    hero = bard_at_3(registry)
    assert "bonus_proficiencies" not in pending_features(hero, registry)
    assert "bonus_proficiencies" in pending_features(hero, registry, "college_of_lore")
    assert "bonus_proficiencies" not in pending_features(hero, registry, "nope")


def test_list_count_caps_by_options(registry):
    hero = build(registry, "druid")
    level_up(hero, registry, hp_method="average")
    # 11 зверей ПО ≤ 1/4, известны 8 -- выбрать можно 3 из положенных 4
    hero.sheet.feature_choices["wild_shape_forms"] = wild_shape_beasts(hero, registry)[:8]
    assert list_count(hero, registry, "wild_shape_forms") == 3


# О4: сейв -- пулы в resources, выборы в feature_choices


def test_pools_live_in_resources_after_sync(registry):
    hero = build_hero("druid", 5, registry)
    assert {"wild_shape", "wild_resurgence"} <= set(hero.creature.resources)
    data = hero.model_dump(mode="json")
    assert data["sheet"]["feature_choices"]["primal_order"] == ["warden"]


def test_hero_with_k5_choices_round_trips(registry):
    from ai_dm.state.hero import HeroState

    hero = build_hero("sorcerer", 5, registry)
    again = HeroState.model_validate(hero.model_dump(mode="json"))
    assert again == hero


# прочее: загрузчик и шаг создания


def test_loader_rejects_non_tool_class_tool(registry):
    from ai_dm.content.loader import check_refs

    items = {kind: dict(objs) for kind, objs in registry_items(registry).items()}
    bad = items["class"]["druid"].model_copy(update={"tool_training": ["dagger"]})
    items["class"]["druid"] = bad
    errors = check_refs(items, PathMap())
    assert any("tool_training" in e and "dagger" in e for e in errors)
    assert not any("tool_training" in e and "bard" in e for e in errors)


class PathMap(dict):
    def __missing__(self, key):
        return f"{key[0]}/{key[1]}"


def registry_items(registry):
    from ai_dm.content.loader import KINDS

    return {kind: {o.id: o for o in registry.all(kind)} for kind in KINDS}


def test_druid_order_step_label_and_sheet(registry):
    from ai_dm.game.hero_steps import Draft, label_divine_order

    draft = Draft(class_id="druid")
    assert label_divine_order(draft, registry) == "Первобытный порядок"
    draft = Draft(class_id="cleric")
    assert label_divine_order(draft, registry) == "Божественный порядок"


def test_protocol_level1_choices_for_druid(registry):
    from ai_dm.protocol.handlers.hero import level1_choices

    request = SimpleNamespace(
        class_id="druid", divine_order="magician", tome_cantrips=[], tome_rituals=[],
        patron_name="", patron_look="",
    )
    assert level1_choices(request, registry) == {"primal_order": ["magician"]}
    assert level1_choices(request, None) == {"divine_order": ["magician"]}
    empty = SimpleNamespace(class_id="druid", divine_order="")
    assert level1_choices(empty, None) == {}


def test_edit_sheet_keeps_order_key():
    from ai_dm.game.hero_create import get_divine_order, put_divine_order

    data = {"choices": {"feature_choices": {"primal_order": ["warden"]}}}
    put_divine_order(data, "magician")
    assert data["choices"]["feature_choices"] == {"primal_order": ["magician"]}
    assert get_divine_order(data) == "magician"
    put_divine_order(data, "")
    assert data["choices"]["feature_choices"] == {}
    put_divine_order(data, "protector")
    assert data["choices"]["feature_choices"] == {"divine_order": ["protector"]}
