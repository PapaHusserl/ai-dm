# Партии К10.2-К10.3: 11 монстров SRD 5.2 с ПО 3-8 (docs/plan-k10.md, п. 2-3 «Простые шаги»).
#   Данные -- srd/data/monsters/*.yaml (source srd-5.2, license CC-BY-4.0, русские имена);
#   КД, HP, ПО, характеристики -- по сверке с open5e srd-2024; armor / shield у всех None.
#   Действия проверяются по атрибутам (kind, damage_type, бонус, кости), не по русским названиям.
import pytest

from ai_dm.core.dice import parse_dice
from ai_dm.core.rng import Rng
from ai_dm.rules.loot import individual_treasure
from ai_dm.rules.roll_pipeline import DAMAGE_TYPE_WORDS

IDS = ["owlbear", "knight", "mummy", "ettin", "troll", "hill_giant", "wraith", "vampire_spawn",
       "wyvern", "stone_giant", "frost_giant"]
TYPES = {
    "monstrosity": ["owlbear"],
    "humanoid": ["knight"],
    "undead": ["mummy", "wraith", "vampire_spawn"],
    "giant": ["ettin", "troll", "hill_giant", "stone_giant", "frost_giant"],
    "dragon": ["wyvern"],
}
CHECKED = {
    # id: (ac, hp, cr) -- сверено с open5e srd-2024
    "owlbear": (13, 59, "3"), "knight": (18, 52, "3"), "mummy": (11, 58, "3"),
    "ettin": (12, 85, "4"), "troll": (15, 94, "5"), "hill_giant": (13, 105, "5"),
    "wraith": (13, 67, "5"), "vampire_spawn": (16, 90, "5"),
    "wyvern": (14, 127, "6"), "stone_giant": (17, 126, "7"), "frost_giant": (15, 149, "8"),
}
SIZES = {
    "owlbear": "large", "knight": "medium", "mummy": "medium", "ettin": "large", "troll": "large",
    "hill_giant": "huge", "wraith": "medium", "vampire_spawn": "medium",
    "wyvern": "large", "stone_giant": "huge", "frost_giant": "huge",
}
SPEEDS = {
    "owlbear": 40, "knight": 30, "mummy": 20, "ettin": 40, "troll": 30, "hill_giant": 40,
    "wraith": 5, "vampire_spawn": 30, "wyvern": 30, "stone_giant": 40, "frost_giant": 40,
}
ABILITIES = {
    "owlbear": (20, 12, 17, 3, 12, 7), "knight": (16, 11, 14, 11, 11, 15),
    "mummy": (16, 8, 15, 6, 12, 12), "ettin": (21, 8, 17, 6, 10, 8),
    "troll": (18, 13, 20, 7, 9, 7), "hill_giant": (21, 8, 19, 5, 9, 6),
    "wraith": (6, 16, 16, 12, 14, 15), "vampire_spawn": (16, 16, 16, 11, 10, 12),
    "wyvern": (19, 10, 16, 5, 12, 6), "stone_giant": (23, 15, 20, 10, 12, 9),
    "frost_giant": (23, 9, 21, 9, 10, 12),
}
SKILLS = {
    "owlbear": {"perception": 5}, "ettin": {"perception": 4}, "troll": {"perception": 5},
    "hill_giant": {"perception": 2}, "vampire_spawn": {"perception": 3, "stealth": 6},
    "knight": {}, "mummy": {}, "wraith": {},
    "wyvern": {"perception": 4},
    "stone_giant": {"athletics": 12, "perception": 4, "stealth": 5},
    "frost_giant": {"athletics": 9, "perception": 3},
}


def get(registry, monster_id):
    return registry.get("monster", monster_id)


def steps(registry, monster_id):
    """Мультиатака: [(count, действие)] -- действие найдено по ссылке шага."""
    monster = get(registry, monster_id)
    by_name = {a.name: a for a in monster.actions}
    return [(s.count, by_name[s.action]) for s in monster.multiattack]


def attack(registry, monster_id, kind, index=0):
    found = [a for a in get(registry, monster_id).actions
             if a.attack_bonus is not None and a.kind == kind]
    return found[index]


def test_the_list_has_11_ids():
    assert len(IDS) == len(set(IDS)) == 11


def test_every_group_is_covered():
    assert sorted(i for ids in TYPES.values() for i in ids) == sorted(IDS)


@pytest.mark.parametrize("monster_id", IDS)
def test_monster_is_loaded(registry, monster_id):
    assert registry.has("monster", monster_id)


