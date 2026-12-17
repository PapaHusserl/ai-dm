# К9.7 (docs/plan-k9.md, критерии 3–4, решение 18): воззвания колдуна 9 уровня в бою —
#   Жизнепийца (+1d6 по оружию договора, кость хитов на лечение) и Дар защитников (1 HP вместо 0).
from combat_kit import ScriptedRng, creature, give_weapon, hp, make_engine, mon, set_hp

from ai_dm.combat.actions import pact_gifts as warlock
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.state.creature import ResourcePool


def hero9(registry, invocations, hero_id="wl"):
    hero = build_hero("warlock", 9, registry)
    hero.id = hero_id
    hero.sheet.feature_choices["eldritch_invocations"] = list(invocations)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    give_weapon(hero, registry, "sickle")
    return hero


def engine_of(registry, cfg, rng, heroes, monster="goblin_warrior"):
    engine = make_engine(
        registry, cfg, heroes=heroes, monsters=[mon("goblin_1", monster, "hall")], rng=rng,
    )
    set_hp(engine, "goblin_1", 100)
    return engine


BLADE = ["pact_of_the_blade", "thirsting_blade"]


def hit(registry, cfg, invocations, wounded=True, **rolls):
    hero = hero9(registry, invocations)
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d4=[2], **rolls), [hero])
    if wounded:
        creature(engine, "wl").hp_current = 10
    engine.perform("wl", "attack:sickle:goblin_1")
    return engine


# Жизнепийца

def test_lifedrinker_adds_d6_and_heals_with_a_hit_die(registry, cfg):
    base = hit(registry, cfg, BLADE)
    engine = hit(registry, cfg, [*BLADE, "lifedrinker"], d6=[4], d8=[5])
    assert hp(engine, "goblin_1") == hp(base, "goblin_1") - 4
    con = (engine.heroes["wl"].sheet.abilities["con"] - 10) // 2
    assert creature(engine, "wl").hp_current == 10 + max(1, 5 + con)
    assert creature(engine, "wl").resources["hit_dice:d8"].current == 8
    assert any("Жизнепийца" in line for line in engine.state.log)


def test_lifedrinker_without_wound_keeps_hit_dice(registry, cfg):
    engine = hit(registry, cfg, [*BLADE, "lifedrinker"], wounded=False, d6=[4])
    assert creature(engine, "wl").resources["hit_dice:d8"].current == 9


def test_lifedrinker_without_hit_dice_only_damages(registry, cfg):
    hero = hero9(registry, [*BLADE, "lifedrinker"])
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d4=[2], d6=[4]), [hero])
    creature(engine, "wl").hp_current = 10
    creature(engine, "wl").resources["hit_dice:d8"].current = 0
    engine.perform("wl", "attack:sickle:goblin_1")
    assert creature(engine, "wl").hp_current == 10


def test_lifedrinker_once_per_turn(registry, cfg):
    hero = hero9(registry, [*BLADE, "lifedrinker"])
    rng = ScriptedRng(d20=[15, 15], d4=[2, 2], d6=[4], d8=[5])
    engine = engine_of(registry, cfg, rng, [hero])
    creature(engine, "wl").hp_current = 10
    engine.perform("wl", "attack:sickle:goblin_1")
    engine.perform("wl", "attack:sickle:goblin_1")
    assert rng.left("d6") == 0 and rng.calls.count("d6") == 1


def test_no_lifedrinker_without_the_invocation_or_pact_weapon(registry, cfg):
    # без воззвания d6 не бросается (ScriptedRng упал бы на лишнем броске)
    hit(registry, cfg, BLADE)
    hero = hero9(registry, ["thirsting_blade", "lifedrinker"])
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d4=[2]), [hero])
    engine.perform("wl", "attack:sickle:goblin_1")


def test_lifedrinker_type_avoids_resistance(registry, cfg, monkeypatch):
    hero = hero9(registry, [*BLADE, "lifedrinker"])
    engine = engine_of(registry, cfg, ScriptedRng(), [hero])
    assert warlock.lifedrinker_type(engine, "goblin_1") == "necrotic"
    assert warlock.lifedrinker_type(engine, "wl") == "necrotic"
    # статблок общий с реестром сессии: правка только через monkeypatch
    monster = engine.monster("goblin_1")
    monkeypatch.setattr(monster, "damage_resistances", ["necrotic"])
    assert warlock.lifedrinker_type(engine, "goblin_1") == "radiant"
    monkeypatch.setattr(monster, "damage_immunities", ["radiant", "psychic"])
    assert warlock.lifedrinker_type(engine, "goblin_1") == "necrotic"


