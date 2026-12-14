# Шаг К8.5 (docs/plan-k8.md, «Тестовые сценарии» К8.5; решение 13): монах 6-10 в бою.
#   * Мощные удары (6): безоружный удар монаха наносит силовой урон; против сопротивления или
#     иммунитета к силовому (при отсутствии такового к дробящему) -- дробящий; строка лога
#     «Мощные удары» (текст -- допущение доебы); монах 5 бьёт дробящим;
#   * Уклонение (7): спасбросок Лов на половину -- успех 0, провал половина; в логе «Уклонение»;
#     места: damage_on_save (заклинание), aura.hit_by_aura, вспышка (cast_burst), дыхание;
#     не действует при недееспособности, при спасброске не Лов, у монаха 6; монстры без изменений;
#     заклинание без половины (mode none): успех 0 и без Уклонения, провал половина с Уклонением;
#   * Самовосстановление (10): в конце своего хода снимается одно из состояний charmed /
#     frightened / poisoned (строка «Самовосстановление»); за ход одно; монах 9 -- нет.
# Монах: человек, Лов 17 (+3); спасбросок Лов провален гранью 2 (с бонусом 8 < СЛ 13) и пройден
# гранью 19. Вне боя (ловушки) и rules/evasion.scale -- tests/unit/rules/test_k8_5_monk_rules.py.
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    custom_registry,
    hp,
    make_engine,
    mon,
    set_hp,
)
from test_cast_p3a import GOBLIN, engine_of, mage
from test_k3b_p3_states_breath_dispel import breath_engine, exhale
from test_monk_combat import monk_at
from test_summons_aura import GUARDIANS, end_turn, priest
from test_summons_aura import engine_of as aura_engine_of

from ai_dm.combat import aura
from ai_dm.combat.actions.cast_support import damage_on_save
from ai_dm.state.creature import ActiveEffect, AppliedCondition

FAIL = 2
PASS = 19


def log_text(engine):
    return "\n".join(engine.state.log)


def lost(engine, ref="hero"):
    return 200 - hp(engine, ref)


def conditions(engine, ref="hero"):
    return [c.id for c in creature(engine, ref).conditions]


# --- 1: Мощные удары ---

def strike(registry, cfg, level, resistances=(), immunities=()):
    # бонусный безоружный удар: попадание (d20 15), кость d8 = 5, Лов +3 -> 8 урона до защит
    reg = custom_registry(
        registry,
        odd_goblin={"damage_resistances": list(resistances), "damage_immunities": list(immunities)},
    )
    engine = make_engine(
        reg, cfg, heroes=[monk_at(registry, level)], rng=ScriptedRng(d20=[15], d8=[5]),
        monsters=[mon("goblin_1", "odd_goblin", "hall")],
    )
    set_hp(engine, "goblin_1", 40)
    engine.perform("hero", "martial_strike:goblin_1")
    return engine


def dealt(engine):
    return 40 - hp(engine, "goblin_1")


def test_monk_six_unarmed_strike_is_force(registry, cfg):
    # дробящий режется вдвое, а удар прошёл целиком -- значит, урон силовой
    assert dealt(strike(registry, cfg, 6, resistances=["bludgeoning"])) == 8


def test_monk_five_unarmed_strike_is_bludgeoning(registry, cfg):
    assert dealt(strike(registry, cfg, 5, resistances=["bludgeoning"])) == 4


def test_monk_six_switches_to_bludgeoning_against_force_resistance(registry, cfg):
    assert dealt(strike(registry, cfg, 6, resistances=["force"])) == 8


def test_monk_six_switches_to_bludgeoning_against_force_immunity(registry, cfg):
    assert dealt(strike(registry, cfg, 6, immunities=["force"])) == 8


def test_monk_five_is_not_saved_by_force_immunity_rules(registry, cfg):
    assert dealt(strike(registry, cfg, 5, resistances=["force"])) == 8


def test_monk_six_force_immunity_beats_bludgeoning_resistance(registry, cfg):
    # силовой режется сильнее (иммунитет), дробящий -- сопротивление: дробящий, вдвое
    engine = strike(registry, cfg, 6, resistances=["bludgeoning"], immunities=["force"])
    assert dealt(engine) == 4


def test_monk_six_force_resistance_with_bludgeoning_immunity_stays_force(registry, cfg):
    engine = strike(registry, cfg, 6, resistances=["force"], immunities=["bludgeoning"])
    assert dealt(engine) == 4


