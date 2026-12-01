# Шаг 266, П1: пул напряжения (docs/plan-266.md, «Тесты» П1; «Решения» п. 1-20).
# Ожидаемый API (предположение доебы по «Файлам» П1, вопрос к папе/кабану):
#   ai_dm.rules.tension.zone_of(world, location_id) -> Location | None -- самая верхняя враждебная
#       локация в цепочке parent_id (цикл не зависает);
#   ai_dm.rules.tension.move(world, hero), tick(ctx), stage(dice, cfg) -> str ("тихо" /
#       "неспокойно" / "вот-вот");
#   ai_dm.state.world.Tension(dice=0, since_s=None, ticks=0, alert=False); Location.tension,
#       Location.complications;
#   ai_dm.content.models.complications.Complication(text, effect=None, damage_type=None), effect
#       из "time" / "damage" / "alert";
#   cfg.tension: step_s=900, full=6, lost_time_s=600, complications (шесть записей);
#   ctx.lost_s -- секунды, потерянные от осложнений за ход (с нуля).
# Бросок пула -- ctx.rng.randbelow(6) по числу кубиков; есть единица -- осложнение.
import json

import pytest
from protocol_kit import dump, make_ctx, req

from ai_dm.core.rng import Rng
from ai_dm.protocol.apply import apply
from ai_dm.rules import tension
from ai_dm.state.creature import ActiveEffect, Expiry
from ai_dm.state.world import Location

HIT = [3, 1, 5, 2, 6, 4]
MISS = [3, 2, 5, 2, 6, 4]


@pytest.fixture
def cfg(cfg):
    # cfg сессионный: тесты правят cfg.tension -- у каждого своя копия
    return cfg.model_copy(deep=True)


class PoolRng(Rng):
    # к6 и к10 -- по сценарию; пустая очередь -- настоящий бросок
    def __init__(self, d6=(), d10=()):
        super().__init__(1)
        self.d6 = list(d6)
        self.d10 = list(d10)

    def randbelow(self, n):
        queue = {6: self.d6, 10: self.d10}.get(n)
        if queue:
            return queue.pop(0) - 1
        return super().randbelow(n)


def complication(**fields):
    from ai_dm.content.models.complications import Complication

    return Complication(text=fields.pop("text", "Свет гаснет"), **fields)


def crypt_ctx(registry, cfg, rng=None, *, dice=0, since=0, now=0, table=None, place=None):
    # враждебная «Крипта» с залом внутри; герой в крипте; таблица конфига -- одна запись
    from ai_dm.state.world import Tension

    cfg.tension.complications = [complication()] if table is None else table
    ctx = make_ctx(registry, cfg, rng)
    world = ctx.bundle.world
    world.locations["crypt"] = Location(
        id="crypt", name="Крипта", hostile=True, complications=list(place or []),
    )
    world.locations["hall"] = Location(id="hall", name="Зал", parent_id="crypt")
    ctx.hero.location_id = "crypt"
    world.clock.advance(now)
    world.locations["crypt"].tension = Tension(dice=dice, since_s=since)
    return ctx


def crypt(ctx):
    return ctx.bundle.world.locations["crypt"]


def pool(ctx):
    return crypt(ctx).tension


def hp_of(ctx):
    return ctx.hero.creature.hp_current


def advance(ctx, seconds):
    ctx.bundle.world.clock.advance(seconds)


# зона

def zone_world(registry, cfg):
    return crypt_ctx(registry, cfg).bundle.world


def test_zone_of_hostile_location_is_itself(registry, cfg):
    assert tension.zone_of(zone_world(registry, cfg), "crypt").id == "crypt"


def test_zone_of_child_without_flag_is_the_hostile_parent(registry, cfg):
    assert tension.zone_of(zone_world(registry, cfg), "hall").id == "crypt"


def test_zone_of_takes_the_topmost_hostile_one(registry, cfg):
    world = zone_world(registry, cfg)
    world.locations["hall"].hostile = True
    assert tension.zone_of(world, "hall").id == "crypt"


def test_zone_of_peaceful_location_is_none(registry, cfg):
    assert tension.zone_of(zone_world(registry, cfg), "vale") is None


def test_zone_of_parent_cycle_returns_none(registry, cfg):
    # осторожно: без сторожа цикла вызов зависает
    world = zone_world(registry, cfg)
    world.locations["a"] = Location(id="a", name="А", parent_id="b")
    world.locations["b"] = Location(id="b", name="Б", parent_id="a")
    assert tension.zone_of(world, "a") is None


# вход, выход, рост

def test_entering_zone_by_travel_starts_empty_pool_at_now(registry, cfg):
    from protocol_kit import ScriptedRng

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[20]))
    forest = ctx.bundle.world.locations["forest"]
    forest.hostile = True
    forest.traps = ["poisoned_needle"]
    apply(ctx, req("advance_time", travel_to="forest"))
    assert forest.tension.dice == 0
    assert forest.tension.since_s == ctx.bundle.world.clock.now_s


