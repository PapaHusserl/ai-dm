# К6 П3 (docs/plan-k6.md, П2, П5–П9, решения 1, 2, 6, 8): паладин в бою.
#   Паладин 5 ур. из сетки (build_hero): Сил 19 (+4), Хар 14 (+2), мастерство +3 -> длинный меч +7,
#   1d8+4 (со щитом); ячейки 4 x 1 и 2 x 2 круга, пулы кары и скакуна по 1, канал 2, руки 25.
#   Воин-гоблин: КД 15, HP 40 в тестах, скимитар +4, 1d6+2.
#   Кара -- вопрос меню после попадания рукопашной (окно до другого пункта или конца хода).
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    hp,
    make_engine,
    mon,
    option_ids,
    set_hp,
    turn,
)
from test_cast_p3a_effects import AT_WIZ, shield_engine

from ai_dm.combat.actions import paladin
from ai_dm.combat.controllers import AutoHeroController, ScriptedController
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.hero_options import class_spells
from ai_dm.state.creature import AppliedCondition
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND
from ai_dm.ui.menu_rows import RANK_BY_KIND

HIT = "attack:longsword:goblin_1"


def paladin_hero(registry, level=5, prepared=()):
    hero = build_hero("paladin", level, registry)
    hero.id = "pal"
    # без Свирепого атакующего: одна кость урона оружием
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    hero.sheet.prepared_of().extend(prepared)
    return hero


def engine_of(registry, cfg, rng=None, hero=None, monster="goblin_warrior", **kwargs):
    hero = hero or paladin_hero(registry)
    engine = make_engine(
        registry, cfg, heroes=[hero], monsters=[mon("goblin_1", monster, "hall")],
        rng=rng or ScriptedRng(), **kwargs,
    )
    set_hp(engine, "goblin_1", 40)
    return engine


def res(engine, name):
    return engine.heroes["pal"].creature.resources[name].current


def smites(engine):
    return [i for i in option_ids(engine, "pal") if i.startswith("smite")]


# окно кары (решение 1)

def test_hit_asks_for_a_smite(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    assert smites(engine) == []
    engine.perform("pal", HIT)
    assert smites(engine) == [
        "smite:divine_smite:free", "smite:divine_smite:1", "smite:divine_smite:2", "smite_skip",
    ]


def test_miss_does_not_ask(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[2]))
    engine.perform("pal", HIT)
    assert smites(engine) == []


def test_ranged_hit_does_not_ask(registry, cfg):
    # дальнобойная рядом с врагом -- с помехой (два d20)
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15, 15], d6=[3]))
    engine.perform("pal", "attack:javelin_thrown:goblin_1")
    assert smites(engine) == []


def test_divine_smite_with_a_slot(registry, cfg):
    # 5 + 4 мечом, 3 + 3 карой
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5, 3, 3]))
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:divine_smite:1")
    assert hp(engine, "goblin_1") == 40 - 9 - 6
    assert res(engine, "spell_slot:1") == 3 and res(engine, "paladins_smite") == 1
    assert turn(engine, "pal").bonus is False
    assert smites(engine) == []


def test_free_smite_spends_the_pool_not_a_slot(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5, 3, 3]))
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:divine_smite:free")
    assert res(engine, "paladins_smite") == 0 and res(engine, "spell_slot:1") == 4
    assert hp(engine, "goblin_1") == 25


def test_second_circle_adds_a_die(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5, 2, 2, 2]))
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:divine_smite:2")
    assert hp(engine, "goblin_1") == 40 - 9 - 6
    assert res(engine, "spell_slot:2") == 1


def test_crit_doubles_smite_dice(registry, cfg):
    # крит: меч 2d8, кара 4d8
    engine = engine_of(registry, cfg, ScriptedRng(d20=[20], d8=[1, 1, 2, 2, 2, 2]))
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:divine_smite:1")
    assert hp(engine, "goblin_1") == 40 - 6 - 8