def test_switch_to_bludgeoning_is_logged(registry, cfg):
    assert "Мощные удары" in log_text(strike(registry, cfg, 6, resistances=["force"]))


def test_monk_five_has_no_empowered_strikes_line(registry, cfg):
    assert "Мощные удары" not in log_text(strike(registry, cfg, 5, resistances=["force"]))


# --- 2-4: Уклонение в бою ---

def arena(registry, cfg, level, rng=None, spells=("fireball",), conds=()):
    # волшебник у двери, монах и гоблин в зале; порядок спасбросков: монах, гоблин
    monk = monk_at(registry, level)
    monk.creature.hp_max = monk.creature.hp_current = 200
    monk.creature.conditions.extend(AppliedCondition(id=c, source="test") for c in conds)
    return engine_of(
        registry, cfg, mage(registry, *spells), rng or ScriptedRng(), monsters=GOBLIN,
        extra=[(monk, "hall")],
    )


def fireball(registry, cfg, level, monk_face, conds=()):
    # 8d6 = 24, половина 12; гоблин проваливает спасбросок
    rng = ScriptedRng(d20=[monk_face, FAIL], d6=[3] * 8)
    engine = arena(registry, cfg, level, rng, conds=conds)
    engine.perform("wiz", "cast:fireball:3:hall")
    return engine


def test_spell_saved_monk_seven_takes_nothing(registry, cfg):
    assert lost(fireball(registry, cfg, 7, PASS)) == 0


def test_spell_failed_monk_seven_takes_half(registry, cfg):
    assert lost(fireball(registry, cfg, 7, FAIL)) == 12


def test_spell_evasion_is_logged(registry, cfg):
    assert "Уклонение" in log_text(fireball(registry, cfg, 7, PASS))


def test_spell_saved_monk_six_takes_half(registry, cfg):
    assert lost(fireball(registry, cfg, 6, PASS)) == 12


def test_spell_failed_monk_six_takes_full(registry, cfg):
    assert lost(fireball(registry, cfg, 6, FAIL)) == 24


def test_spell_monk_six_has_no_evasion_line(registry, cfg):
    assert "Уклонение" not in log_text(fireball(registry, cfg, 6, PASS))


def test_spell_goblin_saved_still_takes_half(registry, cfg):
    rng = ScriptedRng(d20=[FAIL, PASS], d6=[3] * 8)
    engine = arena(registry, cfg, 7, rng)
    engine.perform("wiz", "cast:fireball:3:hall")
    assert hp(engine, "goblin_1") == 30 - 12


def test_spell_goblin_failed_still_takes_full(registry, cfg):
    assert hp(fireball(registry, cfg, 7, PASS), "goblin_1") == 30 - 24


def test_spell_incapacitated_monk_seven_saved_takes_half(registry, cfg):
    assert lost(fireball(registry, cfg, 7, PASS, conds=["incapacitated"])) == 12


def test_spell_paralyzed_monk_seven_takes_full(registry, cfg):
    # паралич: спасбросок Лов провален сам, Уклонения нет
    assert lost(fireball(registry, cfg, 7, PASS, conds=["paralyzed"])) == 24


def test_spell_incapacitated_monk_has_no_evasion_line(registry, cfg):
    engine = fireball(registry, cfg, 7, PASS, conds=["incapacitated"])
    assert "Уклонение" not in log_text(engine)


# --- 5: заклинание без половины при успехе (mode none) ---

def flame(registry, cfg, level, saved):
    # Священное пламя: Лов, при успехе урона нет; 20 урона до Уклонения
    engine = arena(registry, cfg, level, spells=())
    spell = registry.get("spell", "sacred_flame")
    damage_on_save(engine, ("wiz", "hero"), spell, 20, saved)
    return engine


def test_mode_none_saved_monk_seven_takes_nothing(registry, cfg):
    assert lost(flame(registry, cfg, 7, True)) == 0


def test_mode_none_failed_monk_seven_takes_half(registry, cfg):
    assert lost(flame(registry, cfg, 7, False)) == 10


def test_mode_none_failed_monk_six_takes_full(registry, cfg):
    assert lost(flame(registry, cfg, 6, False)) == 20


def test_mode_none_saved_monk_six_takes_nothing(registry, cfg):
    assert lost(flame(registry, cfg, 6, True)) == 0


