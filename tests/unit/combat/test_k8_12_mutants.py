# К8.12: добивание выживших мутантов combat (hunter_tactics, brutal, monk_focus, evasion.in_combat).
# Ожидание -- текст строк лога и граничные случаи, которые прежние тесты не проверяли.
from types import SimpleNamespace

from combat_kit import ScriptedRng, creature, hp, make_engine, mon, part, set_hp
from test_barbarian_combat import barbarian_at
from test_k8_3_barbarian import (
    ATTACK,
    brutal_ids,
    hamstring_engine,
    log_text,
    of_kind,
    pushed_engine,
    reckless_engine,
)
from test_k8_5_monk import PASS, fireball
from test_k8_6_monk import defended
from test_k8_10_hunter import ESCAPE, HIT, MULTI, fight

from ai_dm.combat.actions import brutal, hunter_tactics

# --- Тактика защиты Охотника ---


def test_hindrance_names_escape_the_horde_exactly(registry, cfg):
    engine, _ = fight(registry, cfg, ESCAPE, [HIT])
    assert hunter_tactics.hindrance(engine, "goblin_1", "rng", True) == "Ускользание от орды"


def test_hindrance_names_multiattack_defense_exactly(registry, cfg):
    engine, _ = fight(registry, cfg, MULTI, [HIT])
    hunter_tactics.mark(engine, "goblin_1", "rng")
    assert hunter_tactics.hindrance(engine, "goblin_1", "rng", False) == "Защита от мультиатаки"


def test_hinder_keeps_disadvantage(registry):
    assert hunter_tactics.hinder("disadvantage", "", "note") == ("disadvantage", "note")


def test_hinder_turns_advantage_into_normal(registry):
    assert hunter_tactics.hinder("advantage", "", "note") == ("normal", "note")


def test_hinder_turns_normal_into_disadvantage(registry):
    assert hunter_tactics.hinder("normal", "", "note") == ("disadvantage", "note")


def test_hinder_joins_notes_with_comma(registry):
    assert hunter_tactics.hinder("normal", "a", "b") == ("disadvantage", "a, b")


def test_second_hit_does_not_add_a_second_mark(registry, cfg):
    engine, _ = fight(registry, cfg, MULTI, [HIT])
    hunter_tactics.mark(engine, "goblin_1", "rng")
    hunter_tactics.mark(engine, "goblin_1", "rng")
    marks = [e for e in creature(engine, "rng").active_effects if e.id == hunter_tactics.MARK]
    assert len(marks) == 1


def test_mark_is_a_flag_effect(registry, cfg):
    engine, _ = fight(registry, cfg, MULTI, [HIT])
    hunter_tactics.mark(engine, "goblin_1", "rng")
    (effect,) = [e for e in creature(engine, "rng").active_effects if e.id == hunter_tactics.MARK]
    assert effect.kind == "flag"


# --- Жестокий удар варвара ---

def test_brutal_choice_is_logged(registry, cfg):
    engine = reckless_engine(registry, cfg)
    engine.perform("hero", "brutal_strike:forceful")
    assert "Жестокий удар — толчок — следующая атака Силой" in log_text(engine)


def test_brutal_extra_damage_is_logged(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    assert "Жестокий удар: +4" in log_text(engine)


def test_brutal_extra_damage_on_a_crit_is_two_d10(registry, cfg):
    rng = ScriptedRng(d20=[20], d12=[5, 5], d10=[4, 3])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    assert "Жестокий удар: +7" in log_text(engine)
    assert rng.left("d10") == 0


def test_hamstring_is_logged(registry, cfg):
    assert "подсечка, скорость −15 фт" in log_text(hamstring_engine(registry, cfg))


def test_no_brutal_options_after_the_strike_was_used(registry, cfg):
    engine = hamstring_engine(registry, cfg)
    assert brutal_ids(engine) == []
    assert brutal.can_choose(engine, "hero") is False


def test_brutal_not_ready_for_an_attack_not_by_strength(registry, cfg):
    engine = reckless_engine(registry, cfg)
    engine.perform("hero", "brutal_strike:forceful")
    assert brutal.ready(engine, "hero", SimpleNamespace(strength=True)) is True
    assert brutal.ready(engine, "hero", SimpleNamespace(strength=False)) is False


def forceful_hit(registry, cfg, goblin_hp):
    # удар 5 + 3 + 4 = 12 урона толчком по гоблину с goblin_hp HP
    engine = make_engine(
        registry, cfg, heroes=[barbarian_at(registry, level=9, subclass="berserker")],
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
        rng=ScriptedRng(d20=[15], d12=[5], d10=[4]),
    )
    creature(engine, "goblin_1").hp_max = 40
    set_hp(engine, "goblin_1", goblin_hp)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    return engine


def test_forceful_strike_that_kills_does_not_push(registry, cfg):
    engine = forceful_hit(registry, cfg, 12)
    assert hp(engine, "goblin_1") == 0
    assert part(engine, "goblin_1").zone_id == "hall"
    assert of_kind(engine, "brutal_follow") == []


def test_forceful_strike_leaving_one_hp_still_pushes(registry, cfg):
    engine = forceful_hit(registry, cfg, 13)
    assert hp(engine, "goblin_1") == 1
    assert part(engine, "goblin_1").zone_id != "hall"


def test_follow_is_logged_with_the_zone_name(registry, cfg):
    engine = pushed_engine(registry, cfg)
    (follow,) = of_kind(engine, "brutal_follow")
    engine.perform("hero", follow.id)
    zone_id = part(engine, "goblin_1").zone_id
    name = [z.name for z in engine.state.zones if z.id == zone_id][0]
    assert f"подходит к цели — {name}" in log_text(engine)


# --- Обострённый фокус, Уклонение в бою ---

def test_heightened_focus_temp_hp_are_logged(registry, cfg):
    engine = defended(registry, cfg, 10)
    assert "Обострённый фокус: временные HP 7" in log_text(engine)


def test_evasion_log_names_the_hero_with_both_amounts(registry, cfg):
    engine = fireball(registry, cfg, 7, PASS)
    ref = [r for r in engine.heroes if r != "wiz"][0]
    assert f"{engine.name(ref)}: Уклонение: 24 → 0" in log_text(engine)
