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
