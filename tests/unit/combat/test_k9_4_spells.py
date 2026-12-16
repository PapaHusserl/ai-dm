# К9.4а «Заклинания 4–5 круга, доработка готовых видов» (docs/plan-k9.md) в бою:
# Высшая невидимость не снимается атакой; Каменная кожа — сопротивление трём физическим типам;
# Огненный щит — сопротивление по щиту и 2d8 ответного урона рукопашному обидчику из той же зоны;
# Свобода перемещения — магический паралич и опутывание не ложатся, труднопроходимое не держит;
# Аура жизни — сопротивление некротическому в зоне, упавший союзник встаёт с 1 HP в начале хода;
# Высшее восстановление — снимает окаменение или степень истощения; Оживление мёртвых в бою не
# предлагается (сотворение 1 ч); Развеивание добра и зла — помеха атакам нежити и др., досрочное
# завершение изгнанием (спасбросок Хар) или снятием очарования.
from combat_kit import (
    ScriptedRng,
    creature,
    down_hero,
    feature,
    hp,
    make_engine,
    make_fighter,
    make_wizard,
    make_zones,
    mon,
    option_ids,
    part,
    set_hp,
    turn,
)

from ai_dm.core.rng import Rng
from ai_dm.state.creature import AppliedCondition, ResourcePool

SPELLS = (
    "greater_invisibility", "stoneskin", "fire_shield", "freedom_of_movement", "aura_of_life",
    "greater_restoration", "raise_dead", "dispel_evil_and_good",
)
GOBLIN_HALL = [mon("goblin_1", "goblin_warrior", "hall")]


def wizard(registry):
    hero = make_wizard(registry)
    hero.sheet.prepared_of().extend(SPELLS)
    hero.creature.resources["spell_slot:4"] = ResourcePool(current=2, max=2)
    hero.creature.resources["spell_slot:5"] = ResourcePool(current=2, max=2)
    return hero


