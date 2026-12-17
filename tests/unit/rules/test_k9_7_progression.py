# К9.7 (docs/plan-k9.md, критерии 1–3, 5–6): прогрессия заклинателей 6–10 — всегда подготовленные
#   заклинания подклассов на 7 и 9, Круг земли на 7 и 9, воззвания 5–9 уровня, ячейки и рост.
import pytest

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import always_prepared, bardic_die, cantrip_limit, resource_maxes
from ai_dm.rules.picks import list_options
from ai_dm.rules.progression import level_up
from ai_dm.rules.spellbook import picks_due

SUBCLASS_SPELLS = {
    "cleric": {7: ["aura_of_life", "death_ward"], 9: ["greater_restoration", "mass_cure_wounds"]},
    "sorcerer": {7: ["arcane_eye", "charm_monster"], 9: ["legend_lore", "summon_dragon"]},
    "warlock": {7: ["fire_shield", "wall_of_fire"], 9: ["geas", "insect_plague"]},
}

LANDS = {
    "land_arid": ("blight", "wall_of_stone"),
    "land_polar": ("ice_storm", "cone_of_cold"),
    "land_temperate": ("freedom_of_movement", "tree_stride"),
    "land_tropical": ("polymorph", "insect_plague"),
}


@pytest.mark.parametrize("class_id", sorted(SUBCLASS_SPELLS))
def test_subclass_spells_come_on_7_and_9(registry, class_id):
    spells = SUBCLASS_SPELLS[class_id]
    at6 = set(always_prepared(build_hero(class_id, 6, registry), registry))
    at7 = set(always_prepared(build_hero(class_id, 7, registry), registry))
    at9 = set(always_prepared(build_hero(class_id, 9, registry), registry))
    assert not (set(spells[7]) | set(spells[9])) & at6
    assert set(spells[7]) <= at7 and not set(spells[9]) & at7
    assert set(spells[7]) | set(spells[9]) <= at9


@pytest.mark.parametrize("class_id", sorted(SUBCLASS_SPELLS))
def test_subclass_spells_are_outside_the_limit(registry, class_id):
    hero = build_hero(class_id, 9, registry)
    prepared = set(hero.sheet.spells_prepared.get(class_id, []))
    domain = set(SUBCLASS_SPELLS[class_id][7]) | set(SUBCLASS_SPELLS[class_id][9])
    assert not domain & prepared


@pytest.mark.parametrize("land", sorted(LANDS))
def test_land_spells_on_7_and_9(registry, land):
    seventh, ninth = LANDS[land]
    hero = build_hero("druid", 7, registry)
    hero.sheet.feature_choices["circle_of_the_land_spells"] = [land]
    prepared = always_prepared(hero, registry)
    assert seventh in prepared and ninth not in prepared
    level_up(hero, registry)
    level_up(hero, registry)
    assert {seventh, ninth} <= set(always_prepared(hero, registry))


def test_land_spells_absent_at_6(registry):
    hero = build_hero("druid", 6, registry)
    assert "blight" not in always_prepared(hero, registry)


def test_sheet_of_life_cleric_9_lists_domain_spells_outside_limit(registry):
    # /sheet: четыре заклинания домена 7 и 9 в списке, счётчик «Подготовлено» их не считает
    from ai_dm.game.sheet_text import prepared_header, spell_ids

    hero = build_hero("cleric", 9, registry)
    ids = spell_ids(hero, registry, "cleric")
    assert set(SUBCLASS_SPELLS["cleric"][7]) | set(SUBCLASS_SPELLS["cleric"][9]) <= set(ids)
    count = len(hero.sheet.prepared_of("cleric"))
    assert prepared_header(hero, registry, "cleric").startswith(f"Подготовлено ({count}/")


# воззвания

def warlock_leveling_to(registry, level, pacts=()):
    hero = build_hero("warlock", level - 1, registry)
    hero.sheet.feature_choices["eldritch_invocations"] = list(pacts)
    level_up(hero, registry)
    return set(list_options(hero, registry, "eldritch_invocations"))


def test_invocations_by_level(registry):
    at5 = warlock_leveling_to(registry, 5)
    assert "ascendant_step" in at5 and "whispers_of_the_grave" not in at5
    at7 = warlock_leveling_to(registry, 7)
    assert "whispers_of_the_grave" in at7 and "visions_of_distant_realms" not in at7
    at9 = warlock_leveling_to(registry, 9)
    assert "visions_of_distant_realms" in at9
    assert not {"lifedrinker", "gift_of_the_protectors"} & at9


