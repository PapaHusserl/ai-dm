# Шаг 262, П4: засады (docs/plan-262.md, «Тесты» П4; «Решения» п. 18, 19, 26).
# Ожидаемый API (предположение доебы, вопрос к папе/кабану -- плану сигнатур не дал):
#   Location.garrison: [GarrisonEntry(monster_id, count)] у враждебной локации. Первый вход
#   (rules.hidden.enter) при непустом гарнизоне ставит Hidden.ambush = Ambush(stealth, noticed):
#   один бросок d20 движка (ctx.add_roll(..., engine=True)) + бонус отряда; бонус монстра --
#   Monster.skills["stealth"], нет ключа -- модификатор Ловкости; в отряде -- худший (Р12 = 1).
#   noticed: passive >= stealth -- замечена (Р34 = 1, равенство -- замечена), passive < stealth --
#   нет. Бой, давший застигнутость, ставит ambush.noticed = True (Р35 = 1): следующие бои без
#   помехи. Гарнизон у невраждебной локации засады не даёт: hidden остаётся None, бросков нет.
#   Повторный вход не перебрасывает. start_combat: initiated_by="enemies" при Hidden.ambush с
#   noticed False -- Participant героя surprised=True и строка в log Decision
#   «Засада: <имя героя> застигнут врасплох — помеха на инициативу»; иначе surprised False.
import pytest
from protocol_kit import ScriptedRng, combat_request, goblin, make_ctx, req

from ai_dm.protocol.apply import apply
from ai_dm.rules import hidden
from ai_dm.rules.derived import passive_perception
from ai_dm.state.world import Ambush, GarrisonEntry, Hidden


def garrison_ctx(registry, cfg, garrison, *, d20=(11,), passive=13):
    # враждебный «Лес» с гарнизоном; ловушки пака заданы, чтобы не бросать к6
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=list(d20)))
    forest = ctx.bundle.world.locations["forest"]
    forest.hostile = True
    forest.traps = ["poisoned_needle"]
    forest.garrison = [GarrisonEntry(monster_id=m, count=n) for m, n in garrison]
    if passive is not None:
        set_passive(ctx, passive)
    return ctx


def set_passive(ctx, target):
    for score in range(1, 31):
        ctx.hero.sheet.abilities["wis"] = score
        if passive_perception(ctx.hero, ctx.registry) == target:
            return
    raise AssertionError(f"пассивную {target} не набрать")


def forest(ctx):
    return ctx.bundle.world.locations["forest"]


def ambush(ctx):
    return forest(ctx).hidden.ambush


# бросок и бонус

def test_first_entry_fills_ambush(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)])
    hidden.enter(ctx, "forest")
    assert ambush(ctx) is not None


def test_one_stealth_roll_per_entry(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)])
    hidden.enter(ctx, "forest")
    assert ctx.rng.left("d20") == 0
    assert len(ctx.rolls) == 1


def test_reentry_does_not_reroll_ambush(registry, cfg):
    # второй бросок в очереди -- 20: пересчёт был бы виден
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=(11, 20))
    hidden.enter(ctx, "forest")
    hidden.enter(ctx, "forest", "vale")
    assert ambush(ctx).stealth == 17
    assert ctx.rng.left("d20") == 1


def test_goblin_stealth_uses_data_bonus_not_dex(registry, cfg):
    # +6 из данных, не +2 от Ловкости 15
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=(11,))
    hidden.enter(ctx, "forest")
    assert ambush(ctx).stealth == 17


def test_monster_without_stealth_uses_dex_modifier(registry, cfg):
    # zombie: Ловкость 6 -> -2
    ctx = garrison_ctx(registry, cfg, [("zombie", 2)], d20=(11,))
    hidden.enter(ctx, "forest")
    assert ambush(ctx).stealth == 9


def test_mixed_garrison_rolls_with_worst_bonus(registry, cfg):
    # goblin_warrior +6 и zombie -2: бросок идёт с -2
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 1), ("zombie", 1)], d20=(11,))
    hidden.enter(ctx, "forest")
    assert ambush(ctx).stealth == 9


def test_no_garrison_means_no_ambush_and_no_roll(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [], d20=())
    hidden.enter(ctx, "forest")
    assert ambush(ctx) is None
    assert ctx.rolls == {}


