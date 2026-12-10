# Шаг К5, П4: друид в бою (docs/plan-k5.md, Д4 Дикий облик, Д5 Дикий спутник, Д6 Помощь земли,
# Д7 Дикое возрождение, О2 авто-герой, О4 облик -- ActiveEffect; BACKLOG 308 -- решение 6).
# combat/actions/druid.py, rules/wild_shape.py, combat/caster_options.py, rules/derived.py.
from combat_kit import ScriptedRng, creature, make_engine, make_fighter, mon, option_ids, set_hp

from ai_dm.combat.actions import attack, druid
from ai_dm.combat.controllers import AutoHeroController
from ai_dm.combat.end import conclude
from ai_dm.devtools.grid_heroes import CLASSES, build_hero
from ai_dm.game.sheet_text import class_pool_texts
from ai_dm.master.prompt import caster_extras
from ai_dm.rules import wild_shape
from ai_dm.rules.derived import armor_class, hero_speed, saving_throw_parts, spell_save_dc
from ai_dm.rules.picks import wild_shape_beasts
from ai_dm.rules.spellcasting import cast_problem
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND, GROUPS
from ai_dm.ui.menu_rows import RANK_BY_KIND

POOL = "wild_shape"


def druid_at(registry, level=2, forms=("wolf", "black_bear")):
    hero = build_hero("druid", level, registry)
    hero.sheet.feature_choices["wild_shape_forms"] = list(forms)
    return hero


