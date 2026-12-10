# Б1а (B1-PLAN A1, A5): стартовые наборы классов -- целостность данных и сборка героя с набором.
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rules"))

from test_builder import fighter_choices, wizard_choices  # noqa: E402

from ai_dm.devtools.grid_heroes import bard_choices, druid_choices, sorcerer_choices  # noqa: E402
from ai_dm.game.starter import ranger_choices  # noqa: E402
from ai_dm.rules.builder import CharacterChoices, ValidationErrors, build_character  # noqa: E402
from ai_dm.rules.inventory import find_item  # noqa: E402
from ai_dm.state.hero import HeroState  # noqa: E402

CLASSES = [
    "fighter", "rogue", "cleric", "wizard", "ranger", "barbarian", "monk",
    "bard", "druid", "sorcerer",
]
# К5: выборы 1 уровня барда, друида, чародея -- те же, что у сетки
K5_MAKERS = {"bard": bard_choices, "druid": druid_choices, "sorcerer": sorcerer_choices}


def barbarian_choices(**changes):
    return CharacterChoices(
        name="Торг", species_id="human", class_id="barbarian", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_bonus={"str": 2, "con": 1}, class_skills=["animal_handling", "survival"],
        weapon_masteries=["greataxe", "handaxe"],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
    ).model_copy(update=changes)


def monk_choices(**changes):
    return CharacterChoices(
        name="Лин", species_id="human", class_id="monk", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
        background_bonus={"dex": 2, "con": 1}, class_skills=["acrobatics", "insight"],
        weapon_masteries=[],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
    ).model_copy(update=changes)


def rogue_choices(**changes):
    return CharacterChoices(
        name="Тень", species_id="human", class_id="rogue", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 15, "con": 14, "int": 10, "wis": 12, "cha": 13},
        background_bonus={"dex": 2, "con": 1},
        class_skills=["acrobatics", "insight", "perception", "stealth"],
        weapon_masteries=["dagger", "shortsword"], expertise=["stealth", "perception"],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
    ).model_copy(update=changes)


def cleric_choices(**changes):
    return CharacterChoices(
        name="Отец Марк", species_id="human", class_id="cleric", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 10, "dex": 8, "con": 14, "int": 12, "wis": 15, "cha": 13},
        background_bonus={"str": 2, "con": 1}, class_skills=["history", "insight"],
        weapon_masteries=[], feature_choices={"divine_order": ["protector"]},
        species_choices={"skill": "stealth", "feat": "skilled"},
        feat_choices={"skilled": ["medicine", "religion", "nature"]},
    ).model_copy(update=changes)


def minimal_choices(class_id, kit):
    if class_id == "fighter":
        return fighter_choices(inventory=[], equip=[], class_kit=kit)
    if class_id == "wizard":
        return wizard_choices(class_kit=kit)
    if class_id == "ranger":
        return ranger_choices("hero").model_copy(
            update={"inventory": [], "equip": [], "class_kit": kit}
        )
    if class_id == "rogue":
        return rogue_choices(class_kit=kit)
    if class_id == "barbarian":
        return barbarian_choices(class_kit=kit)
    if class_id == "monk":
        return monk_choices(class_kit=kit)
    if class_id in K5_MAKERS:
        return K5_MAKERS[class_id]().model_copy(update={"class_kit": kit, "hero_id": "h1"})
    return cleric_choices(class_kit=kit)


def all_kits(registry):
    return [(cid, kit) for cid in CLASSES for kit in registry.get("class", cid).starting_kits]


@pytest.mark.parametrize("class_id", CLASSES)
def test_class_has_at_least_one_kit(registry, class_id):
    assert len(registry.get("class", class_id).starting_kits) >= 1


@pytest.mark.parametrize("class_id", CLASSES)
def test_kit_ids_are_unique_within_class(registry, class_id):
    ids = [k.id for k in registry.get("class", class_id).starting_kits]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("class_id", CLASSES)
def test_every_class_has_kit_a(registry, class_id):
    ids = [k.id for k in registry.get("class", class_id).starting_kits]
    assert "a" in ids


def test_all_kit_items_are_found_in_catalog(registry):
    for class_id, kit in all_kits(registry):
        for item_id in kit.items:
            assert find_item(registry, item_id) is not None, (class_id, kit.id, item_id)