def test_pact_invocations_need_their_pact(registry):
    assert "lifedrinker" in warlock_leveling_to(registry, 9, ["pact_of_the_blade"])
    assert "gift_of_the_protectors" in warlock_leveling_to(registry, 9, ["pact_of_the_tome"])


@pytest.mark.parametrize("invocation, spell", [
    ("ascendant_step", "levitate"),
    ("whispers_of_the_grave", "speak_with_dead"),
    ("visions_of_distant_realms", "arcane_eye"),
])
def test_spell_invocations_give_the_spell(registry, invocation, spell):
    hero = build_hero("warlock", 9, registry)
    hero.sheet.feature_choices["eldritch_invocations"] = [invocation]
    assert spell in always_prepared(hero, registry)


def test_gift_of_the_protectors_has_a_long_rest_charge(registry):
    hero = build_hero("warlock", 9, registry)
    hero.sheet.feature_choices["eldritch_invocations"] = [
        "pact_of_the_tome", "gift_of_the_protectors",
    ]
    assert resource_maxes(hero, registry)["gift_of_the_protectors"] == 1


def test_invocation_counts_6_on_7_and_7_on_9(registry):
    table = registry.get("feature", "eldritch_invocations").picks_by_level
    assert table[7] == 6 and table[9] == 7
    assert len(build_hero("warlock", 9, registry).sheet.feature_choices[
        "eldritch_invocations"
    ]) == 7


# рост, уже заложенный в данных

FULL = ("bard", "cleric", "druid", "sorcerer", "wizard")


@pytest.mark.parametrize("class_id", FULL)
def test_full_casters_get_4th_and_5th_circle_slots(registry, class_id):
    maxes = resource_maxes(build_hero(class_id, 9, registry), registry)
    assert maxes["spell_slot:4"] == 3 and maxes["spell_slot:5"] == 1
    maxes = resource_maxes(build_hero(class_id, 10, registry), registry)
    assert maxes["spell_slot:5"] == 2


def test_pact_slots_are_5th_circle_on_9(registry):
    maxes = resource_maxes(build_hero("warlock", 9, registry), registry)
    assert maxes["pact_slot:5"] == 2
    assert not [k for k in maxes if k.startswith("pact_slot:") and k != "pact_slot:5"]


@pytest.mark.parametrize("class_id, before, after", [
    ("bard", 3, 4), ("cleric", 5, 6), ("druid", 3, 4), ("sorcerer", 5, 6), ("wizard", 4, 5),
    ("warlock", 3, 4),
])
def test_cantrip_on_10(registry, class_id, before, after):
    assert cantrip_limit(build_hero(class_id, 9, registry), registry) == before
    assert cantrip_limit(build_hero(class_id, 10, registry), registry) == after


@pytest.mark.parametrize("class_id", ("bard", "cleric", "druid", "sorcerer", "warlock", "wizard"))
def test_build_hero_10_prepares_4th_and_5th_circle(registry, class_id):
    hero = build_hero(class_id, 10, registry)
    circles = {registry.get("spell", s).level for s in hero.sheet.spells_prepared[class_id]}
    assert {4, 5} <= circles


def test_wizard_book_grows_two_per_level(registry):
    hero = build_hero("wizard", 9, registry)
    level_up(hero, registry)
    assert picks_due(hero, registry, "spellbook", 10) == 2


def test_metamagic_4_on_10(registry):
    table = registry.get("feature", "metamagic").picks_by_level
    assert max(n for lvl, n in table.items() if lvl <= 10) == 4
    assert len(build_hero("sorcerer", 10, registry).sheet.feature_choices["metamagic"]) == 4


def test_channel_and_wild_shape_three_from_6(registry):
    assert resource_maxes(build_hero("cleric", 5, registry), registry)["channel_divinity"] == 2
    assert resource_maxes(build_hero("cleric", 6, registry), registry)["channel_divinity"] == 3
    assert resource_maxes(build_hero("druid", 5, registry), registry)["wild_shape"] == 2
    assert resource_maxes(build_hero("druid", 6, registry), registry)["wild_shape"] == 3


def test_bardic_die_d10_on_10(registry):
    assert bardic_die(build_hero("bard", 9, registry), registry) == 8
    assert bardic_die(build_hero("bard", 10, registry), registry) == 10


def test_lands_aid_3d6_on_10():
    from ai_dm.combat.actions.druid import LANDS_AID_DICE

    def dice(level):
        return next(d for floor, d in LANDS_AID_DICE if level >= floor)

    assert dice(9) == "2d6" and dice(10) == "3d6"
