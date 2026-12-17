# К9.6а «Контроль и преграды» (docs/plan-k9.md, решения 11–13): Принуждение (гнать в зону
# бонусным), Смятение (к10 в начале хода), Подчинение зверя и личности (сторона героев, приказ
# пунктом меню героя), Упругая сфера, Телекинез, Отталкивающая жизнь оболочка, Стена силы,
# Каменная стена (зона закрыта, каменную можно разбить).
from types import SimpleNamespace

from combat_kit import (
    creature,
    hp,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    option_ids,
    part,
    set_hp,
)

from ai_dm.combat import barriers
from ai_dm.combat.actions import control, orders
from ai_dm.core.rng import Rng
from ai_dm.state.creature import ResourcePool

SPELLS = (
    "compulsion", "confusion", "dominate_beast", "dominate_person", "resilient_sphere",
    "telekinesis", "antilife_shell", "wall_of_force", "wall_of_stone",
)
GOBLIN_HALL = [mon("goblin_1", "goblin_warrior", "hall")]


def wizard(registry):
    hero = make_wizard(registry)
    hero.sheet.classes[0].level = 9
    hero.sheet.prepared_of().extend(SPELLS)
    for circle in (4, 5, 6):
        hero.creature.resources[f"spell_slot:{circle}"] = ResourcePool(current=3, max=3)
    return hero


def fight(registry, cfg, monsters=GOBLIN_HALL, seed=3, ally_zone="hall"):
    heroes = [(wizard(registry), "hall"), (make_fighter(registry, "ally"), ally_zone)]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=monsters, rng=Rng(seed))
    for one in ("wiz", "ally", *[m["ref"] for m in monsters]):
        creature(engine, one).hp_max = 500
        set_hp(engine, one, 500)
    return engine


def force_saves(engine, outcome):
    engine.save = lambda *a, **k: SimpleNamespace(outcome=outcome)


def kinds(engine, ref):
    return {e.kind for e in creature(engine, ref).active_effects}


def conditions(engine, ref):
    return {c.id for c in creature(engine, ref).conditions}


def test_menu_offers_all_nine(registry, cfg):
    three = GOBLIN_HALL + [mon("wolf_1", "wolf", "balcony"), mon("guard_1", "guard", "hall")]
    ids = option_ids(fight(registry, cfg, three), "wiz")
    for one in (
        "cast:compulsion:4:goblin_1,wolf_1,guard_1", "cast:confusion:4:hall",
        "cast:dominate_beast:4:wolf_1", "cast:dominate_person:5:guard_1",
        "cast:resilient_sphere:4:goblin_1", "cast:resilient_sphere:4:ally",
        "cast:telekinesis:5:goblin_1@door", "cast:antilife_shell:5:",
        "cast:wall_of_force:5:balcony", "cast:wall_of_stone:5:door",
    ):
        assert one in ids, one
    # тип цели: гоблин (фея) ни зверь, ни гуманоид; волк не гуманоид
    assert "cast:dominate_beast:4:goblin_1" not in ids
    assert "cast:dominate_person:5:goblin_1" not in ids
    assert "cast:dominate_person:5:wolf_1" not in ids


# Принуждение


