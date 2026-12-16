# К6 П2 (docs/plan-k6.md, З1, решение 4): заклинания паладина 1–2 кругов и колдуна 0–3 кругов.
#   Заклинатель -- волшебник 1 ур. из combat_kit (Инт +3, СЛ 13, атака заклинанием +5, HP 8, КД 11);
#   гоблин (КД 15, Лов +2, HP 30 в engine_of; скимитар +4, 1d6+2).
#   Мистический заряд -- лучи (rays), число лучей по уровню героя (cantrip_beams); Сглаз -- метка
#   (как Метка охотника); Божественное благоволение -- +1d4 к урону оружием, только на себя;
#   Адское возмездие -- реакция на урон атакой (как Щит, читается само); кары и Призыв скакуна --
#   данные, в меню заклинаний не попадают (бой -- П3), всегда подготовлены у паладина.
from types import SimpleNamespace

import pytest
from combat_kit import ScriptedRng, creature, hp, move_to, option_ids
from test_cast_p3a import cast_ids, effects, engine_of, mage
from test_cast_p3a_effects import AT_WIZ, shield_engine

from ai_dm.combat.actions import cast, rebuke
from ai_dm.combat.controllers import ScriptedController
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import always_prepared, free_cast_pool
from ai_dm.rules.spellcasting import spell_kind
from ai_dm.state.creature import AppliedCondition

NEW_SPELLS = [
    "divine_favor", "divine_smite", "searing_smite", "shining_smite", "find_steed",
    "eldritch_blast", "hellish_rebuke", "hex",
]


# списки и виды

@pytest.mark.parametrize("spell_id", NEW_SPELLS)
def test_new_spells_are_srd_with_a_class(registry, spell_id):
    spell = registry.get("spell", spell_id)
    assert spell.source == "srd-5.2" and spell.description
    assert set(spell.classes) & {"paladin", "warlock"}

@pytest.mark.parametrize("class_id, expected", [
    ("paladin", {1: 13, 2: 11, 3: 6}),
    ("warlock", {0: 7, 1: 12, 2: 10, 3: 11}),
])
def test_class_lists_match_srd_by_circle(registry, class_id, expected):
    # open5e srd-2024, круги 0–3 (как К3 и К5)
    found = {}
    for spell in registry.all("spell"):
        if class_id in spell.classes and spell.level <= 3:
            found[spell.level] = found.get(spell.level, 0) + 1
    assert found == expected


@pytest.mark.parametrize("spell_id, kind", [
    ("divine_favor", "buff"), ("eldritch_blast", "rays"), ("hellish_rebuke", "save"),
    ("hex", "mark"), ("divine_smite", None), ("searing_smite", None), ("shining_smite", None),
    ("find_steed", None),
])
def test_new_spells_have_a_combat_kind(registry, spell_id, kind):
    assert spell_kind(registry.get("spell", spell_id)) == kind


@pytest.mark.parametrize("spell_id", [
    "protection_from_evil_and_good", "shield_of_faith", "aid", "zone_of_truth",
    "burning_hands", "command", "scorching_ray", "suggestion", "fireball", "stinking_cloud",
])
def test_oath_and_patron_spells_exist(registry, spell_id):
    assert registry.has("spell", spell_id)


# всегда подготовленные кара и скакун

def test_paladin_has_divine_smite_always_prepared_with_a_free_pool(registry):
    hero = build_hero("paladin", 2, registry)
    assert "divine_smite" in always_prepared(hero, registry)
    assert free_cast_pool(hero, registry, "divine_smite") == "paladins_smite"
    assert hero.creature.resources["paladins_smite"].max == 1


def test_paladin_gets_find_steed_at_level_5(registry):
    assert "find_steed" not in always_prepared(build_hero("paladin", 4, registry), registry)
    hero = build_hero("paladin", 5, registry)
    assert "find_steed" in always_prepared(hero, registry)
    assert free_cast_pool(hero, registry, "find_steed") == "faithful_steed"


@pytest.mark.parametrize(
    "spell_id", ["divine_smite", "searing_smite", "shining_smite", "find_steed"]
)
def test_smites_and_steed_are_not_in_the_spell_menu(registry, cfg, spell_id):
    engine = engine_of(registry, cfg, mage(registry, spell_id))
    assert cast_ids(engine, spell_id) == []
    assert registry.get("spell", spell_id) in cast.inert_spells(engine, "wiz")


