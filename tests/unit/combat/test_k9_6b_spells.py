# К9.6б «Призывы со статблоками» (docs/plan-k9.md, решения 14–17): Гигантское насекомое, Оживление
# предметов, Призыв дракона -- блок растёт от круга, бонус атаки и СЛ заклинателя; форма -- пункт
# меню; призванный ходит после заклинателя, без приказа бьёт сам, приказ -- пункт меню героя.
from types import SimpleNamespace

from combat_kit import (
    creature,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    option_ids,
    part,
    set_hp,
)

from ai_dm.combat import available, minions
from ai_dm.combat.actions import conjured, multiattack, orders
from ai_dm.combat.barriers import SPHERE
from ai_dm.content import summon_scale
from ai_dm.content.models.monsters import MonsterAction
from ai_dm.content.summon_scale import grow_dice, scaled_id
from ai_dm.core.rng import Rng
from ai_dm.rules import evasion, picks
from ai_dm.rules.derived import ability_mod, spell_attack_bonus, spell_save_dc
from ai_dm.rules.spellcasting import drop_concentration, start_concentration
from ai_dm.state.creature import ActiveEffect, ResourcePool
from ai_dm.state.hero import GrantedSpell

SPELLS = ("giant_insect", "animate_objects", "summon_dragon")
GOBLIN_HALL = [mon("goblin_1", "goblin_warrior", "hall")]


def wizard(registry):
    hero = make_wizard(registry)
    hero.sheet.classes[0].level = 9
    hero.sheet.prepared_of().extend(SPELLS)
    for circle in (4, 5, 6, 7):
        hero.creature.resources[f"spell_slot:{circle}"] = ResourcePool(current=3, max=3)
    return hero


