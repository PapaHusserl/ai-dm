# Шаг К5, П3: бард и чародей в бою (docs/plan-k5.md, Б3, Б5, Б6, Ч3, Ч4, Ч5, Ч7, О2;
# combat/actions/bard.py, sorcerer.py, metamagic.py, combat/caster_options.py,
# rules/roll_pipeline.py bardic_term, rules/rests.sorcerous_restoration).
# Заклинания always_prepared в бою и вне боя.
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    down_hero,
    humanoid_goblins,
    make_engine,
    make_fighter,
    make_line,
    mon,
    option_ids,
    set_hp,
)

from ai_dm.combat.actions import attack, metamagic
from ai_dm.combat.controllers import AutoHeroController
from ai_dm.combat.end import conclude
from ai_dm.core.clock import GameClock
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.progression import apply_level_choices, level_up
from ai_dm.rules.rests import short_rest
from ai_dm.rules.roll_pipeline import BARDIC
from ai_dm.rules.spellcasting import cast_problem
from ai_dm.state.creature import ActiveEffect
from ai_dm.state.hero import LevelChoices
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND, GROUPS
from ai_dm.ui.menu_rows import RANK_BY_KIND


@pytest.fixture
def registry(registry):
    # BACKLOG 308: Удержание личности (Сдвоенное) -- только гуманоиды, гоблин тестов -- гуманоид
    return humanoid_goblins(registry)



def bard_at(registry, level=1, hero_id="hero"):
    hero = build_hero("bard", level, registry)
    hero.id = hero_id
    return hero


def fighter(registry):
    return make_fighter(registry, "ally")


def party(registry, cfg, heroes, rng=None, zone="hall"):
    engine = make_engine(
        registry, cfg, heroes=heroes, rng=rng, monsters=[mon("goblin_1", "goblin_warrior", zone)],
    )
    creature(engine, "goblin_1").hp_max = 40
    set_hp(engine, "goblin_1", 40)
    return engine


def opts(engine, ref="hero"):
    return {o.id: o for o in engine.available_actions(ref)}


# --- Б3: Вдохновение барда ---

def test_inspiration_option_needs_an_ally(registry, cfg):
    engine = party(registry, cfg, [bard_at(registry)])
    assert not any(i.startswith("bardic_inspiration") for i in option_ids(engine, "hero"))


def test_inspiration_is_a_bonus_action_on_ally(registry, cfg):
    engine = party(registry, cfg, [bard_at(registry), fighter(registry)])
    option = opts(engine)["bardic_inspiration:ally"]
    assert option.cost == "bonus"
    engine.perform("hero", "bardic_inspiration:ally")
    pool = engine.heroes["hero"].creature.resources[BARDIC]
    assert pool.current == pool.max - 1
    assert engine.part("hero").turn.bonus is False
    effect = [e for e in creature(engine, "ally").active_effects if e.id == BARDIC][0]
    assert effect.params["die"] == 6
    # повторно того же союзника не вдохновить
    assert "bardic_inspiration:ally" not in option_ids(engine, "hero")


def test_inspiration_die_d8_at_5(registry, cfg):
    engine = party(registry, cfg, [bard_at(registry, 5), fighter(registry)])
    engine.perform("hero", "bardic_inspiration:ally")
    effect = [e for e in creature(engine, "ally").active_effects if e.id == BARDIC][0]
    assert effect.params["die"] == 8


def test_no_inspiration_without_charges(registry, cfg):
    hero = bard_at(registry)
    hero.creature.resources[BARDIC].current = 0
    engine = party(registry, cfg, [hero, fighter(registry)])
    assert "bardic_inspiration:ally" not in option_ids(engine, "hero")