def test_stealth_roll_is_an_engine_roll(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)])
    hidden.enter(ctx, "forest")
    ref = next(iter(ctx.rolls))
    assert ref in ctx.engine_rolls


def test_stealth_roll_is_a_dexterity_stealth_check(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)])
    hidden.enter(ctx, "forest")
    result = next(iter(ctx.rolls.values()))
    assert result.log.text == "Скрытность (Лов): d20 (11) + 6 = 17"


def test_engine_stealth_roll_is_not_accepted_as_failed_roll_ref(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)])
    ctx.hero.location_id = "forest"
    hidden.enter(ctx, "forest")
    ref = next(iter(ctx.rolls))
    decision = apply(ctx, req("trap_trigger", trap_id="t1", failed_roll_ref=ref))
    assert decision.status != "accepted"
    assert forest(ctx).hidden.traps[0].state == "hidden"


# замеченность

def test_stealth_17_against_passive_13_is_not_noticed(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=(11,), passive=13)
    hidden.enter(ctx, "forest")
    assert ambush(ctx).noticed is False


def test_stealth_12_against_passive_13_is_noticed(registry, cfg):
    # zombie -2, к20 = 14 -> 12
    ctx = garrison_ctx(registry, cfg, [("zombie", 1)], d20=(14,), passive=13)
    hidden.enter(ctx, "forest")
    assert ambush(ctx).stealth == 12
    assert ambush(ctx).noticed is True


def test_stealth_13_equal_to_passive_13_is_noticed(registry, cfg):
    # goblin_warrior +6, к20 = 7 -> 13
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=(7,), passive=13)
    hidden.enter(ctx, "forest")
    assert ambush(ctx).stealth == 13
    assert ambush(ctx).noticed is True


def test_garrison_in_non_hostile_location_gives_no_ambush_and_no_roll(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=())
    forest(ctx).hostile = False
    hidden.enter(ctx, "forest")
    assert forest(ctx).hidden is None
    assert ctx.rolls == {}


# start_combat

def combat_ctx(registry, cfg, stealth, noticed, garrison=()):
    ctx = make_ctx(registry, cfg)
    ctx.hero.location_id = "forest"
    forest(ctx).garrison = [GarrisonEntry(monster_id=m, count=1) for m in garrison]
    forest(ctx).hidden = Hidden(level=1, ambush=Ambush(stealth=stealth, noticed=noticed))
    return ctx


def zombie(ref):
    return {"ref": ref, "monster_id": "zombie", "zone": "hall", "group": "goblins"}


def start(ctx, initiated_by, enemies=None):
    enemies = enemies if enemies is not None else [goblin("g1")]
    groups = [{"id": "goblins", "leader": enemies[0]["ref"], "intent": "kill"}]
    request = combat_request(enemies=enemies, groups=groups, initiated_by=initiated_by)
    decision = apply(ctx, request)
    # бой обязан стартовать: иначе проверки после него проходят впустую
    assert ctx.bundle.session.active_combat is not None, decision
    return decision


def hero_part(ctx):
    state = ctx.bundle.session.active_combat
    return next(p for p in state.participants if p.ref == ctx.hero.id)


def surprise_line(ctx):
    return f"Засада: {ctx.hero.name} застигнут врасплох — помеха на инициативу"


def test_combat_hero_participant_carries_hero_name(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False)
    start(ctx, "enemies")
    assert hero_part(ctx).name == ctx.hero.name


def test_enemy_combat_with_unnoticed_ambush_surprises_hero(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False)
    start(ctx, "enemies")
    assert hero_part(ctx).surprised is True


def test_enemy_combat_with_unnoticed_ambush_logs_the_line(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False)
    decision = start(ctx, "enemies")
    assert surprise_line(ctx) in decision.log


def test_enemy_combat_with_noticed_ambush_does_not_surprise(registry, cfg):
    ctx = combat_ctx(registry, cfg, 12, True)
    start(ctx, "enemies")
    assert hero_part(ctx).surprised is False


def test_enemy_combat_with_noticed_ambush_has_no_line(registry, cfg):
    ctx = combat_ctx(registry, cfg, 12, True)
    decision = start(ctx, "enemies")
    assert not any("Засада" in line for line in decision.log)


