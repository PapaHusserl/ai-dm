# Шаг К8.10 (docs/plan-k8.md, «Тестовые сценарии» К8.10, п. 3-5): Охотник 7, Тактика защиты в бою.
#   Герой "rng" -- Охотник 10 (build_hero), вариант Тактики --
#   sheet.feature_choices["defensive_tactics"].
#   * Escape the Horde: attack.attack(..., provoked=True) по герою с этим вариантом -- помеха
#     (строка лога «Ускользание от орды»); преимущество с помехой гасятся в обычный бросок; без
#     варианта, с Multiattack Defense, и обычная (не провоцированная) атака -- без помехи;
#   * Multiattack Defense: враг попал по герою -- его следующие атаки по этому герою до конца его
#     хода с помехой (строка лога «Защита от мультиатаки»); промах первой атаки, другой враг,
#     конец хода врага (engine.expire("end_of_turn", враг)) -- без помехи; метка не задевает
#     атаки этого врага по другим целям.
#   Бросок с помехой берёт две кости d20, без помехи -- одну: проверяется по ScriptedRng.left.
#   Гоблин +4 к попаданию: d20 15 (итог 19) попадает по КД героя, d20 2 -- промах.
#   Урон гоблина 1d6+2, при преимуществе ещё 1d4.
from combat_kit import (
    ScriptedRng,
    creature,
    hp,
    make_engine,
    make_fighter,
    mon,
)

from ai_dm.combat.actions import attack
from ai_dm.combat.opportunity import melee_attack_of
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.state.creature import AppliedCondition

KEY = "defensive_tactics"
ESCAPE = "escape_the_horde"
MULTI = "multiattack_defense"
HIT = 15
MISS = 2


def ranger_with(registry, option):
    hero = build_hero("ranger", 10, registry)
    hero.id = "rng"
    if option is None:
        hero.sheet.feature_choices.pop(KEY, None)
    else:
        hero.sheet.feature_choices[KEY] = [option]
    return hero


def fight(registry, cfg, option, d20, goblins=("goblin_1",), extra_heroes=()):
    rng = ScriptedRng(d20=list(d20), d6=[3] * 10, d4=[2] * 10)
    engine = make_engine(
        registry, cfg, heroes=[ranger_with(registry, option), *extra_heroes], rng=rng,
        monsters=[mon(ref, "goblin_warrior", "hall") for ref in goblins],
    )
    return engine, rng


def strike(engine, attacker="goblin_1", target="rng", provoked=False):
    info = melee_attack_of(engine, attacker)
    return attack.attack(engine, attacker, target, info, provoked=provoked)


def full_hp(engine):
    return creature(engine, "rng").hp_max


def log_text(engine):
    return "\n".join(engine.state.log)


# --- 3: Escape the Horde ---

def test_escape_the_horde_gives_disadvantage_to_a_provoked_attack(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [HIT, MISS])
    strike(engine, provoked=True)
    assert rng.left("d20") == 0
    assert hp(engine, "rng") == full_hp(engine)


def test_escape_the_horde_logs_the_feature_name(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [HIT, MISS])
    strike(engine, provoked=True)
    assert "Ускользание от орды" in log_text(engine)


def test_escape_the_horde_works_on_a_real_opportunity_attack(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [HIT, MISS])
    engine.perform("rng", "move:door")
    assert rng.left("d20") == 0
    assert hp(engine, "rng") == full_hp(engine)
    assert "Ускользание от орды" in log_text(engine)


def test_provoked_attack_without_the_option_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, None, [HIT, MISS])
    strike(engine, provoked=True)
    assert rng.left("d20") == 1
    assert hp(engine, "rng") < full_hp(engine)
    assert "Ускользание от орды" not in log_text(engine)


def test_provoked_attack_with_multiattack_defense_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, MISS])
    strike(engine, provoked=True)
    assert rng.left("d20") == 1
    assert hp(engine, "rng") < full_hp(engine)


def test_ordinary_attack_on_an_escape_the_horde_hero_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [HIT, MISS])
    strike(engine, provoked=False)
    assert rng.left("d20") == 1
    assert hp(engine, "rng") < full_hp(engine)
    assert "Ускользание от орды" not in log_text(engine)


def prone(engine):
    creature(engine, "rng").conditions.append(AppliedCondition(id="prone", source="test"))


def test_control_prone_hero_gives_advantage_to_a_melee_attack(registry, cfg):
    # контроль: без Тактики лежащий герой получает бросок с преимуществом (две кости, лучшая)
    engine, rng = fight(registry, cfg, None, [MISS, HIT])
    prone(engine)
    strike(engine, provoked=True)
    assert rng.left("d20") == 0
    assert hp(engine, "rng") < full_hp(engine)


def test_advantage_and_escape_the_horde_cancel_into_a_normal_roll(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [MISS, HIT])
    prone(engine)
    strike(engine, provoked=True)
    assert rng.left("d20") == 1
    assert hp(engine, "rng") == full_hp(engine)


# --- 4: Multiattack Defense ---

def test_second_attack_after_a_hit_has_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT, MISS])
    strike(engine)
    after_first = hp(engine, "rng")
    assert after_first < full_hp(engine)
    strike(engine)
    assert rng.left("d20") == 0
    assert hp(engine, "rng") == after_first


def test_multiattack_defense_logs_the_feature_name(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT, MISS])
    strike(engine)
    assert "Защита от мультиатаки" not in log_text(engine)
    strike(engine)
    assert "Защита от мультиатаки" in log_text(engine)


def test_third_attack_in_the_same_turn_still_has_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT, MISS, HIT, MISS])
    strike(engine)
    strike(engine)
    strike(engine)
    assert rng.left("d20") == 0


def test_first_attack_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, MISS])
    strike(engine)
    assert rng.left("d20") == 1


def test_a_miss_on_the_first_attack_leaves_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [MISS, HIT])
    strike(engine)
    strike(engine)
    assert rng.left("d20") == 0
    assert hp(engine, "rng") < full_hp(engine)


def test_another_enemy_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT], goblins=("goblin_1", "goblin_2"))
    strike(engine, "goblin_1")
    strike(engine, "goblin_2")
    assert rng.left("d20") == 0
    assert "Защита от мультиатаки" not in log_text(engine)


def test_the_mark_is_gone_when_the_enemy_turn_ends(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT])
    strike(engine)
    engine.expire("end_of_turn", "goblin_1")
    strike(engine)
    assert rng.left("d20") == 0


def test_the_mark_stays_when_another_creature_turn_ends(registry, cfg):
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT, MISS])
    strike(engine)
    engine.expire("end_of_turn", "rng")
    strike(engine)
    assert rng.left("d20") == 0


def test_without_the_option_the_second_attack_has_no_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, None, [HIT, HIT])
    strike(engine)
    strike(engine)
    assert rng.left("d20") == 0


def test_escape_the_horde_hero_gets_no_multiattack_disadvantage(registry, cfg):
    engine, rng = fight(registry, cfg, ESCAPE, [HIT, HIT])
    strike(engine)
    strike(engine)
    assert rng.left("d20") == 0


# --- 5: метка не задевает атаки по другим целям ---

def test_the_mark_does_not_touch_attacks_on_other_targets(registry, cfg):
    ally = make_fighter(registry)
    engine, rng = fight(registry, cfg, MULTI, [HIT, HIT], extra_heroes=[ally])
    strike(engine, "goblin_1", "rng")
    strike(engine, "goblin_1", ally.id)
    assert rng.left("d20") == 0
    assert "Защита от мультиатаки" not in log_text(engine)
