# К9.5 «Заклинания 4-го круга, новые виды» (docs/plan-k9.md, решения 7–10): Изгнание (выход из
# боя на время концентрации, планарные после минуты -- насовсем), Превращение (меню зверей
# герою, слабейший зверь врагу, конец по временным хитам), Защита от смерти (1 HP вместо 0),
# Стена огня (спасбросок при появлении, дальше урон без спасброска всем в зоне).
from types import SimpleNamespace

from combat_kit import (
    creature,
    custom_registry,
    hp,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    option_ids,
    part,
    set_hp,
)

from ai_dm.combat import sentries
from ai_dm.combat.actions import banish, polymorph
from ai_dm.core.rng import Rng
from ai_dm.rules import wild_shape
from ai_dm.rules.damage import apply_damage
from ai_dm.state.creature import ActiveEffect, ResourcePool

SPELLS = ("banishment", "polymorph", "death_ward", "wall_of_fire")
GOBLIN_HALL = [mon("goblin_1", "goblin_warrior", "hall")]
GOBLIN_BALCONY = [mon("goblin_1", "goblin_warrior", "balcony")]


def wizard(registry, level=7):
    hero = make_wizard(registry)
    hero.sheet.classes[0].level = level
    hero.sheet.prepared_of().extend(SPELLS)
    for circle in (4, 5, 6):
        hero.creature.resources[f"spell_slot:{circle}"] = ResourcePool(current=3, max=3)
    return hero


