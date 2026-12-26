# Шаг К10.7 (docs/plan-k10.md, «Правки по ходу»): перезарядка и дыхания монстров.
#   Модель: MonsterAction.recharge (5 или 6) и MonsterAction.area (AreaAction: target cone|one,
#     size_ft, range_ft, save, dc, dice + damage_type парой, condition, duration source_turn|None,
#     web); recharge без area -- ошибка; dice без damage_type -- ошибка.
#   Participant.spent: list[str] = [] -- id разряженных действий (имя в нижнем регистре, "_").
#   Начало хода монстра (start_turn): к6 на каждое разряженное, >= recharge -- заряжено.
#   Опция area:<действие>:<зона|цель> (kind "area"); конус -- одна зона на пункт; один бросок урона,
#     спасбросок каждого в зоне (кроме самого монстра, союзники задеты), успех -- половина,
#     Уклонение как в breathe; опции нет, пока действие разряжено.
#   Тактика: заряженный конус раньше мультиатаки, если (враги - союзники) в зоне > 0.
#   Дыхание слепоты: blinded до конца следующего хода источника, без урона. Паутина: restrained без
#   срока, опция escape (Сила, Атлетика, СЛ паутины).
# Герой-воин: Лов спасброска без мастерства; грани FAIL 2 / PASS 20 против СЛ 15; у героя 200 HP.
import pytest
from combat_kit import (
    ScriptedRng,
    bite,
    creature,
    custom_registry,
    hp,
    make_engine,
    make_fighter,
    mon,
    option_ids,
    part,
    set_hp,
    turn,
)
from pydantic import ValidationError
from test_rogue import rogue_hero

from ai_dm.combat.controllers import EngineTactics
from ai_dm.content.models.monsters import MonsterAction
from ai_dm.rules.derived import skill_bonus
from ai_dm.state.creature import ActiveEffect, AppliedCondition

FAIL = 2
PASS = 20
CONE = {"target": "cone", "size_ft": 15, "save": "dex", "dc": 15}
FIRE = {**CONE, "dice": "5d6", "damage_type": "fire"}
BREATH = {"name": "Breath", "recharge": 5, "area": FIRE}
BLIND = {
    "name": "Blinding Breath", "recharge": 6,
    "area": {**CONE, "dc": 10, "condition": "blinded", "duration": "source_turn"},
}
WEB = {
    "name": "Web", "recharge": 5,
    "area": {
        "target": "one", "range_ft": 60, "save": "dex", "dc": 13, "condition": "restrained",
        "web": True,
    },
}
MULTI = [{"action": "Bite", "count": 2}]


def arena(
    registry, cfg, rng, action=BREATH, extra=(), heroes=None, boss_zone="hall", more=(),
    tank=None,
):
    # босс (200 HP) в зале с действием-областью, мультиатакой и укусом; герой по умолчанию в зале;
    # more -- ещё действия босса; tank -- поля монстра "tank" (союзники и враги босса, 200 HP)
    boss = {"actions": [bite(), action, *more], "multiattack": MULTI, "hp": 200}
    reg = custom_registry(registry, boss=boss, tank={"hp": 200, **(tank or {})})
    engine = make_engine(
        reg, cfg, heroes=heroes or [make_fighter(registry)], rng=rng,
        monsters=[mon("boss", "boss", boss_zone), *extra],
    )
    for ref in engine.heroes:
        creature(engine, ref).hp_max = creature(engine, ref).hp_current = 200
    return engine


def sidekick(zone="hall", side="heroes", ref="sidekick"):
    group = "allies" if side == "heroes" else "goblins"
    return mon(ref, "tank", zone, side=side, group=group)


def spent(engine, ref="boss"):
    return part(engine, ref).spent


def breathe(engine, zone="hall", name="breath"):
    return engine.perform("boss", f"area:{name}:{zone}")


# --- модель ---

def test_recharge_without_area_is_invalid():
    with pytest.raises(ValidationError) as caught:
        MonsterAction.model_validate({"name": "Bite", "recharge": 5})
    assert "extra_forbidden" not in {e["type"] for e in caught.value.errors()}


@pytest.mark.parametrize("recharge", [5, 6])
def test_recharge_with_area_is_valid(recharge):
    action = MonsterAction.model_validate({**BREATH, "recharge": recharge})
    assert (action.recharge, action.area.dice, action.area.damage_type) == (
        recharge, "5d6", "fire")


