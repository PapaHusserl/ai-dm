# Шаг К8.7 (docs/plan-k8.md, «Тестовые сценарии» К8.7; решение 15): плут 6-10 в бою.
#   * Скрытая атака: плут 7 -- 4к6, плут 9 и 10 -- 5к6;
#   * Скрытное мастерство (Вор 9): вариант Хитрого удара id effect "stealth", id пункта
#     cunning_strike:stealth, подпись «Скрытная атака»; Вор 8 и не-Вор 9 его не видят; цена --
#     одна кость Скрытой атаки (5к6 -> 4к6);
#   * скрытый Вор 9 с выбранной Скрытной атакой и состоявшейся Скрытой атакой остаётся скрытым
#     после атаки; в конце хода скрытность остаётся, если в зоне есть место для Спрятаться
#     (zones.has_hiding_place: укрытие или затенение, решение 15), иначе снимается строкой лога
#     «больше не скрыт» (как reveal); без варианта, без Скрытой атаки -- атака снимает скрытность;
#   * Уклонение плута 7 в бою -- общий rules/evasion (тесты К8.5 на плуте).
# Плут: Лов 17 (+3), короткий меч; гоблин в зале, КД 15 -- к20 15 попадает.
import pytest
from combat_kit import ScriptedRng, creature, hp, make_zones, option_ids
from test_cast_p3a import GOBLIN as WIZARD_GOBLIN
from test_cast_p3a import engine_of, mage
from test_rogue import ATTACK, GOBLIN, duel, log_text, rogue_hero, strike_ids
from test_summons_aura import end_turn

from ai_dm.state.combat import ZoneFeature
from ai_dm.state.creature import AppliedCondition

HIT = 15
FAIL = 2
PASS = 19
STEALTH = "cunning_strike:stealth"
REVEALED = "больше не скрыт"


def thief(registry, level=9):
    return rogue_hero(registry, level)


def is_hidden(engine, ref="hero"):
    return any(
        c.id == "invisible" and c.source == "hidden" for c in creature(engine, ref).conditions
    )


# --- 5: кости Скрытой атаки ---

@pytest.mark.parametrize("level, dice", [(7, 4), (8, 4), (9, 5), (10, 5)])
def test_sneak_attack_dice_by_level(registry, cfg, level, dice):
    rng = ScriptedRng(d20=[HIT], d6=[2] + [3] * dice)
    engine = duel(registry, cfg, thief(registry, level), rng, ally=True)
    engine.perform("hero", ATTACK)
    assert f"Скрытая атака +{dice}d6" in log_text(engine)


def test_level_nine_sneak_attack_damage_is_five_dice(registry, cfg):
    rng = ScriptedRng(d20=[HIT], d6=[2, 1, 2, 3, 4, 5])
    engine = duel(registry, cfg, thief(registry, 9), rng, ally=True)
    engine.perform("hero", ATTACK)
    assert hp(engine, GOBLIN) == 40 - (2 + 3) - (1 + 2 + 3 + 4 + 5)


def test_level_seven_sneak_attack_damage_is_four_dice(registry, cfg):
    rng = ScriptedRng(d20=[HIT], d6=[2, 1, 2, 3, 4])
    engine = duel(registry, cfg, thief(registry, 7), rng, ally=True)
    engine.perform("hero", ATTACK)
    assert hp(engine, GOBLIN) == 40 - (2 + 3) - (1 + 2 + 3 + 4)


# --- 6: вариант «Скрытная атака» ---

def test_thief_nine_sees_the_stealth_strike(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    assert STEALTH in strike_ids(engine)


def test_thief_ten_sees_the_stealth_strike(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 10), ScriptedRng(), ally=True)
    assert STEALTH in strike_ids(engine)