def test_smite_data_scales_with_the_slot(registry):
    smite = registry.get("spell", "divine_smite")
    assert [e.dice for e in smite.effects] == ["2d8", "1d8"]
    assert smite.effects[1].vs == ["fiend", "undead"]
    assert smite.upcast.per_slot_level.dice == "1d8"


# авто-подъём колдуна (до П2 падал без заговоров колдуна)

@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
def test_warlock_auto_levels_to_5(registry, level):
    hero = build_hero("warlock", level, registry)
    assert hero.sheet.level == level
    for spell_id in hero.sheet.known_of():
        assert "warlock" in registry.get("spell", spell_id).classes


def test_warlock_level_4_learns_a_warlock_cantrip(registry):
    hero = build_hero("warlock", 4, registry)
    cantrips = [s for s in hero.sheet.known_of() if registry.get("spell", s).level == 0]
    assert cantrips


# Мистический заряд

def test_eldritch_blast_one_beam_at_level_1(registry, cfg):
    hero = mage(registry, cantrips=["eldritch_blast"])
    engine = engine_of(registry, cfg, hero, ScriptedRng(d20=[15, 15], d10=[7, 7]))
    engine.perform("wiz", "cast:eldritch_blast:0:goblin_1")
    assert hp(engine, "goblin_1") == 23


def test_eldritch_blast_two_beams_at_level_5(registry, cfg):
    hero = mage(registry, cantrips=["eldritch_blast"])
    hero.sheet.primary.level = 5
    engine = engine_of(registry, cfg, hero, ScriptedRng(d20=[15, 2], d10=[7, 7]))
    engine.perform("wiz", "cast:eldritch_blast:0:goblin_1")
    # первый луч попал (7), второй промахнулся
    assert hp(engine, "goblin_1") == 23
    engine = engine_of(registry, cfg, hero, ScriptedRng(d20=[15, 15], d10=[7, 4]))
    engine.perform("wiz", "cast:eldritch_blast:0:goblin_1")
    assert hp(engine, "goblin_1") == 19


# Сглаз

def test_hex_marks_the_target_with_necrotic_1d6(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "hex"))
    engine.perform("wiz", "cast:hex:1:goblin_1")
    [mark] = effects(engine, "goblin_1", "hex")
    assert mark.kind == "mark"
    assert mark.params == {"dice": "1d6", "damage_type": "necrotic"}
    assert creature(engine, "wiz").concentration.spell_id == "hex"


def test_hex_adds_damage_to_a_spell_attack(registry, cfg):
    hero = mage(registry, "hex", cantrips=["fire_bolt"])
    engine = engine_of(registry, cfg, hero, ScriptedRng(d20=[15], d10=[5], d6=[4]))
    engine.perform("wiz", "cast:hex:1:goblin_1")
    engine.perform("wiz", "cast:fire_bolt:0:goblin_1")
    assert hp(engine, "goblin_1") == 21


def test_hex_second_circle_is_offered_for_the_longer_duration(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "hex"))
    assert "cast:hex:2:goblin_1" in cast_ids(engine, "hex")


# Божественное благоволение

def test_divine_favor_targets_only_the_caster(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "divine_favor"))
    assert cast_ids(engine, "divine_favor") == ["cast:divine_favor:1:wiz"]


def test_divine_favor_adds_1d4_to_weapon_damage(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "divine_favor"))
    engine.perform("wiz", "cast:divine_favor:1:wiz")
    [buff] = effects(engine, "wiz", "divine_favor")
    assert buff.params == {"target": "weapon_damage", "dice": "1d4"}
    assert engine.part("wiz").turn.bonus is False


# Адское возмездие

def test_hellish_rebuke_burns_the_attacker_on_a_failed_save(registry, cfg):
    # скимитар 15+4 попал, 3+2 урона; возмездие 6+4 огнём, спасбросок Лов 2+2 < 13
    rng = ScriptedRng(d20=[15, 2], d6=[3], d10=[6, 4])
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke")
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "wiz") == 3
    assert hp(engine, "goblin_1") == 20
    assert engine.heroes["wiz"].creature.resources["spell_slot:1"].current == 3
    assert engine.part("wiz").turn.reaction is False


def test_hellish_rebuke_half_on_a_passed_save(registry, cfg):
    rng = ScriptedRng(d20=[15, 18], d6=[3], d10=[6, 4])
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke")
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 25