def test_inspiration_die_turns_a_miss_into_hit(registry, cfg):
    # гоблин КД 15; d20 10 + бонус воина 5 = 15? берём 8: 8 + 5 = 13, к6 = 4 -> 17 попадание
    ally = fighter(registry)
    ally.creature.active_effects.append(
        ActiveEffect(id=BARDIC, source="hero", kind="flag", params={"die": 6})
    )
    engine = party(registry, cfg, [ally], ScriptedRng(d20=[8], d6=[4], d8=[3]))
    weapon = ally.equipped.main_hand
    engine.perform("ally", f"attack:{weapon}:goblin_1")
    assert any("Вдохновение барда" in line for line in engine.state.log)
    assert creature(engine, "goblin_1").hp_current < 40
    assert not any(e.id == BARDIC for e in ally.creature.active_effects)


def test_inspiration_kept_when_it_cannot_help(registry, cfg):
    ally = fighter(registry)
    ally.creature.active_effects.append(
        ActiveEffect(id=BARDIC, source="hero", kind="flag", params={"die": 6})
    )
    engine = party(registry, cfg, [ally], ScriptedRng(d20=[2]))
    engine.perform("ally", f"attack:{ally.equipped.main_hand}:goblin_1")
    assert any(e.id == BARDIC for e in ally.creature.active_effects)


# --- Б6: Источник вдохновения ---

def test_font_of_inspiration_slot_to_charge(registry, cfg):
    hero = bard_at(registry, 5)
    hero.creature.resources[BARDIC].current = 0
    engine = party(registry, cfg, [hero])
    option = opts(engine)["font_of_inspiration:1"]
    assert option.cost == "free"
    slots = hero.creature.resources["spell_slot:1"].current
    engine.perform("hero", "font_of_inspiration:1")
    assert hero.creature.resources[BARDIC].current == 1
    assert hero.creature.resources["spell_slot:1"].current == slots - 1


def test_no_font_of_inspiration_below_5(registry, cfg):
    hero = bard_at(registry, 4)
    hero.creature.resources[BARDIC].current = 0
    engine = party(registry, cfg, [hero])
    assert not any(i.startswith("font_of_inspiration") for i in option_ids(engine, "hero"))


def test_inspiration_short_rest_at_5_only(registry, cfg):
    for level, full in ((4, False), (5, True)):
        hero = bard_at(registry, level)
        pool = hero.creature.resources[BARDIC]
        pool.current = 0
        short_rest(hero, registry, None, GameClock(), cfg)
        assert pool.current == (pool.max if full else 0)


# --- Б5: Острое слово ---

def lore_bard(registry):
    hero = bard_at(registry, 2)
    level_up(hero, registry, hp_method="average")
    choices = LevelChoices(
        level=3, subclass_id="college_of_lore",
        feature_choices={"lore_skills": ["arcana", "nature", "religion"]},
    )
    assert apply_level_choices(hero, registry, choices) is None
    return hero