def test_equip_is_subset_of_items(registry):
    for class_id, kit in all_kits(registry):
        assert set(kit.equip) <= set(kit.items), (class_id, kit.id)


def test_equipped_things_are_armor_or_weapon(registry):
    for class_id, kit in all_kits(registry):
        for item_id in kit.equip:
            assert find_item(registry, item_id)[0] in ("armor", "weapon"), (class_id, item_id)


def test_gold_is_not_negative(registry):
    for class_id, kit in all_kits(registry):
        assert kit.gold_cp >= 0, (class_id, kit.id)


def test_kit_with_no_items_has_gold(registry):
    for class_id, kit in all_kits(registry):
        if not kit.items:
            assert kit.gold_cp > 0, (class_id, kit.id)


def test_plan_table_kit_counts(registry):
    counts = {c: len(registry.get("class", c).starting_kits) for c in CLASSES}
    assert counts == {
        "fighter": 3, "rogue": 2, "cleric": 2, "wizard": 2, "ranger": 2, "barbarian": 2, "monk": 2,
        "bard": 2, "druid": 2, "sorcerer": 2,
    }


def test_plan_table_gold(registry):
    gold = {
        (c, k.id): k.gold_cp for c in CLASSES for k in registry.get("class", c).starting_kits
    }
    assert gold[("fighter", "a")] == 400
    assert gold[("fighter", "c")] == 15500
    assert gold[("rogue", "b")] == 10000
    assert gold[("cleric", "b")] == 11000
    assert gold[("wizard", "b")] == 5500
    assert gold[("ranger", "b")] == 15000


def test_every_class_builds_with_kit_a(registry):
    for class_id in CLASSES:
        hero = build_character(minimal_choices(class_id, "a"), registry)
        assert isinstance(hero, HeroState), (class_id, getattr(hero, "messages", None))


def test_every_kit_of_every_class_builds(registry):
    for class_id, kit in all_kits(registry):
        hero = build_character(minimal_choices(class_id, kit.id), registry)
        assert isinstance(hero, HeroState), (class_id, kit.id, getattr(hero, "messages", None))


def test_built_hero_has_kit_items(registry):
    for class_id, kit in all_kits(registry):
        hero = build_character(minimal_choices(class_id, kit.id), registry)
        have = {e.item_id for e in hero.inventory}
        assert set(kit.items) <= have, (class_id, kit.id)


def test_built_hero_has_kit_equipment_on(registry):
    for class_id, kit in all_kits(registry):
        hero = build_character(minimal_choices(class_id, kit.id), registry)
        worn = {hero.equipped.armor, hero.equipped.shield, hero.equipped.main_hand,
                hero.equipped.off_hand}
        assert set(kit.equip) <= worn, (class_id, kit.id)


def fighter_kit(registry, kit_id):
    kits = registry.get("class", "fighter").starting_kits
    return next(k for k in kits if k.id == kit_id)


def test_fighter_kit_a_has_flail_and_eight_javelins(registry):
    items = fighter_kit(registry, "a").items
    assert items.count("flail") == 1
    assert items.count("javelin") == 8


def test_fighter_kit_a_has_no_spear(registry):
    assert "spear" not in fighter_kit(registry, "a").items


def test_fighter_kit_a_keeps_chain_mail_greatsword_and_gold(registry):
    kit = fighter_kit(registry, "a")
    assert {"chain_mail", "greatsword", "dungeoneers_pack"} <= set(kit.items)
    assert kit.gold_cp == 400


def test_fighter_kit_a_has_no_firearms(registry):
    items = fighter_kit(registry, "a").items
    assert "musket" not in items and "pistol" not in items


def test_minimal_rogue_without_kit_is_not_a_validation_error(registry):
    assert not isinstance(build_character(rogue_choices(), registry), ValidationErrors)


# К3 П2 (решение 11, 32): наборы-пакеты у всех классов, цены SRD

def kit_of(registry, class_id, kit_id):
    kits = registry.get("class", class_id).starting_kits
    return next(k for k in kits if k.id == kit_id)