def test_area_dice_without_damage_type_is_invalid():
    with pytest.raises(ValidationError) as caught:
        MonsterAction.model_validate({
            "name": "Breath", "recharge": 5, "area": {**CONE, "dice": "5d6"},
        })
    assert "extra_forbidden" not in {e["type"] for e in caught.value.errors()}


def test_action_without_recharge_has_none():
    assert MonsterAction.model_validate({"name": "Bite"}).recharge is None


def test_area_condition_without_damage_is_valid():
    action = MonsterAction.model_validate(BLIND)
    assert (action.area.dice, action.area.condition, action.area.duration) == (
        None, "blinded", "source_turn")


# --- состояние заряда ---

def test_spent_defaults_to_empty(registry, cfg):
    assert spent(arena(registry, cfg, ScriptedRng())) == []


def test_old_save_without_spent_loads():
    from ai_dm.state.combat import Participant

    old = '{"ref": "boss", "side": "enemies", "group_id": "g"}'
    assert Participant.model_validate_json(old).spent == []


def test_old_combat_state_without_spent_loads(registry, cfg):
    from ai_dm.state.combat import CombatState

    data = arena(registry, cfg, ScriptedRng()).state.model_dump()
    for p in data["participants"]:
        p.pop("spent")
    assert [p.spent for p in CombatState.model_validate(data).participants] == [[], []]


def test_spent_survives_the_state_roundtrip(registry, cfg):
    from ai_dm.state.combat import CombatState

    engine = arena(registry, cfg, ScriptedRng())
    spent(engine).append("breath")
    again = CombatState.model_validate_json(engine.state.model_dump_json())
    assert [p.spent for p in again.participants] == [[], ["breath"]]


# --- цикл заряда ---

def test_charged_action_is_an_option(registry, cfg):
    assert "area:breath:hall" in option_ids(arena(registry, cfg, ScriptedRng()), "boss")


def test_cone_option_per_zone_in_reach(registry, cfg):
    ids = option_ids(arena(registry, cfg, ScriptedRng()), "boss")
    ids = [i for i in ids if i.startswith("area:")]
    assert sorted(ids) == ["area:breath:balcony", "area:breath:door", "area:breath:hall"]


def test_area_option_has_the_area_kind(registry, cfg):
    options = arena(registry, cfg, ScriptedRng()).available_actions("boss")
    assert [o.kind for o in options if o.id == "area:breath:hall"] == ["area"]


def test_use_spends_the_charge(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert spent(engine) == ["breath"]


def test_spent_action_is_not_an_option(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert not [i for i in option_ids(engine, "boss") if i.startswith("area:")]


def test_use_spends_the_action(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert turn(engine, "boss").action is False


def test_manually_spent_action_is_not_an_option(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng())
    spent(engine).append("breath")
    assert not [i for i in option_ids(engine, "boss") if i.startswith("area:")]


@pytest.mark.parametrize("face", [5, 6])
def test_start_of_turn_roll_5_or_6_recharges(registry, cfg, face):
    engine = arena(registry, cfg, ScriptedRng(d6=[face]))
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert spent(engine) == []


@pytest.mark.parametrize("face", [1, 2, 3, 4])
def test_start_of_turn_roll_1_to_4_keeps_it_spent(registry, cfg, face):
    engine = arena(registry, cfg, ScriptedRng(d6=[face]))
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert spent(engine) == ["breath"]


def test_recharged_action_is_an_option_again(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d6=[5]))
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert "area:breath:hall" in option_ids(engine, "boss")


def test_recharge_six_needs_a_six(registry, cfg):
    action = {**BREATH, "recharge": 6}
    engine = arena(registry, cfg, ScriptedRng(d6=[5]), action=action)
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert spent(engine) == ["breath"]


def test_recharge_six_charges_on_a_six(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d6=[6]), action={**BREATH, "recharge": 6})
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert spent(engine) == []


def test_charged_action_is_not_rolled_for(registry, cfg):
    rng = ScriptedRng()
    engine = arena(registry, cfg, rng)
    engine.start_turn("boss")
    assert (spent(engine), rng.calls) == ([], [])


def test_each_spent_action_gets_its_own_roll(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d6=[6, 1]), more=[WEB])
    spent(engine).extend(["breath", "web"])
    engine.start_turn("boss")
    assert sorted(spent(engine)) in (["breath"], ["web"])
    assert len(spent(engine)) == 1