def goblin_turn_engine(registry, cfg, rng):
    engine = make_engine(
        registry, cfg, heroes=[lore_bard(registry), fighter(registry)], rng=rng,
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    return engine


def test_cutting_words_turns_hit_into_miss(registry, cfg):
    # КД воина 19: 15 + 4 = 19 попадание, к6 6 -> 13 промах
    engine = goblin_turn_engine(registry, cfg, ScriptedRng(d20=[15], d6=[6]))
    ac = engine.armor_class("ally")
    result_hit = 15 + 4
    assert result_hit >= ac and result_hit - 6 < ac
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    pool = engine.heroes["hero"].creature.resources[BARDIC]
    before = pool.current
    attack.attack(engine, "goblin_1", "ally", info)
    assert pool.current == before - 1
    assert engine.part("hero").turn.reaction is False
    assert any("Острое слово" in line and "промах" in line for line in engine.state.log)


def test_cutting_words_not_used_when_hopeless(registry, cfg):
    # крит (20) кость не отменит; урон 2к6 = 4 не валит воина -- реакция цела
    engine = goblin_turn_engine(registry, cfg, ScriptedRng(d20=[20], d6=[1, 1]))
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    attack.attack(engine, "goblin_1", "ally", info)
    assert engine.part("hero").turn.reaction is True


def test_cutting_words_cuts_lethal_damage(registry, cfg):
    # крит: 2к6 (2+2) + 2 = 6 свалил бы воина с 6 HP; Острое слово к6 5 -> урон 1
    engine = goblin_turn_engine(registry, cfg, ScriptedRng(d20=[20], d6=[2, 2, 5]))
    set_hp(engine, "ally", 6)
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    attack.attack(engine, "goblin_1", "ally", info)
    assert engine.part("hero").turn.reaction is False
    assert creature(engine, "ally").hp_current == 5


def test_no_cutting_words_without_subclass(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[bard_at(registry, 2), fighter(registry)],
        rng=ScriptedRng(d20=[13], d6=[3]), monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    attack.attack(engine, "goblin_1", "ally", info)
    assert engine.part("hero").turn.reaction is True


# --- Ч3: Врождённое чародейство ---

def sorc(registry, level=1):
    # Огненный снаряд (d10, 120 фт) -- заговор для атак заклинанием
    hero = build_hero("sorcerer", level, registry)
    hero.sheet.known_of().append("fire_bolt")
    return hero


def test_innate_sorcery_bonus_action(registry, cfg):
    hero = sorc(registry)
    engine = party(registry, cfg, [hero])
    dc = spell_save_dc(hero, registry)
    assert opts(engine)["innate_sorcery"].cost == "bonus"
    engine.perform("hero", "innate_sorcery")
    assert hero.creature.resources["innate_sorcery"].current == 1
    assert spell_save_dc(hero, registry) == dc + 1
    assert "innate_sorcery" not in option_ids(engine, "hero")


def test_innate_sorcery_gives_spell_attack_advantage(registry, cfg):
    hero = sorc(registry)
    engine = party(registry, cfg, [hero], ScriptedRng(d20=[3, 18], d10=[5]), zone="door")
    engine.perform("hero", "innate_sorcery")
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 35


def test_innate_sorcery_ends_with_combat(registry, cfg):
    hero = sorc(registry)
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "innate_sorcery")
    conclude(engine)
    assert not any(e.id == "innate_sorcery" for e in hero.creature.active_effects)


# --- Ч4: Источник магии ---

def test_slot_to_points_is_free(registry, cfg):
    hero = sorc(registry, 2)
    hero.creature.resources["sorcery_points"].current = 0
    engine = party(registry, cfg, [hero])
    assert opts(engine)["font_of_magic:points:1"].cost == "free"
    engine.perform("hero", "font_of_magic:points:1")
    assert hero.creature.resources["sorcery_points"].current == 1


def test_points_to_slot_is_bonus(registry, cfg):
    hero = sorc(registry, 3)
    slots = hero.creature.resources["spell_slot:2"].current
    engine = party(registry, cfg, [hero])
    assert "font_of_magic:slot:3" not in option_ids(engine, "hero")
    assert opts(engine)["font_of_magic:slot:2"].cost == "bonus"
    engine.perform("hero", "font_of_magic:slot:2")
    assert hero.creature.resources["sorcery_points"].current == 0
    assert hero.creature.resources["spell_slot:2"].current == slots + 1


def test_no_points_to_slot_without_points(registry, cfg):
    hero = sorc(registry, 2)
    hero.creature.resources["sorcery_points"].current = 1
    engine = party(registry, cfg, [hero])
    assert "font_of_magic:slot:1" not in option_ids(engine, "hero")


# --- Ч7: Чародейское восстановление ---

def test_sorcerous_restoration_on_short_rest(registry, cfg):
    hero = sorc(registry, 5)
    hero.creature.resources["sorcery_points"].current = 0
    short_rest(hero, registry, None, GameClock(), cfg)
    assert hero.creature.resources["sorcery_points"].current == 2
    assert hero.creature.resources["sorcerous_restoration"].current == 0
    short_rest(hero, registry, None, GameClock(), cfg)
    assert hero.creature.resources["sorcery_points"].current == 2


def test_sorcerous_restoration_needs_both_pools(registry, cfg):
    from ai_dm.rules.rests import sorcerous_restoration

    hero = sorc(registry, 5)
    pools = hero.creature.resources
    pools["sorcery_points"].current = 0
    del pools["sorcerous_restoration"]
    sorcerous_restoration(hero)
    assert pools["sorcery_points"].current == 0
    hero = sorc(registry, 5)
    pools = hero.creature.resources
    del pools["sorcery_points"]
    sorcerous_restoration(hero)
    assert pools["sorcerous_restoration"].current == 1


def test_sorcerous_restoration_not_spent_at_full_points(registry, cfg):
    from ai_dm.rules.rests import sorcerous_restoration

    hero = sorc(registry, 5)
    pools = hero.creature.resources
    pools["sorcery_points"].current = pools["sorcery_points"].max
    sorcerous_restoration(hero)
    assert pools["sorcerous_restoration"].current == 1


# --- Ч5: Метамагия ---

def metamagic_sorc(registry, known, level=3):
    hero = sorc(registry, level)
    hero.sheet.feature_choices["metamagic"] = list(known)
    return hero


def test_metamagic_options_only_known_and_affordable(registry, cfg):
    hero = metamagic_sorc(registry, ["quickened_spell", "empowered_spell"])
    hero.creature.resources["sorcery_points"].current = 1
    engine = party(registry, cfg, [hero])
    ids = option_ids(engine, "hero")
    assert "metamagic:empowered_spell" in ids
    assert "metamagic:quickened_spell" not in ids


def test_metamagic_points_spent_only_on_fitting_spell(registry, cfg):
    hero = metamagic_sorc(registry, ["empowered_spell"])
    engine = party(registry, cfg, [hero], ScriptedRng(d20=[18], d10=[2, 9]), zone="door")
    engine.perform("hero", "metamagic:empowered_spell")
    assert hero.creature.resources["sorcery_points"].current == 3
    assert "metamagic:empowered_spell" not in option_ids(engine, "hero")
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    assert hero.creature.resources["sorcery_points"].current == 2
    # больший из двух бросков
    assert creature(engine, "goblin_1").hp_current == 31
    assert metamagic.flag(engine, "hero") is None


def test_seeking_spell_rerolls_a_miss(registry, cfg):
    hero = metamagic_sorc(registry, ["seeking_spell"])
    engine = party(registry, cfg, [hero], ScriptedRng(d20=[2, 18], d10=[5]), zone="door")
    engine.perform("hero", "metamagic:seeking_spell")
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 35


def test_quickened_spell_costs_bonus_action(registry, cfg):
    hero = metamagic_sorc(registry, ["quickened_spell"])
    engine = party(registry, cfg, [hero], ScriptedRng(d20=[18], d10=[5]), zone="door")
    engine.perform("hero", "metamagic:quickened_spell")
    option = opts(engine)["cast:fire_bolt:0:goblin_1"]
    assert option.cost == "bonus"
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    turn = engine.part("hero").turn
    assert (turn.action, turn.bonus) == (True, False)
    assert hero.creature.resources["sorcery_points"].current == 1


def test_transmuted_spell_changes_damage_type(registry, cfg):
    hero = metamagic_sorc(registry, ["transmuted_spell"])
    engine = party(registry, cfg, [hero], ScriptedRng(d20=[18], d10=[5]), zone="door")
    engine.perform("hero", "metamagic:transmuted_spell:cold")
    spell = [s for s in engine_castable(engine) if s.id == "fire_bolt"][0]
    assert spell.effects[0].damage_type == "cold" or any(
        e.damage_type == "cold" for e in spell.effects if e.type == "damage"
    )


def engine_castable(engine):
    from ai_dm.combat.actions import cast

    return cast.castable_spells(engine, "hero")


def test_distant_spell_doubles_range(registry, cfg):
    hero = metamagic_sorc(registry, ["distant_spell"])
    engine = party(registry, cfg, [hero])
    before = {s.id: s.range_ft for s in engine_castable(engine)}
    engine.perform("hero", "metamagic:distant_spell")
    after = {s.id: s.range_ft for s in engine_castable(engine)}
    assert after["fire_bolt"] == before["fire_bolt"] * 2


def test_heightened_spell_gives_disadvantage_on_save(registry, cfg):
    hero = metamagic_sorc(registry, ["heightened_spell"])
    engine = party(registry, cfg, [hero])
    hero.creature.active_effects.append(
        ActiveEffect(id=metamagic.FLAG, source="hero", kind="flag",
                     params={"option": "heightened_spell", "applied": True})
    )
    metamagic.heighten(engine, "hero", "goblin_1")
    effects = creature(engine, "goblin_1").active_effects
    assert any(e.id == "heightened_spell" and e.params["mode"] == "disadvantage" for e in effects)


def test_careful_spell_spares_allies(registry, cfg):
    hero = metamagic_sorc(registry, ["careful_spell"])
    engine = party(registry, cfg, [hero, fighter(registry)])
    hero.creature.active_effects.append(
        ActiveEffect(id=metamagic.FLAG, source="hero", kind="flag",
                     params={"option": "careful_spell", "applied": True})
    )
    assert metamagic.spared(engine, "hero", ["ally", "goblin_1"]) == ["ally"]


def test_twinned_spell_adds_a_target(registry, cfg):
    hero = metamagic_sorc(registry, ["twinned_spell"])
    engine = make_engine(
        registry, cfg, heroes=[hero],
        monsters=[
            mon("goblin_1", "goblin_warrior", "hall"), mon("goblin_2", "goblin_warrior", "hall"),
        ],
    )
    engine.perform("hero", "metamagic:twinned_spell")
    ids = option_ids(engine, "hero")
    assert "cast:charm_person:1:goblin_1,goblin_2" in ids
    assert opts(engine)["cast:charm_person:1:goblin_1,goblin_2"].params["power"] == 2


def test_subtle_spell_casts_in_silence(registry, cfg):
    hero = metamagic_sorc(registry, ["subtle_spell"])
    engine = party(registry, cfg, [hero])
    hero.creature.active_effects.append(
        ActiveEffect(
            id=metamagic.FLAG, source="hero", kind="flag", params={"option": "subtle_spell"}
        )
    )
    assert metamagic.subtle(engine, "hero")


def test_every_srd_variant_has_a_rule(registry):
    options = registry.get("feature", "metamagic").options
    spell = registry.get("spell", "fire_bolt")
    for option_id in options:
        metamagic.fits(None, None, spell, option_id)


# --- always_prepared в бою и вне боя ---

def test_draconic_spells_castable_in_and_out_of_combat(registry, cfg):
    hero = sorc(registry, 3)
    engine = party(registry, cfg, [hero])
    assert any(i.startswith("cast:command:1:") for i in option_ids(engine, "hero"))
    spell = registry.get("spell", "command")
    from ai_dm.rules.cast_checks import default_cast_check_registry

    assert cast_problem(hero, spell, 1, False, registry, default_cast_check_registry()) is None


# --- меню и авто-герой ---

def test_menu_knows_new_kinds():
    for kind in ("bardic_inspiration", "font_of_inspiration", "innate_sorcery", "font_of_magic"):
        assert kind in CATEGORY_BY_KIND and kind in RANK_BY_KIND
    assert ("Метамагия ▸", "metamagic") in GROUPS


def test_auto_bard_inspires_ally(registry, cfg):
    engine = party(registry, cfg, [bard_at(registry), fighter(registry)])
    options = engine.available_actions("hero")
    assert AutoHeroController(engine).pick_caster(options, "hero") == "bardic_inspiration:ally"


def test_auto_sorcerer_takes_metamagic_before_attack_spell(registry, cfg):
    hero = metamagic_sorc(registry, ["careful_spell", "empowered_spell"])
    engine = party(registry, cfg, [hero], zone="door")
    options = engine.available_actions("hero")
    assert AutoHeroController(engine).pick_caster(options, "hero") == "metamagic:empowered_spell"


# --- ворота К5: ветки покрытия ---

@pytest.mark.parametrize("condition", ["blinded", "incapacitated"])
def test_no_cutting_words_when_blind_or_incapacitated(registry, cfg, condition):
    from ai_dm.state.creature import AppliedCondition

    engine = goblin_turn_engine(registry, cfg, ScriptedRng(d20=[15], d6=[6]))
    creature(engine, "hero").conditions.append(AppliedCondition(id=condition))
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    attack.attack(engine, "goblin_1", "ally", info)
    assert engine.part("hero").turn.reaction is True


def test_metamagic_choices_empty_without_points_pool(registry, cfg):
    hero = metamagic_sorc(registry, ["empowered_spell"])
    del hero.creature.resources["sorcery_points"]
    engine = party(registry, cfg, [hero])
    assert metamagic.choices(engine, "hero") == []


def test_no_quickened_spell_after_leveled_cast_or_without_bonus(registry, cfg):
    hero = metamagic_sorc(registry, ["quickened_spell"])
    engine = party(registry, cfg, [hero])
    assert metamagic.choices(engine, "hero") == [("quickened_spell", None)]
    engine.part("hero").turn.bonus = False
    assert metamagic.choices(engine, "hero") == []
    engine.part("hero").turn.bonus = True
    metamagic.rogue.turn_flag(engine, "hero", "cast_leveled")
    assert metamagic.choices(engine, "hero") == []


def set_flag(engine, option):
    engine.heroes["hero"].creature.active_effects.append(
        ActiveEffect(id=metamagic.FLAG, source="hero", kind="flag", params={"option": option})
    )


def test_extended_spell_doubles_duration_and_guards_concentration(registry, cfg):
    hero = metamagic_sorc(registry, ["extended_spell"])
    engine = party(registry, cfg, [hero])
    set_flag(engine, "extended_spell")
    spell = registry.get("spell", "hold_person")
    assert metamagic.shape(engine, "hero", spell).duration_s == spell.duration_s * 2
    points = hero.creature.resources["sorcery_points"].current
    metamagic.begin(engine, "hero", spell, "goblin_1")
    assert hero.creature.resources["sorcery_points"].current == points - 1
    guard = [e for e in hero.creature.active_effects if e.id == "extended_spell"][0]
    assert guard.params == {"target": "saving_throw", "ability": "con", "mode": "advantage"}
    assert guard.expires.kind == "concentration"


def test_extended_spell_caps_at_a_day(registry, cfg):
    hero = metamagic_sorc(registry, ["extended_spell"])
    engine = party(registry, cfg, [hero])
    set_flag(engine, "extended_spell")
    spell = registry.get("spell", "hold_person").model_copy(update={"duration_s": 86400})
    assert metamagic.shape(engine, "hero", spell).duration_s == metamagic.DAY_S


def test_heightened_spell_on_zone_hits_first_enemy_there(registry, cfg):
    hero = metamagic_sorc(registry, ["heightened_spell"])
    engine = party(registry, cfg, [hero])
    set_flag(engine, "heightened_spell")
    metamagic.begin(engine, "hero", registry.get("spell", "hold_person"), "hall")
    effects = creature(engine, "goblin_1").active_effects
    assert any(e.id == "heightened_spell" and e.params["mode"] == "disadvantage" for e in effects)


# --- mutmut К5: метамагия ---

@pytest.mark.parametrize(
    ("spell_id", "option_id", "expected"),
    [
        ("burning_hands", "careful_spell", True),
        ("hold_person", "careful_spell", False),
        ("fire_bolt", "careful_spell", False),
        ("fire_bolt", "distant_spell", True),
        ("shield", "distant_spell", False),
        ("hold_person", "extended_spell", True),
        ("fire_bolt", "extended_spell", False),
        ("fire_bolt", "seeking_spell", True),
        ("scorching_ray", "seeking_spell", True),
        ("hold_person", "seeking_spell", False),
        ("fire_bolt", "subtle_spell", True),
        ("charm_person", "twinned_spell", True),
        ("fire_bolt", "twinned_spell", False),
    ],
)
def test_metamagic_fits_table(registry, spell_id, option_id, expected):
    spell = registry.get("spell", spell_id)
    assert metamagic.fits(None, None, spell, option_id) is expected


def test_heightened_spell_only_first_of_listed_targets(registry, cfg):
    hero = metamagic_sorc(registry, ["heightened_spell"])
    engine = make_engine(
        registry, cfg, heroes=[hero],
        monsters=[
            mon("goblin_1", "goblin_warrior", "hall"), mon("goblin_2", "goblin_warrior", "hall"),
        ],
    )
    metamagic.heighten(engine, "hero", "goblin_1,goblin_2")
    assert [e.id for e in creature(engine, "goblin_1").active_effects] == ["heightened_spell"]
    assert creature(engine, "goblin_2").active_effects == []


def test_heightened_spell_effect_shape(registry, cfg):
    hero = metamagic_sorc(registry, ["heightened_spell"])
    engine = party(registry, cfg, [hero])
    metamagic.heighten(engine, "hero", "goblin_1")
    effect = creature(engine, "goblin_1").active_effects[0]
    assert effect.kind == "modifier"
    assert effect.source == "hero"
    assert effect.params == {"target": "saving_throw", "mode": "disadvantage", "consume": True}
    assert effect.expires.kind == "end_of_turn"
    assert effect.expires.owner == "hero"


# --- mutmut К5: бард ---

def test_bard_allies_only_capable_in_range_and_not_inspired(registry, cfg):
    from ai_dm.combat.actions import bard

    hero = bard_at(registry)
    near_ally = make_fighter(registry, "near")
    edge_ally = make_fighter(registry, "edge")
    far_ally = make_fighter(registry, "far")
    downed = make_fighter(registry, "downed")
    engine = make_engine(
        registry, cfg,
        heroes=[(hero, "z0"), (near_ally, "z1"), (edge_ally, "z2"), (far_ally, "z3"),
                (downed, "z1")],
        monsters=[mon("goblin_1", "goblin_warrior", "z1")], zones=make_line(4),
    )
    down_hero(engine, "downed")
    assert bard.allies(engine, "hero") == ["near", "edge"]
    assert bard.near(engine, "hero", "edge") is True
    assert bard.near(engine, "hero", "far") is False
    creature(engine, "near").active_effects.append(
        ActiveEffect(id=BARDIC, source="hero", kind="flag", params={"die": 6})
    )
    assert bard.allies(engine, "hero") == ["edge"]


def test_bard_inspired_only_by_bardic_effect(registry, cfg):
    from ai_dm.combat.actions import bard

    engine = party(registry, cfg, [bard_at(registry), fighter(registry)])
    assert bard.inspired(engine, "ally") is False
    creature(engine, "ally").active_effects.append(
        ActiveEffect(id="other", source="hero", kind="flag")
    )
    assert bard.inspired(engine, "ally") is False
    creature(engine, "ally").active_effects.append(
        ActiveEffect(id=BARDIC, source="hero", kind="flag", params={"die": 6})
    )
    assert bard.inspired(engine, "ally") is True


def test_bard_charges_zero_without_pool(registry, cfg):
    from ai_dm.combat.actions import bard

    hero = bard_at(registry)
    engine = party(registry, cfg, [hero])
    assert bard.charges(engine, "hero") == hero.creature.resources[BARDIC].current > 0
    del hero.creature.resources[BARDIC]
    assert bard.charges(engine, "hero") == 0


def test_bard_inspire_effect_log_and_cost(registry, cfg):
    hero = bard_at(registry)
    hero.creature.resources[BARDIC].current = 3
    engine = party(registry, cfg, [hero, fighter(registry)])
    engine.perform("hero", "bardic_inspiration:ally")
    assert hero.creature.resources[BARDIC].current == 2
    effect = [e for e in creature(engine, "ally").active_effects if e.id == BARDIC][0]
    assert effect.kind == "flag"
    assert effect.expires.kind == "seconds"
    assert effect.expires.value == engine.world.clock.now_s + 3600
    assert any(line.endswith("→ " + engine.name("ally") + " (к6)") for line in engine.state.log)


def test_bard_font_adds_one_charge_and_logs(registry, cfg):
    hero = bard_at(registry, 5)
    hero.creature.resources[BARDIC].current = 1
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "font_of_inspiration:1")
    assert hero.creature.resources[BARDIC].current == 2
    assert any(line.endswith("Источник вдохновения — ячейка 1 круга → заряд")
               for line in engine.state.log)