def test_mode_none_failed_goblin_takes_full(registry, cfg):
    engine = arena(registry, cfg, 7, spells=())
    damage_on_save(engine, ("wiz", "goblin_1"), registry.get("spell", "sacred_flame"), 20, False)
    assert hp(engine, "goblin_1") == 10


def test_half_mode_direct_saved_monk_seven_takes_nothing(registry, cfg):
    engine = arena(registry, cfg, 7)
    damage_on_save(engine, ("wiz", "hero"), registry.get("spell", "fireball"), 20, True)
    assert lost(engine) == 0


def test_half_mode_direct_failed_monk_seven_takes_half(registry, cfg):
    engine = arena(registry, cfg, 7)
    damage_on_save(engine, ("wiz", "hero"), registry.get("spell", "fireball"), 20, False)
    assert lost(engine) == 10


# --- 4: аура ---

def aura_hit(registry, cfg, level, ability, face, mode=None):
    # аура жреца (как у Духовных стражей, 3d8 = 4+5+6 = 15) по монаху; ability -- на что спасбросок
    monk = monk_at(registry, level)
    monk.creature.hp_max = monk.creature.hp_current = 200
    engine = aura_engine_of(
        registry, cfg, priest(registry, GUARDIANS), rng=ScriptedRng(d20=[face], d8=[4, 5, 6]),
        extra=[(monk, "hall")],
    )
    params = {"spell": GUARDIANS, "dice": "3d8", "ability": ability, "damage_type": "radiant"}
    if mode is not None:
        params["mode"] = mode
    effect = ActiveEffect(id="aura_probe", source="cler", kind="aura", params=params)
    aura.hit_by_aura(engine, ("cler", "hero"), effect)
    return engine


def test_aura_saved_dex_monk_seven_takes_nothing(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "dex", PASS)) == 0


def test_aura_failed_dex_monk_seven_takes_half(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "dex", FAIL)) == 7


def test_aura_evasion_is_logged(registry, cfg):
    assert "Уклонение" in log_text(aura_hit(registry, cfg, 7, "dex", PASS))


def test_aura_saved_dex_monk_six_takes_half(registry, cfg):
    assert lost(aura_hit(registry, cfg, 6, "dex", PASS)) == 7


def test_aura_failed_dex_monk_six_takes_full(registry, cfg):
    assert lost(aura_hit(registry, cfg, 6, "dex", FAIL)) == 15


def test_aura_wisdom_save_has_no_evasion_saved(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "wis", PASS)) == 7


def test_aura_wisdom_save_has_no_evasion_failed(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "wis", FAIL)) == 15


def test_aura_mode_none_saved_monk_seven_takes_nothing(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "dex", PASS, mode="none")) == 0


def test_aura_mode_none_failed_monk_seven_takes_half(registry, cfg):
    assert lost(aura_hit(registry, cfg, 7, "dex", FAIL, mode="none")) == 7


def test_aura_mode_none_failed_monk_six_takes_full(registry, cfg):
    assert lost(aura_hit(registry, cfg, 6, "dex", FAIL, mode="none")) == 15


def test_aura_hits_a_goblin_with_the_old_rules(registry, cfg):
    engine = aura_engine_of(
        registry, cfg, priest(registry, GUARDIANS), rng=ScriptedRng(d20=[PASS], d8=[4, 5, 6]),
    )
    effect = ActiveEffect(
        id="aura_probe", source="cler", kind="aura",
        params={"spell": GUARDIANS, "dice": "3d8", "ability": "dex", "damage_type": "radiant"},
    )
    aura.hit_by_aura(engine, ("cler", "goblin_1"), effect)
    assert hp(engine, "goblin_1") == 30 - 7


# --- 4: вспышка (Ледяной нож) ---

def knife(registry, cfg, level, monk_face):
    # попадание 1d10 = 5, вспышка 2d6 = 6 (половина 3); гоблин проваливает спасбросок
    rng = ScriptedRng(d20=[12, monk_face, FAIL], d10=[5], d6=[3, 3])
    engine = arena(registry, cfg, level, rng, spells=("ice_knife",))
    engine.perform("wiz", "cast:ice_knife:1:goblin_1")
    return engine


def test_burst_saved_monk_seven_takes_nothing(registry, cfg):
    assert lost(knife(registry, cfg, 7, PASS)) == 0