def test_recharge_roll_is_logged(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d6=[5]))
    spent(engine).append("breath")
    engine.start_turn("boss")
    assert any("Breath" in line for line in engine.state.log)


def test_hero_turn_start_does_not_roll_recharge(registry, cfg):
    rng = ScriptedRng()
    engine = arena(registry, cfg, rng)
    engine.start_turn("hero")
    assert rng.calls == []


# --- конус ---

def test_failed_save_takes_the_full_roll(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert hp(engine, "hero") == 200 - 20


def test_passed_save_takes_half(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[PASS], d6=[4] * 5))
    breathe(engine)
    assert hp(engine, "hero") == 200 - 10


def test_one_damage_roll_for_everyone(registry, cfg):
    rng = ScriptedRng(d20=[FAIL, FAIL], d6=[4] * 5)
    engine = arena(registry, cfg, rng, extra=[sidekick()])
    breathe(engine)
    assert (rng.left("d6"), hp(engine, "hero"), hp(engine, "sidekick")) == (0, 180, 180)


def test_every_target_saves_on_its_own(registry, cfg):
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL, PASS], d6=[4] * 5), extra=[sidekick()],
    )
    breathe(engine)
    assert (hp(engine, "hero"), hp(engine, "sidekick")) == (180, 190)


def test_cone_hits_the_chosen_zone_only(registry, cfg):
    # герой в зале, друг героя у двери: выбрана дверь
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5), extra=[sidekick("door")],
    )
    breathe(engine, "door")
    assert (hp(engine, "hero"), hp(engine, "sidekick")) == (200, 180)


def test_cone_spares_other_zones(registry, cfg):
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5), extra=[sidekick("balcony")],
    )
    breathe(engine, "hall")
    assert (hp(engine, "hero"), hp(engine, "sidekick")) == (180, 200)


def test_ally_of_the_monster_is_hit_too(registry, cfg):
    ally = sidekick("hall", side="enemies", ref="ally")
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL, FAIL], d6=[4] * 5), extra=[ally])
    breathe(engine)
    assert hp(engine, "ally") == 180


def test_the_monster_itself_is_not_hit(registry, cfg):
    rng = ScriptedRng(d20=[FAIL], d6=[4] * 5)
    engine = arena(registry, cfg, rng)
    breathe(engine)
    assert (hp(engine, "boss"), rng.left("d20")) == (200, 0)


def test_damage_type_goes_through_immunity(registry, cfg):
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL, FAIL], d6=[4] * 5), extra=[sidekick()],
        tank={"damage_immunities": ["fire"]},
    )
    breathe(engine)
    assert hp(engine, "sidekick") == 200


def test_evasion_hero_takes_nothing_on_a_passed_save(registry, cfg):
    rogue = rogue_hero(registry, 7)
    engine = arena(
        registry, cfg, ScriptedRng(d20=[PASS], d6=[4] * 5), heroes=[(rogue, "hall")],
    )
    breathe(engine)
    assert hp(engine, "hero") == 200


def test_evasion_hero_takes_half_on_a_failed_save(registry, cfg):
    rogue = rogue_hero(registry, 7)
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5), heroes=[(rogue, "hall")],
    )
    breathe(engine)
    assert hp(engine, "hero") == 200 - 10


def test_evasion_is_logged(registry, cfg):
    rogue = rogue_hero(registry, 7)
    engine = arena(
        registry, cfg, ScriptedRng(d20=[PASS], d6=[4] * 5), heroes=[(rogue, "hall")],
    )
    breathe(engine)
    assert any("Уклонение" in line for line in engine.state.log)


def test_downed_hero_in_the_cone_is_not_a_target_of_a_second_save(registry, cfg):
    # лежащий (status down) в зоне не бросает спасбросок: один бросок на живого героя
    second = make_fighter(registry, "hero2")
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5),
        heroes=[make_fighter(registry), (second, "hall")],
    )
    part(engine, "hero2").status = "dead"
    set_hp(engine, "hero2", 0)
    breathe(engine)
    assert hp(engine, "hero") == 180


# --- тактика ---

def choose(engine):
    return EngineTactics(engine).choose_turn(engine.available_actions("boss"), "boss")


