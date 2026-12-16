# К9.4б «Заклинания 4–5 круга, перенесённые из К9.1–К9.2» (docs/plan-k9.md): урон двух типов в
# области (Град, Огненный столп), отложенный урон (Едкая сфера), урон с повтором (Воображаемый
# убийца), стражи в зоне (Чёрные щупальца, Верный пёс, Страж веры, Призыв элементаля), доп. урон
# в эманации (Призыв малых элементалей), Заражение (три успеха или провала, снятие отравления).
from types import SimpleNamespace

import pytest
from combat_kit import (
    creature,
    hp,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    move_to,
    option_ids,
    set_hp,
)

from ai_dm.combat import sentries
from ai_dm.combat.actions import cast_lasting
from ai_dm.core.rng import Rng
from ai_dm.state.creature import ResourcePool

SPELLS = (
    "ice_storm", "flame_strike", "vitriolic_sphere", "phantasmal_killer", "black_tentacles",
    "conjure_minor_elementals", "faithful_hound", "guardian_of_faith", "conjure_elemental",
    "contagion", "lesser_restoration",
)
GOBLIN_HALL = [mon("goblin_1", "goblin_warrior", "hall")]
GOBLIN_BALCONY = [mon("goblin_1", "goblin_warrior", "balcony")]


def wizard(registry):
    hero = make_wizard(registry)
    hero.sheet.prepared_of().extend(SPELLS)
    for circle in (2, 4, 5, 6):
        hero.creature.resources[f"spell_slot:{circle}"] = ResourcePool(current=3, max=3)
    return hero