def fight(registry, cfg, monsters=GOBLIN_HALL, seed=3):
    heroes = [(wizard(registry), "hall"), (make_fighter(registry, "ally"), "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=monsters, rng=Rng(seed))
    for one in ("wiz", "ally", *[m["ref"] for m in monsters]):
        creature(engine, one).hp_max = 500
        set_hp(engine, one, 500)
    return engine


def summoned(engine):
    return [p for p in engine.state.participants if p.ref.startswith(minions.PREFIX)]


def wiz(engine):
    return engine.heroes["wiz"]


# масштаб блока


def test_grow_dice():
    assert grow_dice("1d6+7", 0, 2) == "1d6+9"
    assert grow_dice("2d6+3", 2, 0) == "4d6+3"
    assert grow_dice("1d4", 1, 0) == "2d4"
    assert grow_dice("1d4+1", 0, -1) == "1d4"


def test_insect_block_grows_with_circle(registry):
    base = registry.get("monster", scaled_id("giant_insect_wasp", 4, 7, 15))
    assert (base.ac, base.hp, base.multiattack[0].count) == (15, 30, 2)
    assert base.actions[0].attack_bonus == 7 and base.actions[0].damage_dice == "1d6+7"
    high = registry.get("monster", scaled_id("giant_insect_wasp", 7, 7, 15))
    assert (high.ac, high.hp, high.multiattack[0].count) == (18, 60, 3)
    assert high.actions[0].damage_dice == "1d6+10" and high.fly_ft == 40
    # базовый блок не меняется, собранный не попадает в список монстров
    assert registry.get("monster", "giant_insect_wasp").hp == 30
    assert scaled_id("giant_insect_wasp", 7, 7, 15) not in registry.ids("monster")
    assert registry.has("monster", scaled_id("giant_insect_wasp", 7, 7, 15))


def test_dragon_and_objects_blocks(registry):
    dragon = registry.get("monster", scaled_id("draconic_spirit_gem", 6, 8, 16))
    assert (dragon.ac, dragon.hp, dragon.multiattack[0].count) == (20, 60, 3)
    # решение 32 К9: сопротивления SRD у всех семейств, самоцветный дышит холодом
    assert dragon.breath.dc == 16 and dragon.breath.damage_type == "cold"
    assert dragon.damage_resistances == ["acid", "cold", "fire", "lightning", "poison"]
    huge = registry.get("monster", scaled_id("animated_object_huge", 7, 8, 16))
    assert (huge.ac, huge.hp, huge.actions[0].damage_dice) == (15, 40, "4d12+3")
    medium = registry.get("monster", scaled_id("animated_object_medium", 5, 8, 16))
    assert medium.actions[0].damage_dice == "1d4+3" and medium.actions[0].attack_bonus == 8


# меню


def test_menu_offers_forms(registry, cfg):
    ids = option_ids(fight(registry, cfg), "wiz")
    for one in (
        "cast:giant_insect:4:wiz:v:giant_insect_centipede",
        "cast:giant_insect:4:wiz:v:giant_insect_spider",
        "cast:giant_insect:5:wiz:v:giant_insect_wasp",
        "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic",
        "cast:summon_dragon:5:wiz:v:draconic_spirit_metallic",
        "cast:summon_dragon:5:wiz:v:draconic_spirit_gem",
        "cast:animate_objects:5:wiz:v:animated_object_medium",
    ):
        assert one in ids, one
    labels = [o.label for o in fight(registry, cfg).available_actions("wiz")]
    assert "Гигантское насекомое (Гигантская оса)" in labels


def test_objects_sizes_by_ability(registry, cfg):
    engine = fight(registry, cfg)
    mod = ability_mod(wiz(engine), "int")
    ids = option_ids(engine, "wiz")
    for size, weight in (("medium", 1), ("large", 2), ("huge", 3)):
        offered = f"cast:animate_objects:5:wiz:v:animated_object_{size}" in ids
        assert offered == (mod // weight > 0), size


def test_animate_dead_not_in_combat(registry, cfg):
    engine = fight(registry, cfg)
    wiz(engine).sheet.prepared_of().append("animate_dead")
    assert not any("animate_dead" in i for i in option_ids(engine, "wiz"))


# призыв в бою


def test_insect_joins_after_caster(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:5:wiz:v:giant_insect_spider")
    [one] = summoned(engine)
    hero = wiz(engine)
    expected = scaled_id(
        "giant_insect_spider", 5, spell_attack_bonus(hero, registry, "giant_insect"),
        spell_save_dc(hero, registry, "giant_insect"),
    )
    assert one.monster_id == expected and one.side == part(engine, "wiz").side
    assert one.creature.hp_max == 40 and one.controller == "engine"
    order = engine.state.initiative_order
    assert order.index(one.ref) == order.index("wiz") + 1
    assert creature(engine, "wiz").concentration.spell_id == "giant_insect"
    assert hero.minions[-1].monster_id == expected
    assert "spell_slot:5" and hero.creature.resources["spell_slot:5"].current == 2


def test_objects_count_and_bonus_order(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    mod = ability_mod(wiz(engine), "int")
    assert len(summoned(engine)) == max(1, mod)
    first = summoned(engine)[0].ref
    # приказ предметам -- бонусным действием
    order = f"order:{first}:goblin_1"
    assert order in option_ids(engine, "wiz")
    engine.perform("wiz", order)
    assert not part(engine, "wiz").turn.bonus
    assert not any(i.startswith("order:") for i in option_ids(engine, "wiz"))


def test_order_free_for_dragon_and_drives_attack(registry, cfg):
    two = GOBLIN_HALL + [mon("goblin_2", "goblin_warrior", "hall")]
    engine = fight(registry, cfg, two)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic")
    [dragon] = summoned(engine)
    before = part(engine, "wiz").turn.model_copy()
    engine.perform("wiz", f"order:{dragon.ref}:goblin_2")
    assert part(engine, "wiz").turn == before
    options = engine.available_actions(dragon.ref)
    chosen = orders.pick_order(engine, options, dragon.ref)
    assert chosen is not None and (chosen.endswith("goblin_2") or chosen == "multiattack")


def test_without_order_fights_by_itself(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:4:wiz:v:giant_insect_wasp")
    [one] = summoned(engine)
    options = engine.available_actions(one.ref)
    assert orders.pick_order(engine, options, one.ref) is None
    assert engine.controllers[one.ref].choose_turn(options, one.ref) == "multiattack"


def test_dragon_breath_hits_enemies_in_zone(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_gem")
    [dragon] = summoned(engine)
    engine.save = lambda *a, **k: SimpleNamespace(outcome="failure")
    before = {r: creature(engine, r).hp_current for r in ("goblin_1", "ally", "wiz")}
    multiattack.breathe(engine, dragon.ref)
    assert creature(engine, "goblin_1").hp_current < before["goblin_1"]
    # своих дыхание не задевает
    assert creature(engine, "ally").hp_current == before["ally"]
    assert creature(engine, "wiz").hp_current == before["wiz"]


def test_breath_none_without_block(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:4:wiz:v:giant_insect_wasp")
    [one] = summoned(engine)
    assert multiattack.breathe(engine, one.ref) == []


def test_concentration_end_dismisses(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_metallic")
    [dragon] = summoned(engine)
    creature(engine, "wiz").concentration = None
    engine.drop_concentration_effects("wiz")
    assert dragon.status == "fled" and dragon.creature.hp_current == 0
    minions.after_combat(engine)
    assert wiz(engine).minions == []


def test_new_concentration_dismisses(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:4:wiz:v:giant_insect_centipede")
    engine.state.turn_index = engine.state.initiative_order.index("wiz")
    part(engine, "wiz").turn.action = True
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_gem")
    statuses = {p.monster_id.split("@")[0]: p.status for p in summoned(engine)}
    assert statuses == {"giant_insect_centipede": "fled", "draconic_spirit_gem": "active"}


# вне боя


def test_outside_add_scales_and_counts(registry):
    hero = wizard(registry)
    spell = registry.get("spell", "animate_objects").model_copy(deep=True)
    spell.effects[0].resource = "animated_object_medium"
    count = minions.add(hero, spell, registry, 0, 6)
    assert count == max(1, ability_mod(hero, "int")) == len(hero.minions)
    assert hero.minions[0].monster_id.startswith("animated_object_medium@6:")
    assert hero.minions[0].until_s == 60


def test_outside_participants_carry_order_mark(registry):
    hero = wizard(registry)
    spell = registry.get("spell", "giant_insect").model_copy(deep=True)
    spell.effects[0].resource = "giant_insect_wasp"
    minions.add(hero, spell, registry, 0, 4)
    [p] = minions.participants(hero, registry, "hall")
    marks = [e for e in p.creature.active_effects if e.kind == orders.CONJURED]
    assert marks and marks[0].source == hero.id and marks[0].expires.owner == hero.id


def test_outside_drop_concentration_removes(registry):
    hero = wizard(registry)
    spell = registry.get("spell", "giant_insect").model_copy(deep=True)
    spell.effects[0].resource = "giant_insect_wasp"
    minions.add(hero, spell, registry, 0, 4)
    hero.minions.append(hero.minions[0].model_copy(update={"monster_id": "skeleton"}))
    start_concentration(hero, SimpleNamespace(npcs={}), spell, 4, 0)
    drop_concentration(hero, SimpleNamespace(npcs={}))
    assert [m.monster_id for m in hero.minions] == ["skeleton"]


def test_counts_helper(registry):
    hero = wizard(registry)
    insect = registry.get("spell", "giant_insect")
    assert conjured.count_of(hero, registry, insect, "giant_insect_wasp") == 1


# выжившие мутанты: число предметов и формы


def test_outside_add_plain_conjure_returns_one(registry):
    hero = wizard(registry)
    spell = registry.get("spell", "animate_dead").model_copy(deep=True)
    spell.effects[0].resource = "skeleton"
    assert minions.add(hero, spell, registry, 0) == 1
    assert [m.monster_id for m in hero.minions] == ["skeleton"]


def test_objects_weak_caster_gets_one_medium_only(registry, cfg):
    engine = fight(registry, cfg)
    wiz(engine).sheet.abilities["int"] = 10
    ids = option_ids(engine, "wiz")
    assert "cast:animate_objects:5:wiz:v:animated_object_medium" in ids
    assert "cast:animate_objects:5:wiz:v:animated_object_large" not in ids
    assert "cast:animate_objects:5:wiz:v:animated_object_huge" not in ids
    assert conjured.object_count(wiz(engine), registry, "animated_object_medium") == 1


def test_objects_count_uses_ability_of_spell_grant(registry):
    hero = wizard(registry)
    hero.sheet.spells_always_prepared.append(
        GrantedSpell(spell_id="animate_objects", source="test", ability="cha")
    )
    assert ability_mod(hero, "int") == 3 and ability_mod(hero, "cha") == 0
    assert conjured.object_count(hero, registry, "animated_object_medium") == 1


def test_monster_for_uses_attack_and_dc_of_spell_grant(registry):
    hero = wizard(registry)
    hero.sheet.spells_always_prepared.append(
        GrantedSpell(spell_id="giant_insect", source="test", ability="cha")
    )
    spell = registry.get("spell", "giant_insect")
    attack = spell_attack_bonus(hero, registry, "giant_insect")
    dc = spell_save_dc(hero, registry, "giant_insect")
    assert attack != spell_attack_bonus(hero, registry) and dc != spell_save_dc(hero, registry)
    expected = scaled_id("giant_insect_wasp", 4, attack, dc)
    assert conjured.monster_for(hero, registry, spell, 4, "giant_insect_wasp") == expected


def test_targets_only_in_combat(registry, cfg):
    engine = fight(registry, cfg)
    assert conjured.targets(engine, "wiz", registry.get("spell", "giant_insect")) == ["wiz"]
    assert conjured.targets(engine, "wiz", registry.get("spell", "animate_dead")) == []


# выжившие мутанты: призыв в бою


def test_cast_objects_follow_caster_in_order(registry, cfg):
    engine = fight(registry, cfg)
    part(engine, "wiz").initiative = 77
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    objects = summoned(engine)
    order = engine.state.initiative_order
    start = order.index("wiz")
    assert [p.ref for p in objects] == order[start + 1:start + 1 + len(objects)]
    assert len(objects) == ability_mod(wiz(engine), "int")
    for index, one in enumerate(objects):
        assert one.ref == minions.minion_ref(index, one.monster_id)
        assert one.initiative == 77 and one.controller == "engine"
        assert one.name == registry.get("monster", one.monster_id).name


def test_cast_minions_live_as_long_as_concentration(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:4:wiz:v:giant_insect_wasp")
    until = creature(engine, "wiz").concentration.until_s
    assert until is not None
    assert [m.until_s for m in wiz(engine).minions] == [until]


def test_cast_logs_summon_without_count(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:giant_insect:4:wiz:v:giant_insect_wasp")
    name = registry.get("monster", "giant_insect_wasp").name
    spell = registry.get("spell", "giant_insect")
    assert f"{engine.name('wiz')}: {spell.name} — {name} рядом" in engine.state.log


def test_cast_logs_count_of_two(registry, cfg):
    engine = fight(registry, cfg)
    wiz(engine).sheet.abilities["int"] = 14
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    name = registry.get("monster", "animated_object_medium").name
    spell = registry.get("spell", "animate_objects")
    assert len(summoned(engine)) == 2
    assert f"{engine.name('wiz')}: {spell.name} — {name} ×2 рядом" in engine.state.log


def test_release_logs_disappearance(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_metallic")
    [dragon] = summoned(engine)
    creature(engine, "wiz").concentration = None
    engine.drop_concentration_effects("wiz")
    assert f"  {dragon.name} исчезает" in engine.state.log


# выжившие мутанты: приказы


def two_goblins(registry, cfg):
    return fight(registry, cfg, GOBLIN_HALL + [mon("goblin_2", "goblin_warrior", "hall")])


def test_order_options_enemies_only(registry, cfg):
    engine = two_goblins(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic")
    [dragon] = summoned(engine)
    targets = {o.params["target"] for o in engine.available_actions("wiz") if o.kind == "order"}
    assert targets == {"goblin_1", "goblin_2"}
    set_hp(engine, "goblin_2", 0)
    part(engine, "goblin_2").status = "dead"
    targets = {o.params["target"] for o in engine.available_actions("wiz") if o.kind == "order"}
    assert targets == {"goblin_1"} and dragon.status == "active"


def test_order_options_skip_current_target(registry, cfg):
    engine = two_goblins(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic")
    [dragon] = summoned(engine)
    engine.perform("wiz", f"order:{dragon.ref}:goblin_2")
    targets = {o.params["target"] for o in engine.available_actions("wiz") if o.kind == "order"}
    assert targets == {"goblin_1"}


def test_order_option_costs(registry, cfg):
    engine = two_goblins(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic")
    free = [o for o in engine.available_actions("wiz") if o.kind == "order"]
    assert free and {o.cost for o in free} == {"free"}
    engine = two_goblins(registry, cfg)
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    bonus = [o for o in engine.available_actions("wiz") if o.kind == "order"]
    assert bonus and {o.cost for o in bonus} == {"bonus"}


def test_order_options_skip_bonus_servant_keep_free_one(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    first = summoned(engine)[0]
    creature(engine, first.ref).active_effects.append(
        ActiveEffect(id="giant_insect", source="wiz", kind=orders.CONJURED)
    )
    part(engine, "wiz").turn.bonus = False
    servants = [o.params["servant"] for o in orders.order_options(engine, "wiz")]
    assert servants and set(servants) == {first.ref}


def test_servants_only_of_given_caster(registry, cfg):
    engine = fight(registry, cfg)
    creature(engine, "goblin_1").active_effects.append(
        ActiveEffect(id="summon_dragon", source="ally", kind=orders.CONJURED)
    )
    assert orders.servants(engine, "wiz") == []
    assert [one for one, _ in orders.servants(engine, "ally")] == ["goblin_1"]
    assert not any(o.kind == "order" for o in orders.order_options(engine, "wiz"))


def test_perform_order_spends_bonus_and_logs(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    first = summoned(engine)[0]
    engine.perform("wiz", f"order:{first.ref}:goblin_1")
    assert part(engine, "wiz").turn.bonus is False
    expected = (
        f"{engine.name('wiz')} приказывает оживлённым предметам: "
        f"атаковать {engine.name('goblin_1')}"
    )
    assert expected in engine.state.log
    # один бонус -- приказ всем предметам (SRD)
    orders_of = [orders.ordered(engine, p.ref) for p in summoned(engine)]
    assert orders_of == ["goblin_1"] * len(orders_of)


# находки ревью


def test_objects_menu_one_line_per_enemy(registry, cfg):
    engine = fight(registry, cfg)
    wiz(engine).sheet.abilities["int"] = 18
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    assert len(summoned(engine)) == 4
    lines = [o for o in engine.available_actions("wiz") if o.kind == "order"]
    assert len(lines) == 1 and "оживлённым предметам" in lines[0].label


def test_one_huge_object_only(registry):
    hero = wizard(registry)
    hero.sheet.abilities["int"] = 22
    assert conjured.object_count(hero, registry, "animated_object_huge") == 1
    assert conjured.object_count(hero, registry, "animated_object_large") == 3


def test_ordered_dragon_uses_multiattack_on_target(registry, cfg):
    two = GOBLIN_HALL + [mon("goblin_2", "goblin_warrior", "hall")]
    engine = fight(registry, cfg, two)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_chromatic")
    [dragon] = summoned(engine)
    engine.perform("wiz", f"order:{dragon.ref}:goblin_2")
    options = engine.available_actions(dragon.ref)
    assert orders.pick_order(engine, options, dragon.ref) == "multiattack"
    hits = [o for o in available.attack_options(engine, dragon.ref)]
    assert multiattack.ordered_attack(engine, hits, dragon.ref).endswith("goblin_2")


def test_sealed_dragon_does_not_breathe(registry, cfg):
    engine = fight(registry, cfg)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_gem")
    [dragon] = summoned(engine)
    dragon.creature.active_effects.append(ActiveEffect(id="x", source="ally", kind=SPHERE))
    assert multiattack.breathe(engine, dragon.ref) == []


def test_has_rejects_non_summon_and_bad_suffix(registry):
    assert not registry.has("monster", "goblin_warrior@3:5:13")
    assert not registry.has("monster", "giant_insect_wasp@x")
    assert registry.has("monster", "giant_insect_wasp@4:-1:12")


def test_narrator_ids_skip_summon_blocks(registry):
    ids = registry.narrator_monster_ids()
    assert "giant_insect_wasp" not in ids and "goblin_warrior" in ids


# выжившие мутанты: дыхание


def breath_setup(registry, cfg, goblins=1):
    monsters = GOBLIN_HALL + [mon("goblin_2", "goblin_warrior", "hall")][:goblins - 1]
    engine = fight(registry, cfg, monsters)
    engine.perform("wiz", "cast:summon_dragon:5:wiz:v:draconic_spirit_gem")
    [dragon] = summoned(engine)
    engine.state.log.clear()
    return engine, dragon


def breath_loss(registry, cfg, outcome):
    engine, dragon = breath_setup(registry, cfg)
    engine.save = lambda *a, **k: SimpleNamespace(outcome=outcome)
    before = creature(engine, "goblin_1").hp_current
    multiattack.breathe(engine, dragon.ref)
    return before - creature(engine, "goblin_1").hp_current


def test_breath_success_halves_damage(registry, cfg):
    failed = breath_loss(registry, cfg, "failure")
    assert failed > 1
    assert breath_loss(registry, cfg, "success") == failed // 2


def test_breath_save_called_with_ability_and_dc(registry, cfg, monkeypatch):
    engine, dragon = breath_setup(registry, cfg)
    calls = []

    def fake_save(*args):
        calls.append(args)
        return SimpleNamespace(outcome="failure")

    spied = []
    original = evasion.in_combat

    def spy(engine_, victim, ability, *rest):
        spied.append((victim, ability))
        return original(engine_, victim, ability, *rest)

    monkeypatch.setattr(evasion, "in_combat", spy)
    engine.save = fake_save
    multiattack.breathe(engine, dragon.ref)
    dc = registry.get("monster", dragon.monster_id).breath.dc
    assert calls == [("goblin_1", "dex", dc)] and dc == 15
    assert spied == [("goblin_1", "dex")]


def test_breath_log_lines(registry, cfg):
    engine, dragon = breath_setup(registry, cfg)
    engine.save = lambda *a, **k: SimpleNamespace(outcome="failure")
    multiattack.breathe(engine, dragon.ref)
    log = engine.state.log
    assert f"  {dragon.name}: дыхание" in log
    roll = [line for line in log if line.startswith("  Дыхание: 2d6 (")]
    assert len(roll) == 1 and roll[0].endswith("холодный")
    assert f"  {engine.name('goblin_1')}: {engine.hp_text('goblin_1')}" in log


def test_breath_kills_report_every_victim_and_killer(registry, cfg):
    engine, dragon = breath_setup(registry, cfg, goblins=2)
    set_hp(engine, "goblin_1", 1)
    set_hp(engine, "goblin_2", 1)
    engine.save = lambda *a, **k: SimpleNamespace(outcome="failure")
    events = multiattack.breathe(engine, dragon.ref)
    assert [e.data["id"] for e in events] == ["goblin_1", "goblin_2"]
    assert part(engine, "goblin_1").last_hit_by == dragon.ref


# выжившие мутанты: реестр, масштаб, выбор зверя


def test_registry_has_scaled_id_only_for_monsters(registry):
    assert registry.has("monster", scaled_id("giant_insect_wasp", 6, 7, 15))
    assert not registry.has("monster", scaled_id("no_such_monster", 6, 7, 15))
    assert not registry.has("spell", scaled_id("fireball", 5, 7, 15))
    assert not registry.has("nokind", scaled_id("giant_insect_wasp", 5, 7, 15))


def test_build_keeps_actions_without_attack_or_damage(registry):
    base = registry.get("monster", "draconic_spirit_gem").model_copy(update={
        "actions": [MonsterAction(name="Рёв")], "hp_dice": "8d10+16",
    })
    built = summon_scale.build(base, scaled_id(base.id, 6, 8, 16))
    assert built.actions[0].attack_bonus is None and built.actions[0].damage_dice is None
    assert built.id == scaled_id(base.id, 6, 8, 16)
    assert built.hp_dice is None


def test_build_attacks_stay_when_not_half_circle(registry):
    base = registry.get("monster", "draconic_spirit_gem")
    flat = base.model_copy(update={
        "summon": base.summon.model_copy(update={"attacks_half_circle": False}),
    })
    built = summon_scale.build(flat, scaled_id(base.id, 6, 8, 16))
    assert built.multiattack[0].count == base.multiattack[0].count == 2


def test_shape_beast_filters():
    def kind(creature_type, summon, traits):
        return SimpleNamespace(creature_type=creature_type, summon=summon, traits=traits)

    assert picks.is_shape_beast(kind("beast", None, []))
    assert not picks.is_shape_beast(kind("beast", object(), []))
    assert not picks.is_shape_beast(kind("dragon", None, []))
    assert not picks.is_shape_beast(kind("beast", None, ["swarm"]))