def test_tactics_take_the_charged_cone_before_the_multiattack(registry, cfg):
    assert choose(arena(registry, cfg, ScriptedRng())) == "area:breath:hall"


def test_tactics_take_the_multiattack_when_spent(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng())
    spent(engine).append("breath")
    assert choose(engine) == "multiattack"


def test_tactics_skip_the_cone_when_allies_match_enemies(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(), extra=[sidekick("hall", "enemies", "ally")])
    assert choose(engine) == "multiattack"


def test_tactics_skip_the_cone_when_allies_outnumber_enemies(registry, cfg):
    extra = [sidekick("hall", "enemies", "ally1"), sidekick("hall", "enemies", "ally2")]
    assert choose(arena(registry, cfg, ScriptedRng(), extra=extra)) == "multiattack"


def test_tactics_pick_the_zone_with_more_enemies(registry, cfg):
    second = make_fighter(registry, "hero2")
    third = make_fighter(registry, "hero3")
    engine = arena(
        registry, cfg, ScriptedRng(),
        heroes=[(make_fighter(registry), "door"), (second, "hall"), (third, "hall")],
    )
    assert choose(engine) == "area:breath:hall"


def test_tactics_count_allies_against_a_zone(registry, cfg):
    # герой у двери (+1), в зале только союзник босса (-1): конус в дверь
    engine = arena(
        registry, cfg, ScriptedRng(), heroes=[(make_fighter(registry), "door")],
        extra=[sidekick("hall", "enemies", "ally")],
    )
    assert choose(engine) == "area:breath:door"


def test_tactics_cone_is_taken_in_a_real_turn(registry, cfg):
    from ai_dm.combat.controllers import ScriptedController

    rng = ScriptedRng(d20=[FAIL], d6=[4] * 5)
    engine = arena(registry, cfg, rng)
    engine.controllers["hero"] = ScriptedController([])
    engine.step()
    engine.step()
    assert (hp(engine, "hero"), spent(engine)) == (180, ["breath"])


# --- Дыхание слепоты ---

def conds(engine, ref="hero"):
    return [c.id for c in creature(engine, ref).conditions]


def test_failed_save_blinds(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    assert conds(engine) == ["blinded"]


def test_passed_save_does_not_blind(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[PASS]), action=BLIND)
    breathe(engine, name="blinding_breath")
    assert conds(engine) == []


