# К-мульти, КМ6 (docs/plan-k-multi.md): умения -- по уровню своего класса.
#   Умения класса и подкласса -- по уровню этого класса, id без повторов; max_by_level пула и level
#   у spell_access -- по уровню класса-источника; Защита без доспехов -- только от первого класса;
#   общий пул Канала божественности -- наибольший максимум (SRD 5.2), не сумма.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import (
    always_prepared,
    armor_class,
    class_entry_features,
    hero_feature_ids,
    hero_feature_levels,
    resource_maxes,
    saving_throw_parts,
    species_traits,
)
from ai_dm.state.hero import ClassLevel


def hero_with(registry, *classes):
    # герой с заданными записями классов: (class_id, level[, subclass_id])
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c[0], level=c[1], subclass_id=(c[2:] or [None])[0])
                          for c in classes]
    hero.equipped.armor = None
    hero.equipped.shield = None
    return hero


def test_class_entry_features_unknown_subclass_is_skipped(registry):
    entry = ClassLevel(class_id="fighter", level=3, subclass_id="no_such_subclass")
    assert class_entry_features(entry, registry) == class_entry_features(
        ClassLevel(class_id="fighter", level=3), registry
    )


def test_species_traits_of_known_species(registry):
    hero = hero_with(registry, ("fighter", 1))
    assert species_traits(hero, registry) == list(registry.get("species", "human").traits)
    assert species_traits(hero, registry)


def test_species_traits_unknown_species_is_empty(registry):
    hero = hero_with(registry, ("fighter", 1))
    hero.sheet.species_id = "no_such_species"
    assert species_traits(hero, registry) == []


def test_fighter2_rogue3_features_by_class_level(registry):
    ids = hero_feature_ids(hero_with(registry, ("fighter", 2), ("rogue", 3)), registry)
    assert "action_surge" in ids
    assert "cunning_action" in ids
    assert "extra_attack" not in ids
    assert "uncanny_dodge" not in ids


def test_single_class_unchanged(registry):
    ids = hero_feature_ids(hero_with(registry, ("fighter", 5)), registry)
    assert "extra_attack" in ids


def test_fighter5_paladin5_one_extra_attack(registry):
    ids = hero_feature_ids(hero_with(registry, ("fighter", 5), ("paladin", 5)), registry)
    assert ids.count("extra_attack") == 1
    rest = [i for i in ids if i not in ("ability_score_improvement", "expertise")]
    assert len(rest) == len(set(rest))


def test_feature_level_is_source_class_level(registry):
    levels = dict(hero_feature_levels(hero_with(registry, ("fighter", 2), ("rogue", 3)), registry))
    assert levels["action_surge"] == 2
    assert levels["cunning_action"] == 3


def test_barbarian1_monk1_ac_by_first_class(registry):
    hero = hero_with(registry, ("barbarian", 1), ("monk", 1))
    hero.sheet.abilities.update(con=16, wis=10, dex=10)
    ids = hero_feature_ids(hero, registry)
    assert "unarmored_defense" in ids
    assert "monk_unarmored_defense" not in ids
    assert armor_class(hero, registry) == 13


def test_monk1_barbarian1_keeps_monk_defense(registry):
    ids = hero_feature_ids(hero_with(registry, ("monk", 1), ("barbarian", 1)), registry)
    assert "monk_unarmored_defense" in ids
    assert "unarmored_defense" not in ids


def test_cleric2_paladin3_channel_pool_max_not_sum(registry):
    maxes = resource_maxes(hero_with(registry, ("cleric", 2), ("paladin", 3)), registry)
    assert maxes["channel_divinity"] == 2


def test_cleric6_paladin3_channel_takes_larger(registry):
    maxes = resource_maxes(hero_with(registry, ("paladin", 3), ("cleric", 6)), registry)
    assert maxes["channel_divinity"] == 3


def test_rage_pool_by_barbarian_level(registry):
    one = resource_maxes(hero_with(registry, ("barbarian", 1)), registry)["rage"]
    multi = resource_maxes(hero_with(registry, ("barbarian", 1), ("fighter", 8)), registry)["rage"]
    assert multi == one


def test_land_spell_level5_by_druid_level(registry):
    def hero(*classes):
        h = hero_with(registry, *classes)
        h.sheet.feature_choices["circle_of_the_land_spells"] = ["land_polar"]
        return h
    assert "sleet_storm" not in always_prepared(hero(("druid", 3, "circle_of_the_land"),
                                                     ("fighter", 5)), registry)
    assert "sleet_storm" in always_prepared(hero(("druid", 5, "circle_of_the_land")), registry)
    assert "fog_cloud" in always_prepared(hero(("druid", 3, "circle_of_the_land"),
                                               ("fighter", 5)), registry)


def test_saving_throws_only_starting_class(registry):
    hero = hero_with(registry, ("fighter", 1), ("rogue", 1))
    labels = [label for label, _ in saving_throw_parts(hero, registry, "dex")]
    assert "мастерство" not in labels
    labels = [label for label, _ in saving_throw_parts(hero, registry, "str")]
    assert "мастерство" in labels


def test_asi_counts_in_each_class(registry):
    ids = hero_feature_ids(hero_with(registry, ("fighter", 4), ("rogue", 4)), registry)
    assert ids.count("ability_score_improvement") == 2


def test_bard_expertise_rows_kept_within_class(registry):
    ids = hero_feature_ids(hero_with(registry, ("bard", 10)), registry)
    assert ids.count("expertise") == 2