@pytest.mark.parametrize("kit_id", ["a", "b"])
def test_fighter_kits_carry_the_dungeoneers_pack(registry, kit_id):
    assert "dungeoneers_pack" in fighter_kit(registry, kit_id).items
    assert "explorers_pack" not in fighter_kit(registry, kit_id).items


def test_rogue_kit_a_carries_the_burglars_pack(registry):
    items = kit_of(registry, "rogue", "a").items
    assert "burglars_pack" in items
    assert "explorers_pack" not in items


def test_cleric_kit_a_is_chain_shirt_shield_mace_holy_symbol_and_priests_pack(registry):
    kit = kit_of(registry, "cleric", "a")
    assert sorted(kit.items) == sorted(
        ["chain_shirt", "shield", "mace", "holy_symbol", "priests_pack"]
    )
    assert sorted(kit.equip) == ["chain_shirt", "mace", "shield"]


def test_wizard_kit_a_has_the_spellbook_and_scholars_pack(registry):
    items = kit_of(registry, "wizard", "a").items
    assert "spellbook" in items
    assert "scholars_pack" in items
    assert "explorers_pack" not in items


def test_explorers_pack_is_in_ranger_barbarian_monk_and_druid_kits(registry):
    owners = {c for c, kit in all_kits(registry) if "explorers_pack" in kit.items}
    assert owners == {"ranger", "barbarian", "monk", "druid"}


# К4 П1 (В1, М1): стартовые наборы варвара и монаха по SRD 5.2.1


def test_barbarian_kit_a_is_greataxe_four_handaxes_explorers_pack_15_gp(registry):
    kit = registry.get("class", "barbarian").starting_kits[0]
    assert sorted(kit.items) == sorted(["greataxe"] + ["handaxe"] * 4 + ["explorers_pack"])
    assert (kit.equip, kit.gold_cp) == (["greataxe"], 1500)


def test_monk_kit_a_is_spear_five_daggers_explorers_pack_11_gp(registry):
    kit = registry.get("class", "monk").starting_kits[0]
    assert sorted(kit.items) == sorted(["spear"] + ["dagger"] * 5 + ["explorers_pack"])
    assert (kit.equip, kit.gold_cp) == (["spear"], 1100)


@pytest.mark.parametrize("class_id, gold", [("barbarian", 7500), ("monk", 5000)])
def test_barbarian_and_monk_kit_b_is_gold_only(registry, class_id, gold):
    kit = registry.get("class", class_id).starting_kits[1]
    assert (kit.id, kit.items, kit.gold_cp) == ("b", [], gold)


@pytest.mark.parametrize("pack_id, cost_cp", [
    ("dungeoneers_pack", 1200), ("burglars_pack", 1600), ("priests_pack", 3300),
    ("scholars_pack", 4000), ("spellbook", 5000),
])
def test_new_kit_items_are_in_the_catalog_with_srd_prices(registry, pack_id, cost_cp):
    kind, item = find_item(registry, pack_id)
    assert kind == "item"
    assert item.cost_cp == cost_cp


def test_built_cleric_wears_chain_shirt_shield_and_holds_mace(registry):
    hero = build_character(cleric_choices(class_kit="a", feature_choices={
        "divine_order": ["protector"]}), registry)
    assert hero.equipped.armor == "chain_shirt"
    assert hero.equipped.shield == "shield"
    assert hero.equipped.main_hand == "mace"


def test_built_wizard_gets_the_spellbook_in_the_inventory(registry):
    hero = build_character(minimal_choices("wizard", "a"), registry)
    assert "spellbook" in {e.item_id for e in hero.inventory}
    assert "scholars_pack" in {e.item_id for e in hero.inventory}


def test_built_rogue_and_fighter_carry_their_packs(registry):
    rogue = build_character(minimal_choices("rogue", "a"), registry)
    fighter = build_character(minimal_choices("fighter", "b"), registry)
    assert "burglars_pack" in {e.item_id for e in rogue.inventory}
    assert "dungeoneers_pack" in {e.item_id for e in fighter.inventory}


def test_divine_order_is_required_for_the_cleric_in_every_kit(registry):
    for kit in registry.get("class", "cleric").starting_kits:
        result = build_character(cleric_choices(class_kit=kit.id, feature_choices={}), registry)
        assert isinstance(result, ValidationErrors), kit.id