def fight(registry, cfg, monsters=GOBLIN_BALCONY, seed=3):
    heroes = [(wizard(registry), "hall"), (make_fighter(registry, "ally"), "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=monsters, rng=Rng(seed))
    for one in ("wiz", "ally", "goblin_1"):
        creature(engine, one).hp_max = 500
        set_hp(engine, one, 500)
    return engine


def force_saves(engine, outcomes):
    # спасброски по очереди: "success" / "failure"; последний повторяется
    queue = list(outcomes)

    def save(ref, ability, dc, cover=0, base_adv="normal"):
        outcome = queue.pop(0) if len(queue) > 1 else queue[0]
        engine.log(f"  {ref}: спасбросок {ability}: {outcome}")
        return SimpleNamespace(outcome=outcome)

    engine.save = save


def lost(engine, ref):
    return 500 - hp(engine, ref)


def kinds(engine, ref):
    return [e.kind for e in creature(engine, ref).active_effects]


def condition_ids(engine, ref):
    return [c.id for c in creature(engine, ref).conditions]


def test_menu_offers_all_ten(registry, cfg):
    ids = option_ids(fight(registry, cfg), "wiz")
    for one in (
        "cast:ice_storm:4:balcony", "cast:flame_strike:5:balcony",
        "cast:vitriolic_sphere:4:balcony",
        "cast:phantasmal_killer:4:goblin_1", "cast:black_tentacles:4:balcony",
        "cast:conjure_minor_elementals:4:", "cast:faithful_hound:4:balcony",
        "cast:guardian_of_faith:4:balcony", "cast:conjure_elemental:5:balcony:v:fire",
        "cast:conjure_elemental:5:balcony:v:thunder",
    ):
        assert one in ids, one


def test_contagion_is_touch_only(registry, cfg):
    assert not any(i.startswith("cast:contagion:") for i in option_ids(fight(registry, cfg), "wiz"))
    near = fight(registry, cfg, GOBLIN_HALL)
    assert "cast:contagion:5:goblin_1:v:wis" in option_ids(near, "wiz")


# Град и Огненный столп


def test_ice_storm_deals_two_types(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:ice_storm:4:balcony")
    assert 6 <= lost(engine, "goblin_1") <= 44
    log = "\n".join(engine.state.log)
    assert "дробящ" in log or "bludgeoning" in log


def test_ice_storm_upcast_adds_d10_only(registry, cfg):
    # 6-й круг: 4d10 + 4d6 — до 64; без ошибки разных граней
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:ice_storm:6:balcony")
    assert 8 <= lost(engine, "goblin_1") <= 64


def test_flame_strike_halves_both_on_success(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["success"])
    engine.perform("wiz", "cast:flame_strike:5:balcony")
    assert 4 <= lost(engine, "goblin_1") <= 30


def test_flame_strike_resistance_applies_per_type(registry, cfg, monkeypatch):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    monster = engine.monster("goblin_1")
    monkeypatch.setattr(monster, "damage_immunities", ["fire"])
    engine.perform("wiz", "cast:flame_strike:5:balcony")
    assert 5 <= lost(engine, "goblin_1") <= 30


# Едкая сфера


def test_vitriolic_sphere_burns_again_at_end_of_next_turn(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:vitriolic_sphere:4:balcony")
    first = lost(engine, "goblin_1")
    assert 10 <= first <= 40
    assert "delayed" in kinds(engine, "goblin_1")
    cast_lasting.end_turn(engine, "goblin_1")
    assert 5 <= lost(engine, "goblin_1") - first <= 20
    assert "delayed" not in kinds(engine, "goblin_1")


def test_vitriolic_sphere_success_has_no_delayed(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["success"])
    engine.perform("wiz", "cast:vitriolic_sphere:4:balcony")
    assert "delayed" not in kinds(engine, "goblin_1")


# Воображаемый убийца


def test_phantasmal_killer_fail_keeps_hurting(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure", "failure", "success"])
    engine.perform("wiz", "cast:phantasmal_killer:4:goblin_1")
    first = lost(engine, "goblin_1")
    assert 4 <= first <= 40
    targets = {e.params.get("target") for e in creature(engine, "goblin_1").active_effects}
    assert {"attack_roll", "ability_check"} <= targets
    cast_lasting.end_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") > first
    second = lost(engine, "goblin_1")
    cast_lasting.end_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") == second
    assert "held" not in kinds(engine, "goblin_1")
    assert creature(engine, "wiz").concentration is None


def test_phantasmal_killer_success_ends_the_spell(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["success"])
    engine.perform("wiz", "cast:phantasmal_killer:4:goblin_1")
    assert 2 <= lost(engine, "goblin_1") <= 20
    assert creature(engine, "wiz").concentration is None
    assert "held" not in kinds(engine, "goblin_1")


def test_old_repeat_saves_skip_lasting(registry, cfg):
    from ai_dm.combat.actions import cast_conditions

    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:phantasmal_killer:4:goblin_1")
    first = lost(engine, "goblin_1")
    force_saves(engine, ["success"])
    cast_conditions.repeat_saves(engine, "goblin_1")
    assert "held" in kinds(engine, "goblin_1")
    assert lost(engine, "goblin_1") == first


# Чёрные щупальца


def test_black_tentacles_grab_on_cast_and_escape(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:black_tentacles:4:balcony")
    assert 3 <= lost(engine, "goblin_1") <= 18
    assert "restrained" in condition_ids(engine, "goblin_1")
    assert "grip" in kinds(engine, "goblin_1")
    sentries.free(engine, creature(engine, "goblin_1").active_effects[-1], "goblin_1")
    assert "restrained" not in condition_ids(engine, "goblin_1")


def test_black_tentacles_once_per_turn_and_on_end_of_turn(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, ["success"])
    engine.perform("wiz", "cast:black_tentacles:4:balcony")
    assert lost(engine, "goblin_1") == 0
    force_saves(engine, ["failure"])
    sentries.end_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") == 0  # метка «уже в этот ход» с сотворения
    from ai_dm.combat import aura

    aura.clear_marks(engine)
    sentries.end_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") > 0
    assert condition_ids(engine, "goblin_1").count("restrained") == 1


def test_hero_in_tentacles_gets_escape_option(registry, cfg):
    engine = fight(registry, cfg, GOBLIN_HALL)
    force_saves(engine, ["failure"])
    engine.perform("wiz", "cast:black_tentacles:4:hall")
    assert "escape:black_tentacles" in option_ids(engine, "ally")
    engine.perform("ally", "escape:black_tentacles")
    log = "\n".join(engine.state.log)
    assert "вырывается" in log


# Призыв малых элементалей


def test_minor_elementals_add_damage_in_own_zone(registry, cfg):
    engine = fight(registry, cfg, GOBLIN_HALL)
    engine.perform("wiz", "cast:conjure_minor_elementals:4:")
    assert "elemental_strike" in kinds(engine, "wiz")
    from ai_dm.combat.actions.attack import elemental_damage

    dealt = SimpleNamespace(final=0)
    calls = []
    engine_damage = engine.damage

    def spy(ref, amount, damage_type):
        calls.append(damage_type)
        return engine_damage(ref, amount, damage_type)

    engine.damage = spy
    elemental_damage(engine, ("wiz", "goblin_1"), False, _result(dealt))
    assert calls == ["acid"]
    move_to(engine, "goblin_1", "balcony")
    calls.clear()
    elemental_damage(engine, ("wiz", "goblin_1"), False, _result(dealt))
    assert calls == []


def _result(_):
    from ai_dm.rules.damage import DamageResult

    return DamageResult(final=0, temp_absorbed=0, hp_lost=0, was_down=False, dropped=False,
                        overkill=0, raw=0, notes=[], damage_types=[])


def test_minor_elementals_skip_resisted_type(registry, cfg, monkeypatch):
    from ai_dm.combat.actions.attack import elemental_type

    engine = fight(registry, cfg, GOBLIN_HALL)
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_resistances", ["acid"])
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_immunities", ["cold"])
    assert elemental_type(engine, "goblin_1") == "fire"
    assert elemental_type(engine, "wiz") == "acid"


# Верный пёс


def test_faithful_hound_bites_at_start_of_caster_turn(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:faithful_hound:4:balcony")
    assert creature(engine, "wiz").concentration is None
    force_saves(engine, ["failure"])
    sentries.start_turn(engine, "wiz")
    assert 4 <= lost(engine, "goblin_1") <= 32


def test_faithful_hound_misses_on_success(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:faithful_hound:4:balcony")
    force_saves(engine, ["success"])
    sentries.start_turn(engine, "wiz")
    assert lost(engine, "goblin_1") == 0


# Страж веры


def test_guardian_hits_foe_starting_turn_and_vanishes_at_60(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:guardian_of_faith:4:balcony")
    force_saves(engine, ["failure"])
    sentries.start_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") == 20
    from ai_dm.combat import aura

    for _ in range(3):
        aura.clear_marks(engine)
        sentries.start_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") == 60
    assert "sentry" not in kinds(engine, "wiz")


def test_guardian_half_on_success_and_spares_allies(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:guardian_of_faith:4:balcony")
    force_saves(engine, ["success"])
    sentries.start_turn(engine, "goblin_1")
    assert lost(engine, "goblin_1") == 10
    move_to(engine, "ally", "balcony")
    sentries.start_turn(engine, "ally")
    assert lost(engine, "ally") == 0


def test_guardian_hits_foe_entering_zone(registry, cfg):
    engine = fight(registry, cfg, GOBLIN_HALL)
    engine.perform("wiz", "cast:guardian_of_faith:4:balcony")
    force_saves(engine, ["failure"])
    move_to(engine, "goblin_1", "balcony")
    sentries.on_enter(engine, "goblin_1")
    assert lost(engine, "goblin_1") == 20


# Призыв элементаля


def test_conjure_elemental_holds_one_and_repeats(registry, cfg):
    monsters = GOBLIN_BALCONY + [mon("goblin_2", "goblin_warrior", "balcony")]
    engine = fight(registry, cfg, monsters)
    creature(engine, "goblin_2").hp_max = 500
    set_hp(engine, "goblin_2", 500)
    engine.perform("wiz", "cast:conjure_elemental:5:balcony:v:fire")
    force_saves(engine, ["failure"])
    sentries.start_turn(engine, "goblin_1")
    first = lost(engine, "goblin_1")
    assert 8 <= first <= 64
    assert "restrained" in condition_ids(engine, "goblin_1")
    sentries.start_turn(engine, "goblin_2")
    assert lost(engine, "goblin_2") == 0  # дух уже держит одного
    from ai_dm.combat import aura

    aura.clear_marks(engine)
    sentries.start_turn(engine, "goblin_1")
    assert 4 <= lost(engine, "goblin_1") - first <= 32
    aura.clear_marks(engine)
    force_saves(engine, ["success"])
    sentries.start_turn(engine, "goblin_1")
    assert "restrained" not in condition_ids(engine, "goblin_1")


def test_conjure_elemental_ends_with_concentration(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:conjure_elemental:5:balcony:v:cold")
    force_saves(engine, ["failure"])
    sentries.start_turn(engine, "goblin_1")
    cast_lasting.end_spell(engine, "wiz", engine.registry.get("spell", "conjure_elemental"))
    assert "restrained" not in condition_ids(engine, "goblin_1")
    assert "sentry" not in kinds(engine, "wiz")


# Заражение


def contagion(registry, cfg, saves):
    engine = fight(registry, cfg, GOBLIN_HALL)
    force_saves(engine, saves)
    engine.perform("wiz", "cast:contagion:5:goblin_1:v:wis")
    return engine


def test_contagion_fail_poisons_and_hurts(registry, cfg):
    engine = contagion(registry, cfg, ["failure"])
    assert 11 <= lost(engine, "goblin_1") <= 88
    assert "poisoned" in condition_ids(engine, "goblin_1")
    mods = [e.params for e in creature(engine, "goblin_1").active_effects if e.kind == "modifier"]
    assert {"target": "saving_throw", "mode": "disadvantage", "ability": "wis"}.items() <= \
        mods[0].items()


def test_contagion_success_does_nothing(registry, cfg):
    engine = contagion(registry, cfg, ["success"])
    assert lost(engine, "goblin_1") == 0
    assert "poisoned" not in condition_ids(engine, "goblin_1")


@pytest.mark.parametrize(("saves", "poisoned"), [
    (["success"] * 3, False), (["failure"] * 3, True),
])
def test_contagion_three_saves_decide(registry, cfg, saves, poisoned):
    engine = contagion(registry, cfg, ["failure"])
    for outcome in saves:
        force_saves(engine, [outcome])
        cast_lasting.end_turn(engine, "goblin_1")
    assert ("poisoned" in condition_ids(engine, "goblin_1")) is poisoned
    assert "held" not in kinds(engine, "goblin_1")


def test_contagion_two_successes_keep_going(registry, cfg):
    engine = contagion(registry, cfg, ["failure"])
    force_saves(engine, ["success"])
    cast_lasting.end_turn(engine, "goblin_1")
    cast_lasting.end_turn(engine, "goblin_1")
    assert "held" in kinds(engine, "goblin_1")


@pytest.mark.parametrize(("outcome", "cured"), [("success", True), ("failure", False)])
def test_cure_of_contagion_needs_con_save(registry, cfg, outcome, cured):
    engine = fight(registry, cfg)
    force_saves(engine, ["failure"])
    move_to(engine, "goblin_1", "hall")
    engine.perform("wiz", "cast:contagion:5:goblin_1:v:con")
    force_saves(engine, [outcome])
    from ai_dm.combat.actions.cast_conditions import cast_cure

    cast_cure(engine, "wiz", engine.registry.get("spell", "lesser_restoration"), "goblin_1", 2)
    assert ("poisoned" not in condition_ids(engine, "goblin_1")) is cured