def test_cutting_words_spends_exactly_one_charge(registry, cfg):
    engine = goblin_turn_engine(registry, cfg, ScriptedRng(d20=[15], d6=[6]))
    pool = engine.heroes["hero"].creature.resources[BARDIC]
    pool.current = 3
    info = [i for i in attack.attacks_of(engine, "goblin_1") if i.kind == "melee"][0]
    attack.attack(engine, "goblin_1", "ally", info)
    assert pool.current == 2


# --- mutmut К5: чародей ---

def test_font_to_points_takes_one_slot_and_adds_circle(registry, cfg):
    hero = sorc(registry, 3)
    hero.creature.resources["sorcery_points"].current = 1
    hero.creature.resources["spell_slot:2"].current = 5
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "font_of_magic:points:2")
    assert hero.creature.resources["spell_slot:2"].current == 4
    assert hero.creature.resources["sorcery_points"].current == 3
    assert "Источник магии — ячейка 2 круга → 2 очк." in engine.state.log[-1]


def test_font_to_slot_spends_bonus_and_points_and_logs(registry, cfg):
    hero = sorc(registry, 3)
    hero.creature.resources["sorcery_points"].current = 3
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "font_of_magic:slot:2")
    assert engine.part("hero").turn.bonus is False
    assert hero.creature.resources["sorcery_points"].current == 0
    assert "Источник магии — 3 очк. → ячейка 2 круга" in engine.state.log[-1]