def test_move_marks_entered_zone_with_now(registry, cfg):
    ctx = crypt_ctx(registry, cfg, now=500)
    crypt(ctx).tension = None
    tension.move(ctx.bundle.world, ctx.hero)
    assert pool(ctx).since_s == 500
    assert pool(ctx).dice == 0


def test_tick_outside_zone_changes_nothing(registry, cfg):
    ctx = crypt_ctx(registry, cfg, now=5000)
    ctx.hero.location_id = "vale"
    crypt(ctx).tension = None
    before = dump(ctx)
    tension.tick(ctx)
    assert dump(ctx) == before


def test_900_seconds_give_one_die(registry, cfg):
    ctx = crypt_ctx(registry, cfg, now=900)
    tension.tick(ctx)
    assert pool(ctx).dice == 1


def test_under_step_gives_no_die(registry, cfg):
    ctx = crypt_ctx(registry, cfg, now=899)
    tension.tick(ctx)
    assert pool(ctx).dice == 0


def test_remainder_of_a_step_is_not_lost(registry, cfg):
    ctx = crypt_ctx(registry, cfg, now=1799)
    tension.tick(ctx)
    assert pool(ctx).dice == 1
    advance(ctx, 1)
    tension.tick(ctx)
    assert pool(ctx).dice == 2


def test_step_comes_from_config(registry, cfg):
    cfg.tension.step_s = 600
    ctx = crypt_ctx(registry, cfg, now=600)
    tension.tick(ctx)
    assert pool(ctx).dice == 1


def test_moving_between_rooms_of_one_zone_keeps_the_pool(registry, cfg):
    ctx = crypt_ctx(registry, cfg, dice=2, now=0)
    ctx.hero.location_id = "hall"
    tension.tick(ctx)
    assert pool(ctx).dice == 2
    assert pool(ctx).since_s == 0


def test_leaving_zone_empties_pool_and_forgets_time(registry, cfg):
    ctx = crypt_ctx(registry, cfg, dice=3, now=100)
    ctx.hero.location_id = "vale"
    tension.tick(ctx)
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s is None


def test_time_outside_is_not_counted_on_return(registry, cfg):
    ctx = crypt_ctx(registry, cfg, dice=3, now=100)
    ctx.hero.location_id = "vale"
    tension.tick(ctx)
    advance(ctx, 50000)
    ctx.hero.location_id = "crypt"
    tension.tick(ctx)
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == ctx.bundle.world.clock.now_s


# полный пул

def test_sixth_die_rolls_six_d6_and_empties_the_pool(registry, cfg):
    rng = PoolRng(d6=MISS)
    ctx = crypt_ctx(registry, cfg, rng, dice=5, since=0, now=900)
    tension.tick(ctx)
    assert rng.d6 == []
    assert pool(ctx).dice == 0


def test_pool_not_full_rolls_nothing(registry, cfg):
    rng = PoolRng(d6=HIT)
    ctx = crypt_ctx(registry, cfg, rng, dice=4, since=0, now=900)
    tension.tick(ctx)
    assert rng.d6 == HIT
    assert pool(ctx).dice == 5


def test_full_from_config_rolls_on_the_fourth_die(registry, cfg):
    cfg.tension.full = 4
    rng = PoolRng(d6=[3, 2, 5, 2])
    ctx = crypt_ctx(registry, cfg, rng, dice=3, since=0, now=900)
    tension.tick(ctx)
    assert rng.d6 == []
    assert pool(ctx).dice == 0


def test_a_one_gives_a_complication_tick(registry, cfg):
    ctx = crypt_ctx(registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900)
    tension.tick(ctx)
    assert pool(ctx).ticks == 1


def test_no_one_gives_no_tick_and_no_effect(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=MISS), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert pool(ctx).ticks == 0
    assert ctx.lost_s == 0


def test_long_shift_gives_one_roll_and_burns_the_rest(registry, cfg):
    rng = PoolRng(d6=HIT)
    ctx = crypt_ctx(registry, cfg, rng, dice=0, since=0, now=28800)
    tension.tick(ctx)
    assert rng.d6 == []
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == 28800
    assert pool(ctx).ticks == 1


def test_ticks_survive_leaving_the_zone(registry, cfg):
    ctx = crypt_ctx(registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900)
    tension.tick(ctx)
    ctx.hero.location_id = "vale"
    tension.tick(ctx)
    assert pool(ctx).ticks == 1


# источник записи и общая таблица

def test_location_table_wins_over_the_common_one(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")], place=[complication(effect="alert")],
    )
    tension.tick(ctx)
    assert pool(ctx).alert is True
    assert ctx.lost_s == 0