def fight(registry, cfg, heroes, rng=None, monsters=None, hp=40):
    monsters = monsters or [mon("goblin_1", "goblin_warrior", "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, rng=rng, monsters=monsters)
    for spec in monsters:
        creature(engine, spec["ref"]).hp_max = hp
        set_hp(engine, spec["ref"], hp)
    return engine


def shaped(registry, cfg, level=2, form="wolf", rng=None, monsters=None):
    engine = fight(registry, cfg, [druid_at(registry, level)], rng, monsters)
    engine.perform("hero", f"wild_shape:{form}")
    return engine


# --- Д4: Дикий облик ---

def test_wild_shape_options_are_bonus_per_known_form(registry, cfg):
    engine = fight(registry, cfg, [druid_at(registry)])
    options = {o.id: o for o in engine.available_actions("hero")}
    assert {"wild_shape:wolf", "wild_shape:black_bear"} <= set(options)
    assert options["wild_shape:wolf"].cost == "bonus"


def test_shape_spends_charge_and_gives_temp_hp_by_level(registry, cfg):
    engine = shaped(registry, cfg, level=3)
    hero = engine.heroes["hero"]
    pool = hero.creature.resources[POOL]
    assert pool.current == pool.max - 1
    assert hero.creature.hp_temp == 3
    assert engine.part("hero").turn.bonus is False
    effect = wild_shape.form_effect(hero)
    assert effect.params["monster"] == "wolf"
    assert effect.expires.kind == "seconds"
    assert effect.expires.value == engine.world.clock.now_s + 3600


def test_form_duration_half_level_hours(registry, cfg):
    engine = shaped(registry, cfg, level=5)
    effect = wild_shape.form_effect(engine.heroes["hero"])
    assert effect.expires.value == engine.world.clock.now_s + 2 * 3600


def test_temp_hp_do_not_stack_down(registry, cfg):
    hero = druid_at(registry)
    hero.creature.hp_temp = 7
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_shape:wolf")
    assert hero.creature.hp_temp == 7


def test_form_uses_beast_ac_speed_and_physical_abilities(registry, cfg):
    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    assert engine.armor_class("hero") == 12
    assert armor_class(hero, registry) == 12
    assert hero_speed(hero, registry) == 40
    # Сил 14 волка (+2), без мастерства; Мдр своя (15 -> +2) с мастерством друида
    assert saving_throw_parts(hero, registry, "str") == [("Сил", 2)]
    wis = saving_throw_parts(hero, registry, "wis")
    assert wis[0] == ("Мдр", 2) and wis[1][0] == "мастерство"
    assert wild_shape.ability_score(hero, "int") == hero.sheet.abilities["int"]


def test_form_attacks_are_beast_actions(registry, cfg):
    engine = shaped(registry, cfg)
    infos = attack.attacks_of(engine, "hero")
    assert [i.id for i in infos] == ["укус"]
    assert infos[0].bonus == 4
    assert "attack:укус:goblin_1" in option_ids(engine, "hero")


def test_attack_in_form_rolls_beast_damage(registry, cfg):
    # укус волка +4: d20 15 -> 19 попадание, 1d6+2 = 5
    engine = shaped(registry, cfg, rng=ScriptedRng(d20=[15], d6=[3]))
    engine.perform("hero", "attack:укус:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 35


def test_no_spells_in_form(registry, cfg):
    hero = druid_at(registry, 3)
    engine = fight(registry, cfg, [hero])
    assert any(o.kind == "cast" for o in engine.available_actions("hero"))
    engine.perform("hero", "wild_shape:wolf")
    assert not any(o.kind == "cast" for o in engine.available_actions("hero"))


def test_no_second_shape_while_in_form(registry, cfg):
    engine = shaped(registry, cfg)
    engine.part("hero").turn.bonus = True
    ids = option_ids(engine, "hero")
    assert not any(i.startswith("wild_shape:") for i in ids)
    assert "wild_shape_end" in ids


def test_no_shape_without_charges(registry, cfg):
    hero = druid_at(registry)
    hero.creature.resources[POOL].current = 0
    engine = fight(registry, cfg, [hero])
    assert not any(i.startswith("wild_shape:") for i in option_ids(engine, "hero"))


def test_revert_is_a_bonus_action(registry, cfg):
    engine = shaped(registry, cfg)
    engine.part("hero").turn.bonus = True
    engine.perform("hero", "wild_shape_end")
    hero = engine.heroes["hero"]
    assert wild_shape.form_id(hero) is None
    assert engine.part("hero").turn.bonus is False
    assert any("кончается — бонусным действием" in line for line in engine.state.log)
    # снова свой КД и свои атаки
    assert engine.armor_class("hero") == armor_class(hero, registry)
    assert "укус" not in [i.id for i in attack.attacks_of(engine, "hero")]


def test_damage_hits_temp_hp_first(registry, cfg):
    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    before = hero.creature.hp_current
    engine.damage("hero", 3, "slashing")
    assert hero.creature.hp_temp == 0
    assert hero.creature.hp_current == before - 1
    assert wild_shape.form_id(hero) == "wolf"


def test_zero_hp_ends_form(registry, cfg):
    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    engine.damage("hero", hero.creature.hp_current + hero.creature.hp_temp, "slashing")
    assert wild_shape.form_id(hero) is None
    assert any("0 хитов" in line for line in engine.state.log)


def test_incapacitated_ends_form_at_turn_start(registry, cfg):
    from ai_dm.state.creature import AppliedCondition

    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    hero.creature.conditions.append(AppliedCondition(id="incapacitated", source="goblin_1"))
    engine.start_turn("hero")
    assert wild_shape.form_id(hero) is None


def test_form_expires_by_clock(registry, cfg):
    engine = shaped(registry, cfg)
    engine.world.clock.now_s += 3600
    druid.check(engine, "hero")
    assert wild_shape.form_id(engine.heroes["hero"]) is None
    assert any("срок вышел" in line for line in engine.state.log)


def test_form_ends_with_combat(registry, cfg):
    engine = shaped(registry, cfg)
    engine.state.outcome = "victory"
    conclude(engine)
    assert wild_shape.form_id(engine.heroes["hero"]) is None


def test_multiattack_in_bear_form(registry, cfg):
    # медведь: два Разрыва +4, 1d6+2; d20 15, 15 -> оба попадания, d6 3, 3 -> 5 + 5
    rng = ScriptedRng(d20=[15, 15], d6=[3, 3])
    engine = shaped(registry, cfg, level=4, form="black_bear", rng=rng)
    assert "multiattack" in option_ids(engine, "hero")
    engine.perform("hero", "multiattack")
    assert creature(engine, "goblin_1").hp_current == 30


def test_sheet_and_narrator_see_form(registry, cfg):
    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    assert "В облике: Волк" in class_pool_texts(hero, registry)
    assert caster_extras(hero, registry)["wild_shape_form"] == "wolf"


def test_new_beasts_in_forms(registry):
    hero = build_hero("druid", 4, registry)
    beasts = wild_shape_beasts(hero, registry)
    assert {"ape", "crocodile", "giant_goat", "warhorse", "elk", "cat"} <= set(beasts)
    assert "hawk" not in beasts
    low = wild_shape_beasts(build_hero("druid", 2, registry), registry)
    assert "ape" not in low and "wolf" in low


def test_new_beast_poison_bite(registry, cfg):
    # гиг. паук-волк: укус +5, 1d4+3 колющего + 2d4 яда
    hero = druid_at(registry, forms=("giant_wolf_spider",))
    engine = fight(registry, cfg, [hero], ScriptedRng(d20=[15], d4=[2, 1, 1]))
    engine.perform("hero", "wild_shape:giant_wolf_spider")
    engine.perform("hero", "attack:укус:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 40 - 5 - 2


# --- Д5: Дикий спутник ---

def test_wild_companion_casts_find_familiar_for_a_charge(registry):
    from ai_dm.rules.cast_checks import default_cast_check_registry

    hero = build_hero("druid", 2, registry)
    spell = registry.get("spell", "find_familiar")
    checks = default_cast_check_registry()
    assert cast_problem(hero, spell, 1, True, registry, checks) is None
    hero.creature.resources[POOL].current = 0
    assert cast_problem(hero, spell, 1, True, registry, checks) is not None
    # за ячейку -- тоже можно
    assert cast_problem(hero, spell, 1, False, registry, checks) is None


# --- Д6: Помощь земли ---

def land_druid(registry, level=3):
    return druid_at(registry, level)


def two_goblins():
    return [mon(f"goblin_{n}", "goblin_warrior", "hall") for n in (1, 2)]


def test_lands_aid_damages_enemies_and_heals_ally(registry, cfg):
    # 2к6 = 3 + 4 = 7 некротического; гоблин 1 проваливает (d20 2), гоблин 2 спасается (d20 19) --
    # 3; лечение 2к6 = 2 + 2 союзнику
    ally = make_fighter(registry, "ally")
    rng = ScriptedRng(d6=[3, 4, 2, 2], d20=[2, 19])
    monsters = two_goblins()
    engine = fight(registry, cfg, [land_druid(registry), ally], rng, monsters)
    set_hp(engine, "ally", 3)
    option = {o.id: o for o in engine.available_actions("hero")}["lands_aid:hall"]
    assert option.cost == "action"
    engine.perform("hero", "lands_aid:hall")
    assert creature(engine, "goblin_1").hp_current == 33
    assert creature(engine, "goblin_2").hp_current == 37
    assert creature(engine, "ally").hp_current == 7
    hero = engine.heroes["hero"]
    assert hero.creature.resources[POOL].current == hero.creature.resources[POOL].max - 1
    assert engine.part("hero").turn.action is False


def test_lands_aid_needs_charge_and_subclass(registry, cfg):
    engine = fight(registry, cfg, [druid_at(registry, 2)])
    assert not any(i.startswith("lands_aid") for i in option_ids(engine, "hero"))
    hero = land_druid(registry)
    hero.creature.resources[POOL].current = 0
    engine = fight(registry, cfg, [hero])
    assert not any(i.startswith("lands_aid") for i in option_ids(engine, "hero"))


def test_lands_aid_save_uses_spell_dc(registry, cfg):
    # Сл 8 + 2 + Мдр 2 = 12: спас 10 + Тел гоблина 0 = 10 -- провал, полный урон
    rng = ScriptedRng(d6=[1, 1], d20=[10])
    engine = fight(registry, cfg, [land_druid(registry)], rng)
    assert spell_save_dc(engine.heroes["hero"], registry) == 12
    engine.perform("hero", "lands_aid:hall")
    assert creature(engine, "goblin_1").hp_current == 38


def test_lands_aid_dice_by_level(registry, cfg):
    engine = fight(registry, cfg, [land_druid(registry)])
    entry = [e for e in engine.heroes["hero"].sheet.classes if e.class_id == "druid"][0]
    for level, dice in ((3, "2d6"), (10, "3d6"), (14, "4d6")):
        entry.level = level
        assert druid.lands_aid_dice(engine, "hero") == dice


# --- Д7: Дикое возрождение ---

def test_resurgence_slot_to_charge_once_per_turn(registry, cfg):
    hero = druid_at(registry, 5)
    hero.creature.resources[POOL].current = 0
    engine = fight(registry, cfg, [hero])
    ids = option_ids(engine, "hero")
    assert "wild_resurgence:charge:1" in ids
    slots = hero.creature.resources["spell_slot:1"].current
    engine.perform("hero", "wild_resurgence:charge:1")
    assert hero.creature.resources[POOL].current == 1
    assert hero.creature.resources["spell_slot:1"].current == slots - 1
    hero.creature.resources[POOL].current = 0
    assert not any(i.startswith("wild_resurgence:charge") for i in option_ids(engine, "hero"))


def test_resurgence_no_slot_swap_while_charges_left(registry, cfg):
    engine = fight(registry, cfg, [druid_at(registry, 5)])
    assert not any(i.startswith("wild_resurgence:charge") for i in option_ids(engine, "hero"))


def test_resurgence_charge_to_slot_once_per_long_rest(registry, cfg):
    hero = druid_at(registry, 5)
    engine = fight(registry, cfg, [hero])
    slots = hero.creature.resources["spell_slot:1"].current
    engine.perform("hero", "wild_resurgence:slot")
    assert hero.creature.resources["spell_slot:1"].current == slots + 1
    assert hero.creature.resources["wild_resurgence"].current == 0
    assert "wild_resurgence:slot" not in option_ids(engine, "hero")


def test_no_resurgence_before_5(registry, cfg):
    hero = druid_at(registry, 4)
    hero.creature.resources[POOL].current = 0
    engine = fight(registry, cfg, [hero])
    assert not any(i.startswith("wild_resurgence") for i in option_ids(engine, "hero"))


# --- О2: авто-герой ---

def test_auto_druid_takes_sturdiest_form(registry, cfg):
    engine = fight(registry, cfg, [druid_at(registry, 4)])
    options = engine.available_actions("hero")
    assert AutoHeroController(engine).pick_own(options, "hero") == "wild_shape:black_bear"


def test_auto_druid_lands_aid_on_two_enemies(registry, cfg):
    engine = fight(registry, cfg, [land_druid(registry)], monsters=two_goblins())
    options = engine.available_actions("hero")
    assert AutoHeroController(engine).pick_own(options, "hero") == "lands_aid:hall"


def test_auto_druid_shapes_when_one_enemy(registry, cfg):
    engine = fight(registry, cfg, [land_druid(registry)])
    options = engine.available_actions("hero")
    assert AutoHeroController(engine).pick_own(options, "hero").startswith("wild_shape:")


def test_grid_has_new_classes():
    assert {"bard", "druid", "sorcerer"} <= set(CLASSES)


def test_grid_sorcerer_has_attack_cantrip(registry):
    hero = build_hero("sorcerer", 1, registry)
    assert "fire_bolt" in hero.sheet.spells_known["sorcerer"]


def test_menu_knows_druid_kinds():
    for kind in ("wild_shape", "wild_shape_end", "lands_aid", "wild_resurgence"):
        assert kind in RANK_BY_KIND
    for kind in ("wild_shape_end", "lands_aid", "wild_resurgence"):
        assert kind in CATEGORY_BY_KIND
    assert ("Дикий облик ▸", "wild_shape") in GROUPS


# --- BACKLOG 308: только гуманоиды ---

def test_hold_person_only_on_humanoids(registry, cfg):
    hero = build_hero("sorcerer", 3, registry)
    hero.sheet.spells_prepared["sorcerer"].append("hold_person")
    hero.sheet.spells_known["sorcerer"].append("hold_person")
    monsters = [mon("goblin_1", "goblin_warrior", "hall"), mon("guard_1", "guard", "hall")]
    engine = fight(registry, cfg, [hero], monsters=monsters)
    holds = [i for i in option_ids(engine, "hero") if i.startswith("cast:hold_person:2:")]
    assert holds and all("goblin_1" not in i for i in holds)
    assert any("guard_1" in i for i in holds)


def test_person_spells_are_humanoid_only(registry):
    for spell_id in ("hold_person", "charm_person", "calm_emotions"):
        assert registry.get("spell", spell_id).target_types == ["humanoid"]


# --- ворота К5: ветки покрытия ---

def test_beast_is_the_form_statblock(registry, cfg):
    engine = fight(registry, cfg, [druid_at(registry)])
    assert druid.beast(engine, "hero") is None
    engine.perform("hero", "wild_shape:wolf")
    assert druid.beast(engine, "hero").id == "wolf"


def test_lands_aid_skips_zones_beyond_60_ft(registry, cfg):
    from combat_kit import make_line

    hero = land_druid(registry)
    monsters = [mon("goblin_1", "goblin_warrior", "z2"), mon("goblin_2", "goblin_warrior", "z3")]
    engine = make_engine(
        registry, cfg, heroes=[(hero, "z0")], monsters=monsters, zones=make_line(4),
    )
    assert druid.lands_aid_zones(engine, "hero") == ["z2"]


# --- mutmut К5: друид ---

def test_lands_aid_events_log_and_charge(registry, cfg):
    ally = make_fighter(registry, "ally")
    hero = land_druid(registry)
    hero.creature.resources[POOL].current = 3
    rng = ScriptedRng(d6=[3, 4, 2, 2], d20=[2, 19])
    engine = fight(registry, cfg, [hero, ally], rng, two_goblins())
    set_hp(engine, "ally", 3)
    events = engine.perform("hero", "lands_aid:hall")
    assert hero.creature.resources[POOL].current == 2
    attacks = [e.data for e in events if e.type == "attack"]
    assert attacks == [
        {"attacker": "hero", "target": "goblin_1", "weapon": "lands_aid", "mode": "spell",
         "outcome": "auto", "damage": 7},
        {"attacker": "hero", "target": "goblin_2", "weapon": "lands_aid", "mode": "spell",
         "outcome": "auto", "damage": 3},
    ]
    log = engine.state.log
    assert f"{engine.name('hero')}: Помощь земли" in log
    assert "  Урон (Помощь земли): 2d6 (3, 4) = 7 некротический" in log
    assert f"  {engine.name('goblin_1')}: {engine.hp_text('goblin_1')}" in log
    assert "  Лечение (Помощь земли): 2d6 (2, 2) = 4" in log
    assert f"  {engine.name('ally')} восстанавливает 4: {engine.hp_text('ally')}" in log


def test_lands_aid_kill_credits_the_druid(registry, cfg):
    engine = fight(registry, cfg, [land_druid(registry)], ScriptedRng(d6=[3, 4], d20=[2]))
    set_hp(engine, "goblin_1", 3)
    events = engine.perform("hero", "lands_aid:hall")
    assert engine.part("goblin_1").status == "dead"
    assert engine.part("goblin_1").last_hit_by == "hero"
    died = [e.data for e in events if e.type == "monster_died"]
    assert [d["by"] for d in died] == ["hero"]


def test_lands_aid_damage_is_necrotic(registry, cfg):
    from combat_kit import custom_registry

    immune = custom_registry(registry, goblin_warrior={"damage_immunities": ["necrotic"]})
    engine = fight(immune, cfg, [land_druid(immune)], ScriptedRng(d6=[3, 4], d20=[2]))
    engine.perform("hero", "lands_aid:hall")
    assert creature(engine, "goblin_1").hp_current == 40


def test_lands_aid_heal_log_and_label(registry, cfg):
    ally = make_fighter(registry, "ally")
    engine = fight(registry, cfg, [land_druid(registry), ally], ScriptedRng(d6=[3, 4]))
    set_hp(engine, "ally", 1)
    druid.lands_aid_heal(engine, "hero", "hall", "2d6")
    assert "  Лечение (Помощь земли): 2d6 (3, 4) = 7" in engine.state.log
    line = f"  {engine.name('ally')} восстанавливает 7: {engine.hp_text('ally')}"
    assert line in engine.state.log


def test_lands_aid_heal_of_one_point_raises_a_downed_ally(registry, cfg):
    ally = make_fighter(registry, "ally")
    engine = fight(registry, cfg, [land_druid(registry), ally], ScriptedRng(d6=[1]))
    set_hp(engine, "ally", 0)
    engine.part("ally").status = "down"
    druid.lands_aid_heal(engine, "hero", "hall", "1d6")
    assert creature(engine, "ally").hp_current == 1
    assert engine.part("ally").status == "active"


def test_heal_target_is_lowest_share_of_hit_points(registry, cfg):
    first = make_fighter(registry, "ally_a")
    second = make_fighter(registry, "ally_b")
    engine = fight(registry, cfg, [land_druid(registry), first, second])
    creature(engine, "ally_a").hp_max = 10
    set_hp(engine, "ally_a", 5)
    creature(engine, "ally_b").hp_max = 40
    set_hp(engine, "ally_b", 3)
    assert druid.heal_target(engine, "hero", "hall") == "ally_b"


def test_lands_aid_option_label_names_the_zone(registry, cfg):
    hero = land_druid(registry)
    engine = fight(registry, cfg, [hero])
    option = {o.id: o for o in engine.available_actions("hero")}["lands_aid:hall"]
    left = hero.creature.resources[POOL].current
    assert option.label == f"Помощь земли → Центр зала (заряд облика, осталось {left})"


def test_drop_form_removes_only_the_form_effect(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    engine = shaped(registry, cfg)
    hero = engine.heroes["hero"]
    keep = [
        ActiveEffect(id="wild_shape", source="hero", kind="flag"),
        ActiveEffect(id="other", source="hero", kind="form"),
    ]
    hero.creature.active_effects.extend(keep)
    wild_shape.drop_form(hero)
    assert hero.creature.active_effects == keep


def test_shape_spends_exactly_one_charge(registry, cfg):
    hero = druid_at(registry)
    hero.creature.resources[POOL].current = 3
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_shape:wolf")
    assert hero.creature.resources[POOL].current == 2


def test_shape_with_equal_temp_hp_keeps_their_expiry(registry, cfg):
    from ai_dm.state.creature import Expiry

    hero = druid_at(registry, 2)
    hero.creature.hp_temp = 2
    hero.creature.hp_temp_expires = Expiry(kind="seconds", value=999)
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_shape:wolf")
    assert hero.creature.hp_temp_expires == Expiry(kind="seconds", value=999)


def test_shape_with_new_temp_hp_clears_their_expiry(registry, cfg):
    from ai_dm.state.creature import Expiry

    hero = druid_at(registry, 3)
    hero.creature.hp_temp = 1
    hero.creature.hp_temp_expires = Expiry(kind="seconds", value=999)
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_shape:wolf")
    assert hero.creature.hp_temp == 3
    assert hero.creature.hp_temp_expires is None


def test_end_form_log_names_the_beast(registry, cfg):
    engine = shaped(registry, cfg)
    name = registry.get("monster", "wolf").name
    engine.part("hero").turn.bonus = True
    engine.perform("hero", "wild_shape_end")
    assert f"{engine.name('hero')}: Дикий облик ({name}) кончается — бонусным действием" \
        in engine.state.log


def test_resurgence_to_charge_log(registry, cfg):
    hero = druid_at(registry, 5)
    hero.creature.resources[POOL].current = 0
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_resurgence:charge:1")
    assert f"{engine.name('hero')}: Дикое возрождение — ячейка 1 круга → заряд облика" \
        in engine.state.log


def test_resurgence_to_slot_spends_one_charge_and_logs(registry, cfg):
    hero = druid_at(registry, 5)
    hero.creature.resources[POOL].current = 3
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_resurgence:slot")
    assert hero.creature.resources[POOL].current == 2
    assert f"{engine.name('hero')}: Дикое возрождение — заряд облика → ячейка 1 круга" \
        in engine.state.log


def test_resurgence_to_slot_creates_missing_pool_beyond_max(registry, cfg):
    hero = druid_at(registry, 5)
    del hero.creature.resources["spell_slot:1"]
    engine = fight(registry, cfg, [hero])
    engine.perform("hero", "wild_resurgence:slot")
    pool = hero.creature.resources["spell_slot:1"]
    assert (pool.current, pool.max) == (1, 0)


def test_lands_aid_heal_raises_a_downed_ally(registry, cfg):
    ally = make_fighter(registry, "ally")
    engine = fight(registry, cfg, [land_druid(registry), ally], ScriptedRng(d6=[3, 4]))
    set_hp(engine, "ally", 0)
    engine.part("ally").status = "down"
    druid.lands_aid_heal(engine, "hero", "hall", "2d6")
    assert creature(engine, "ally").hp_current == 7
    assert engine.part("ally").status == "active"