def test_undead_take_an_extra_die(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[19], d8=[5, 3, 3, 4]), monster="zombie")
    engine.perform("pal", HIT)
    before = hp(engine, "goblin_1")
    engine.perform("pal", "smite:divine_smite:1")
    assert before - hp(engine, "goblin_1") == 10


def test_another_option_closes_the_window(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    engine.perform("pal", HIT)
    engine.perform("pal", "divine_sense")
    assert smites(engine) == []


def test_skip_closes_the_window_without_cost(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    engine.perform("pal", HIT)
    engine.perform("pal", "smite_skip")
    assert smites(engine) == [] and turn(engine, "pal").bonus is True


def test_no_smite_without_the_bonus_action(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    turn(engine, "pal").bonus = False
    engine.perform("pal", HIT)
    assert smites(engine) == []


def test_opportunity_hit_opens_no_window(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    engine.state.turn_index = 1
    engine.perform("pal", HIT)
    engine.state.turn_index = 0
    assert smites(engine) == []


def test_searing_smite_burns_until_a_save(registry, cfg):
    hero = paladin_hero(registry, prepared=["searing_smite"])
    rng = ScriptedRng(d20=[15, 2, 18], d8=[5], d6=[3, 2, 2])
    engine = engine_of(registry, cfg, rng, hero=hero)
    engine.perform("pal", HIT)
    assert "smite:searing_smite:1" in smites(engine)
    engine.perform("pal", "smite:searing_smite:1")
    assert hp(engine, "goblin_1") == 40 - 9 - 3
    engine.burn("goblin_1")
    engine.burn("goblin_1")
    assert hp(engine, "goblin_1") == 28 - 2 - 2
    assert not [e for e in creature(engine, "goblin_1").active_effects if e.kind == "burn"]


def test_shining_smite_gives_advantage_against_the_target(registry, cfg):
    hero = paladin_hero(registry, prepared=["shining_smite"])
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5], d6=[1, 1]), hero=hero)
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:shining_smite:2")
    [glow] = [e for e in creature(engine, "goblin_1").active_effects if e.id == "shining_smite"]
    assert glow.params["mode"] == "advantage" and glow.params["side"] == "target"
    assert engine.heroes["pal"].creature.concentration.spell_id == "shining_smite"


# Наложение рук (П2)

def test_lay_on_hands_heals_from_the_pool(registry, cfg):
    engine = engine_of(registry, cfg)
    engine.heroes["pal"].creature.hp_current = 20
    missing = engine.heroes["pal"].creature.hp_max - 20
    engine.perform("pal", "lay_on_hands:pal")
    assert engine.heroes["pal"].creature.hp_current == engine.heroes["pal"].creature.hp_max
    assert res(engine, "lay_on_hands") == 25 - missing
    assert turn(engine, "pal").bonus is False


def test_lay_on_hands_cures_poison_for_5(registry, cfg):
    engine = engine_of(registry, cfg)
    engine.heroes["pal"].creature.conditions.append(AppliedCondition(id="poisoned", source="x"))
    engine.perform("pal", "lay_on_hands_cure:pal")
    assert not engine.heroes["pal"].creature.conditions
    assert res(engine, "lay_on_hands") == 20


def test_lay_on_hands_needs_a_wound(registry, cfg):
    engine = engine_of(registry, cfg)
    assert not [i for i in option_ids(engine, "pal") if i.startswith("lay_on_hands")]


# канал (П6, П7)

def test_divine_sense_spends_a_charge(registry, cfg):
    engine = engine_of(registry, cfg, monster="zombie")
    engine.perform("pal", "divine_sense")
    assert res(engine, "channel_divinity") == 1
    assert "Божественное чувство — Воин-гоблин (undead)" in "\n".join(engine.state.log)
    assert "divine_sense" not in option_ids(engine, "pal")


def test_sacred_weapon_adds_charisma_and_radiant(registry, cfg):
    # 13 + 7 + 2 = 22; без оружия 20
    engine = engine_of(registry, cfg, ScriptedRng(d20=[13], d8=[5]))
    engine.perform("pal", "sacred_weapon:radiant")
    assert res(engine, "channel_divinity") == 1
    engine.perform("pal", HIT)
    log = "\n".join(engine.state.log)
    assert "Священное оружие" in log and "излуч" in log
    assert hp(engine, "goblin_1") == 31


def test_channel_needs_the_subclass_level(registry, cfg):
    engine = engine_of(registry, cfg, hero=paladin_hero(registry, level=2))
    ids = option_ids(engine, "pal")
    assert "divine_sense" not in ids and not [i for i in ids if i.startswith("sacred")]


# Доп. атака (П8)

def test_extra_attack_at_level_5(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[2, 2]))
    engine.perform("pal", HIT)
    assert turn(engine, "pal").attacks_left == 1
    engine.perform("pal", HIT)
    assert turn(engine, "pal").attacks_left == 0