def test_empty_location_table_falls_back_to_the_common_one(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert ctx.lost_s == 600


def test_both_tables_empty_give_a_bare_complication(registry, cfg):
    ctx = crypt_ctx(registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900, table=[])
    tension.tick(ctx)
    assert pool(ctx).ticks == 1
    assert pool(ctx).alert is False
    assert ctx.lost_s == 0
    assert hp_of(ctx) == 200


def test_default_common_table_has_six_texts_verbatim(cfg):
    assert [entry.text for entry in cfg.tension.complications] == [
        "Шум выдал героя: его услышали",
        "Свет гаснет: факел или лампа чадит и меркнет",
        "Кто-то идёт: шаги или голоса приближаются",
        "Здесь уже были: свежие следы, тронутые вещи",
        "Место давит: холод, смрад, дурнота",
        "Что-то сдвинулось: скрип, осыпь, щелчок за спиной",
    ]


def test_default_common_table_effects(cfg):
    effects = {entry.text.split(":")[0]: entry for entry in cfg.tension.complications}
    assert effects["Шум выдал героя"].effect == "alert"
    assert effects["Место давит"].effect == "damage"
    assert effects["Место давит"].damage_type == "poison"
    assert effects["Что-то сдвинулось"].effect == "time"
    assert [e.effect for k, e in effects.items() if k in (
        "Свет гаснет", "Кто-то идёт", "Здесь уже были",
    )] == [None, None, None]


def test_default_config_values(cfg):
    assert cfg.tension.step_s == 900
    assert cfg.tension.full == 6
    assert cfg.tension.lost_time_s == 600


# ступени

@pytest.mark.parametrize(
    "dice, word",
    [(0, "тихо"), (1, "тихо"), (2, "неспокойно"), (3, "неспокойно"), (4, "вот-вот"),
     (5, "вот-вот")],
)
def test_stage_word_by_dice(cfg, dice, word):
    assert tension.stage(dice, cfg) == word


@pytest.mark.parametrize(
    "dice, word",
    [(0, "тихо"), (1, "неспокойно"), (2, "неспокойно"), (3, "вот-вот"), (5, "вот-вот")],
)
def test_stage_word_follows_stages_from_config(cfg, dice, word):
    cfg.tension.stages = (1, 3)
    assert tension.stage(dice, cfg) == word


# эффект: время

def test_time_effect_adds_lost_time_to_clock_and_ctx(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert ctx.lost_s == 600
    assert ctx.bundle.world.clock.now_s == 1500


def test_lost_time_comes_from_config(registry, cfg):
    cfg.tension.lost_time_s = 300
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert ctx.lost_s == 300
    assert ctx.bundle.world.clock.now_s == 1200


def test_lost_time_counts_toward_the_next_die(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert pool(ctx).since_s == 900
    advance(ctx, 300)
    tension.tick(ctx)
    assert pool(ctx).dice == 1


# эффект: урон

def damage_ctx(registry, cfg, *, hp=20, level=3, d10=(7,)):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT, d10=d10), dice=5, since=0, now=900,
        table=[complication(effect="damage", damage_type="poison")],
    )
    ctx.hero.sheet.primary.level = level
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = hp
    return ctx


def test_damage_effect_rolls_nuisance_dice_and_hurts(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    tension.tick(ctx)
    assert hp_of(ctx) == 13


def test_damage_effect_respects_resistance(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    ctx.hero.creature.active_effects = [ActiveEffect(
        id="antitoxin", source="h1", kind="resist", params={"damage_type": "poison"},
        expires=Expiry(kind="seconds", value=100000),
    )]
    tension.tick(ctx)
    assert hp_of(ctx) == 17


def test_damage_effect_eats_temp_hp_first(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    ctx.hero.creature.hp_temp = 5
    tension.tick(ctx)
    assert ctx.hero.creature.hp_temp == 0
    assert hp_of(ctx) == 18


def test_damage_effect_leaves_one_hp(registry, cfg):
    ctx = damage_ctx(registry, cfg, hp=4)
    tension.tick(ctx)
    assert hp_of(ctx) == 1


def test_damage_equal_to_hp_leaves_one_hp_not_zero(registry, cfg):
    ctx = damage_ctx(registry, cfg, hp=10, d10=(10,))
    tension.tick(ctx)
    assert hp_of(ctx) == 1


def test_floor_hit_does_not_knock_the_hero_out(registry, cfg):
    ctx = damage_ctx(registry, cfg, hp=4)
    tension.tick(ctx)
    assert ctx.hero.status == "active"
    assert [c.id for c in ctx.hero.creature.conditions] == []
    assert ctx.hero.creature.death_saves.failures == 0


def test_hero_with_one_hp_takes_no_damage(registry, cfg):
    ctx = damage_ctx(registry, cfg, hp=1)
    tension.tick(ctx)
    assert hp_of(ctx) == 1
    assert ctx.hero.creature.hp_temp == 0


# эффект: настороже

def test_alert_effect_raises_the_flag(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="alert")],
    )
    tension.tick(ctx)
    assert pool(ctx).alert is True


def test_alert_flag_survives_a_move_between_rooms(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="alert")],
    )
    tension.tick(ctx)
    ctx.hero.location_id = "hall"
    tension.tick(ctx)
    assert pool(ctx).alert is True