def fight(registry, cfg, monsters=GOBLIN_HALL, seed=3):
    heroes = [(wizard(registry), "hall"), (make_fighter(registry, "ally"), "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=monsters, rng=Rng(seed))
    for one in ("wiz", "ally", *[m["ref"] for m in monsters]):
        creature(engine, one).hp_max = 500
        set_hp(engine, one, 500)
    return engine


def force_saves(engine, outcome):
    engine.save = lambda *a, **k: SimpleNamespace(outcome=outcome)


def lost(engine, ref):
    return 500 - hp(engine, ref)


def test_menu_offers_all_four(registry, cfg):
    ids = option_ids(fight(registry, cfg), "wiz")
    for one in (
        "cast:banishment:4:goblin_1", "cast:polymorph:4:goblin_1",
        "cast:polymorph:4:ally:v:cat", "cast:death_ward:4:ally", "cast:wall_of_fire:4:hall",
    ):
        assert one in ids, one
    # меню зверей: ПО не выше уровня цели, у врага меню нет
    assert not any(i.startswith("cast:polymorph:4:goblin_1:v:") for i in ids)


def test_banishment_upcast_takes_two_targets(registry, cfg):
    two = [mon("goblin_1", "goblin_warrior", "hall"), mon("goblin_2", "goblin_warrior", "hall")]
    ids = option_ids(fight(registry, cfg, two), "wiz")
    assert "cast:banishment:5:goblin_1,goblin_2" in ids
    assert "cast:banishment:4:goblin_1,goblin_2" not in ids


# Изгнание


def test_banishment_fail_removes_and_returns_on_concentration_loss(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:banishment:4:goblin_1")
    assert part(engine, "goblin_1").status == "fled"
    assert not any(i.endswith(":goblin_1") for i in option_ids(engine, "wiz") if "attack" in i)
    part(engine, "goblin_1").zone_id = "balcony"
    creature(engine, "wiz").concentration = None
    engine.drop_concentration_effects("wiz")
    assert part(engine, "goblin_1").status == "active"
    assert part(engine, "goblin_1").zone_id == "hall"
    assert not [e for e in creature(engine, "goblin_1").active_effects if e.kind == "banished"]


def test_banishment_success_keeps_target(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:banishment:4:goblin_1")
    assert part(engine, "goblin_1").status == "active"
    assert creature(engine, "wiz").concentration is not None


def test_banishment_full_minute_native_is_gone(registry, cfg):
    # гоблин SRD 2024 -- фея; второй цели нужен гуманоид
    reg = custom_registry(
        registry, imp={"creature_type": "fiend"}, thug={"creature_type": "humanoid"},
    )
    engine = fight(reg, cfg, [mon("imp_1", "imp", "hall"), mon("goblin_1", "thug", "hall")])
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:banishment:5:imp_1,goblin_1")
    banish.start_turn(engine, "wiz")
    assert part(engine, "imp_1").status == "fled"
    engine.state.round += 10
    banish.start_turn(engine, "wiz")
    assert part(engine, "imp_1").status == "fled"
    assert part(engine, "goblin_1").status == "active"
    assert creature(engine, "wiz").concentration is None
    assert "уходит на родной план" in "\n".join(engine.state.log)


def test_banishment_breaks_on_new_concentration(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:banishment:4:goblin_1")
    engine.part("wiz").turn.action = True
    engine.perform("wiz", "cast:wall_of_fire:4:balcony")
    assert part(engine, "goblin_1").status == "active"


# Превращение


def test_polymorph_ally_takes_beast_form(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:polymorph:4:ally:v:wolf")
    ally = engine.heroes["ally"]
    assert wild_shape.form_id(ally) == "wolf"
    assert creature(engine, "ally").hp_temp == registry.get("monster", "wolf").hp
    assert engine.armor_class("ally") == registry.get("monster", "wolf").ac


def test_polymorph_beasts_capped_by_level(registry, cfg):
    engine = fight(registry, cfg)
    engine.heroes["ally"].sheet.classes[0].level = 1
    choices = polymorph.beast_choices(engine, "ally")
    assert "cat" in choices
    for one in choices:
        assert polymorph.Fraction(registry.get("monster", one).cr) <= 1
    assert polymorph.beast_choices(engine, "goblin_1") == []


def test_polymorph_ally_ends_when_temp_hp_gone(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:polymorph:4:ally:v:cat")
    engine.damage("ally", 5, "slashing")
    assert wild_shape.form_id(engine.heroes["ally"]) is None
    assert creature(engine, "wiz").concentration is None
    assert lost(engine, "ally") == 3


def test_polymorph_enemy_fail_becomes_weakest(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:polymorph:4:goblin_1")
    weakest = polymorph.weakest(engine, "goblin_1")
    assert part(engine, "goblin_1").monster_id == weakest.id
    assert creature(engine, "goblin_1").hp_temp == weakest.hp
    # тип существа прежний
    assert engine.tags("goblin_1") & {registry.get("monster", "goblin_warrior").creature_type}


def test_polymorph_enemy_reverts_on_temp_hp_and_concentration(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:polymorph:4:goblin_1")
    engine.damage("goblin_1", 50, "fire")
    assert part(engine, "goblin_1").monster_id == "goblin_warrior"
    assert creature(engine, "wiz").concentration is None
    engine2 = fight(registry, cfg)
    force_saves(engine2, "failure")
    engine2.perform("wiz", "cast:polymorph:4:goblin_1")
    creature(engine2, "wiz").concentration = None
    engine2.drop_concentration_effects("wiz")
    assert part(engine2, "goblin_1").monster_id == "goblin_warrior"
    assert creature(engine2, "goblin_1").hp_temp == 0


def test_polymorph_enemy_success_keeps_form(registry, cfg):
    engine = fight(registry, cfg)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:polymorph:4:goblin_1")
    assert part(engine, "goblin_1").monster_id == "goblin_warrior"


def test_polymorph_survives_combat_end_but_wild_shape_does_not(registry, cfg):
    from ai_dm.combat.actions import druid

    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:polymorph:4:ally:v:cat")
    druid.after_combat(engine)
    assert wild_shape.form_id(engine.heroes["ally"]) == "cat"


# Защита от смерти


def test_death_ward_keeps_one_hp_once(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:death_ward:4:ally")
    set_hp(engine, "ally", 5)
    dealt = engine.damage("ally", 900, "slashing")
    assert hp(engine, "ally") == 1
    assert not dealt.dropped and dealt.overkill == 0
    engine.damage("ally", 5, "slashing")
    assert hp(engine, "ally") == 0


def test_death_ward_out_of_combat_expiry(registry):
    from ai_dm.state.creature import CreatureState, Expiry

    state = CreatureState(hp_current=3, hp_max=10)
    state.active_effects.append(
        ActiveEffect(id="death_ward", source="x", kind="death_ward",
                     expires=Expiry(kind="seconds", value=100))
    )
    target = SimpleNamespace(creature=state)
    apply_damage(target, 9, "fire", registry, now_s=200)
    assert state.hp_current == 0


# Стена огня


def test_wall_of_fire_hits_everyone_in_zone_on_cast(registry, cfg):
    two = [mon("goblin_1", "goblin_warrior", "balcony")]
    engine = fight(registry, cfg, two)
    engine.part("ally").zone_id = "balcony"
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:wall_of_fire:4:balcony")
    assert 5 <= lost(engine, "goblin_1") <= 40
    assert 5 <= lost(engine, "ally") <= 40
    assert lost(engine, "wiz") == 0


def test_wall_of_fire_half_on_success(registry, cfg):
    engine = fight(registry, cfg, GOBLIN_BALCONY)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:wall_of_fire:4:balcony")
    assert 2 <= lost(engine, "goblin_1") <= 20


def test_wall_of_fire_end_of_turn_without_save(registry, cfg):
    from ai_dm.combat import aura

    engine = fight(registry, cfg, GOBLIN_BALCONY)
    force_saves(engine, "success")
    engine.perform("wiz", "cast:wall_of_fire:4:balcony")
    aura.clear_marks(engine)
    before = lost(engine, "goblin_1")
    sentries.end_turn(engine, "goblin_1")
    assert 5 <= lost(engine, "goblin_1") - before <= 40


def test_wall_of_fire_on_enter_and_upcast(registry, cfg):
    engine = fight(registry, cfg, GOBLIN_BALCONY)
    force_saves(engine, "failure")
    engine.perform("wiz", "cast:wall_of_fire:6:hall")
    effect = [e for e in creature(engine, "wiz").active_effects if e.kind == "sentry"][0]
    assert effect.params["dice"] == "7d8"
    engine.part("goblin_1").zone_id = "hall"
    sentries.on_enter(engine, "goblin_1")
    assert 7 <= lost(engine, "goblin_1") <= 56


def test_wall_of_fire_far_zone_offered(registry, cfg):
    ids = option_ids(fight(registry, cfg), "wiz")
    assert "cast:wall_of_fire:4:door" in ids