@pytest.mark.parametrize("monster_id", IDS)
def test_source_and_license(registry, monster_id):
    monster = get(registry, monster_id)
    assert (monster.source, monster.license) == ("srd-5.2", "CC-BY-4.0")


@pytest.mark.parametrize("monster_id", IDS)
def test_name_is_russian(registry, monster_id):
    name = get(registry, monster_id).name
    assert any("а" <= c.lower() <= "я" or c.lower() == "ё" for c in name)


@pytest.mark.parametrize("monster_id, name", sorted({
    "owlbear": "Совомедведь", "knight": "Рыцарь", "mummy": "Мумия", "ettin": "Эттин",
    "troll": "Тролль", "hill_giant": "Холмовой великан", "wraith": "Призрак-рейф",
    "vampire_spawn": "Порождение вампира", "wyvern": "Виверна",
    "stone_giant": "Каменный великан", "frost_giant": "Морозный великан",
}.items()))
def test_exact_name(registry, monster_id, name):
    assert get(registry, monster_id).name == name


@pytest.mark.parametrize("kind, ids", sorted(TYPES.items()))
def test_creature_type(registry, kind, ids):
    assert [get(registry, i).creature_type for i in ids] == [kind] * len(ids)


@pytest.mark.parametrize("monster_id, size", sorted(SIZES.items()))
def test_size(registry, monster_id, size):
    assert get(registry, monster_id).size == size


@pytest.mark.parametrize("monster_id, speed", sorted(SPEEDS.items()))
def test_speed(registry, monster_id, speed):
    assert get(registry, monster_id).speed_ft == speed


@pytest.mark.parametrize("monster_id", IDS)
def test_cr_is_between_three_and_eight(registry, monster_id):
    assert get(registry, monster_id).cr in ["3", "4", "5", "6", "7", "8"]


@pytest.mark.parametrize("monster_id", IDS)
def test_cr_has_xp_and_treasure(registry, monster_id):
    cr = get(registry, monster_id).cr
    assert registry.get("table", "cr_xp").rows[cr] > 0
    assert individual_treasure(cr, Rng(1), registry) > 0


@pytest.mark.parametrize("monster_id, stats", sorted(CHECKED.items()))
def test_checked_stats(registry, monster_id, stats):
    monster = get(registry, monster_id)
    assert (monster.ac, monster.hp, monster.cr) == stats


@pytest.mark.parametrize("monster_id, scores", sorted(ABILITIES.items()))
def test_abilities(registry, monster_id, scores):
    abilities = get(registry, monster_id).abilities
    assert tuple(abilities[k] for k in ("str", "dex", "con", "int", "wis", "cha")) == scores


@pytest.mark.parametrize("monster_id, skills", sorted(SKILLS.items()))
def test_skills(registry, monster_id, skills):
    assert dict(get(registry, monster_id).skills or {}) == skills


@pytest.mark.parametrize("monster_id", IDS)
def test_no_armor_or_shield(registry, monster_id):
    monster = get(registry, monster_id)
    assert (monster.armor, monster.shield) == (None, None)


@pytest.mark.parametrize("monster_id", IDS)
def test_traits_exist_in_the_registry(registry, monster_id):
    for trait in get(registry, monster_id).traits:
        assert registry.has("feature", trait)


@pytest.mark.parametrize("monster_id", IDS)
def test_attacks_are_parsable(registry, monster_id):
    for action in get(registry, monster_id).actions:
        if action.attack_bonus is None:
            continue
        assert action.damage_dice is not None
        parse_dice(action.damage_dice)
        assert action.damage_type in DAMAGE_TYPE_WORDS
        if action.extra_damage_dice is not None:
            parse_dice(action.extra_damage_dice)
            assert action.extra_damage_type in DAMAGE_TYPE_WORDS
        if action.kind == "ranged":
            assert action.range_normal_ft
        else:
            assert action.reach_ft


@pytest.mark.parametrize("monster_id", IDS)
def test_multiattack_steps_name_real_actions(registry, monster_id):
    monster = get(registry, monster_id)
    names = [a.name for a in monster.actions]
    assert all(step.action in names and step.count >= 1 for step in monster.multiattack)


@pytest.mark.parametrize("monster_id", IDS)
def test_immunity_types_are_known(registry, monster_id):
    monster = get(registry, monster_id)
    for kind in (monster.damage_immunities, monster.damage_resistances,
                 monster.damage_vulnerabilities):
        assert set(kind) <= set(DAMAGE_TYPE_WORDS)
    for condition in monster.condition_immunities:
        assert registry.has("condition", condition)