def test_leaving_the_zone_drops_the_alert(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="alert")],
    )
    tension.tick(ctx)
    ctx.hero.location_id = "vale"
    tension.tick(ctx)
    assert pool(ctx).alert is False


def test_alert_gives_advantage_on_the_ambush_stealth_roll(registry, cfg):
    # два к20, берётся больший; без флага -- один бросок
    from protocol_kit import ScriptedRng

    from ai_dm.rules import hidden
    from ai_dm.state.world import GarrisonEntry

    ctx = crypt_ctx(registry, cfg, ScriptedRng(d20=[3, 18]))
    crypt(ctx).traps = ["poisoned_needle"]
    crypt(ctx).garrison = [GarrisonEntry(monster_id="goblin_warrior", count=3)]
    pool(ctx).alert = True
    hidden.enter(ctx, "crypt")
    bonus = crypt(ctx).hidden.ambush.stealth - 18
    assert bonus == registry.get("monster", "goblin_warrior").skills["stealth"]


def test_without_alert_ambush_stealth_is_one_d20(registry, cfg):
    from protocol_kit import ScriptedRng

    from ai_dm.rules import hidden
    from ai_dm.state.world import GarrisonEntry

    rng = ScriptedRng(d20=[3, 18])
    ctx = crypt_ctx(registry, cfg, rng)
    crypt(ctx).traps = ["poisoned_needle"]
    crypt(ctx).garrison = [GarrisonEntry(monster_id="goblin_warrior", count=3)]
    hidden.enter(ctx, "crypt")
    assert rng.left("d20") == 1


# выжившие мутанты П1 (разбор доебы)

def test_grow_moves_since_to_the_last_whole_step(registry, cfg):
    ctx = crypt_ctx(registry, cfg, dice=0, since=0, now=1799)
    tension.tick(ctx)
    assert pool(ctx).dice == 1
    assert pool(ctx).since_s == 900