def test_burst_failed_monk_seven_takes_half(registry, cfg):
    assert lost(knife(registry, cfg, 7, FAIL)) == 3


def test_burst_evasion_is_logged(registry, cfg):
    assert "Уклонение" in log_text(knife(registry, cfg, 7, PASS))


def test_burst_saved_monk_six_takes_half(registry, cfg):
    assert lost(knife(registry, cfg, 6, PASS)) == 3


def test_burst_failed_monk_six_takes_full(registry, cfg):
    assert lost(knife(registry, cfg, 6, FAIL)) == 6


def test_burst_goblin_failed_takes_the_hit_and_the_full_burst(registry, cfg):
    assert hp(knife(registry, cfg, 7, PASS), "goblin_1") == 30 - 5 - 6


# --- 4: дыхание ---

def exhaled(registry, cfg, level, monk_face):
    # 3d6 = 2+3+4 = 9 (половина 4); гоблин проваливает спасбросок
    monk = monk_at(registry, level)
    monk.creature.hp_max = monk.creature.hp_current = 200
    rng = ScriptedRng(d20=[monk_face, FAIL], d6=[2, 3, 4])
    engine = breath_engine(registry, cfg, rng, monsters=GOBLIN, extra=[(monk, "hall")])
    exhale(engine)
    return engine


def test_breath_saved_monk_seven_takes_nothing(registry, cfg):
    assert lost(exhaled(registry, cfg, 7, PASS)) == 0


def test_breath_failed_monk_seven_takes_half(registry, cfg):
    assert lost(exhaled(registry, cfg, 7, FAIL)) == 4


def test_breath_evasion_is_logged(registry, cfg):
    assert "Уклонение" in log_text(exhaled(registry, cfg, 7, PASS))


def test_breath_saved_monk_six_takes_half(registry, cfg):
    assert lost(exhaled(registry, cfg, 6, PASS)) == 4


def test_breath_failed_monk_six_takes_full(registry, cfg):
    assert lost(exhaled(registry, cfg, 6, FAIL)) == 9


def test_breath_failed_goblin_takes_full(registry, cfg):
    assert hp(exhaled(registry, cfg, 7, PASS), "goblin_1") == 30 - 9


# --- 7: Самовосстановление ---

def restored(registry, cfg, level, *states, turns=1, ref="hero"):
    # монах с состояниями; ходов героя в конце хода -- turns
    monk = monk_at(registry, level)
    for state in states:
        monk.creature.conditions.append(AppliedCondition(id=state, source="goblin_1"))
    engine = make_engine(
        registry, cfg, heroes=[monk], monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    for _ in range(turns):
        end_turn(engine, ref)
    return engine


@pytest.mark.parametrize("state", ["charmed", "frightened", "poisoned"])
def test_self_restoration_removes_the_state_at_turn_end(registry, cfg, state):
    assert state not in conditions(restored(registry, cfg, 10, state))


@pytest.mark.parametrize("state", ["charmed", "frightened", "poisoned"])
def test_self_restoration_is_logged(registry, cfg, state):
    assert "Самовосстановление" in log_text(restored(registry, cfg, 10, state))


def test_self_restoration_removes_only_one_of_two_per_turn(registry, cfg):
    left = conditions(restored(registry, cfg, 10, "frightened", "poisoned"))
    assert len([c for c in left if c in ("frightened", "poisoned")]) == 1


def test_self_restoration_removes_the_second_on_the_next_turn(registry, cfg):
    engine = restored(registry, cfg, 10, "frightened", "poisoned", turns=2)
    assert conditions(engine) == []


@pytest.mark.parametrize("state", ["charmed", "frightened", "poisoned"])
def test_monk_nine_keeps_the_state(registry, cfg, state):
    assert state in conditions(restored(registry, cfg, 9, state))


def test_monk_nine_has_no_self_restoration_line(registry, cfg):
    assert "Самовосстановление" not in log_text(restored(registry, cfg, 9, "poisoned"))


def test_self_restoration_ignores_other_states(registry, cfg):
    assert "blinded" in conditions(restored(registry, cfg, 10, "blinded"))


def test_self_restoration_does_not_fire_at_the_turn_end_of_another(registry, cfg):
    engine = restored(registry, cfg, 10, "poisoned", turns=0)
    end_turn(engine, "goblin_1")
    assert "poisoned" in conditions(engine)