def test_font_to_slot_creates_missing_pool_beyond_max(registry, cfg):
    hero = sorc(registry, 3)
    del hero.creature.resources["spell_slot:1"]
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "font_of_magic:slot:1")
    pool = hero.creature.resources["spell_slot:1"]
    assert (pool.current, pool.max) == (1, 0)


def test_sorcery_points_zero_without_pool(registry, cfg):
    from ai_dm.combat.actions import sorcerer

    hero = sorc(registry, 3)
    engine = party(registry, cfg, [hero])
    assert sorcerer.points(engine, "hero") == hero.creature.resources["sorcery_points"].current
    del hero.creature.resources["sorcery_points"]
    assert sorcerer.points(engine, "hero") == 0


def test_innate_sorcery_effect_and_cost(registry, cfg):
    from ai_dm.combat.actions import sorcerer

    hero = sorc(registry)
    hero.creature.resources["innate_sorcery"].current = 3
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "innate_sorcery")
    assert engine.part("hero").turn.bonus is False
    assert hero.creature.resources["innate_sorcery"].current == 2
    effect = [e for e in hero.creature.active_effects if e.id == "innate_sorcery"][0]
    assert effect.kind == "flag"
    assert (effect.expires.kind, effect.expires.value) == ("rounds", sorcerer.INNATE_ROUNDS)
    assert any("Врождённое чародейство (Сл +1" in line for line in engine.state.log)


def test_innate_sorcery_active_blocks_second_use(registry, cfg):
    from ai_dm.combat.actions import sorcerer

    hero = sorc(registry)
    hero.creature.resources["innate_sorcery"].current = 2
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "innate_sorcery")
    assert sorcerer.innate_active(hero.creature) is True
    assert sorcerer.can_innate(engine, "hero") is False
    other = ActiveEffect(id="other", source="hero", kind="flag")
    hero.creature.active_effects[:] = [other]
    assert sorcerer.innate_active(hero.creature) is False
    assert sorcerer.can_innate(engine, "hero") is True


def test_metamagic_choose_logs_option_name(registry, cfg):
    hero = metamagic_sorc(registry, ["empowered_spell"])
    engine = party(registry, cfg, [hero])
    engine.perform("hero", "metamagic:empowered_spell")
    name = registry.get("feature", "empowered_spell").name
    assert any(line.endswith(f"Метамагия — {name}") for line in engine.state.log)