def test_stealth_strike_label(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    option = [o for o in engine.available_actions("hero") if o.id == STEALTH][0]
    assert (option.label, option.kind) == ("Скрытная атака", "cunning_strike")


def test_stealth_strike_comes_with_the_old_variants(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    assert {"cunning_strike:trip", "cunning_strike:withdraw", STEALTH} <= set(strike_ids(engine))


def test_thief_eight_has_no_stealth_strike(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 8), ScriptedRng(), ally=True)
    assert STEALTH not in strike_ids(engine)


def test_non_thief_nine_has_no_stealth_strike(registry, cfg):
    hero = thief(registry, 9)
    hero.sheet.primary.subclass_id = None
    engine = duel(registry, cfg, hero, ScriptedRng(), ally=True)
    assert STEALTH not in strike_ids(engine)


def test_stealth_strike_choice_is_free(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    engine.perform("hero", STEALTH)
    state = engine.part("hero").turn
    assert (state.action, state.bonus) == (True, True)


def test_stealth_strike_choice_is_logged(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    engine.perform("hero", STEALTH)
    assert "Скрытная атака" in log_text(engine)


def test_stealth_strike_costs_one_sneak_die(registry, cfg):
    rng = ScriptedRng(d20=[HIT], d6=[2, 1, 2, 3, 4])
    engine = duel(registry, cfg, thief(registry, 9), rng, ally=True)
    engine.perform("hero", STEALTH)
    engine.perform("hero", ATTACK)
    assert "Скрытая атака +4d6" in log_text(engine)
    assert hp(engine, GOBLIN) == 40 - (2 + 3) - (1 + 2 + 3 + 4)


def test_stealth_strike_replaces_the_previous_choice(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 9), ScriptedRng(), ally=True)
    engine.perform("hero", "cunning_strike:trip")
    engine.perform("hero", STEALTH)
    flags = [e for e in creature(engine, "hero").active_effects if e.id == "cunning_strike"]
    assert [e.params["effect"] for e in flags] == ["stealth"]


# --- 7: скрытность после Скрытной атаки ---

def lair(registry, cfg, *features, level=9, rng=None, choose=True, ally=False):
    # скрытый плут в зале с указанными свойствами зоны; Скрытная атака выбрана (choose)
    zones = make_zones(hall=[ZoneFeature(kind=kind) for kind in features])
    rng = rng or ScriptedRng(d20=[HIT, HIT], d6=[2, 1, 2, 3, 4, 5])
    engine = duel(registry, cfg, thief(registry, level), rng, zones=zones, ally=ally)
    creature(engine, "hero").conditions.append(AppliedCondition(id="invisible", source="hidden"))
    if choose:
        engine.perform("hero", STEALTH)
    return engine


def test_stealth_strike_keeps_the_hero_hidden_after_the_attack(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters")
    engine.perform("hero", ATTACK)
    assert is_hidden(engine)


def test_stealth_strike_attack_is_not_revealed_in_the_log(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters")
    engine.perform("hero", ATTACK)
    assert REVEALED not in log_text(engine)


def test_stealth_strike_without_cover_still_keeps_hidden_during_the_turn(registry, cfg):
    engine = lair(registry, cfg)
    engine.perform("hero", ATTACK)
    assert is_hidden(engine)


def test_stealth_strike_still_deals_sneak_damage(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters")
    engine.perform("hero", ATTACK)
    assert hp(engine, GOBLIN) == 40 - (2 + 3) - (1 + 2 + 3 + 4)


def test_hidden_stays_at_turn_end_behind_three_quarter_cover(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters")
    engine.perform("hero", ATTACK)
    end_turn(engine, "hero")
    assert is_hidden(engine)


def test_hidden_stays_at_turn_end_in_an_obscured_zone(registry, cfg):
    engine = lair(registry, cfg, "obscured")
    engine.perform("hero", ATTACK)
    end_turn(engine, "hero")
    assert is_hidden(engine)


def test_hidden_stays_at_turn_end_behind_half_cover(registry, cfg):
    # решение 15: любое место, где можно Спрятаться (zones.has_hiding_place)
    engine = lair(registry, cfg, "cover_half")
    engine.perform("hero", ATTACK)
    end_turn(engine, "hero")
    assert is_hidden(engine)


def test_hidden_is_lost_at_turn_end_without_a_hiding_place(registry, cfg):
    engine = lair(registry, cfg)
    engine.perform("hero", ATTACK)
    end_turn(engine, "hero")
    assert not is_hidden(engine)


def test_loss_of_hiding_at_turn_end_is_logged(registry, cfg):
    engine = lair(registry, cfg)
    engine.perform("hero", ATTACK)
    assert REVEALED not in log_text(engine)
    end_turn(engine, "hero")
    assert REVEALED in log_text(engine)


def test_difficult_ground_alone_is_not_a_hiding_place(registry, cfg):
    engine = lair(registry, cfg, "difficult")
    engine.perform("hero", ATTACK)
    end_turn(engine, "hero")
    assert not is_hidden(engine)


def test_thief_ten_keeps_hidden_after_the_stealth_strike(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters", level=10)
    engine.perform("hero", ATTACK)
    assert is_hidden(engine)


# --- 8: без варианта / без Скрытой атаки / нескрытый -- как раньше ---

def test_hidden_thief_without_the_variant_is_revealed_by_the_attack(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters", choose=False)
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)


def test_other_variant_does_not_keep_the_hero_hidden(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters", choose=False)
    engine.perform("hero", "cunning_strike:withdraw")
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)


def test_miss_with_the_variant_reveals_the_hero(registry, cfg):
    # промах: Скрытой атаки нет, вариант не потрачен -- скрытность снимается, как раньше
    engine = lair(registry, cfg, "cover_three_quarters", rng=ScriptedRng(d20=[1, 1], d6=[2]))
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)


def test_miss_with_the_variant_keeps_the_variant_unspent(registry, cfg):
    engine = lair(registry, cfg, "cover_three_quarters", rng=ScriptedRng(d20=[1, 1], d6=[2]))
    engine.perform("hero", ATTACK)
    flags = [e for e in creature(engine, "hero").active_effects if e.id == "cunning_strike"]
    assert [e.params["effect"] for e in flags] == ["stealth"]


def test_attack_without_a_sneak_attack_reveals_the_hero(registry, cfg):
    # длинный меч не фехтовальный: Скрытой атаки нет
    zones = make_zones(hall=[ZoneFeature(kind="cover_three_quarters")])
    hero = rogue_hero(registry, 9, weapon="longsword")
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[HIT, HIT], d8=[4]), zones=zones)
    creature(engine, "hero").conditions.append(AppliedCondition(id="invisible", source="hidden"))
    engine.perform("hero", STEALTH)
    engine.perform("hero", f"attack:longsword:{GOBLIN}")
    assert not is_hidden(engine)


def test_not_hidden_thief_attacks_as_before(registry, cfg):
    # нескрытый Вор 9 с ударом из союзника: 4 кости (вариант потрачен), скрытым не становится
    rng = ScriptedRng(d20=[HIT], d6=[2, 1, 2, 3, 4])
    engine = duel(registry, cfg, thief(registry, 9), rng, ally=True)
    engine.perform("hero", STEALTH)
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)
    assert hp(engine, GOBLIN) == 40 - (2 + 3) - (1 + 2 + 3 + 4)


def test_hidden_non_thief_nine_is_revealed_by_the_attack(registry, cfg):
    hero = thief(registry, 9)
    hero.sheet.primary.subclass_id = None
    zones = make_zones(hall=[ZoneFeature(kind="cover_three_quarters")])
    rng = ScriptedRng(d20=[HIT, HIT], d6=[2, 1, 2, 3, 4, 5])
    engine = duel(registry, cfg, hero, rng, zones=zones)
    creature(engine, "hero").conditions.append(AppliedCondition(id="invisible", source="hidden"))
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)


def test_second_attack_in_the_same_turn_reveals_the_hero(registry, cfg):
    # вариант потрачен первой Скрытой атакой; вторая атака (без выбора) снимает скрытность
    rng = ScriptedRng(d20=[HIT, HIT, HIT, HIT], d6=[2, 1, 2, 3, 4, 3])
    engine = lair(registry, cfg, "cover_three_quarters", rng=rng)
    engine.perform("hero", ATTACK)
    engine.part("hero").turn.action = True
    engine.perform("hero", ATTACK)
    assert not is_hidden(engine)


# --- 4: Уклонение плута 7 в бою ---

def arena(registry, cfg, level, rng):
    # волшебник у двери, плут и гоблин в зале; порядок спасбросков: плут, гоблин
    rogue = rogue_hero(registry, level)
    rogue.creature.hp_max = rogue.creature.hp_current = 200
    return engine_of(
        registry, cfg, mage(registry, "fireball"), rng, monsters=WIZARD_GOBLIN,
        extra=[(rogue, "hall")],
    )


def fireball(registry, cfg, level, rogue_face):
    # 8d6 = 24, половина 12; гоблин проваливает спасбросок
    engine = arena(registry, cfg, level, ScriptedRng(d20=[rogue_face, FAIL], d6=[3] * 8))
    engine.perform("wiz", "cast:fireball:3:hall")
    return engine


def lost(engine):
    return 200 - hp(engine, "hero")


def test_rogue_seven_saved_fireball_takes_nothing(registry, cfg):
    assert lost(fireball(registry, cfg, 7, PASS)) == 0


def test_rogue_seven_failed_fireball_takes_half(registry, cfg):
    assert lost(fireball(registry, cfg, 7, FAIL)) == 12


def test_rogue_seven_evasion_is_logged(registry, cfg):
    assert "Уклонение" in log_text(fireball(registry, cfg, 7, PASS))


def test_rogue_six_saved_fireball_takes_half(registry, cfg):
    assert lost(fireball(registry, cfg, 6, PASS)) == 12


def test_rogue_six_failed_fireball_takes_full(registry, cfg):
    assert lost(fireball(registry, cfg, 6, FAIL)) == 24


def test_rogue_six_has_no_evasion_line(registry, cfg):
    assert "Уклонение" not in log_text(fireball(registry, cfg, 6, PASS))


# --- 9: опции боя плута без правок ---

def test_rogue_ten_keeps_the_old_options(registry, cfg):
    engine = duel(registry, cfg, thief(registry, 10), ScriptedRng(), ally=True)
    assert {"cunning_strike:trip", "cunning_strike:withdraw", "dash_bonus"} <= set(
        option_ids(engine, "hero")
    )