def test_lost_time_adds_to_what_the_turn_already_lost(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    ctx.lost_s = 100
    tension.tick(ctx)
    assert ctx.lost_s == 700


def test_time_complication_fact_for_the_narrator(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    tension.tick(ctx)
    assert ctx.complication == {"text": "Свет гаснет", "effect": {"lost_min": 10}}


def test_damage_complication_fact_for_the_narrator(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    tension.tick(ctx)
    assert ctx.complication == {"text": "Свет гаснет", "effect": {"damage": 7, "hp_left": 13}}


def test_complication_ticks_add_up(registry, cfg):
    ctx = crypt_ctx(registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900)
    pool(ctx).ticks = 1
    tension.tick(ctx)
    assert pool(ctx).ticks == 2


def test_hero_with_two_hp_takes_the_damage_down_to_one(registry, cfg):
    ctx = damage_ctx(registry, cfg, hp=2)
    tension.tick(ctx)
    assert hp_of(ctx) == 1


def test_expired_resistance_does_not_soften_the_damage(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    ctx.hero.creature.active_effects = [ActiveEffect(
        id="antitoxin", source="h1", kind="resist", params={"damage_type": "poison"},
        expires=Expiry(kind="seconds", value=500),
    )]
    tension.tick(ctx)
    assert hp_of(ctx) == 13


def test_damage_line_in_the_feed_is_a_plain_hazard_line(registry, cfg):
    ctx = damage_ctx(registry, cfg)
    tension.tick(ctx)
    assert ctx.pool_lines == ["Урон (опасность): 1d10 (7) ядовитый"]


# шаг 266, П2: безрассудство (docs/plan-266.md, «Тесты» П2; «Решения» п. 19, 27, 28, 30-36).
# Ожидаемый API: tension.reckless(ctx); запрос reckless_action(cause); desperate-проверка
# (skill_check / saving_throw) вне боя в зоне зовёт reckless раз за ход; в result решения --
# блок "tension" {stage, complication{note, text?, effect?}}; строки эффекта -- в log решения
# после строки броска проверки; пол в 1 хит у damage в ходу с осложнением без записи.

NOTE_RECORD = (
    "случилось сейчас: опиши по факту, не отменяй и не смягчай; всё положенное движок уже "
    "применил — damage и advance_time за это не зови"
)
NOTE_INVENT = (
    "случилось сейчас: придумай досаду сам — не смерть и не бой с нуля; не отменяй и не смягчай"
)
FLOOR_LINE = "Урон не добивает: остаётся 1 HP"
CHECKS = ["skill_check", "saving_throw"]


def desperate(ctx, kind="skill_check", category="easy", position="desperate"):
    if kind == "saving_throw":
        return apply(ctx, req("saving_throw", ability="con", category=category, position=position))
    return apply(
        ctx, req("skill_check", skill="athletics", category=category, position=position)
    )


def reckless_ctx(registry, cfg, *, dice=2, since=50, now=100, d6=(3, 1, 5), **kwargs):
    return crypt_ctx(
        registry, cfg, PoolRng(d6=d6, d10=kwargs.pop("d10", ())), dice=dice, since=since,
        now=now, **kwargs,
    )


@pytest.mark.parametrize("kind", CHECKS)
def test_desperate_check_adds_a_die_and_rolls_the_pool_without_reset(registry, cfg, kind):
    rng = PoolRng(d6=[3, 1, 5, 6])
    ctx = crypt_ctx(registry, cfg, rng, dice=2, since=50, now=100)
    desperate(ctx, kind)
    assert rng.d6 == [6]
    assert pool(ctx).dice == 3
    assert pool(ctx).since_s == 50


@pytest.mark.parametrize("kind", CHECKS)
def test_desperate_check_with_a_one_gives_a_tick_and_the_complication(registry, cfg, kind):
    ctx = reckless_ctx(registry, cfg, table=[complication(text="Обвал")])
    d = desperate(ctx, kind)
    assert pool(ctx).ticks == 1
    assert d.result["tension"]["complication"]["text"] == "Обвал"
    assert d.result["tension"]["complication"]["note"] == NOTE_RECORD


@pytest.mark.parametrize("kind", CHECKS)
def test_desperate_check_without_ones_tells_only_the_stage(registry, cfg, kind):
    ctx = reckless_ctx(registry, cfg, d6=(3, 2, 5), table=[complication(effect="time")])
    d = desperate(ctx, kind)
    assert d.result["tension"] == {"stage": "неспокойно"}
    assert pool(ctx).ticks == 0
    assert ctx.lost_s == 0
    assert pool(ctx).dice == 3


def test_desperate_check_on_the_last_die_rolls_with_a_reset(registry, cfg):
    cfg.tension.full = 3
    ctx = reckless_ctx(registry, cfg)
    desperate(ctx)
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == ctx.bundle.world.clock.now_s


def test_desperate_saving_throw_on_the_last_die_rolls_with_a_reset(registry, cfg):
    cfg.tension.full = 3
    ctx = reckless_ctx(registry, cfg)
    desperate(ctx, "saving_throw")
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == ctx.bundle.world.clock.now_s


def test_narrator_gets_the_record_note_and_no_signal(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(text="Обвал")])
    d = desperate(ctx)
    assert d.status == "accepted"
    assert d.result["tension"]["complication"]["note"] == NOTE_RECORD
    assert not d.signal_to_master


def test_narrator_gets_the_invent_note_for_a_bare_complication(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[])
    d = desperate(ctx)
    block = d.result["tension"]["complication"]
    assert block == {"note": NOTE_INVENT}
    assert not d.signal_to_master


def test_result_block_has_no_pool_numbers(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(text="Обвал")])
    text = json.dumps(desperate(ctx).result["tension"], ensure_ascii=False)
    assert "dice" not in text
    assert "full" not in text
    assert "3" not in text


def test_result_block_carries_the_effect_fact(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(text="Обвал", effect="time")])
    block = desperate(ctx).result["tension"]["complication"]
    assert block["effect"] == {"lost_min": 10}


# эффекты от безрассудства

def test_reckless_time_effect_moves_the_clock_and_logs_after_the_roll_line(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(effect="time")])
    d = desperate(ctx)
    assert ctx.bundle.world.clock.now_s == 100 + 600
    assert ctx.lost_s == 600
    assert d.log[0] == ctx.rolls["r1"].log.text
    assert d.log[1:] == ["Прошло минут: 10."]


def test_reckless_damage_effect_hurts_and_logs_after_the_roll_line(registry, cfg):
    ctx = reckless_ctx(
        registry, cfg, d10=(7,), table=[complication(effect="damage", damage_type="poison")],
    )
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = 20
    d = desperate(ctx)
    assert hp_of(ctx) == 13
    assert d.log[1] == "Урон (опасность): 1d10 (7) ядовитый"
    assert d.result["tension"]["complication"]["effect"] == {"damage": 7, "hp_left": 13}