def test_blinding_breath_deals_no_damage(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    assert hp(engine, "hero") == 200


def test_blindness_lasts_until_the_end_of_the_next_turn_of_the_source(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    expires = creature(engine, "hero").conditions[0].expires
    assert (expires.kind, expires.owner, expires.value) == ("end_of_turn", "boss", 1)


def test_blindness_is_gone_after_the_next_end_of_the_source_turn(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    engine.expire("end_of_turn", "boss")
    assert conds(engine) == ["blinded"]
    engine.expire("end_of_turn", "boss")
    assert conds(engine) == []


def test_blinding_breath_spends_its_charge(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    assert spent(engine) == ["blinding_breath"]


def test_blinding_breath_blinds_every_target_in_the_zone(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL, FAIL]), action=BLIND, extra=[sidekick()])
    breathe(engine, name="blinding_breath")
    assert (conds(engine), conds(engine, "sidekick")) == (["blinded"], ["blinded"])


# --- Паутина ---

def web_engine(registry, cfg, rng):
    return arena(registry, cfg, rng, action=WEB)


def web(engine):
    return engine.perform("boss", "area:web:hero")


def test_web_is_an_option_per_enemy(registry, cfg):
    assert "area:web:hero" in option_ids(web_engine(registry, cfg, ScriptedRng()), "boss")


def test_web_is_not_offered_against_an_ally(registry, cfg):
    ally = sidekick("hall", "enemies", "ally")
    engine = arena(registry, cfg, ScriptedRng(), action=WEB, extra=[ally])
    assert "area:web:ally" not in option_ids(engine, "boss")


def test_web_failed_save_restrains(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    assert conds(engine) == ["restrained"]


def test_web_passed_save_does_not_restrain(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[PASS]))
    web(engine)
    assert conds(engine) == []


def test_web_restraint_has_no_expiry(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    assert creature(engine, "hero").conditions[0].expires is None


def test_web_spends_its_charge_and_the_action(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    assert (spent(engine), turn(engine, "boss").action) == (["web"], False)


def test_web_hits_one_target_only(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=WEB, extra=[sidekick()])
    web(engine)
    assert (conds(engine), conds(engine, "sidekick")) == (["restrained"], [])


def test_web_is_not_offered_to_a_restrained_target_in_tactics(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    spent(engine).clear()
    turn(engine, "boss").action = True
    assert choose(engine) == "multiattack"


def test_tactics_web_the_nearest_free_enemy(registry, cfg):
    assert choose(web_engine(registry, cfg, ScriptedRng())) == "area:web:hero"


def escapes(engine):
    return [o for o in engine.available_actions("hero") if o.kind == "escape"]


def test_restrained_target_gets_an_escape_option(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    assert escapes(engine) == []
    web(engine)
    assert len(escapes(engine)) == 1


def test_escape_label_names_the_check_and_the_dc(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    assert "СЛ 13" in escapes(engine)[0].label


def test_athletics_at_the_dc_frees(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    face = 13 - skill_bonus(engine.heroes["hero"], registry, "athletics")
    engine.rng.queues["d20"] = [face]
    engine.perform("hero", escapes(engine)[0].id)
    assert conds(engine) == []


def test_athletics_below_the_dc_keeps_the_web(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    face = 12 - skill_bonus(engine.heroes["hero"], registry, "athletics")
    engine.rng.queues["d20"] = [face]
    engine.perform("hero", escapes(engine)[0].id)
    assert conds(engine) == ["restrained"]


def test_escape_costs_the_action(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    engine.rng.queues["d20"] = [10]
    engine.perform("hero", escapes(engine)[0].id)
    assert turn(engine, "hero").action is False


# --- добивание мутантов (выжившие в диффе) ---

def grip_engine(registry, cfg, rng, dc=5):
    # герой в щупальцах: restrained от black_tentacles и эффект grip
    engine = arena(registry, cfg, rng)
    hero = creature(engine, "hero")
    hero.conditions.append(AppliedCondition(id="restrained", source="black_tentacles"))
    hero.active_effects.append(
        ActiveEffect(id="black_tentacles", source="boss", kind="grip", params={"dc": dc}),
    )
    return engine


def test_web_escape_line_names_the_web(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    engine.rng.queues["d20"] = [PASS]
    engine.perform("hero", escapes(engine)[0].id)
    assert any("вырывается из паутины:" in line for line in engine.state.log)


def test_web_escape_success_says_free(registry, cfg):
    engine = web_engine(registry, cfg, ScriptedRng(d20=[FAIL]))
    web(engine)
    engine.rng.queues["d20"] = [PASS]
    engine.perform("hero", escapes(engine)[0].id)
    assert f"  {engine.name('hero')} свободен" in engine.state.log


def test_grip_escape_line_names_the_vines(registry, cfg):
    engine = grip_engine(registry, cfg, ScriptedRng(d20=[PASS]))
    engine.perform("hero", "escape:black_tentacles")
    assert any("вырывается из лоз:" in line for line in engine.state.log)


def test_grip_escape_success_frees_without_ending_a_spell(registry, cfg):
    engine = grip_engine(registry, cfg, ScriptedRng(d20=[PASS]))
    engine.perform("hero", "escape:black_tentacles")
    assert conds(engine) == []
    assert not any("заклинание кончается" in line for line in engine.state.log)


def test_grip_escape_failure_keeps_the_hold(registry, cfg):
    engine = grip_engine(registry, cfg, ScriptedRng(d20=[FAIL]), dc=40)
    engine.perform("hero", "escape:black_tentacles")
    assert conds(engine) == ["restrained"]
    assert not any("свободен" in line for line in engine.state.log)


def test_escape_picks_the_effect_of_the_chosen_spell(registry, cfg):
    # первым стоит чужой неприступный эффект: берётся тот, чей id в пункте
    engine = grip_engine(registry, cfg, ScriptedRng(d20=[PASS]))
    creature(engine, "hero").active_effects.insert(0, ActiveEffect(
        id="ensnaring_strike", source="boss", kind="ensnared", params={"dc": 40},
    ))
    engine.perform("hero", "escape:black_tentacles")
    assert conds(engine) == []


def test_blinding_breath_log_has_no_dice_note(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    assert f"{engine.name('boss')}: Blinding Breath" in engine.state.log


def test_breath_log_shows_the_dice_and_the_total(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert f"{engine.name('boss')}: Breath: 5d6 = 20" in engine.state.log


def test_breath_logs_the_hp_of_each_victim(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    breathe(engine)
    assert f"  {engine.name('hero')}: {engine.hp_text('hero')}" in engine.state.log


def test_breath_event_describes_the_hit(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL], d6=[4] * 5))
    events = [e for e in breathe(engine) if e.type == "attack"]
    assert [e.data for e in events] == [{
        "attacker": "boss", "target": "hero", "weapon": "breath", "mode": "area",
        "outcome": "auto", "damage": 20,
    }]


def test_blinding_breath_event_has_zero_damage(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    events = [e for e in breathe(engine, name="blinding_breath") if e.type == "attack"]
    assert [e.data["damage"] for e in events] == [0]


def test_every_victim_gets_its_own_event(registry, cfg):
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL, FAIL], d6=[4] * 5), extra=[sidekick()],
    )
    events = [e for e in breathe(engine) if e.type == "attack"]
    assert [e.data["target"] for e in events] == ["hero", "sidekick"]


def test_breath_kill_is_credited_to_the_monster(registry, cfg):
    engine = arena(
        registry, cfg, ScriptedRng(d20=[FAIL, FAIL], d6=[4] * 5), extra=[sidekick()],
    )
    set_hp(engine, "sidekick", 5)
    events = breathe(engine)
    died = [e.data for e in events if e.type == "monster_died"]
    assert [d["by"] for d in died] == ["boss"]


def test_blinding_breath_log_names_the_condition(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    breathe(engine, name="blinding_breath")
    word = engine.registry.get("condition", "blinded").name.lower()
    assert f"  {engine.name('hero')}: {word}" in engine.state.log


def test_condition_is_not_imposed_on_a_victim_at_zero_hp(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    set_hp(engine, "hero", 0)
    breathe(engine, name="blinding_breath")
    assert conds(engine) == []


def test_condition_is_imposed_on_a_victim_at_one_hp(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(d20=[FAIL]), action=BLIND)
    set_hp(engine, "hero", 1)
    breathe(engine, name="blinding_breath")
    assert conds(engine) == ["blinded"]


def test_web_effect_matches_kind_and_id_together(registry, cfg):
    from ai_dm.combat.actions.recharge import web_effect

    engine = arena(registry, cfg, ScriptedRng())
    effects = creature(engine, "hero").active_effects
    effects.append(ActiveEffect(id="web", source="boss", kind="modifier"))
    effects.append(ActiveEffect(id="net", source="boss", kind="web"))
    wanted = ActiveEffect(id="web", source="boss", kind="web")
    effects.append(wanted)
    assert web_effect(engine, "hero", "web") is wanted


def test_web_effect_is_none_without_a_match(registry, cfg):
    from ai_dm.combat.actions.recharge import web_effect

    assert web_effect(arena(registry, cfg, ScriptedRng()), "hero", "web") is None


def test_free_removes_only_the_condition_of_that_web(registry, cfg):
    from ai_dm.combat.actions.recharge import free

    engine = arena(registry, cfg, ScriptedRng())
    hero = creature(engine, "hero")
    effect = ActiveEffect(
        id="web", source="boss", kind="web", params={"condition": "restrained"},
    )
    hero.active_effects.append(effect)
    hero.conditions.extend([
        AppliedCondition(id="restrained", source="boss"),
        AppliedCondition(id="restrained", source="other"),
        AppliedCondition(id="blinded", source="boss"),
    ])
    free(engine, "hero", effect)
    assert [(c.id, c.source) for c in hero.conditions] == [
        ("restrained", "other"), ("blinded", "boss"),
    ]


def test_start_turn_rolls_for_a_spent_action_after_a_charged_one(registry, cfg):
    # breath заряжен и идёт первым, web разряжен: бросок на web всё равно есть
    engine = arena(registry, cfg, ScriptedRng(d6=[6]), more=[WEB])
    spent(engine).append("web")
    engine.start_turn("boss")
    assert spent(engine) == []


def test_cone_options_skip_unreachable_zones_but_keep_later_ones(registry, cfg):
    # с балкона дверь недосягаема и стоит первой в списке зон
    engine = arena(registry, cfg, ScriptedRng(), boss_zone="balcony")
    ids = [i for i in option_ids(engine, "boss") if i.startswith("area:")]
    assert sorted(ids) == ["area:breath:balcony", "area:breath:hall"]


WEB30 = {**WEB, "area": {**WEB["area"], "range_ft": 30}}


def test_one_options_respect_the_range_and_keep_later_targets(registry, cfg):
    # герой на балконе (60 фт > 30) стоит раньше друга героя в зале (30 фт, ровно предел)
    engine = arena(
        registry, cfg, ScriptedRng(), action=WEB30, boss_zone="door", extra=[sidekick()],
    )
    part(engine, "hero").zone_id = "balcony"
    ids = [i for i in option_ids(engine, "boss") if i.startswith("area:")]
    assert ids == ["area:web:sidekick"]


def test_one_options_skip_a_dead_enemy(registry, cfg):
    second = make_fighter(registry, "hero2")
    engine = arena(
        registry, cfg, ScriptedRng(), action=WEB, heroes=[make_fighter(registry), (second, "hall")],
    )
    part(engine, "hero2").status = "dead"
    ids = [i for i in option_ids(engine, "boss") if i.startswith("area:")]
    assert ids == ["area:web:hero"]


def test_area_options_are_empty_without_the_action(registry, cfg):
    from ai_dm.combat.actions.area_pick import area_options

    engine = arena(registry, cfg, ScriptedRng())
    turn(engine, "boss").action = False
    assert area_options(engine, "boss") == []


def test_area_options_are_empty_for_an_incapable_monster(registry, cfg):
    from ai_dm.combat.actions.area_pick import area_options

    engine = arena(registry, cfg, ScriptedRng())
    part(engine, "boss").status = "down"
    assert area_options(engine, "boss") == []


def test_area_options_are_empty_for_a_sealed_monster(registry, cfg):
    from ai_dm.combat.actions.area_pick import area_options
    from ai_dm.combat.barriers import SPHERE

    engine = arena(registry, cfg, ScriptedRng())
    creature(engine, "boss").active_effects.append(
        ActiveEffect(id="sphere", source="hero", kind=SPHERE),
    )
    assert area_options(engine, "boss") == []


def test_area_options_collect_every_ready_action(registry, cfg):
    engine = arena(registry, cfg, ScriptedRng(), more=[WEB])
    ids = [i for i in option_ids(engine, "boss") if i.startswith("area:")]
    assert "area:breath:hall" in ids
    assert "area:web:hero" in ids


def test_tactics_count_an_ally_as_minus_one(registry, cfg):
    # два врага и один союзник в зале: +1 > 0
    second = make_fighter(registry, "hero2")
    engine = arena(
        registry, cfg, ScriptedRng(), heroes=[make_fighter(registry), (second, "hall")],
        extra=[sidekick("hall", "enemies", "ally")],
    )
    assert choose(engine) == "area:breath:hall"


@pytest.mark.parametrize(("boss_zone", "hero_zone", "expected"), [
    ("hall", "hall", 2.0),
    ("hall", "door", 1.5),
    ("door", "balcony", 1 + 1 / 3),
])
def test_one_target_score_falls_with_distance(registry, cfg, boss_zone, hero_zone, expected):
    from ai_dm.combat.actions.area_pick import score

    engine = arena(registry, cfg, ScriptedRng(), action=WEB, boss_zone=boss_zone)
    part(engine, "hero").zone_id = hero_zone
    option = next(o for o in engine.available_actions("boss") if o.id == "area:web:hero")
    assert score(engine, "boss", option) == pytest.approx(expected)


# --- check_action: область ---

def test_check_action_reports_each_bad_area_field():
    from ai_dm.content.monster_checks import check_action

    action = MonsterAction.model_validate({
        "name": "Breath", "recharge": 5,
        "area": {**FIRE, "dice": "xx", "damage_type": "nonsense", "condition": "nocond"},
    })
    calls = []
    check_action(action, "m", lambda kind, ident: False, lambda *args: calls.append(args))
    assert calls == [
        ("monster", "m", "area", "неизвестное состояние 'nocond'"),
        ("monster", "m", "area", "неизвестный тип урона 'nonsense'"),
        ("monster", "m", "area", "не кубики 'xx'"),
    ]


def test_check_action_accepts_a_good_area():
    from ai_dm.content.monster_checks import check_action

    action = MonsterAction.model_validate({**BREATH, "area": {**FIRE, "condition": "blinded"}})
    calls = []
    check_action(action, "m", lambda kind, ident: True, lambda *args: calls.append(args))
    assert calls == []