@pytest.mark.parametrize("monster_id", IDS)
def test_no_disarmer_tag(registry, monster_id):
    assert "disarmer" not in get(registry, monster_id).tags


# защиты


def test_mummy_defenses(registry):
    monster = get(registry, "mummy")
    assert {"necrotic", "poison"} <= set(monster.damage_immunities)
    assert {"charmed", "exhaustion", "frightened", "paralyzed", "poisoned"} <= set(
        monster.condition_immunities
    )


def test_wraith_defenses(registry):
    monster = get(registry, "wraith")
    assert {"necrotic", "poison"} <= set(monster.damage_immunities)
    assert {"acid", "cold", "fire"} <= set(monster.damage_resistances)
    assert {"charmed", "exhaustion", "grappled", "paralyzed", "petrified", "poisoned", "prone",
            "restrained", "unconscious"} <= set(monster.condition_immunities)


def test_wraith_flies(registry):
    assert get(registry, "wraith").fly_ft == 60


def test_wraith_traits(registry):
    traits = get(registry, "wraith").traits
    assert {"incorporeal_movement", "sunlight_sensitivity"} <= set(traits)


def test_vampire_spawn_defenses(registry):
    assert "necrotic" in get(registry, "vampire_spawn").damage_resistances


def test_vampire_spawn_traits(registry):
    assert "spider_climb" in get(registry, "vampire_spawn").traits


@pytest.mark.parametrize("monster_id", ["owlbear", "knight", "ettin", "troll", "hill_giant",
                                        "stone_giant", "frost_giant"])
def test_walkers_have_no_fly_speed(registry, monster_id):
    assert get(registry, monster_id).fly_ft == 0


def test_wyvern_flies(registry):
    assert get(registry, "wyvern").fly_ft == 80


def test_frost_giant_is_immune_to_cold(registry):
    assert "cold" in get(registry, "frost_giant").damage_immunities


# атаки и мультиатаки


def test_owlbear_multiattack_and_claws(registry):
    [(count, action)] = steps(registry, "owlbear")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 7, 5)
    assert (action.damage_dice, action.damage_type) == ("2d8+5", "slashing")


def test_knight_multiattack_is_two_swords(registry):
    [(count, action)] = steps(registry, "knight")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 5, 5)
    assert (action.damage_dice, action.damage_type) == ("2d6+3", "slashing")


def test_knight_sword_has_radiant_extra(registry):
    sword = attack(registry, "knight", "melee")
    assert (sword.extra_damage_dice, sword.extra_damage_type) == ("1d8", "radiant")


def test_knight_crossbow(registry):
    bow = attack(registry, "knight", "ranged")
    assert (bow.attack_bonus, bow.range_normal_ft, bow.range_long_ft) == (2, 100, 400)
    assert (bow.damage_dice, bow.damage_type) == ("2d10", "piercing")
    assert (bow.extra_damage_dice, bow.extra_damage_type) == ("1d8", "radiant")


def test_mummy_multiattack_is_two_fists(registry):
    [(count, action)] = steps(registry, "mummy")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 5, 5)
    assert (action.damage_dice, action.damage_type) == ("1d10+3", "bludgeoning")
    assert (action.extra_damage_dice, action.extra_damage_type) == ("3d6", "necrotic")


def test_ettin_multiattack_is_axe_then_morningstar(registry):
    pairs = steps(registry, "ettin")
    assert [c for c, _ in pairs] == [1, 1]
    axe, star = (a for _, a in pairs)
    assert (axe.attack_bonus, axe.reach_ft, axe.damage_dice, axe.damage_type) == (
        7, 5, "2d8+5", "slashing")
    assert (star.attack_bonus, star.reach_ft, star.damage_dice, star.damage_type) == (
        7, 5, "2d8+5", "piercing")


def test_ettin_axe_knocks_prone_without_a_save(registry):
    axe = steps(registry, "ettin")[0][1]
    rider = axe.on_hit
    assert (rider.condition, rider.save, rider.max_size) == ("prone", None, "large")


def test_ettin_morningstar_has_no_rider(registry):
    assert steps(registry, "ettin")[1][1].on_hit is None


def test_troll_multiattack_is_three_rends(registry):
    [(count, action)] = steps(registry, "troll")
    assert count == 3
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 7, 10)
    assert (action.damage_dice, action.damage_type) == ("2d6+4", "slashing")