# скакун (П9, решение 2)

def test_free_steed_joins_after_the_hero_and_attacks(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[18], d8=[4]))
    engine.perform("pal", "find_steed:free")
    steed = "minion:0:otherworldly_steed"
    assert res(engine, "faithful_steed") == 0
    assert engine.state.initiative_order[:2] == ["pal", steed]
    engine.state.turn_index = 1
    engine.step()
    assert hp(engine, "goblin_1") == 40 - 6
    assert engine.heroes["pal"].minions[0].monster_id == "otherworldly_steed"


def test_recast_replaces_the_steed(registry, cfg):
    engine = engine_of(registry, cfg)
    engine.perform("pal", "find_steed:free")
    turn(engine, "pal").action = True
    engine.perform("pal", "find_steed:2")
    statuses = [p.status for p in engine.state.participants if p.ref.startswith("minion:")]
    assert statuses == ["fled", "active"]
    assert res(engine, "spell_slot:2") == 1


def test_no_steed_before_level_5(registry, cfg):
    engine = engine_of(registry, cfg, hero=paladin_hero(registry, level=4))
    assert not [i for i in option_ids(engine, "pal") if i.startswith("find_steed")]


# Адское возмездие -- вопрос (решение 6)

def test_rebuke_refused_by_the_controller(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[3])
    controllers = {"wiz": ScriptedController(["keep"])}
    engine = shield_engine(registry, cfg, rng, "hellish_rebuke", controllers=controllers)
    engine.perform("goblin_1", AT_WIZ)
    assert hp(engine, "goblin_1") == 30
    assert engine.controllers["wiz"].seen[0].options == ["hellish_rebuke:1", "keep"]


def test_rebuke_toggle_answers_in_advance(registry, cfg):
    # решение 9 (П4): игрок по умолчанию не отвечает; переключатель -- отвечать и обратно
    from ai_dm.combat.actions import rebuke
    from ai_dm.game.controllers import PlayerController

    engine = shield_engine(registry, cfg, ScriptedRng(), "hellish_rebuke")
    engine.controllers["wiz"] = PlayerController([])
    assert rebuke.wants(engine, "wiz", "goblin_1", 1) is False
    labels = {o.id: o.label for o in engine.available_actions("wiz")}
    assert labels["rebuke_toggle"] == "Адское возмездие: отвечать"
    engine.perform("wiz", "rebuke_toggle")
    assert rebuke.wants(engine, "wiz", "goblin_1", 1) is True
    labels = {o.id: o.label for o in engine.available_actions("wiz")}
    assert labels["rebuke_toggle"] == "Адское возмездие: не отвечать"
    engine.perform("wiz", "rebuke_toggle")
    assert rebuke.wants(engine, "wiz", "goblin_1", 1) is False