def test_reckless_effect_lines_are_not_lost_in_pool_lines(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(effect="time")])
    d = desperate(ctx)
    assert "Прошло минут: 10." in d.log
    assert ctx.pool_lines == []


def test_reckless_alert_effect_raises_the_flag_without_a_line(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(effect="alert")])
    d = desperate(ctx)
    assert pool(ctx).alert is True
    assert len(d.log) == 1


def test_reckless_no_effect_log_is_just_the_roll_line_in_normal_play(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    d = desperate(ctx)
    assert d.log == [ctx.rolls["r1"].log.text]


# рост перед броском

def test_time_passed_in_the_turn_grows_the_pool_before_the_roll(registry, cfg):
    rng = PoolRng(d6=[3, 2, 5, 2])
    ctx = crypt_ctx(registry, cfg, rng, dice=1, since=0, now=1900)
    desperate(ctx)
    assert rng.d6 == []
    assert pool(ctx).dice == 4
    assert pool(ctx).since_s == 1800


def test_growth_to_full_then_rolls_six_dice_with_a_reset(registry, cfg):
    rng = PoolRng(d6=[3, 2, 5, 2, 6, 4])
    ctx = crypt_ctx(registry, cfg, rng, dice=5, since=0, now=900)
    desperate(ctx)
    assert rng.d6 == []
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == 900


@pytest.mark.parametrize("position", ["risky", "controlled"])
def test_risky_and_controlled_checks_leave_the_pool_alone(registry, cfg, position):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    d = desperate(ctx, position=position)
    assert pool(ctx).dice == 2
    assert pool(ctx).ticks == 0
    assert "tension" not in d.result


def test_desperate_check_outside_the_zone_works_as_before(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    ctx.hero.location_id = "vale"
    d = desperate(ctx)
    assert pool(ctx).dice == 2
    assert "tension" not in d.result
    assert d.status == "accepted"
    assert d.log == [ctx.rolls["r1"].log.text]


def test_desperate_check_after_start_combat_leaves_the_pool_alone(registry, cfg):
    from protocol_kit import combat_request

    ctx = reckless_ctx(registry, cfg, table=[complication()])
    apply(ctx, combat_request())
    assert ctx.bundle.session.active_combat is not None
    d = desperate(ctx)
    assert pool(ctx).dice == 2
    assert "tension" not in d.result


def test_world_role_check_leaves_the_pool_alone(registry, cfg):
    from ai_dm.protocol.requests import parse_request

    ctx = reckless_ctx(registry, cfg, table=[complication()])
    ctx.mode = "world"
    request = parse_request(
        {"type": "skill_check", "skill": "athletics", "category": "easy", "actor": "aldric"},
        "world",
    )
    apply(ctx, request)
    assert pool(ctx).dice == 2


# запрос reckless_action

def test_reckless_action_in_the_zone_rolls_the_pool(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(text="Обвал", effect="time")])
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.status == "accepted"
    assert pool(ctx).dice == 3
    assert pool(ctx).ticks == 1
    assert ctx.lost_s == 600
    assert d.result["tension"]["complication"]["text"] == "Обвал"
    assert "Прошло минут: 10." in d.log


def test_reckless_action_outside_the_zone_is_accepted_without_effect(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    ctx.hero.location_id = "vale"
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.status == "accepted"
    assert pool(ctx).dice == 2
    assert "tension" not in d.result


def test_reckless_action_after_start_combat_is_accepted_without_effect(registry, cfg):
    from protocol_kit import combat_request

    ctx = reckless_ctx(registry, cfg, table=[complication()])
    apply(ctx, combat_request())
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.status == "accepted"
    assert pool(ctx).dice == 2
    assert "tension" not in d.result


def test_reckless_action_in_normal_play_has_an_empty_log_without_effect(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.log == []


def test_reckless_action_cause_does_not_reach_the_log(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(effect="time")])
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert "выбил дверь" not in json.dumps([d.log, d.result], ensure_ascii=False)


# два повода за ход

@pytest.mark.parametrize("order", ["check_first", "action_first"])
def test_two_reasons_in_a_turn_give_one_die_and_one_roll(registry, cfg, order):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    action = req("reckless_action", cause="выбил дверь")
    if order == "check_first":
        first, second = desperate(ctx), apply(ctx, action)
    else:
        first, second = apply(ctx, action), desperate(ctx)
    assert pool(ctx).dice == 3
    assert pool(ctx).ticks == 1
    assert "tension" in first.result
    assert "tension" not in second.result


def test_two_desperate_checks_give_one_die_and_one_roll(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication()])
    first = desperate(ctx)
    second = desperate(ctx)
    assert pool(ctx).dice == 3
    assert pool(ctx).ticks == 1
    assert "tension" in first.result
    assert "tension" not in second.result


def test_second_reckless_roll_of_a_turn_does_not_touch_the_effect(registry, cfg):
    ctx = reckless_ctx(registry, cfg, table=[complication(effect="time")])
    desperate(ctx)
    desperate(ctx)
    assert ctx.lost_s == 600


def test_reckless_after_a_start_of_turn_complication_keeps_it_and_adds_a_tick(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT + [1]), dice=5, since=0, now=900, table=[complication()],
    )
    tension.tick(ctx)
    saved = ctx.complication
    assert saved is not None
    desperate(ctx)
    assert ctx.complication is saved
    assert pool(ctx).ticks == 2