def test_lifedrinker_skips_a_fallen_target(registry, cfg):
    engine = hit(registry, cfg, [*BLADE, "lifedrinker"], d6=[4], d8=[5])
    engine.part("goblin_1").status = "dead"
    info = type("Info", (), {"kind": "melee", "weapon_id": "sickle"})()
    creature(engine, "wl").active_effects.clear()
    assert warlock.lifedrinker(engine, "wl", "goblin_1", info, False) == []
    assert warlock.lifedrinker(engine, "goblin_1", "wl", info, False) == []


# Дар защитников

def tome_engine(registry, cfg, cha=16, charges=1):
    wl = hero9(registry, ["pact_of_the_tome", "gift_of_the_protectors"])
    wl.sheet.abilities["cha"] = cha
    ally = build_hero("fighter", 9, registry)
    ally.id = "ally"
    engine = engine_of(registry, cfg, ScriptedRng(), [wl, ally])
    creature(engine, "wl").resources["gift_of_the_protectors"] = ResourcePool(
        current=charges, max=1
    )
    return engine


def test_gift_keeps_ally_at_one_hp_once(registry, cfg):
    engine = tome_engine(registry, cfg)
    set_hp(engine, "ally", 5)
    dealt = engine.damage("ally", 8, "slashing")
    from ai_dm.combat import downed

    downed.after_damage(engine, "ally", dealt, "goblin_1")
    assert creature(engine, "ally").hp_current == 1
    assert engine.part("ally").status == "active"
    assert creature(engine, "wl").resources["gift_of_the_protectors"].current == 0
    # второй раз — до длинного отдыха не срабатывает
    dealt = engine.damage("ally", 8, "slashing")
    downed.after_damage(engine, "ally", dealt, "goblin_1")
    assert creature(engine, "ally").hp_current == 0


def test_gift_page_holds_cha_mod_names(registry, cfg):
    # Хар 10: мод. 0 -> одно имя, самого колдуна
    engine = tome_engine(registry, cfg, cha=10)
    assert warlock.protector(engine, "wl") is not None
    assert warlock.protector(engine, "ally") is None


def test_gift_not_on_outright_death(registry, cfg):
    engine = tome_engine(registry, cfg)
    set_hp(engine, "ally", 5)
    maximum = creature(engine, "ally").hp_max
    dealt = engine.damage("ally", 5 + maximum, "slashing")
    assert warlock.protect(engine, "ally", dealt) is False


def test_gift_needs_a_charge(registry, cfg):
    engine = tome_engine(registry, cfg, charges=0)
    set_hp(engine, "ally", 5)
    dealt = engine.damage("ally", 8, "slashing")
    assert warlock.protect(engine, "ally", dealt) is False


def test_gift_ignores_undamaged_drop(registry, cfg):
    engine = tome_engine(registry, cfg)
    dealt = engine.damage("ally", 1, "slashing")
    assert warlock.protect(engine, "ally", dealt) is False


# Разбор выживших мутантов (К9.7)

def drinker(registry, cfg, rng=None):
    hero = hero9(registry, [*BLADE, "lifedrinker"])
    ally = build_hero("fighter", 9, registry)
    ally.id = "ally"
    engine = engine_of(registry, cfg, rng or ScriptedRng(d6=[4], d8=[5]), [hero, ally])
    creature(engine, "wl").hp_current = 10
    return engine


def strike(engine, ref="wl", target="goblin_1", kind="melee", weapon="sickle", crit=False):
    info = type("Info", (), {"kind": kind, "weapon_id": weapon})()
    return warlock.lifedrinker(engine, ref, target, info, crit)


def flag_of(engine):
    return next(e for e in creature(engine, "wl").active_effects if e.id == "lifedrinker_used")


def test_lifedrinker_needs_melee_and_a_weapon(registry, cfg):
    engine = drinker(registry, cfg)
    assert strike(engine, kind="ranged") == []
    assert strike(engine, weapon=None) == []
    assert strike(engine, kind="ranged", weapon=None) == []