def test_hellish_rebuke_needs_the_reaction(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[3])
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke")
    engine.part("wiz").turn.reaction = False
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 30


def test_hellish_rebuke_not_read_when_the_hero_drops(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[6])
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke")
    engine.heroes["wiz"].creature.hp_current = 5
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 30


def test_hellish_rebuke_not_read_without_the_spell(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[3])
    engine = shield_engine(registry, cfg, rng)
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 30


def test_hellish_rebuke_is_not_in_the_turn_menu(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "hellish_rebuke"))
    assert not [i for i in option_ids(engine, "wiz") if "hellish_rebuke" in i]


# выжившие мутанты К6: Адское возмездие -- готовность, порог урона, лог

def rebuke_engine(registry, cfg, rng=None):
    return shield_engine(registry, cfg, rng or ScriptedRng(d20=[2], d10=[6, 4]), "hellish_rebuke")


def test_rebuke_ready_for_an_attacker_in_the_same_zone(registry, cfg):
    engine = rebuke_engine(registry, cfg)
    assert rebuke.ready(engine, "wiz", "goblin_1") is True


def test_rebuke_ready_at_exactly_60_feet(registry, cfg):
    # door -> hall -> balcony: две зоны, 60 фт -- ровно предел дальности
    engine = rebuke_engine(registry, cfg)
    move_to(engine, "goblin_1", "balcony")
    assert rebuke.ready(engine, "wiz", "goblin_1") is True


def test_rebuke_not_ready_for_an_incapacitated_hero(registry, cfg):
    engine = rebuke_engine(registry, cfg)
    condition = AppliedCondition(id="incapacitated", source="x")
    engine.heroes["wiz"].creature.conditions.append(condition)
    assert rebuke.ready(engine, "wiz", "goblin_1") is False


@pytest.mark.parametrize("status", ["dead", "fled"])
def test_rebuke_not_ready_against_a_gone_attacker(registry, cfg, status):
    engine = rebuke_engine(registry, cfg)
    engine.part("goblin_1").status = status
    assert rebuke.ready(engine, "wiz", "goblin_1") is False


def test_rebuke_ignores_a_hit_that_dealt_nothing(registry, cfg):
    engine = rebuke_engine(registry, cfg)
    assert rebuke.react(engine, "wiz", "goblin_1", SimpleNamespace(final=0)) == []
    assert engine.part("wiz").turn.reaction is True


def test_rebuke_answers_a_hit_that_dealt_one_point(registry, cfg):
    engine = rebuke_engine(registry, cfg)
    rebuke.react(engine, "wiz", "goblin_1", SimpleNamespace(final=1))
    assert engine.part("wiz").turn.reaction is False


def test_rebuke_question_names_the_attacker(registry, cfg):
    controllers = {"wiz": ScriptedController(["keep"])}
    engine = shield_engine(
        registry, cfg, ScriptedRng(d20=[15], d6=[3]), "hellish_rebuke", controllers=controllers
    )
    engine.perform("goblin_1", AT_WIZ)
    assert engine.controllers["wiz"].seen[0].attacker == "goblin_1"


def test_rebuke_logs_the_cast(registry, cfg):
    engine = shield_engine(
        registry, cfg, ScriptedRng(d20=[15, 2], d6=[3], d10=[6, 4]), "hellish_rebuke"
    )
    engine.perform("goblin_1", AT_WIZ)
    assert "  Лиэль: Адское возмездие (1 круг) — Воин-гоблин в зелёном пламени" in engine.state.log


def test_rebuke_logs_the_damage_roll_with_label_and_type(registry, cfg):
    engine = shield_engine(
        registry, cfg, ScriptedRng(d20=[15, 2], d6=[3], d10=[6, 4]), "hellish_rebuke"
    )
    engine.perform("goblin_1", AT_WIZ)
    assert "  Урон (Адское возмездие): 2d10 (6, 4) = 10 огненный" in engine.state.log


def test_rebuke_upcast_adds_a_die(registry, cfg):
    # ячеек 1 круга нет -- берётся 2 круг: 3d10 = 13, спасбросок провален
    rng = ScriptedRng(d20=[15, 2], d6=[3], d10=[6, 4, 3])
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke")
    engine.heroes["wiz"].creature.resources["spell_slot:1"].current = 0
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 17