def test_surprising_combat_marks_ambush_as_noticed(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False)
    start(ctx, "enemies")
    assert ambush(ctx).noticed is True


def test_second_enemy_combat_does_not_surprise_again(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False)
    start(ctx, "enemies")
    ctx.bundle.session.active_combat = None
    decision = start(ctx, "enemies")
    assert hero_part(ctx).surprised is False
    assert not any("Засада" in line for line in decision.log)


@pytest.mark.parametrize("noticed", [False, True])
def test_hero_initiated_combat_never_surprises_hero(registry, cfg, noticed):
    ctx = combat_ctx(registry, cfg, 17, noticed)
    start(ctx, "hero")
    assert hero_part(ctx).surprised is False


def test_enemy_combat_without_ambush_does_not_surprise(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.hero.location_id = "forest"
    start(ctx, "enemies")
    assert hero_part(ctx).surprised is False


# отметка «сыграна» (Р36 = 2, Р37 = а2 + б1: бой, где есть монстр гарнизона, любой исход)

def test_enemy_combat_with_garrison_monster_surprises_and_marks_both(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    decision = start(ctx, "enemies")
    assert hero_part(ctx).surprised is True
    assert surprise_line(ctx) in decision.log
    assert ambush(ctx).noticed is True
    assert ambush(ctx).played is True


def test_hero_initiated_combat_with_garrison_monster_marks_only_played(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    decision = start(ctx, "hero")
    assert hero_part(ctx).surprised is False
    assert not any("Засада" in line for line in decision.log)
    assert ambush(ctx).noticed is False
    assert ambush(ctx).played is True


def test_enemy_combat_after_played_ambush_does_not_surprise(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    start(ctx, "hero")
    ctx.bundle.session.active_combat = None
    decision = start(ctx, "enemies")
    assert hero_part(ctx).surprised is False
    assert not any("Засада" in line for line in decision.log)


def test_combat_without_garrison_monster_does_not_play_the_ambush(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    start(ctx, "hero", enemies=[zombie("z1")])
    assert ambush(ctx).played is False


def test_enemy_combat_without_garrison_monster_still_surprises(registry, cfg):
    # п. 56 от состава боя не зависит
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    start(ctx, "enemies", enemies=[zombie("z1")])
    assert hero_part(ctx).surprised is True
    assert ambush(ctx).noticed is True
    assert ambush(ctx).played is False


def test_one_garrison_monster_among_several_plays_the_ambush(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior", "zombie"])
    start(ctx, "hero", enemies=[zombie("z1")])
    assert ambush(ctx).played is True


def test_garrison_monster_next_to_a_stranger_plays_the_ambush(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["zombie"])
    start(ctx, "hero", enemies=[zombie("z1"), goblin("g2")])
    assert ambush(ctx).played is True


def test_garrison_cut_from_combat_does_not_play_the_ambush(registry, cfg):
    # срез max_enemies оставляет только постороннего (zombie); гарнизон в бой не вошёл
    small = cfg.model_copy(deep=True)
    small.limits.max_enemies = 1
    ctx = combat_ctx(registry, small, 17, False, garrison=["goblin_warrior"])
    decision = start(ctx, "enemies", enemies=[zombie("z1"), goblin("g2")])
    assert decision.status == "clamped"
    assert hero_part(ctx).surprised is True
    assert ambush(ctx).noticed is True
    assert ambush(ctx).played is False


def test_rejected_start_combat_leaves_ambush_untouched(registry, cfg):
    ctx = combat_ctx(registry, cfg, 17, False, garrison=["goblin_warrior"])
    groups = [{"id": "goblins", "leader": "nobody", "intent": "kill"}]
    request = combat_request(enemies=[goblin("g1")], groups=groups, initiated_by="enemies")
    decision = apply(ctx, request)
    assert ctx.bundle.session.active_combat is None, decision
    assert ambush(ctx).noticed is False
    assert ambush(ctx).played is False


# location_create: гарнизон

def new_location(**kwargs):
    fields = {"id": "cellar", "name": "Подвал", "parent_id": "vale_tavern"}
    fields.update(kwargs)
    return req("location_create", **fields)


def test_location_create_stores_garrison(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location(
        hostile=True, garrison=[{"monster_id": "goblin_warrior", "count": 3}]
    ))
    assert ctx.bundle.world.locations["cellar"].garrison == [
        GarrisonEntry(monster_id="goblin_warrior", count=3)
    ]


def test_location_create_unknown_garrison_monster_is_refused(registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = apply(ctx, new_location(garrison=[{"monster_id": "no_such", "count": 1}]))
    assert decision.code == "unknown_monster"
    assert "cellar" not in ctx.bundle.world.locations


def test_location_create_garrison_count_zero_is_refused(registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = apply(ctx, new_location(garrison=[{"monster_id": "goblin_warrior", "count": 0}]))
    assert decision.code == "bad_amount"
    assert "cellar" not in ctx.bundle.world.locations


def test_location_create_garrison_count_one_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location(garrison=[{"monster_id": "goblin_warrior", "count": 1}]))
    assert "cellar" in ctx.bundle.world.locations


def test_location_create_without_garrison_is_empty(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location())
    assert ctx.bundle.world.locations["cellar"].garrison == []


def test_location_create_tool_schema_has_garrison():
    from ai_dm.protocol.schema import build_tool

    assert "garrison" in build_tool("location_create")["input_schema"]["properties"]


# шаг 267, П2: довзвод засады («Тесты» 15): у расставленной локации hidden.ambush is None
# (подмога сбросила) при непустом гарнизоне -- вход бросает Скрытность заново; ловушки не трогает

def rearmed_ctx(registry, cfg, garrison=(("goblin_warrior", 3),), d20=(11, 20)):
    ctx = garrison_ctx(registry, cfg, list(garrison), d20=d20)
    hidden.enter(ctx, "forest")
    forest(ctx).hidden.ambush = None
    return ctx


def test_reentry_after_ambush_reset_rolls_stealth_again(registry, cfg):
    ctx = rearmed_ctx(registry, cfg)
    hidden.enter(ctx, "forest", "vale")
    assert ambush(ctx) is not None
    assert ambush(ctx).stealth == 26


def test_rearm_roll_is_an_engine_roll(registry, cfg):
    ctx = rearmed_ctx(registry, cfg)
    hidden.enter(ctx, "forest", "vale")
    assert ctx.rng.left("d20") == 0
    assert len(ctx.rolls) == 2


def test_rearm_keeps_the_traps_and_rolls_no_d6(registry, cfg):
    ctx = rearmed_ctx(registry, cfg)
    traps = [t.model_dump() for t in forest(ctx).hidden.traps]
    hidden.enter(ctx, "forest", "vale")
    assert ambush(ctx) is not None
    assert [t.model_dump() for t in forest(ctx).hidden.traps] == traps
    assert "d6" not in ctx.rng.calls


def test_rearm_debug_line_is_the_one_ambush_line_without_traps(registry, cfg):
    # Р13 (а): одна строка про засаду, ловушки не повторяются
    ctx = rearmed_ctx(registry, cfg)
    ctx.bundle.world.settings["debug"] = True
    log = []
    hidden.enter(ctx, "forest", "vale", log)
    assert log == [
        "[отладка] Засада: goblin_warrior ×3 — Скрытность 26 против пассивной 13, не замечена"
    ]


def test_rearm_debug_line_is_hidden_without_debug(registry, cfg):
    ctx = rearmed_ctx(registry, cfg)
    log = []
    hidden.enter(ctx, "forest", "vale", log)
    assert ambush(ctx) is not None
    assert log == []


def test_rearm_with_empty_garrison_makes_no_roll(registry, cfg):
    ctx = rearmed_ctx(registry, cfg, garrison=(), d20=())
    hidden.enter(ctx, "forest", "vale")
    assert ambush(ctx) is None
    assert ctx.rolls == {}


def test_entry_with_existing_ambush_does_not_rearm(registry, cfg):
    ctx = garrison_ctx(registry, cfg, [("goblin_warrior", 3)], d20=(11, 20))
    hidden.enter(ctx, "forest")
    hidden.enter(ctx, "forest", "vale")
    assert ambush(ctx).stealth == 17


# шаг 267, П2: засада на «дороге» (waylay в travel; «Тесты» 16, 16а, 17)
# Контракт: advance_time travel_to дольше 7200 с останавливает героя на «дороге» (temporary);
# перед hidden.enter travel зовёт reprisal.waylay: созревшая запись kind="ambush" ставит у
# «дороги» garrison = troop и hidden с засадой без ловушек, запись снимается.

def road_ctx(registry, cfg, *, kind="ambush", gone_s=10**9, debug=False, d20=(11, 11)):
    from ai_dm.state.world import Connection, Faction, Location, Reprisal

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=list(d20)))
    world = ctx.bundle.world
    world.locations["tower"] = Location(id="tower", name="Старая башня")
    world.locations["vale"].connections.append(Connection(to="tower", distance_m=24000))
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")
    world.settings["debug"] = debug
    world.reprisals = [Reprisal(
        owner="pact", cause="garrison", source_id="forest", ripe_s=0, kind=kind, gone_s=gone_s,
        hinted=True, troop=[GarrisonEntry(monster_id="goblin_warrior", count=3)],
    )]
    return ctx


def go_far(ctx, to="tower"):
    return apply(ctx, req("advance_time", travel_to=to))


def the_road(ctx):
    return ctx.bundle.world.locations[ctx.hero.location_id]


def test_road_stop_gets_the_garrison_of_the_waiting_ambush(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    assert the_road(ctx).temporary is True
    assert [(e.monster_id, e.count) for e in the_road(ctx).garrison] == [("goblin_warrior", 3)]


def test_road_stop_gets_an_ambush_without_traps(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    road = the_road(ctx)
    assert road.hidden.traps == []
    assert road.hidden.ambush is not None


def test_road_ambush_is_one_stealth_roll(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    assert ctx.rng.left("d20") == 1
    assert the_road(ctx).hidden.ambush.stealth == 17


def test_road_ambush_drops_the_record(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    assert ctx.bundle.world.reprisals == []


def test_road_ambush_debug_line_is_the_262_one(registry, cfg):
    ctx = road_ctx(registry, cfg, debug=True)
    decision = go_far(ctx)
    lines = [line for line in decision.log if line.startswith("[отладка] Засада:")]
    assert len(lines) == 1
    assert "goblin_warrior ×3 — Скрытность 17 против пассивной" in lines[0]


def test_road_ambush_has_no_debug_line_without_debug(registry, cfg):
    ctx = road_ctx(registry, cfg)
    decision = go_far(ctx)
    assert the_road(ctx).hidden.ambush is not None
    assert [line for line in decision.log if "[отладка]" in line] == []


def test_road_ambush_road_is_not_hostile(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    assert the_road(ctx).garrison
    assert the_road(ctx).hostile is False


def test_travel_under_two_hours_leaves_the_record_waiting(registry, cfg):
    ctx = road_ctx(registry, cfg)
    ctx.bundle.world.locations["vale"].connections[-1].distance_m = 9520
    go_far(ctx)
    assert [r.kind for r in ctx.bundle.world.reprisals] == ["ambush"]


def test_second_stop_on_the_same_road_has_no_second_ambush(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    before = the_road(ctx).hidden.model_dump()
    go_far(ctx)
    assert the_road(ctx).hidden.model_dump() == before
    assert ctx.rng.left("d20") == 1


def test_ripening_record_without_ambush_kind_gives_no_road_ambush(registry, cfg):
    ctx = road_ctx(registry, cfg, kind=None, gone_s=None)
    go_far(ctx)
    assert the_road(ctx).garrison == []
    assert [r.kind for r in ctx.bundle.world.reprisals] == [None]


def test_expired_ambush_does_not_stand_on_the_road_and_is_dropped(registry, cfg):
    # границы ещё не было, срок вышел к моменту остановки (после первого 2-часового отрезка)
    ctx = road_ctx(registry, cfg, gone_s=7200)
    go_far(ctx)
    assert the_road(ctx).garrison == []
    assert the_road(ctx).hidden is None
    assert ctx.bundle.world.reprisals == []


def test_expired_ambush_dropped_on_the_road_stop_says_so_in_the_feed(registry, cfg):
    # Р13 (б): та же строка, что на границе, в ленте хода
    ctx = road_ctx(registry, cfg, gone_s=7200, debug=True)
    decision = go_far(ctx)
    assert (
        "[отладка] Ответ противника: Хранители Пакта — засада снята: не дождалась за 7 дн."
        in decision.log
    )


def test_expired_ambush_dropped_on_the_road_stop_is_silent_without_debug(registry, cfg):
    ctx = road_ctx(registry, cfg, gone_s=7200)
    decision = go_far(ctx)
    assert [line for line in decision.log if "[отладка]" in line] == []


def second_waiting_ambush(ctx):
    from ai_dm.state.world import Faction, Reprisal

    world = ctx.bundle.world
    world.factions["rivals"] = Faction(id="rivals", name="Соперники")
    world.reprisals.append(Reprisal(
        owner="rivals", cause="garrison", source_id="forest", ripe_s=0, kind="ambush",
        gone_s=10**9, hinted=True, troop=[GarrisonEntry(monster_id="zombie", count=2)],
    ))


def test_two_waiting_ambushes_one_stop_takes_the_first_one(registry, cfg):
    ctx = road_ctx(registry, cfg)
    second_waiting_ambush(ctx)
    go_far(ctx)
    assert [(e.monster_id, e.count) for e in the_road(ctx).garrison] == [("goblin_warrior", 3)]
    assert [r.owner for r in ctx.bundle.world.reprisals] == ["rivals"]


def test_second_waiting_ambush_does_not_stand_on_the_same_road(registry, cfg):
    ctx = road_ctx(registry, cfg)
    second_waiting_ambush(ctx)
    go_far(ctx)
    before = the_road(ctx).model_dump()
    go_far(ctx)
    assert the_road(ctx).model_dump() == before
    assert [r.owner for r in ctx.bundle.world.reprisals] == ["rivals"]


def test_not_yet_expired_ambush_stands_on_the_road(registry, cfg):
    ctx = road_ctx(registry, cfg, gone_s=7201)
    go_far(ctx)
    assert [(e.monster_id, e.count) for e in the_road(ctx).garrison] == [("goblin_warrior", 3)]


def test_standing_road_ambush_is_not_dropped_by_the_term(registry, cfg):
    ctx = road_ctx(registry, cfg, gone_s=20000)
    go_far(ctx)
    ctx.bundle.world.clock.advance(100000)
    go_far(ctx)
    assert the_road(ctx).hidden.ambush is not None


def test_arrival_removes_the_road_with_its_ambush(registry, cfg):
    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    road_id = ctx.hero.location_id
    assert the_road(ctx).hidden.ambush is not None
    go_far(ctx)
    go_far(ctx)
    assert road_id not in ctx.bundle.world.locations


def test_enemy_combat_on_the_road_surprises_the_hero(registry, cfg):
    from ai_dm.core.rng import Rng

    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    the_road(ctx).hidden.ambush = Ambush(stealth=40, noticed=False)
    ctx.rng = Rng(1)
    decision = start(ctx, "enemies")
    assert hero_part(ctx).surprised is True
    assert surprise_line(ctx) in decision.log


def test_victory_record_is_not_made_on_the_road(registry, cfg):
    # хозяина у «дороги» нет: победа на ней записи не даёт
    from ai_dm.rules import reprisal

    ctx = road_ctx(registry, cfg)
    go_far(ctx)
    ctx.bundle.world.reprisals = []
    assert reprisal.owner_of(ctx.bundle.world, ctx.hero.location_id) is None


def test_place_road_ambush_itself_rolls_the_ambush_and_has_no_traps(registry, cfg):
    # сама расстановка, без довзвода на входе (мутанты hidden.place_road_ambush 5, 8)
    from ai_dm.state.world import Location

    ctx = road_ctx(registry, cfg)
    road = Location(id="road_t", name="Дорога", temporary=True)
    ctx.bundle.world.locations["road_t"] = road
    hidden.place_road_ambush(ctx, road, [GarrisonEntry(monster_id="goblin_warrior", count=3)], [])
    assert road.hidden.ambush is not None
    assert road.hidden.ambush.stealth == 17
    assert road.hidden.traps == []