def test_rebuke_toggle_only_with_the_spell(registry, cfg):
    engine = shield_engine(registry, cfg, ScriptedRng())
    assert "rebuke_toggle" not in option_ids(engine, "wiz")
    assert "rebuke_toggle" in option_ids(
        shield_engine(registry, cfg, ScriptedRng(), "hellish_rebuke"), "wiz"
    )


def test_player_controller_is_not_asked(registry, cfg):
    # игрок отвечает заранее переключателем (по умолчанию -- нет, решение 9): его контроллер
    # не спрашивают, шаги не тратятся
    from ai_dm.combat.actions import rebuke
    from ai_dm.game.controllers import PlayerController

    engine = shield_engine(registry, cfg, ScriptedRng(), "hellish_rebuke")
    player = PlayerController(["dash"])
    engine.controllers["wiz"] = player
    assert rebuke.wants(engine, "wiz", "goblin_1", 1) is False
    assert player.steps == ["dash"]


# авто-герой (О2)

def test_auto_paladin_smites_free_first(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    engine.perform("pal", HIT)
    options = engine.available_actions("pal")
    assert AutoHeroController(engine).choose_turn(options, "pal") == "smite:divine_smite:free"


def test_auto_paladin_smites_with_the_lowest_slot(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    engine.heroes["pal"].creature.resources["paladins_smite"].current = 0
    engine.perform("pal", HIT)
    options = engine.available_actions("pal")
    assert AutoHeroController(engine).choose_turn(options, "pal") == "smite:divine_smite:1"


def test_auto_paladin_heals_itself_when_hurt(registry, cfg):
    engine = engine_of(registry, cfg)
    engine.heroes["pal"].creature.hp_current = 10
    options = engine.available_actions("pal")
    assert AutoHeroController(engine).choose_turn(options, "pal") == "lay_on_hands:pal"


# решение 8, меню

def test_divine_smite_is_not_a_creation_choice(registry):
    ids = [s.id for s in class_spells(registry, "paladin", 1)]
    assert "divine_smite" not in ids and "searing_smite" in ids


@pytest.mark.parametrize("kind", [
    "smite", "smite_skip", "lay_on_hands", "divine_sense", "sacred_weapon", "find_steed",
    "rebuke_toggle",
])
def test_menu_knows_paladin_kinds(kind):
    assert CATEGORY_BY_KIND[kind] == "free" and kind in RANK_BY_KIND


def test_window_helpers_ignore_monsters(registry, cfg):
    engine = engine_of(registry, cfg)
    paladin.close_window(engine, "goblin_1")
    assert paladin.smite_options(engine, "goblin_1") == []


# добор покрытия К6: краевые случаи

def test_no_smite_on_a_killed_target(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]))
    set_hp(engine, "goblin_1", 3)
    engine.perform("pal", HIT)
    assert smites(engine) == []


def test_searing_smite_does_not_burn_a_corpse(registry, cfg):
    hero = paladin_hero(registry, prepared=["searing_smite"])
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5], d6=[3]), hero=hero)
    set_hp(engine, "goblin_1", 10)
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:searing_smite:1")
    assert engine.part("goblin_1").status == "dead"
    assert not [e for e in creature(engine, "goblin_1").active_effects if e.kind == "burn"]


def test_auto_paladin_skips_other_smites(registry, cfg):
    hero = paladin_hero(registry, prepared=["searing_smite"])
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5]), hero=hero)
    engine.perform("pal", HIT)
    options = [
        o for o in engine.available_actions("pal")
        if not (o.kind == "smite" and o.params["spell"] == "divine_smite")
    ]
    assert "smite:searing_smite:1" in {o.id for o in options}
    assert paladin.auto_pick(engine, options, "pal") == "smite_skip"


def test_lay_on_hands_with_an_empty_pool(registry, cfg):
    engine = engine_of(registry, cfg)
    engine.heroes["pal"].creature.hp_current = 10
    engine.heroes["pal"].creature.resources["lay_on_hands"].current = 0
    assert not [i for i in option_ids(engine, "pal") if i.startswith("lay_on_hands")]