# пол в 1 хит (Решения п. 30)

def floor_ctx(registry, cfg, *, hp=4, d10=(7,), table=None, extra_d20=()):
    # ход с осложнением без записи в начале хода; ScriptedRng: лишний бросок -- ошибка теста
    from protocol_kit import ScriptedRng

    rng = ScriptedRng(d1=[1, 1, 1], d6=HIT, d10=list(d10), d20=list(extra_d20), d4=[2])
    table = [] if table is None else table
    ctx = crypt_ctx(registry, cfg, rng, dice=5, since=0, now=900, table=table)
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = hp
    tension.tick(ctx)
    return ctx


def hit(ctx, severity="nuisance", **fields):
    return apply(ctx, req("damage", severity=severity, damage_type="fire", **fields))


def test_floor_keeps_one_hit_point_after_bare_complication(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=4)
    d = hit(ctx)
    assert hp_of(ctx) == 1
    assert d.result["hp"] == 1
    assert d.result["hero_status"] == "alive"


def test_floor_reports_no_death_saves(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=4)
    d = hit(ctx)
    assert d.result["death_saves"] == "none"


def test_roll_pool_resets_by_default(registry, cfg):
    ctx = crypt_ctx(registry, cfg, PoolRng(d6=[3, 4]), dice=2, since=50, now=100)
    tension.roll_pool(ctx, crypt(ctx))
    assert pool(ctx).dice == 0
    assert pool(ctx).since_s == 100


def test_tick_keeps_pool_lines_already_in_the_turn(registry, cfg):
    ctx = crypt_ctx(
        registry, cfg, PoolRng(d6=HIT), dice=5, since=0, now=900,
        table=[complication(effect="time")],
    )
    ctx.pool_lines = ["ранее"]
    tension.tick(ctx)
    assert ctx.pool_lines[0] == "ранее"
    assert len(ctx.pool_lines) > 1


def test_floor_line_follows_the_damage_line(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=4)
    d = hit(ctx)
    assert d.log[0].startswith("Урон (опасность)")
    assert d.log.index(FLOOR_LINE) > 0
    assert d.log[-1] == FLOOR_LINE


def test_floor_does_not_knock_out_or_kill_or_roll_death_saves(registry, cfg):
    from ai_dm.state.creature import Concentration

    ctx = floor_ctx(registry, cfg, hp=4)
    ctx.hero.creature.concentration = Concentration(spell_id="bless", circle=1, until_s=None)
    hit(ctx)
    assert ctx.hero.status == "active"
    assert [c.id for c in ctx.hero.creature.conditions] == []
    assert ctx.hero.creature.death_saves.failures == 0
    assert "hero_died" not in [e.type for e in ctx.events]
    assert ctx.hero.creature.concentration is not None


def test_floor_is_silent_when_the_hero_stays_up(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=20)
    d = hit(ctx)
    assert hp_of(ctx) == 13
    assert FLOOR_LINE not in d.log


def test_floor_hero_with_one_hp_keeps_it_and_gets_the_line(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=1)
    d = hit(ctx)
    assert hp_of(ctx) == 1
    assert FLOOR_LINE in d.log


def test_floor_temp_hp_absorbing_the_blow_gives_no_line(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=4)
    ctx.hero.creature.hp_temp = 10
    d = hit(ctx)
    assert hp_of(ctx) == 4
    assert FLOOR_LINE not in d.log


def test_floor_turns_instant_death_into_one_hit_point(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=10, d10=(10, 10))
    ctx.hero.creature.hp_max = 10
    d = hit(ctx, "dangerous")
    assert hp_of(ctx) == 1
    assert ctx.hero.status == "active"
    assert d.result["hero_status"] == "alive"


def test_floor_deadly_after_a_failed_desperate_check_keeps_status_and_signal(registry, cfg):
    from protocol_kit import ScriptedRng

    rng = ScriptedRng(d6=[3, 1, 5], d10=[5, 6, 7, 8], d20=[1])
    ctx = crypt_ctx(registry, cfg, rng, dice=2, since=50, now=100, table=[])
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = 10
    ref = desperate(ctx, category="hard").result["roll_ref"]
    d = hit(ctx, "deadly", failed_roll_ref=ref)
    assert hp_of(ctx) == 1
    assert d.status == "accepted"
    assert not d.signal_to_master
    assert d.result["severity"] == "deadly"