def test_lifedrinker_ignores_other_effects_for_once_per_turn(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    engine = drinker(registry, cfg)
    creature(engine, "wl").active_effects.append(ActiveEffect(id="other", source="wl", kind="flag"))
    assert strike(engine) != []


def test_lifedrinker_flag_lasts_to_the_end_of_the_current_turn(registry, cfg):
    engine = drinker(registry, cfg)
    engine.state.initiative_order = ["goblin_1", "wl"]
    engine.state.turn_index = 0
    strike(engine)
    flag = flag_of(engine)
    assert flag.kind == "flag" and flag.source == "wl"
    assert flag.expires.kind == "end_of_turn" and flag.expires.owner == "goblin_1"


def test_turn_owner_falls_back_to_the_actor_without_initiative(registry, cfg):
    engine = drinker(registry, cfg)
    engine.state.initiative_order = ["goblin_1", "wl"]
    engine.state.turn_index = 1
    assert warlock.turn_owner(engine, "ally") == "wl"
    engine.state.initiative_order = []
    assert warlock.turn_owner(engine, "ally") == "ally"


def test_lifedrinker_logs_label_target_hp_and_event(registry, cfg):
    engine = drinker(registry, cfg)
    events = strike(engine)
    log = engine.state.log
    assert any("Урон (Жизнепийца)" in line for line in log)
    assert f"  Воин-гоблин: {engine.hp_text('goblin_1')}" in log
    assert events[0].data == {
        "attacker": "wl", "target": "goblin_1", "weapon": "lifedrinker", "mode": "spell",
        "outcome": "auto", "damage": 4,
    }


def test_lifedrinker_kill_is_credited_to_the_warlock(registry, cfg):
    engine = drinker(registry, cfg)
    set_hp(engine, "goblin_1", 1)
    events = strike(engine)
    died = [e for e in events if e.type == "monster_died"]
    assert died and died[0].data["by"] == "wl"


def test_lifedrinker_crit_reaches_the_downed_target(registry, cfg):
    engine = drinker(registry, cfg, ScriptedRng(d6=[4, 4], d8=[5]))
    set_hp(engine, "ally", 0)
    strike(engine, target="ally", crit=True)
    engine2 = drinker(registry, cfg, ScriptedRng(d6=[4], d8=[5]))
    set_hp(engine2, "ally", 0)
    strike(engine2, target="ally", crit=False)
    assert (
        engine.heroes["ally"].creature.death_saves.failures
        > engine2.heroes["ally"].creature.death_saves.failures
    )


def test_drink_with_last_hit_die(registry, cfg):
    engine = drinker(registry, cfg, ScriptedRng(d8=[5]))
    pool = creature(engine, "wl").resources["hit_dice:d8"]
    pool.current = 1
    warlock.drink(engine, "wl")
    assert pool.current == 0 and creature(engine, "wl").hp_current > 10


def test_drink_heals_at_least_one(registry, cfg):
    engine = drinker(registry, cfg, ScriptedRng(d8=[1]))
    engine.heroes["wl"].sheet.abilities["con"] = 6
    warlock.drink(engine, "wl")
    assert creature(engine, "wl").hp_current == 11


def test_drink_logs_actual_healing(registry, cfg):
    engine = drinker(registry, cfg, ScriptedRng(d8=[8]))
    maximum = creature(engine, "wl").hp_max
    creature(engine, "wl").hp_current = maximum - 1
    warlock.drink(engine, "wl")
    assert any(line.endswith("кость хитов d8 → +1 HP") for line in engine.state.log)
    assert creature(engine, "wl").hp_current == maximum


def two_warlocks(registry, cfg, first_charges, second_charges, first_status="alive"):
    first = hero9(registry, ["pact_of_the_tome", "gift_of_the_protectors"], "wl")
    second = hero9(registry, ["pact_of_the_tome", "gift_of_the_protectors"], "wl2")
    ally = build_hero("fighter", 9, registry)
    ally.id = "ally"
    engine = engine_of(registry, cfg, ScriptedRng(), [ally, first, second])
    for ref, charges in (("wl", first_charges), ("wl2", second_charges)):
        creature(engine, ref).resources["gift_of_the_protectors"] = ResourcePool(
            current=charges, max=1
        )
    engine.heroes["wl"].status = first_status
    return engine


def test_protector_skips_heroes_without_the_gift(registry, cfg):
    engine = two_warlocks(registry, cfg, 1, 1)
    found = warlock.protector(engine, "wl")
    assert found is not None and found[0] == "wl"


def test_protector_skips_a_spent_warlock_for_the_next(registry, cfg):
    engine = two_warlocks(registry, cfg, 0, 1)
    found = warlock.protector(engine, "wl2")
    assert found is not None and found[0] == "wl2"


def test_protector_skips_a_dead_warlock(registry, cfg):
    engine = two_warlocks(registry, cfg, 1, 1, first_status="dead")
    found = warlock.protector(engine, "wl2")
    assert found is not None and found[0] == "wl2"


def test_protect_ignores_a_blow_at_zero_hp(registry, cfg):
    engine = tome_engine(registry, cfg)
    set_hp(engine, "ally", 0)
    dealt = engine.damage("ally", 3, "slashing")
    assert dealt.dropped is False
    assert warlock.protect(engine, "ally", dealt) is False


def test_protect_ignores_a_hero_with_hit_points(registry, cfg):
    engine = tome_engine(registry, cfg)
    set_hp(engine, "ally", 5)
    dealt = engine.damage("ally", 8, "slashing")
    creature(engine, "ally").hp_current = 1
    assert warlock.protect(engine, "ally", dealt) is False


def test_protect_logs_the_gift(registry, cfg):
    engine = tome_engine(registry, cfg)
    set_hp(engine, "ally", 5)
    dealt = engine.damage("ally", 8, "slashing")
    assert warlock.protect(engine, "ally", dealt) is True
    assert any("Дар защитников" in line and "1 HP вместо 0" in line for line in engine.state.log)