def test_sacred_weapon_needs_a_weapon_in_hand(registry, cfg):
    hero = paladin_hero(registry)
    hero.equipped.main_hand = None
    engine = engine_of(registry, cfg, hero=hero)
    assert not [i for i in option_ids(engine, "pal") if i.startswith("sacred")]


def test_sacred_weapon_with_weapon_damage_keeps_its_type(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[13], d8=[5]))
    engine.perform("pal", "sacred_weapon:normal")
    engine.perform("pal", HIT)
    log = "\n".join(engine.state.log)
    assert "Священное оружие" in log and "излуч" not in log.split("клинок светится")[-1]
    assert hp(engine, "goblin_1") == 31


def test_recast_steed_keeps_other_minions(registry, cfg):
    from ai_dm.state.hero import Minion

    hero = paladin_hero(registry)
    hero.minions.append(Minion(monster_id="skeleton", spell_id="animate_dead", hp_current=13))
    engine = engine_of(registry, cfg, hero=hero)
    engine.perform("pal", "find_steed:free")
    assert hero.minions[0].hp_current == 13


# выжившие мутанты К6: кара -- лог, события, бонус нежити

def smite_events(registry, cfg, hp_left=40):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d8=[5, 3, 3]))
    set_hp(engine, "goblin_1", hp_left)
    engine.perform("pal", HIT)
    return engine, engine.perform("pal", "smite:divine_smite:1")


def test_smite_logs_the_cast(registry, cfg):
    engine, _ = smite_events(registry, cfg)
    assert "Аделина: Божественная кара (1 круг) → Воин-гоблин" in engine.state.log


def test_smite_logs_the_damage_roll_with_label_and_type(registry, cfg):
    engine, _ = smite_events(registry, cfg)
    assert "  Урон (Божественная кара): 2d8 (3, 3) = 6 излучением" in engine.state.log


def test_smite_logs_the_target_hp(registry, cfg):
    engine, _ = smite_events(registry, cfg)
    assert engine.state.log[-1] == "  Воин-гоблин: HP 25/10"


def test_smite_returns_the_attack_event(registry, cfg):
    _, events = smite_events(registry, cfg)
    assert events[0].type == "attack"
    assert events[0].data == {
        "attacker": "pal", "target": "goblin_1", "weapon": "divine_smite", "mode": "spell",
        "outcome": "auto", "damage": 6,
    }


def test_smite_kill_keeps_the_attack_event_and_credits_the_hero(registry, cfg):
    _, events = smite_events(registry, cfg, hp_left=12)
    assert [e.type for e in events[:2]] == ["attack", "monster_died"]
    assert events[1].data["by"] == "pal"


def test_undead_bonus_die_does_not_grow_with_the_slot(registry, cfg):
    # 5 + 4 мечом, 3d8 карой 2 круга (6), +1d8 нежити (4) без роста
    engine = engine_of(
        registry, cfg, ScriptedRng(d20=[19], d8=[5, 2, 2, 2, 4]), monster="zombie"
    )
    engine.perform("pal", HIT)
    before = hp(engine, "goblin_1")
    engine.perform("pal", "smite:divine_smite:2")
    assert before - hp(engine, "goblin_1") == 10


def test_crit_fire_smite_bypasses_undead_fortitude(registry, cfg):
    # крит -- Стойкость нежити не работает (огонь не излучение): зомби добит карой
    hero = paladin_hero(registry, prepared=["searing_smite"])
    rng = ScriptedRng(d20=[20, 20], d8=[1, 1], d6=[6, 6])
    engine = engine_of(registry, cfg, rng, hero=hero, monster="zombie")
    set_hp(engine, "goblin_1", 16)
    engine.perform("pal", HIT)
    engine.perform("pal", "smite:searing_smite:1")
    assert engine.part("goblin_1").status == "dead"