def test_no_floor_in_a_turn_without_a_complication(registry, cfg):
    from protocol_kit import ScriptedRng

    rng = ScriptedRng(d10=[7], d20=[15, 15, 15], d4=[2])
    ctx = crypt_ctx(registry, cfg, rng, dice=0, since=0, now=0)
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = 4
    d = hit(ctx)
    assert hp_of(ctx) == 0
    assert FLOOR_LINE not in d.log


@pytest.mark.parametrize(
    "table", [[complication()], [complication(effect="time")]], ids=["plain", "time"],
)
def test_no_floor_after_a_complication_with_a_record(registry, cfg, table):
    ctx = floor_ctx(registry, cfg, hp=4, table=table, extra_d20=[15, 15, 15])
    d = hit(ctx)
    assert hp_of(ctx) == 0
    assert FLOOR_LINE not in d.log


def test_no_floor_for_damage_before_the_reckless_roll(registry, cfg):
    from protocol_kit import ScriptedRng

    rng = ScriptedRng(d6=[3, 1, 5], d10=[7], d20=[15, 15, 15, 20], d4=[2])
    ctx = crypt_ctx(registry, cfg, rng, dice=2, since=50, now=100, table=[])
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = 4
    d = hit(ctx)
    assert hp_of(ctx) == 0
    assert FLOOR_LINE not in d.log
    desperate(ctx)
    assert hp_of(ctx) == 0


def test_reckless_bare_complication_sets_the_floor_for_the_next_damage(registry, cfg):
    from protocol_kit import ScriptedRng

    rng = ScriptedRng(d6=[3, 1, 5], d10=[7], d20=[20])
    ctx = crypt_ctx(registry, cfg, rng, dice=2, since=50, now=100, table=[])
    ctx.hero.creature.hp_max = 20
    ctx.hero.creature.hp_current = 4
    desperate(ctx)
    d = hit(ctx)
    assert hp_of(ctx) == 1
    assert FLOOR_LINE in d.log


def test_floor_stays_after_a_later_reckless_complication_with_a_record(registry, cfg):
    ctx = floor_ctx(registry, cfg, hp=4)
    cfg.tension.complications = [complication()]
    pool(ctx).dice = 1
    ctx.rng.queues["d6"] = [1, 4]
    ctx.rng.queues["d20"] = [20]
    desperate(ctx)
    assert pool(ctx).ticks == 2
    hit(ctx)
    assert hp_of(ctx) == 1


def test_floor_is_gone_in_the_next_turn(registry, cfg):
    from protocol_kit import ScriptedRng

    ctx = floor_ctx(registry, cfg, hp=4)
    later = make_ctx(
        registry, cfg, ScriptedRng(d10=[7], d20=[15, 15, 15], d4=[2]), bundle=ctx.bundle,
    )
    d = hit(later)
    assert hp_of(later) == 0
    assert FLOOR_LINE not in d.log


def travel_into_hostile_forest(registry, cfg):
    # шаг 266, П2 (отчёт мамы): вход в зону путём посреди хода, пула у зоны ещё нет
    ctx = make_ctx(registry, cfg, PoolRng())
    forest = ctx.bundle.world.locations["forest"]
    forest.hostile = True
    forest.traps = ["poisoned_needle"]
    apply(ctx, req("advance_time", travel_to="forest"))
    return ctx, forest


def test_reckless_action_after_travel_into_a_zone_grows_the_new_pool(registry, cfg):
    ctx, forest = travel_into_hostile_forest(registry, cfg)
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.status == "accepted"
    assert forest.tension.dice == 1


def test_reckless_action_after_travel_tells_the_stage(registry, cfg):
    ctx, _ = travel_into_hostile_forest(registry, cfg)
    d = apply(ctx, req("reckless_action", cause="выбил дверь"))
    assert d.result["tension"]["stage"] == "тихо"


def test_desperate_check_after_travel_into_a_zone_grows_the_new_pool(registry, cfg):
    ctx, forest = travel_into_hostile_forest(registry, cfg)
    d = desperate(ctx)
    assert d.status == "accepted"
    assert forest.tension.dice == 1


def test_floor_does_not_help_a_hero_who_is_already_down(registry, cfg):
    from ai_dm.state.creature import AppliedCondition

    ctx = floor_ctx(registry, cfg, hp=4, d10=(3,), extra_d20=[2, 2, 2])
    ctx.hero.creature.hp_current = 0
    ctx.hero.creature.conditions.append(AppliedCondition(id="unconscious", source="0_hp"))
    d = hit(ctx)
    assert ctx.hero.status == "dead"
    assert FLOOR_LINE not in d.log