def test_compulsion_drives_charmed_to_zone_then_saves(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:compulsion:4:goblin_1")
    assert "charmed" in conditions(engine, "goblin_1")
    assert "compel:balcony" in option_ids(engine, "wiz")
    engine.perform("wiz", "compel:balcony")
    assert not engine.part("wiz").turn.bonus
    engine.start_turn("goblin_1")
    assert part(engine, "goblin_1").zone_id == "balcony"
    assert part(engine, "goblin_1").turn.move == 0
    force_saves(engine, "success")
    from ai_dm.combat.actions.cast_conditions import repeat_saves

    repeat_saves(engine, "goblin_1")
    assert "charmed" not in conditions(engine, "goblin_1")
    assert control.COMPELLED not in kinds(engine, "goblin_1")


def test_compulsion_without_direction_does_not_move(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:compulsion:4:goblin_1")
    engine.start_turn("goblin_1")
    assert part(engine, "goblin_1").zone_id == "hall"


# Смятение


def roll_d10(engine, value):
    engine.rng.randint = lambda a, b: value


def test_confusion_stand_still_loses_turn(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:confusion:4:hall")
    assert control.CONFUSED in kinds(engine, "goblin_1")
    roll_d10(engine, 4)
    engine.start_turn("goblin_1")
    turn = part(engine, "goblin_1").turn
    assert not turn.action and not turn.bonus and not turn.reaction and turn.move == 0


def test_confusion_wander_moves_to_neighbour(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:confusion:4:hall")
    roll_d10(engine, 1)
    engine.start_turn("goblin_1")
    assert part(engine, "goblin_1").zone_id in ("door", "balcony")


def test_confusion_lash_out_attacks_in_melee(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:confusion:4:hall")
    roll_d10(engine, 7)
    start = len(engine.state.log)
    engine.start_turn("goblin_1")
    assert any("goblin" in line.lower() or "->" in line for line in engine.state.log[start:])
    assert not part(engine, "goblin_1").turn.action


def test_confusion_free_will_keeps_action_but_no_bonus(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:confusion:4:hall")
    roll_d10(engine, 10)
    engine.start_turn("goblin_1")
    turn = part(engine, "goblin_1").turn
    assert turn.action and not turn.bonus


# Подчинение


def test_dominate_flips_side_and_order_drives_attack(registry, cfg):
    two = [mon("goblin_1", "guard", "hall"), mon("goblin_2", "goblin_warrior", "hall")]
    engine = fight(registry, cfg, two)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:dominate_person:5:goblin_1")
    assert part(engine, "goblin_1").side == "heroes"
    assert "charmed" in conditions(engine, "goblin_1")
    order = "order:goblin_1:goblin_2"
    assert order in option_ids(engine, "wiz")
    before = part(engine, "wiz").turn.model_copy()
    engine.perform("wiz", order)
    # приказ без траты действия
    assert part(engine, "wiz").turn == before
    options = engine.available_actions("goblin_1")
    chosen = orders.pick_order(engine, options, "goblin_1")
    assert chosen is not None and chosen.endswith("goblin_2")


GUARD = [mon("goblin_1", "guard", "hall")]


def test_dominate_damage_repeats_save_and_frees(registry, cfg):
    engine = fight(registry, cfg, GUARD)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:dominate_person:5:goblin_1")
    force_saves(engine, "success")
    engine.damage("goblin_1", 5, "slashing")
    assert part(engine, "goblin_1").side == "enemies"
    assert "charmed" not in conditions(engine, "goblin_1")


def test_dominate_ends_with_concentration(registry, cfg):
    engine = fight(registry, cfg, GUARD)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:dominate_person:5:goblin_1")
    creature(engine, "wiz").concentration = None
    engine.drop_concentration_effects("wiz")
    assert part(engine, "goblin_1").side == "enemies"
    assert control.DOMINATED not in kinds(engine, "goblin_1")


def test_dominate_save_has_advantage(registry, cfg):
    engine = fight(registry, cfg, GUARD)
    seen = []
    engine.save = lambda *a, **k: seen.append(k) or SimpleNamespace(outcome="success")
    engine.perform("wiz", "cast:dominate_person:5:goblin_1")
    assert seen[0]["base_adv"] == "advantage"
    assert part(engine, "goblin_1").side == "enemies"


# Упругая сфера


def test_sphere_blocks_damage_and_attacks(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:resilient_sphere:4:goblin_1")
    assert barriers.sealed(engine, "goblin_1")
    engine.damage("goblin_1", 20, "fire")
    assert hp(engine, "goblin_1") == 500
    attacks = [i for i in option_ids(engine, "ally") if i.startswith("attack:")]
    assert not [i for i in attacks if "goblin_1" in i]
    assert not [i for i in option_ids(engine, "goblin_1") if i.startswith("attack:")]


def test_sphere_on_ally_needs_no_save(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:resilient_sphere:4:ally")
    assert barriers.sealed(engine, "ally")


def test_sphere_enemy_success_resists(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:resilient_sphere:4:goblin_1")
    assert not barriers.sealed(engine, "goblin_1")


# Телекинез


def test_telekinesis_moves_and_restrains_then_recast_by_action(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:telekinesis:5:goblin_1@door")
    assert part(engine, "goblin_1").zone_id == "door"
    assert "restrained" in conditions(engine, "goblin_1")
    # конец этого хода заклинателя не снимает, конец следующего -- снимает
    engine.expire("end_of_turn", "wiz")
    assert "restrained" in conditions(engine, "goblin_1")
    engine.expire("end_of_turn", "wiz")
    assert "restrained" not in conditions(engine, "goblin_1")
    part(engine, "wiz").turn.action = True
    assert "kinesis:goblin_1:hall" in option_ids(engine, "wiz")
    engine.perform("wiz", "kinesis:goblin_1:hall")
    assert part(engine, "goblin_1").zone_id == "hall"


def test_telekinesis_success_stays(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:telekinesis:5:goblin_1@door")
    assert part(engine, "goblin_1").zone_id == "hall"
    assert "restrained" not in conditions(engine, "goblin_1")


# Оболочка


def test_shell_blocks_entry_and_melee_not_undead(registry, cfg):
    monsters = [
        mon("goblin_1", "goblin_warrior", "hall"), mon("bones", "skeleton", "door"),
        mon("goblin_2", "goblin_warrior", "door"),
    ]
    engine = fight(registry, cfg, monsters)
    engine.perform("wiz", "cast:antilife_shell:5:")
    goblin_melee = [
        o for o in engine.available_actions("goblin_1")
        if o.kind == "attack" and o.params["target"] == "wiz" and o.params["mode"] == "melee"
    ]
    assert goblin_melee == []
    assert "move:hall" not in option_ids(engine, "goblin_2")
    assert "move:hall" in option_ids(engine, "bones")
    # союзник проходит
    assert barriers.barred(engine, "ally", "hall") is False


def test_shell_ends_when_caster_leaves(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:antilife_shell:5:")
    engine.perform("wiz", "move:door")
    assert creature(engine, "wiz").concentration is None
    assert barriers.SHELL not in kinds(engine, "wiz")


# Стены


def test_wall_of_force_seals_zone(registry, cfg):
    engine = fight(registry, cfg, [mon("goblin_1", "goblin_warrior", "balcony")])
    engine.perform("wiz", "cast:wall_of_force:5:balcony")
    assert "move:hall" not in option_ids(engine, "goblin_1")
    assert "move:balcony" not in option_ids(engine, "ally")
    # заклинание сквозь стену не идёт, урон от участника по ту сторону не проходит
    part(engine, "wiz").turn.action = True
    casts = [i for i in option_ids(engine, "wiz") if i.startswith("cast:")]
    assert not [i for i in casts if i.endswith("goblin_1")]
    engine.state.turn_index = engine.state.initiative_order.index("ally")
    engine.damage("goblin_1", 20, "fire")
    assert hp(engine, "goblin_1") == 500


def test_wall_of_stone_breaks(registry, cfg):
    engine = fight(registry, cfg, [mon("goblin_1", "goblin_warrior", "balcony")])
    engine.perform("wiz", "cast:wall_of_stone:5:balcony")
    wall = [e for e in creature(engine, "wiz").active_effects if e.kind == barriers.WALL][0]
    assert wall.params["hp"] == 180 and wall.params["ac"] == 15
    assert "break_wall:balcony" in option_ids(engine, "ally")
    assert "break_wall:balcony" not in option_ids(engine, "goblin_1")
    wall.params["hp"] = 1
    engine.rng.d = lambda sides: 20
    engine.perform("ally", "break_wall:balcony")
    assert barriers.WALL not in kinds(engine, "wiz")
    assert "move:balcony" in option_ids(engine, "ally")


def test_wall_of_force_has_no_break(registry, cfg):
    engine = fight(registry, cfg, [mon("goblin_1", "goblin_warrior", "balcony")])
    engine.perform("wiz", "cast:wall_of_force:5:balcony")
    assert not [i for i in option_ids(engine, "ally") if i.startswith("break_wall")]