def test_hill_giant_multiattack_is_two_clubs(registry):
    [(count, action)] = steps(registry, "hill_giant")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 8, 10)
    assert (action.damage_dice, action.damage_type) == ("3d8+5", "bludgeoning")


def test_hill_giant_club_knocks_prone(registry):
    rider = steps(registry, "hill_giant")[0][1].on_hit
    assert (rider.condition, rider.save, rider.max_size) == ("prone", None, "large")


def test_hill_giant_trash_throw(registry):
    throw = attack(registry, "hill_giant", "ranged")
    assert (throw.attack_bonus, throw.range_normal_ft, throw.range_long_ft) == (8, 60, 240)
    assert (throw.damage_dice, throw.damage_type) == ("2d10+5", "bludgeoning")


def test_hill_giant_trash_poisons_until_the_target_turn(registry):
    rider = attack(registry, "hill_giant", "ranged").on_hit
    assert (rider.condition, rider.save, rider.duration) == ("poisoned", None, "target_turn")


def test_wraith_has_no_multiattack(registry):
    assert get(registry, "wraith").multiattack == []


def test_wraith_life_drain(registry):
    drain = attack(registry, "wraith", "melee")
    assert (drain.attack_bonus, drain.reach_ft) == (6, 5)
    assert (drain.damage_dice, drain.damage_type) == ("4d8+3", "necrotic")


def test_vampire_spawn_multiattack_is_two_claws(registry):
    [(count, action)] = steps(registry, "vampire_spawn")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 6, 5)
    assert (action.damage_dice, action.damage_type) == ("2d4+3", "slashing")


def test_wyvern_multiattack_is_bite_then_sting(registry):
    pairs = steps(registry, "wyvern")
    assert [c for c, _ in pairs] == [1, 1]
    bite, sting = (a for _, a in pairs)
    assert (bite.kind, bite.attack_bonus, bite.reach_ft) == ("melee", 7, 5)
    assert (bite.damage_dice, bite.damage_type) == ("2d8+4", "piercing")
    assert (sting.kind, sting.attack_bonus, sting.reach_ft) == ("melee", 7, 10)
    assert (sting.damage_dice, sting.damage_type) == ("2d6+4", "piercing")


def test_wyvern_sting_has_poison_extra(registry):
    sting = steps(registry, "wyvern")[1][1]
    assert (sting.extra_damage_dice, sting.extra_damage_type) == ("7d6", "poison")


def test_wyvern_sting_poisons_until_its_own_turn(registry):
    rider = steps(registry, "wyvern")[1][1].on_hit
    assert (rider.condition, rider.save, rider.duration) == ("poisoned", None, "source_turn")


def test_wyvern_bite_has_no_rider_or_extra(registry):
    bite = steps(registry, "wyvern")[0][1]
    assert (bite.on_hit, bite.extra_damage_dice) == (None, None)


def test_stone_giant_multiattack_is_two_greatclubs(registry):
    [(count, action)] = steps(registry, "stone_giant")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 9, 15)
    assert (action.damage_dice, action.damage_type) == ("3d10+6", "bludgeoning")


def test_stone_giant_boulder(registry):
    boulder = attack(registry, "stone_giant", "ranged")
    assert (boulder.attack_bonus, boulder.range_normal_ft, boulder.range_long_ft) == (9, 60, 240)
    assert (boulder.damage_dice, boulder.damage_type) == ("2d8+6", "bludgeoning")


def test_stone_giant_boulder_knocks_prone_without_a_save(registry):
    rider = attack(registry, "stone_giant", "ranged").on_hit
    assert (rider.condition, rider.save, rider.max_size) == ("prone", None, "large")


def test_stone_giant_greatclub_has_no_rider(registry):
    assert steps(registry, "stone_giant")[0][1].on_hit is None


def test_frost_giant_multiattack_is_two_axes(registry):
    [(count, action)] = steps(registry, "frost_giant")
    assert count == 2
    assert (action.kind, action.attack_bonus, action.reach_ft) == ("melee", 9, 10)
    assert (action.damage_dice, action.damage_type) == ("2d12+6", "slashing")
    assert (action.extra_damage_dice, action.extra_damage_type) == ("2d8", "cold")


def test_frost_giant_bow(registry):
    bow = attack(registry, "frost_giant", "ranged")
    assert (bow.attack_bonus, bow.range_normal_ft, bow.range_long_ft) == (9, 150, 600)
    assert (bow.damage_dice, bow.damage_type) == ("2d10+6", "piercing")
    assert (bow.extra_damage_dice, bow.extra_damage_type) == ("2d6", "cold")