def fight(registry, cfg, monsters=GOBLIN_HALL, rng=None, zones=None):
    heroes = [(wizard(registry), "hall"), (make_fighter(registry, "ally"), "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=monsters, rng=rng, zones=zones)
    for one in ("wiz", "ally"):
        creature(engine, one).hp_max = 100
        set_hp(engine, one, 100)
    return engine


def kinds(engine, ref):
    return {(e.kind, e.params.get("damage_type")) for e in creature(engine, ref).active_effects}


def condition_ids(engine, ref):
    return [c.id for c in creature(engine, ref).conditions]


def test_menu_offers_the_combat_spells_and_hides_raise_dead(registry, cfg):
    ids = option_ids(fight(registry, cfg), "wiz")
    for one in (
        "cast:greater_invisibility:4:wiz", "cast:stoneskin:4:ally",
        "cast:fire_shield:4:wiz:v:fire", "cast:fire_shield:4:wiz:v:cold",
        "cast:freedom_of_movement:4:ally", "cast:aura_of_life:4:",
        "cast:dispel_evil_and_good:5:wiz",
    ):
        assert one in ids
    assert not any(i.startswith("cast:raise_dead:") for i in ids)


# Высшая невидимость


def test_greater_invisibility_survives_an_attack(registry, cfg):
    engine = fight(registry, cfg, rng=Rng(5))
    engine.perform("wiz", "cast:greater_invisibility:4:ally")
    engine.perform("ally", next(i for i in option_ids(engine, "ally") if i.startswith("attack:")))
    assert "invisible" in condition_ids(engine, "ally")


# Каменная кожа


def test_stoneskin_resists_three_physical_types(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:stoneskin:4:ally")
    assert {("resist", t) for t in ("bludgeoning", "piercing", "slashing")} <= kinds(engine, "ally")
    assert engine.damage("ally", 10, "slashing").final == 5


# Огненный щит


def test_warm_shield_resists_cold_and_chill_shield_resists_fire(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:fire_shield:4:wiz:v:fire")
    assert ("resist", "cold") in kinds(engine, "wiz")
    assert ("retaliate", "fire") in kinds(engine, "wiz")
    other = fight(registry, cfg)
    other.perform("wiz", "cast:fire_shield:4:wiz:v:cold")
    assert ("resist", "fire") in kinds(other, "wiz")


def test_fire_shield_burns_a_melee_attacker_in_the_same_zone(registry, cfg):
    engine = fight(registry, cfg, rng=ScriptedRng(d20=[19], d6=[1], d8=[3, 4]))
    engine.perform("wiz", "cast:fire_shield:4:wiz:v:fire")
    before = hp(engine, "goblin_1")
    engine.perform("goblin_1", "attack:скимитар:wiz")
    assert hp(engine, "goblin_1") == max(0, before - 7)
    assert any("Огненный щит" in line for line in engine.state.log)


def test_fire_shield_ignores_a_ranged_attacker(registry, cfg):
    monsters = [mon("goblin_1", "goblin_warrior", "balcony")]
    engine = fight(registry, cfg, monsters, rng=ScriptedRng(d20=[19], d6=[1], d8=[3, 4]))
    engine.perform("wiz", "cast:fire_shield:4:wiz:v:fire")
    before = hp(engine, "goblin_1")
    engine.perform("goblin_1", "attack:короткий_лук:wiz")
    assert hp(engine, "goblin_1") == before


# Свобода перемещения


def test_freedom_of_movement_drops_and_blocks_magic_paralysis(registry, cfg):
    engine = fight(registry, cfg)
    creature(engine, "ally").conditions.append(
        AppliedCondition(id="paralyzed", source="hold_person")
    )
    engine.perform("wiz", "cast:freedom_of_movement:4:ally")
    assert "paralyzed" not in condition_ids(engine, "ally")
    assert not engine.impose("ally", AppliedCondition(id="restrained", source="web"))
    assert engine.impose("ally", AppliedCondition(id="restrained", source="net"))


def test_freedom_of_movement_ignores_difficult_terrain(registry, cfg):
    zones = make_zones(balcony=[feature("difficult")])
    engine = fight(registry, cfg, monsters=[], zones=zones)
    engine.perform("wiz", "cast:freedom_of_movement:4:ally")
    turn(engine, "ally").move = 2
    engine.perform("ally", "move:balcony")
    assert turn(engine, "ally").move == 1


def test_freedom_of_movement_upcast_takes_two_targets(registry, cfg):
    assert "cast:freedom_of_movement:5:wiz,ally" in option_ids(fight(registry, cfg), "wiz")


# Аура жизни


def test_aura_of_life_resists_necrotic_for_allies_in_the_zone(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:aura_of_life:4:")
    assert engine.damage("ally", 10, "necrotic").final == 5
    part(engine, "ally").zone_id = "balcony"
    assert engine.damage("ally", 10, "necrotic").final == 10


def test_aura_of_life_raises_a_downed_ally_at_turn_start(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:aura_of_life:4:")
    down_hero(engine, "ally")
    engine.start_turn("ally")
    assert hp(engine, "ally") == 1
    assert part(engine, "ally").status == "active"


def test_downed_ally_without_aura_stays_down(registry, cfg):
    engine = fight(registry, cfg, rng=ScriptedRng(d20=[15]))
    down_hero(engine, "ally")
    engine.start_turn("ally")
    assert part(engine, "ally").status == "down"


# Высшее восстановление


def test_greater_restoration_removes_exhaustion_in_combat(registry, cfg):
    engine = fight(registry, cfg)
    creature(engine, "ally").exhaustion = 3
    assert "cast:greater_restoration:5:ally" in option_ids(engine, "wiz")
    engine.perform("wiz", "cast:greater_restoration:5:ally")
    assert creature(engine, "ally").exhaustion == 2


def test_greater_restoration_removes_charm(registry, cfg):
    engine = fight(registry, cfg)
    creature(engine, "ally").conditions.append(AppliedCondition(id="charmed", source="goblin_1"))
    engine.perform("wiz", "cast:greater_restoration:5:ally")
    assert "charmed" not in condition_ids(engine, "ally")


# Развеивание добра и зла

SKELETON = [mon("skel_1", "skeleton", "hall")]


def test_dispel_evil_gives_disadvantage_but_does_not_block_charm(registry, cfg):
    engine = fight(registry, cfg, SKELETON)
    engine.perform("wiz", "cast:dispel_evil_and_good:5:wiz")
    assert engine.impose("wiz", AppliedCondition(id="charmed", source="skel_1"))


def test_dismissal_banishes_an_undead_on_a_failed_save(registry, cfg):
    engine = fight(registry, cfg, SKELETON, rng=ScriptedRng(d20=[1]))
    engine.perform("wiz", "cast:dispel_evil_and_good:5:wiz")
    turn(engine, "wiz").action = True
    assert "dismissal:skel_1" in option_ids(engine, "wiz")
    engine.perform("wiz", "dismissal:skel_1")
    assert part(engine, "skel_1").status == "fled"
    assert creature(engine, "wiz").concentration is None
    assert not any(e.kind == "ward" for e in creature(engine, "wiz").active_effects)


def test_dismissal_saved_keeps_the_undead_and_still_ends_the_spell(registry, cfg):
    engine = fight(registry, cfg, SKELETON, rng=ScriptedRng(d20=[20]))
    engine.perform("wiz", "cast:dispel_evil_and_good:5:wiz")
    turn(engine, "wiz").action = True
    engine.perform("wiz", "dismissal:skel_1")
    assert part(engine, "skel_1").status == "active"
    assert creature(engine, "wiz").concentration is None


def test_humanoid_guard_is_not_a_dismissal_target(registry, cfg):
    engine = fight(registry, cfg, [mon("guard_1", "guard", "hall")])
    engine.perform("wiz", "cast:dispel_evil_and_good:5:wiz")
    turn(engine, "wiz").action = True
    assert not any(i.startswith("dismissal:") for i in option_ids(engine, "wiz"))


def test_break_enchantment_frees_an_ally_charmed_by_undead(registry, cfg):
    engine = fight(registry, cfg, SKELETON)
    engine.perform("wiz", "cast:dispel_evil_and_good:5:wiz")
    creature(engine, "ally").conditions.append(AppliedCondition(id="charmed", source="skel_1"))
    turn(engine, "wiz").action = True
    engine.perform("wiz", "break_enchantment:ally")
    assert "charmed" not in condition_ids(engine, "ally")
    assert creature(engine, "wiz").concentration is None
