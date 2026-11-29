# Шаг 262, П3: поиск, обезвреживание и срабатывание ловушек (docs/plan-262.md, «Тесты» П3).
# Ожидаемый API (предположение доебы, вопрос к папе/кабану -- плану точных имён полей не дал):
#   trap_search{skill: perception|investigation} -- бросок героя движком, без СЛ в строке и без
#       цены 265; результат {"found": [id найденных PlacedTrap]}; строка ленты "Поиск ловушек: ...";
#       находит скрытую ловушку локации героя, если итог >= detect.dc и навык совпал с detect.skill.
#   trap_disarm{trap_id: id PlacedTrap} -- найденная ловушка; disarm без skill/dc -- state
#       "disarmed" без броска, строка "Ловушка обезврежена: <имя>"; с skill (игла) -- бросок движка
#       в позиции risky, результат {"roll_ref"}, roll_ref в ctx.used_rolls; провал -- строка
#       "Сработала ловушка: <имя>" и срабатывание; скрытая ловушка -- Invalid.
#   trap_trigger{trap_id, failed_roll_ref} -- по проваленной проверке героя; бросок тратится;
#       повтор по уже сработавшей ловушке без сброса -- Decision "rejected".
#   Срабатывание: тяжесть trap.severity_by_level.get(hazard_band(Hidden.level), trap.severity),
#       кубы hazard_dice(Hidden.level, тяжесть), СЛ save.dc по полосе Hidden.level; спасбросок
#       движка; провал -- урон и condition; успех -- половина (save.half, вниз) или ничего; без save
#       -- урон без спасброска. После: resets -- state "found", иначе "sprung".
#   Страховка: travel из локации со скрытой path-ловушкой срабатывает её, если цель не та, откуда
#       пришёл (Hidden.entered_from); object-ловушки, найденные и обезвреженные -- нет.
import pytest
from protocol_kit import ScriptedRng, dump, make_bundle, make_ctx, req
from pydantic import ValidationError

from ai_dm.content.models.traps import Trap
from ai_dm.protocol.apply import HANDLERS, apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.schema import MODE_TOOLS
from ai_dm.rules.creatures import purge_expired
from ai_dm.rules.derived import skill_bonus
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry
from ai_dm.state.hero import Journey
from ai_dm.state.session import ChapterState
from ai_dm.state.world import Connection, God, Hidden, Location, PlacedTrap

TRAP_REQUESTS = ("trap_search", "trap_disarm", "trap_trigger", "trap_escape")


def trap_ctx(registry, cfg, traps, *, level=1, entered_from=None, reg=None, **queues):
    # герой в «Лесу», в нём расставлено скрытое: traps -- [(trap_id, state)] -> t1, t2...
    queues.setdefault("d20", [])
    ctx = make_ctx(reg or registry, cfg, ScriptedRng(**queues))
    ctx.hero.location_id = "forest"
    placed = [
        PlacedTrap(id=f"t{n}", trap_id=trap_id, state=state)
        for n, (trap_id, state) in enumerate(traps, 1)
    ]
    ctx.bundle.world.locations["forest"].hidden = Hidden(
        level=level, traps=placed, entered_from=entered_from
    )
    return ctx


def face_for(ctx, skill, total):
    # грань d20, дающая сумму total (без естественных 1 и 20)
    face = total - skill_bonus(ctx.hero, ctx.registry, skill)
    assert 2 <= face <= 19
    return face


def placed(ctx, trap_id="t1"):
    return next(t for t in ctx.bundle.world.locations["forest"].hidden.traps if t.id == trap_id)


def hp_lost(ctx):
    return 200 - ctx.hero.creature.hp_current


def condition_ids(ctx):
    return [c.id for c in ctx.hero.creature.conditions]


def search(ctx, skill="perception"):
    return apply(ctx, req("trap_search", skill=skill))


def disarm(ctx, trap_id="t1"):
    return apply(ctx, req("trap_disarm", trap_id=trap_id))


def failed_check(ctx):
    # проваленная проверка героя (первая грань d20 очереди -- 1)
    return apply(ctx, req("skill_check", skill="persuasion", category="hard")).result["roll_ref"]


def trigger(ctx, trap_id="t1"):
    ref = failed_check(ctx)
    return apply(ctx, req("trap_trigger", trap_id=trap_id, failed_roll_ref=ref))


def fixture_registry(registry):
    # ловушка без привязки к камню: тяжесть nuisance, на полосе 5-10 -- deadly
    trap = Trap.model_validate({
        "id": "band_probe", "name": "Проба полос", "source": "test", "license": "test",
        "severity": "nuisance", "levels": [1, 20], "severity_by_level": {"5-10": "deadly"},
        "trigger": {"kind": "path", "text": "плита"},
        "detect": {"skill": "perception", "dc": 15},
        "disarm": {"text": "клин"},
        "save": {"ability": "dex", "dc": [10]},
        "damage_type": "bludgeoning",
    })
    return registry.with_items({"trap": [trap]})


# наборы инструментов

@pytest.mark.parametrize("name", TRAP_REQUESTS)
def test_trap_request_is_in_explore_tools(name):
    assert name in MODE_TOOLS["explore"]


@pytest.mark.parametrize("name", TRAP_REQUESTS)
def test_trap_request_has_a_handler(name):
    assert name in HANDLERS


def test_trap_trigger_request_has_no_severity_field():
    # без поля тяжести запрос годен, с ним -- нет (extra="forbid")
    req("trap_trigger", trap_id="t1", failed_roll_ref="r1")
    with pytest.raises(ValidationError):
        req("trap_trigger", trap_id="t1", failed_roll_ref="r1", severity="deadly")


# trap_search

def test_search_with_total_equal_to_dc_finds_the_trap(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 15)]
    d = search(ctx)
    assert d.result["found"] == ["t1"]
    assert placed(ctx).state == "found"


def test_search_with_total_below_dc_leaves_the_trap_hidden(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 14)]
    d = search(ctx)
    assert d.result["found"] == []
    assert placed(ctx).state == "hidden"


def test_search_by_a_dead_hero_is_invalid_and_rolls_nothing(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[20])
    ctx.hero.status = "dead"
    d = search(ctx)
    assert isinstance(d, Invalid)
    assert d.code == "hero_dead"
    assert len(ctx.rolls) == 0
    assert placed(ctx).state == "hidden"


def test_search_line_starts_with_search_label(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[10])
    assert search(ctx).log[0].startswith("Поиск ловушек:")


@pytest.mark.parametrize("word", ["СЛ", "успех", "провал"])
def test_search_line_has_no_dc_and_no_outcome_word(registry, cfg, word):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[10])
    assert word.lower() not in search(ctx).log[0].lower()


@pytest.mark.parametrize("hidden", [False, True], ids=["not_placed", "no_traps"])
def test_search_in_a_place_without_traps_gives_empty_list(registry, cfg, hidden):
    ctx = trap_ctx(registry, cfg, [], d20=[10])
    if not hidden:
        ctx.bundle.world.locations["forest"].hidden = None
    d = search(ctx)
    assert d.result["found"] == []
    assert d.log[0].startswith("Поиск ловушек:")


def test_perception_search_never_finds_an_investigation_trap(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("hidden_pit", "hidden")], d20=[20])
    d = search(ctx)
    assert d.result["found"] == []
    assert placed(ctx).state == "hidden"


def test_investigation_search_finds_an_investigation_trap(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("hidden_pit", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "investigation", 15)]
    assert search(ctx, "investigation").result["found"] == ["t1"]


def test_failed_search_owes_no_price(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[2])
    search(ctx)
    assert ctx.unpaid_fails == []


# trap_disarm

def test_disarm_without_check_marks_trap_disarmed_and_rolls_nothing(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    d = disarm(ctx)
    assert isinstance(d, Decision)
    assert placed(ctx).state == "disarmed"
    assert ctx.rng.calls == []


def test_disarm_without_check_gives_disarmed_line(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    assert "Ловушка обезврежена: Падающая сеть" in disarm(ctx).log


def needle_fail_ctx(registry, cfg):
    # обезвреживание иглы провалено (грань 2), спасбросок Телосложения провален, урон 1d10 = 5
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[2, 1], d10=[5])
    return ctx, disarm(ctx)


def test_failed_needle_disarm_gives_sprung_line(registry, cfg):
    _, d = needle_fail_ctx(registry, cfg)
    assert "Сработала ловушка: Отравленная игла" in d.log


def test_failed_needle_disarm_deals_damage(registry, cfg):
    ctx, _ = needle_fail_ctx(registry, cfg)
    assert hp_lost(ctx) == 5


def test_failed_needle_disarm_spends_its_roll(registry, cfg):
    ctx, d = needle_fail_ctx(registry, cfg)
    assert d.result["roll_ref"] in ctx.used_rolls


def test_failed_needle_disarm_leaves_no_unpaid_fail(registry, cfg):
    ctx, _ = needle_fail_ctx(registry, cfg)
    assert ctx.unpaid_fails == []


def test_needle_disarm_roll_is_risky(registry, cfg):
    ctx, d = needle_fail_ctx(registry, cfg)
    assert ctx.rolls[d.result["roll_ref"]].tags["position"] == "risky"


def test_successful_needle_disarm_marks_it_disarmed(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[20])
    disarm(ctx)
    assert placed(ctx).state == "disarmed"


def test_successful_needle_disarm_does_no_damage(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[20])
    disarm(ctx)
    assert hp_lost(ctx) == 0


def test_disarming_a_hidden_trap_is_invalid_and_changes_nothing(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")])
    before = dump(ctx)
    assert isinstance(disarm(ctx), Invalid)
    assert dump(ctx) == before


# trap_trigger

def test_trigger_with_failed_roll_springs_the_trap(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    d = trigger(ctx)
    assert isinstance(d, Decision)
    assert d.status == "accepted"
    assert placed(ctx).state == "sprung"


def test_trigger_spends_the_failed_roll(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    trigger(ctx)
    assert "r1" in ctx.used_rolls


def test_trigger_gives_sprung_line(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    assert "Сработала ловушка: Падающая сеть" in trigger(ctx).log


def test_repeated_trigger_without_reset_is_rejected(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1, 1])
    trigger(ctx)
    d = trigger(ctx)
    assert d.status == "rejected"
    assert d.signal_to_master


def test_trap_with_reset_is_found_after_springing(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("poisoned_darts", "hidden")], d20=[1, 1], d10=[5, 5, 5, 5]
    )
    trigger(ctx)
    assert placed(ctx).state == "found"


# урон: тяжесть, кубы, полосы

@pytest.mark.parametrize(
    "level, dice", [(1, 4), (5, 10), (11, 18), (17, 24)], ids=["1-4", "5-10", "11-16", "17-20"]
)
def test_trap_without_band_table_uses_its_severity_on_every_band(registry, cfg, level, dice):
    # «Обрушение свода»: deadly на всех полосах, кубы -- hazard_dice(Hidden.level, deadly)
    ctx = trap_ctx(
        registry, cfg, [("collapsing_roof", "hidden")], level=level, d20=[1, 1], d10=[5] * dice
    )
    trigger(ctx)
    assert hp_lost(ctx) == 5 * dice


@pytest.mark.parametrize("level", [11, 16, 17, 20])
def test_rolling_stone_rolls_ten_dice_on_both_bands(registry, cfg, level):
    # 11-16 dangerous = 10d10, 17-20 nuisance (severity_by_level) = 10d10, а не 18d10
    ctx = trap_ctx(
        registry, cfg, [("rolling_stone", "hidden")], level=level, d20=[1, 1], d10=[5] * 10
    )
    trigger(ctx)
    assert hp_lost(ctx) == 50


def test_rolling_stone_failed_save_gives_prone(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("rolling_stone", "hidden")], level=11, d20=[1, 1], d10=[5] * 10
    )
    trigger(ctx)
    assert "prone" in condition_ids(ctx)


def test_rolling_stone_passed_save_does_no_damage(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("rolling_stone", "hidden")], level=11, d20=[1, 20])
    trigger(ctx)
    assert hp_lost(ctx) == 0


def test_rolling_stone_passed_save_gives_no_condition(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("rolling_stone", "hidden")], level=11, d20=[1, 20])
    trigger(ctx)
    assert condition_ids(ctx) == []


@pytest.mark.parametrize(
    "level, dice", [(4, 1), (5, 10), (10, 10), (11, 4)], ids=["4", "5", "10", "11"]
)
def test_trap_severity_by_level_is_read_from_the_band(registry, cfg, level, dice):
    # nuisance, на 5-10 -- deadly: 1d10 / 10d10 / 10d10 / 4d10 (nuisance на 11-16)
    reg = fixture_registry(registry)
    ctx = trap_ctx(
        registry, cfg, [("band_probe", "hidden")], level=level, reg=reg, d20=[1, 1],
        d10=[5] * dice,
    )
    trigger(ctx)
    assert hp_lost(ctx) == 5 * dice


def test_pack_rolling_stone_for_a_third_level_hero_is_base_dangerous(registry, cfg):
    # 2d10 (1-4:dangerous): ключа полосы 1-4 нет, действует базовая severity
    ctx = trap_ctx(
        registry, cfg, [("rolling_stone", "hidden")], level=3, d20=[1, 1], d10=[5, 5]
    )
    trigger(ctx)
    assert hp_lost(ctx) == 10


def test_dice_follow_hidden_level_not_current_hero_level(registry, cfg):
    # расставлено на 4-м, сработало на 5-м: 4d10 (1-4:deadly), не 10d10
    ctx = trap_ctx(
        registry, cfg, [("collapsing_roof", "hidden")], level=4, d20=[1, 1], d10=[1] + [5] * 4
    )
    # на проваленной проверке героя 5-го уровня +d10 Тактического ума: первый d10 очереди
    ctx.hero.sheet.primary.level = 5
    trigger(ctx)
    assert hp_lost(ctx) == 20


# спасбросок: половина, ничего, состояния

@pytest.mark.parametrize("trap_id", ["collapsing_roof", "fire_casting_statue"])
def test_passed_save_halves_damage_rounding_down(registry, cfg, trap_id):
    # 4d10 = 5+5+5+6 = 21 -> 10
    ctx = trap_ctx(registry, cfg, [(trap_id, "hidden")], d20=[1, 20], d10=[5, 5, 5, 6])
    trigger(ctx)
    assert hp_lost(ctx) == 10


def test_passed_save_half_damage_has_a_line_right_after_the_damage_line(registry, cfg):
    # Р30 (п. 51): «Спасбросок пройден: 21 → 10 дробящий» сразу за строкой урона
    ctx = trap_ctx(registry, cfg, [("collapsing_roof", "hidden")], d20=[1, 20], d10=[5, 5, 5, 6])
    log = trigger(ctx).log
    at = next(i for i, line in enumerate(log) if line.startswith("Урон (опасность)"))
    assert log[at + 1] == "Спасбросок пройден: 21 → 10 дробящий"


def test_failed_save_has_no_passed_save_line(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("collapsing_roof", "hidden")], d20=[1, 1], d10=[5, 5, 5, 6])
    assert not any("Спасбросок пройден" in line for line in trigger(ctx).log)


def test_passed_save_without_half_has_no_passed_save_line(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_darts", "hidden")], d20=[1, 20])
    assert not any("Спасбросок пройден" in line for line in trigger(ctx).log)


def test_half_damage_then_resistance_lines_go_in_order_21_10_5(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    ctx = trap_ctx(registry, cfg, [("collapsing_roof", "hidden")], d20=[1, 20], d10=[5, 5, 5, 6])
    ctx.hero.creature.active_effects = [ActiveEffect(
        id="stoneskin_elixir", source="h1", kind="resist", params={"damage_type": "bludgeoning"},
    )]
    log = trigger(ctx).log
    at = next(i for i, line in enumerate(log) if line.startswith("Урон (опасность)"))
    assert log[at + 1] == "Спасбросок пройден: 21 → 10 дробящий"
    assert log[at + 2].startswith("Сопротивление") and log[at + 2].endswith("10 → 5 дробящий")
    assert hp_lost(ctx) == 5


def test_passed_save_without_half_does_no_damage(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_darts", "hidden")], d20=[1, 20])
    trigger(ctx)
    assert hp_lost(ctx) == 0


def test_failed_save_net_restrains_without_damage(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    trigger(ctx)
    assert "restrained" in condition_ids(ctx)
    assert hp_lost(ctx) == 0


def test_failed_save_needle_poisons_and_hurts(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 1], d10=[5])
    trigger(ctx)
    assert "poisoned" in condition_ids(ctx)
    assert hp_lost(ctx) == 5


def test_passed_save_needle_gives_no_condition(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 20])
    trigger(ctx)
    assert condition_ids(ctx) == []


def test_trap_without_save_hits_without_saving_throw(registry, cfg):
    # «Яма с кольями», 1-й уровень: 2d10 без спасброска (очередь d20 -- только проваленная проверка)
    ctx = trap_ctx(registry, cfg, [("spiked_pit", "hidden")], d20=[1], d10=[5, 5])
    d = trigger(ctx)
    assert isinstance(d, Decision)
    assert hp_lost(ctx) == 10


# страховка на выходе

def exit_ctx(registry, cfg, traps, entered_from="vale", **queues):
    ctx = trap_ctx(registry, cfg, traps, entered_from=entered_from, **queues)
    forest = ctx.bundle.world.locations["forest"]
    forest.connections.append(Connection(to="deep", distance_m=1000))
    ctx.bundle.world.locations["deep"] = Location(id="deep", name="Чаща")
    return ctx


def leave(ctx, to):
    return apply(ctx, req("advance_time", travel_to=to))


def test_leaving_forward_springs_a_hidden_path_trap(registry, cfg):
    ctx = exit_ctx(registry, cfg, [("hidden_pit", "hidden")], d10=[5])
    leave(ctx, "deep")
    assert placed(ctx).state == "sprung"
    assert hp_lost(ctx) == 5


def test_leaving_back_to_where_hero_came_from_does_not_spring(registry, cfg):
    ctx = exit_ctx(registry, cfg, [("hidden_pit", "hidden")], d10=[5])
    ctx.bundle.world.locations["forest"].connections.append(Connection(to="vale", distance_m=4800))
    leave(ctx, "vale")
    assert placed(ctx).state == "hidden"


def test_object_trap_does_not_spring_on_leaving(registry, cfg):
    ctx = exit_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1], d10=[5])
    leave(ctx, "deep")
    assert placed(ctx).state == "hidden"


@pytest.mark.parametrize("state", ["found", "disarmed"])
def test_found_or_disarmed_trap_does_not_spring_on_leaving(registry, cfg, state):
    ctx = exit_ctx(registry, cfg, [("hidden_pit", state)], d10=[5])
    leave(ctx, "deep")
    assert placed(ctx).state == state


def deep_forest_ctx(registry, cfg, **queues):
    # Вейл -> Лес (враждебный, яма от пака) -> Чаща
    ctx = make_ctx(registry, cfg, ScriptedRng(**queues))
    world = ctx.bundle.world
    world.locations["forest"].hostile = True
    world.locations["forest"].traps = ["hidden_pit"]
    world.locations["forest"].connections.append(Connection(to="deep", distance_m=1000))
    world.locations["deep"] = Location(id="deep", name="Чаща")
    return ctx


def test_entering_records_where_hero_came_from(registry, cfg):
    ctx = deep_forest_ctx(registry, cfg)
    leave(ctx, "forest")
    assert ctx.bundle.world.locations["forest"].hidden.entered_from == "vale"


def test_hidden_trap_set_on_entry_springs_when_hero_goes_on(registry, cfg):
    ctx = deep_forest_ctx(registry, cfg, d10=[5])
    leave(ctx, "forest")
    leave(ctx, "deep")
    assert ctx.bundle.world.locations["forest"].hidden.traps[0].state == "sprung"


def test_passive_check_on_entry_adds_no_roll(registry, cfg):
    ctx = deep_forest_ctx(registry, cfg)
    leave(ctx, "forest")
    assert ctx.rolls == {}


# ответы папы («Правки по ревью», «П3, вопросы доебы до кода»)

def test_search_signal_names_the_found_trap_without_dc(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 15)]
    d = search(ctx)
    assert "Отравленная игла" in d.signal_to_master
    assert "СЛ" not in d.signal_to_master


def test_search_signal_has_no_names_when_nothing_found(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[2])
    assert "Отравленная игла" not in (search(ctx).signal_to_master or "")


def test_successful_needle_disarm_gives_disarmed_line(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[20])
    assert "Ловушка обезврежена: Отравленная игла" in disarm(ctx).log


@pytest.mark.parametrize("state", ["disarmed", "sprung"])
def test_disarming_a_disarmed_or_sprung_trap_is_rejected(registry, cfg, state):
    ctx = trap_ctx(registry, cfg, [("falling_net", state)])
    d = disarm(ctx)
    assert d.status == "rejected"
    assert placed(ctx).state == state


def test_disarm_of_unknown_trap_id_is_invalid(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    assert isinstance(disarm(ctx, "t9"), Invalid)


def test_trigger_of_unknown_trap_id_is_invalid(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1])
    assert isinstance(trigger(ctx, "t9"), Invalid)


def test_trigger_of_a_disarmed_trap_is_rejected(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "disarmed")], d20=[1])
    assert trigger(ctx).status == "rejected"
    assert placed(ctx).state == "disarmed"


def test_rejected_trigger_does_not_spend_the_roll(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "disarmed")], d20=[1])
    trigger(ctx)
    assert "r1" not in ctx.used_rolls


def test_trigger_of_a_found_trap_springs_it(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")], d20=[1, 1])
    trigger(ctx)
    assert placed(ctx).state == "sprung"


def test_trap_save_roll_is_an_engine_roll(registry, cfg):
    # r1 -- проваленная проверка героя, r2 -- спасбросок ловушки: как failed_roll_ref не годится
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    trigger(ctx)
    assert "r2" in ctx.engine_rolls
    assert "r1" not in ctx.engine_rolls


def test_sprung_line_comes_before_save_and_damage_lines(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 1], d10=[5])
    d = trigger(ctx)
    assert d.log[0] == "Сработала ловушка: Отравленная игла"
    assert len(d.log) > 1


@pytest.mark.parametrize("request_name", ["trap_trigger", "trap_disarm"])
def test_dead_hero_gets_invalid(registry, cfg, request_name):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    ctx.hero.status = "dead"
    assert isinstance(apply(ctx, req(request_name, trap_id="t1")), Invalid)


def test_spring_dropping_hero_to_zero_gives_damage_lines(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 1, 15, 15, 15], d10=[5], d4=[1]
    )
    ctx.hero.creature.hp_current = 3
    d = trigger(ctx)
    assert any("падает без сознания" in line for line in d.log)
    assert any("Спасброски от смерти вне боя" in line for line in d.log)


# entered_from

def test_reentry_from_another_side_overwrites_entered_from(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("hidden_pit", "found")], entered_from="vale")
    world = ctx.bundle.world
    world.locations["deep"] = Location(
        id="deep", name="Чаща", connections=[Connection(to="forest", distance_m=1000)]
    )
    ctx.hero.location_id = "deep"
    leave(ctx, "forest")
    assert world.locations["forest"].hidden.entered_from == "deep"


def test_unknown_entered_from_never_springs_path_trap(registry, cfg):
    ctx = exit_ctx(registry, cfg, [("hidden_pit", "hidden")], entered_from=None, d10=[5])
    leave(ctx, "deep")
    assert placed(ctx).state == "hidden"


# Р21: failed_roll_ref необязателен (п. 40)

def test_trigger_without_roll_ref_springs_and_spends_nothing(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1])
    d = apply(ctx, req("trap_trigger", trap_id="t1"))
    assert d.status == "accepted"
    assert placed(ctx).state == "sprung"
    assert ctx.used_rolls == set()


def test_trigger_with_roll_of_a_success_is_rejected(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[20])
    ref = apply(ctx, req("skill_check", skill="persuasion", category="very_easy")).result[
        "roll_ref"
    ]
    d = apply(ctx, req("trap_trigger", trap_id="t1", failed_roll_ref=ref))
    assert d.status == "rejected"
    assert placed(ctx).state == "hidden"


def test_trigger_with_an_already_spent_roll_is_rejected(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("falling_net", "hidden"), ("falling_net", "hidden")], d20=[1, 1]
    )
    ref = failed_check(ctx)
    apply(ctx, req("trap_trigger", trap_id="t1", failed_roll_ref=ref))
    d = apply(ctx, req("trap_trigger", trap_id="t2", failed_roll_ref=ref))
    assert d.status == "rejected"
    assert placed(ctx, "t2").state == "hidden"


def test_trigger_with_an_engine_roll_is_rejected(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("falling_net", "hidden"), ("falling_net", "hidden")], d20=[1, 1]
    )
    trigger(ctx)
    d = apply(ctx, req("trap_trigger", trap_id="t2", failed_roll_ref="r2"))
    assert d.status == "rejected"
    assert placed(ctx, "t2").state == "hidden"


# Р22: страховка прерывает путь (п. 41)

def two_pits_ctx(registry, cfg):
    return exit_ctx(registry, cfg, [("hidden_pit", "hidden"), ("hidden_pit", "hidden")], d10=[5, 5])


def test_exit_springs_only_the_first_trap(registry, cfg):
    ctx = two_pits_ctx(registry, cfg)
    leave(ctx, "deep")
    assert (placed(ctx, "t1").state, placed(ctx, "t2").state) == ("sprung", "hidden")


def test_exit_spring_keeps_hero_in_place_and_clock_still(registry, cfg):
    ctx = two_pits_ctx(registry, cfg)
    before = ctx.bundle.world.clock.now_s
    leave(ctx, "deep")
    assert ctx.hero.location_id == "forest"
    assert ctx.bundle.world.clock.now_s == before


def test_exit_spring_line_is_followed_by_the_cut_line(registry, cfg):
    ctx = two_pits_ctx(registry, cfg)
    log = leave(ctx, "deep").log
    sprung = next(i for i, line in enumerate(log) if line.startswith("Сработала ловушка"))
    cut = log.index("Путь к «Чаща» прерван: остаёшься в «Лес»")
    assert cut > sprung


def test_next_exit_springs_the_next_trap(registry, cfg):
    ctx = two_pits_ctx(registry, cfg)
    leave(ctx, "deep")
    leave(ctx, "deep")
    assert placed(ctx, "t2").state == "sprung"


# Р23, Р24: строка обезвреживания, повторный поиск (п. 43, 44)

def test_failed_needle_disarm_roll_line_ends_with_dc_and_fail(registry, cfg):
    _, d = needle_fail_ctx(registry, cfg)
    assert any(line.endswith("против СЛ 15 → провал") for line in d.log)


def test_successful_needle_disarm_roll_line_ends_with_dc_and_success(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[20])
    assert any(line.endswith("против СЛ 15 → успех") for line in disarm(ctx).log)


def test_second_search_is_accepted_and_rolls_again(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[2, 2])
    search(ctx)
    d = search(ctx)
    assert d.status == "accepted"
    assert len(ctx.rolls) == 2


# Р25: освобождение из сети (п. 42)

@pytest.mark.parametrize("level, dc", [(4, 10), (5, 12), (11, 14), (17, 16)])
def test_net_restraint_carries_source_and_escape_dc_by_band(registry, cfg, level, dc):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], level=level, d20=[1, 1])
    trigger(ctx)
    cond = next(c for c in ctx.hero.creature.conditions if c.id == "restrained")
    assert (cond.source, cond.dc, cond.expires) == ("trap:falling_net", dc, None)


def test_same_trap_does_not_stack_the_same_condition(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("falling_net", "hidden"), ("falling_net", "hidden")], d20=[1] * 6
    )
    trigger(ctx, "t1")
    trigger(ctx, "t2")
    assert condition_ids(ctx).count("restrained") == 1


def netted_ctx(registry, cfg, face=None, **queues):
    # герой опутан сетью с СЛ освобождения 10; face -- итог Атлетики
    ctx = trap_ctx(registry, cfg, [], **queues)
    ctx.hero.creature.conditions.append(
        AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    if face is not None:
        ctx.rng.queues["d20"] = [face_for(ctx, "athletics", face)]
    return ctx


def escape(ctx):
    return apply(ctx, req("trap_escape"))


def test_escape_with_total_equal_to_dc_frees_the_hero(registry, cfg):
    ctx = netted_ctx(registry, cfg, 10, d20=[1])
    d = escape(ctx)
    assert d.result["freed"] is True
    assert condition_ids(ctx) == []


def test_escape_roll_line_has_dc_and_success(registry, cfg):
    ctx = netted_ctx(registry, cfg, 10, d20=[1])
    assert any("против СЛ 10 → успех" in line for line in escape(ctx).log)


def test_escape_with_total_below_dc_keeps_the_condition(registry, cfg):
    ctx = netted_ctx(registry, cfg, 9, d20=[1])
    d = escape(ctx)
    assert d.result["freed"] is False
    assert condition_ids(ctx) == ["restrained"]


def test_failed_escape_line_says_fail_and_no_freed_line(registry, cfg):
    ctx = netted_ctx(registry, cfg, 9, d20=[1])
    log = escape(ctx).log
    assert any("против СЛ 10 → провал" in line for line in log)
    assert "Освободился из ловушки: Падающая сеть" not in log


def test_successful_escape_adds_freed_line(registry, cfg):
    ctx = netted_ctx(registry, cfg, 10, d20=[1])
    assert "Освободился из ловушки: Падающая сеть" in escape(ctx).log


def test_failed_escape_can_be_repeated(registry, cfg):
    ctx = netted_ctx(registry, cfg, 9, d20=[1])
    escape(ctx)
    ctx.rng.queues["d20"] = [face_for(ctx, "athletics", 10)]
    assert escape(ctx).result["freed"] is True


def test_escape_roll_is_the_heros_own_not_an_engine_roll(registry, cfg):
    ctx = netted_ctx(registry, cfg, 9, d20=[1])
    ref = escape(ctx).result["roll_ref"]
    assert ctx.roll_actors[ref] == "hero"
    assert ref not in ctx.engine_rolls


def test_failed_escape_has_no_position_and_no_price(registry, cfg):
    ctx = netted_ctx(registry, cfg, 9, d20=[1])
    ref = escape(ctx).result["roll_ref"]
    assert ctx.rolls[ref].tags.get("position") is None
    assert ctx.unpaid_fails == []


def test_escape_without_trap_condition_is_rejected(registry, cfg):
    ctx = trap_ctx(registry, cfg, [])
    assert escape(ctx).status == "rejected"


def test_escape_from_a_foreign_restraint_is_rejected_and_keeps_it(registry, cfg):
    ctx = trap_ctx(registry, cfg, [])
    ctx.hero.creature.conditions.append(AppliedCondition(id="restrained", source="hero"))
    assert escape(ctx).status == "rejected"
    assert condition_ids(ctx) == ["restrained"]


def test_escape_of_a_dead_hero_is_invalid(registry, cfg):
    ctx = netted_ctx(registry, cfg)
    ctx.hero.status = "dead"
    assert isinstance(escape(ctx), Invalid)


# Р27 (в): travel не пускает опутанного (п. 48)

def netted_travel_ctx(registry, cfg, condition):
    ctx = trap_ctx(registry, cfg, [])
    ctx.bundle.world.locations["forest"].connections.append(
        Connection(to="deep", distance_m=1000)
    )
    ctx.bundle.world.locations["deep"] = Location(id="deep", name="Чаща")
    ctx.hero.creature.conditions.append(condition)
    return ctx


def test_travel_refuses_a_hero_netted_by_a_trap(registry, cfg):
    ctx = netted_travel_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    before = ctx.bundle.world.clock.now_s
    d = leave(ctx, "deep")
    assert isinstance(d, Decision)
    assert d.status == "rejected"
    assert d.reason == "герой опутан: сначала освободись"
    assert "Падающая сеть" in d.signal_to_master
    assert "trap_escape" in d.signal_to_master
    assert d.log == []
    assert ctx.hero.location_id == "forest"
    assert ctx.bundle.world.clock.now_s == before


def test_netted_hero_may_stay_at_the_node_of_an_unfinished_journey(registry, cfg):
    ctx = netted_travel_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    ctx.hero.journey = Journey(to="deep", pace="normal", start_id="vale")
    d = leave(ctx, "forest")
    assert d.status == "accepted"
    assert d.log == ["Путь к «Чаща» прерван: остаёшься в «Лес»"]
    assert ctx.hero.journey is None


def test_netted_hero_refused_travel_leaves_a_hidden_path_trap_hidden(registry, cfg):
    ctx = netted_travel_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    ctx.bundle.world.locations["forest"].hidden.traps.append(
        PlacedTrap(id="t1", trap_id="hidden_pit", state="hidden")
    )
    d = leave(ctx, "deep")
    assert d.status == "rejected"
    assert placed(ctx).state == "hidden"


def test_travel_lets_a_foreign_restraint_go(registry, cfg):
    ctx = netted_travel_ctx(registry, cfg, AppliedCondition(id="restrained", source="hero"))
    leave(ctx, "deep")
    assert ctx.hero.location_id == "deep"


def test_travel_lets_a_poisoned_hero_go(registry, cfg):
    ctx = netted_travel_ctx(
        registry, cfg, AppliedCondition(id="poisoned", source="trap:poisoned_needle")
    )
    leave(ctx, "deep")
    assert ctx.hero.location_id == "deep"


# Р26: сроки состояний от ловушек (п. 45)

@pytest.mark.parametrize(
    "trap_id, level, cond, seconds, dice",
    [("poisoned_needle", 1, "poisoned", 3600, 1), ("rolling_stone", 11, "prone", 60, 10)],
)
def test_condition_expires_after_trap_duration(registry, cfg, trap_id, level, cond, seconds, dice):
    ctx = trap_ctx(
        registry, cfg, [(trap_id, "hidden")], level=level, d20=[1, 1], d10=[5] * dice
    )
    trigger(ctx)
    start = ctx.bundle.world.clock.now_s
    ctx.bundle.world.clock.now_s = start + seconds - 1
    purge_expired(ctx.bundle)
    assert cond in condition_ids(ctx)
    ctx.bundle.world.clock.now_s = start + seconds
    purge_expired(ctx.bundle)
    assert cond not in condition_ids(ctx)


# разбор выживших мутантов П3 (текст ответа движка, ключи результата, часы мира, владелец броска)

def expire_effect(ctx, target):
    # эффект -100 на броски вида target, истёкший к часам мира: учитывать его нельзя
    ctx.bundle.world.clock.now_s = 1000
    ctx.hero.creature.active_effects.append(ActiveEffect(
        id="old_curse", source="x", kind="modifier",
        params={"target": target, "amount": -100}, expires=Expiry(kind="seconds", value=500),
    ))


def test_hero_dead_invalid_explains_traps_no_longer_touch_him(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")])
    ctx.hero.status = "dead"
    assert search(ctx).message == "герой мёртв: ловушки его уже не касаются"


def test_unknown_trap_id_gives_unknown_trap_code(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    assert disarm(ctx, "t9").code == "unknown_trap"


def test_disarm_in_a_place_without_hidden_gives_unknown_trap(registry, cfg):
    ctx = trap_ctx(registry, cfg, [])
    ctx.bundle.world.locations["forest"].hidden = None
    assert disarm(ctx).code == "unknown_trap"


def test_search_roll_line_names_skill_ability_and_bonus_parts(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[10])
    assert search(ctx).log == ["Поиск ловушек: Восприятие (Мдр): d20 (10) + 2 мастерство = 12"]


def test_search_takes_an_effect_bound_to_the_searched_skill(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.hero.creature.active_effects.append(ActiveEffect(
        id="keen", source="x", kind="modifier",
        params={"target": "skill", "skill": "perception", "amount": 5},
    ))
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 10)]
    assert search(ctx).result["found"] == ["t1"]


def test_search_ignores_an_expired_effect(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 15)]
    expire_effect(ctx, "ability_check")
    assert search(ctx).result["found"] == ["t1"]


def test_search_roll_belongs_to_the_hero(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[10])
    search(ctx)
    assert ctx.roll_actors["r1"] == "hero"


def test_search_that_finds_nothing_gives_no_signal(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[2])
    assert search(ctx).signal_to_master is None


def test_search_signal_lists_found_trap_names_separated_by_comma(registry, cfg):
    ctx = trap_ctx(
        registry, cfg, [("poisoned_needle", "hidden"), ("falling_net", "hidden")], d20=[1]
    )
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 15)]
    assert "Отравленная игла, Падающая сеть" in search(ctx).signal_to_master


def test_search_result_is_roll_ref_and_found_ids(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "perception", 15)]
    assert search(ctx).result == {"roll_ref": "r1", "found": ["t1"]}


def test_disarming_a_hidden_trap_gives_trap_hidden_code(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")])
    assert disarm(ctx).code == "trap_hidden"


def test_disarming_a_spent_trap_tells_the_master_to_describe_it(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "disarmed")])
    d = disarm(ctx)
    assert d.reason == "ловушка t1 уже не действует"
    assert d.signal_to_master == (
        "Ловушка «Падающая сеть» уже обезврежена или сработала: обезвреживать нечего. "
        "Опиши по факту."
    )


def test_disarm_without_check_result_says_disarmed(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "found")])
    assert disarm(ctx).result == {"disarmed": True}


def test_successful_needle_disarm_result_has_roll_data_and_position(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "sleight_of_hand", 15)]
    assert disarm(ctx).result == {
        "roll_ref": "r1", "outcome": "success", "dc": 15, "total": 15, "position": "risky",
        "disarmed": True,
    }


def test_failed_needle_disarm_result_says_not_disarmed(registry, cfg):
    _, d = needle_fail_ctx(registry, cfg)
    assert d.result["disarmed"] is False


def test_needle_disarm_roll_belongs_to_the_hero(registry, cfg):
    ctx, d = needle_fail_ctx(registry, cfg)
    assert ctx.roll_actors[d.result["roll_ref"]] == "hero"


def test_needle_disarm_ignores_an_expired_effect(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "found")], d20=[1])
    ctx.rng.queues["d20"] = [face_for(ctx, "sleight_of_hand", 15)]
    expire_effect(ctx, "ability_check")
    assert disarm(ctx).result["disarmed"] is True


def test_trigger_of_a_disarmed_trap_tells_the_master_to_describe_it(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "disarmed")], d20=[1])
    d = trigger(ctx)
    assert d.reason == "ловушка t1 уже не действует"
    assert d.signal_to_master == (
        "Ловушка «Падающая сеть» уже обезврежена или сработала: повторно не срабатывает. "
        "Опиши по факту."
    )


def test_trigger_by_a_bad_roll_explains_which_roll_is_good(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[20])
    ref = apply(ctx, req("skill_check", skill="persuasion", category="very_easy")).result[
        "roll_ref"
    ]
    d = apply(ctx, req("trap_trigger", trap_id="t1", failed_roll_ref=ref))
    assert d.reason == "ловушка по негодному броску"
    assert d.signal_to_master == (
        "failed_roll_ref — только ещё не использованный проваленный бросок героя этого хода: "
        "ловушка не сработала. Опиши по факту."
    )


def test_trigger_of_a_net_result_has_trap_save_and_zero_damage(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    assert trigger(ctx).result == {"trap_id": "t1", "failed_save": True, "damage": 0}


def test_trigger_of_a_needle_result_has_damage_and_hero_status(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 1], d10=[5])
    assert trigger(ctx).result == {
        "trap_id": "t1", "failed_save": True, "damage": 5, "hero_status": "alive",
    }


def test_trap_save_roll_belongs_to_the_hero(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1])
    trigger(ctx)
    assert ctx.roll_actors["r2"] == "hero"


def test_trap_save_ignores_an_expired_effect(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[19])
    expire_effect(ctx, "saving_throw")
    d = apply(ctx, req("trap_trigger", trap_id="t1"))
    assert d.result["failed_save"] is False


def test_trap_damage_ignores_an_expired_resistance(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("poisoned_needle", "hidden")], d20=[1, 1], d10=[5])
    ctx.bundle.world.clock.now_s = 1000
    ctx.hero.creature.active_effects.append(ActiveEffect(
        id="stone_skin", source="x", kind="resist", params={"damage_type": "poison"},
        expires=Expiry(kind="seconds", value=500),
    ))
    trigger(ctx)
    assert hp_lost(ctx) == 5


def test_trap_condition_is_added_even_if_hero_has_the_same_one_from_another_source(
    registry, cfg
):
    # своё «опутан» даёт помеху на спасбросок Ловкости: две кости
    ctx = trap_ctx(registry, cfg, [("falling_net", "hidden")], d20=[1, 1, 1])
    ctx.hero.creature.conditions.append(AppliedCondition(id="restrained", source="hero"))
    trigger(ctx)
    sources = sorted(c.source for c in ctx.hero.creature.conditions if c.id == "restrained")
    assert sources == ["hero", "trap:falling_net"]


def test_escape_without_a_trap_condition_explains_nothing_to_escape(registry, cfg):
    ctx = trap_ctx(registry, cfg, [])
    d = escape(ctx)
    assert d.reason == "освобождаться не от чего"
    assert d.signal_to_master == (
        "На герое нет состояния от ловушки, из которого можно освободиться. Опиши по факту."
    )


def test_escape_result_is_roll_ref_outcome_and_freed(registry, cfg):
    ctx = netted_ctx(registry, cfg, 10, d20=[1])
    assert escape(ctx).result == {"roll_ref": "r1", "outcome": "success", "freed": True}


def test_escape_ignores_an_expired_effect(registry, cfg):
    ctx = netted_ctx(registry, cfg, 10, d20=[1])
    expire_effect(ctx, "ability_check")
    assert escape(ctx).result["freed"] is True


def test_travel_refusal_for_a_netted_hero_tells_the_master_to_describe_it(registry, cfg):
    ctx = netted_travel_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    assert leave(ctx, "deep").signal_to_master == (
        "Герой опутан ловушкой «Падающая сеть» и не может уйти: освобождение — trap_escape. "
        "Опиши по факту."
    )


def test_exit_spring_result_reports_a_stay_in_place(registry, cfg):
    ctx = two_pits_ctx(registry, cfg)
    now = ctx.bundle.world.clock.now_s
    result = leave(ctx, "deep").result
    keys = ("seconds", "now_s", "location_id", "path", "stayed")
    assert {key: result[key] for key in keys} == {
        "seconds": 0, "now_s": now, "location_id": "forest", "path": [], "stayed": True,
    }


def test_entering_after_two_hops_records_the_previous_stop_as_came_from(registry, cfg):
    ctx = deep_forest_ctx(registry, cfg)
    world = ctx.bundle.world
    world.locations["forest"].hostile = False
    world.locations["forest"].traps = []
    world.locations["deep"].hostile = True
    world.locations["deep"].traps = ["hidden_pit"]
    leave(ctx, "deep")
    assert world.locations["deep"].hidden.entered_from == "forest"


# хвост урона вне боя (hazard_aftermath): вмешательство бога, смерть, статус героя

def aftermath_ctx(registry, cfg, rng, *, favor=None, chapter=True, scene=True):
    bundle = make_bundle(registry, hp=10, with_scene=scene)
    if favor is not None:
        bundle.world.pantheon["selune"] = God(id="selune", name="Селунэ", rivals=[])
        bundle.heroes[0].favor = {"selune": favor}
    if chapter:
        bundle.session.current_chapter = ChapterState(id="ch1", number=1)
    return make_ctx(registry, cfg, rng, bundle=bundle)


def deadly_hit(ctx):
    # 2d10 по герою с 10 HP: мгновенная смерть без спасбросков
    return apply(ctx, req("damage", severity="dangerous", damage_type="fire"))


def saved_by_god(registry, cfg, **kwargs):
    ctx = aftermath_ctx(
        registry, cfg, ScriptedRng(d10=[10, 10], d100=[10]), favor=9, **kwargs
    )
    return ctx, deadly_hit(ctx)


def test_intervention_without_a_chapter_records_an_empty_chapter(registry, cfg):
    ctx, _ = saved_by_god(registry, cfg, chapter=False)
    assert ctx.hero.divine.intervention_chapter == ""


def test_intervention_without_a_scene_records_an_empty_scene_for_the_debt(registry, cfg):
    ctx, _ = saved_by_god(registry, cfg, scene=False)
    assert list(ctx.hero.divine.debt_scene.values()) == [""]


def test_intervention_adds_the_god_saves_the_hero_line(registry, cfg):
    ctx, d = saved_by_god(registry, cfg)
    assert f"Селунэ вмешивается и спасает {ctx.hero.name}: 1 HP, бог ждёт услугу" in d.log


def test_intervention_writes_a_favor_chronicle_entry_about_hero_and_god(registry, cfg):
    ctx, _ = saved_by_god(registry, cfg)
    entries = [e for e in ctx.bundle.chronicle.entries if e.kind == "favor"]
    assert [(e.text, e.refs) for e in entries] == [
        (f"Селунэ спас {ctx.hero.name} от смерти", ["hero", "selune"])
    ]


def test_intervention_can_save_the_hero_during_out_of_combat_death_saves(registry, cfg):
    # падение на 0 HP, затем спасбросок с естественной 1 (два провала) и ещё провал: бог спасает
    rng = ScriptedRng(d10=[10], d20=[1, 2], d100=[10])
    ctx = aftermath_ctx(registry, cfg, rng, favor=9)
    apply(ctx, req("damage", severity="nuisance", damage_type="fire"))
    assert ctx.hero.status != "dead"
    assert ctx.hero.creature.hp_current == 1


def test_hazard_death_event_names_the_hero_and_the_hazard_cause(registry, cfg):
    ctx = aftermath_ctx(registry, cfg, ScriptedRng(d10=[10, 10]))
    deadly_hit(ctx)
    assert [e.data for e in ctx.events if e.type == "hero_died"] == [
        {"id": "hero", "cause": "hazard", "by": None}
    ]


def test_hazard_death_is_stamped_with_the_world_clock(registry, cfg):
    ctx = aftermath_ctx(registry, cfg, ScriptedRng(d10=[10, 10]))
    ctx.bundle.world.clock.now_s = 5000
    deadly_hit(ctx)
    assert ctx.hero.death.at_s == 5000


def test_damage_to_a_hero_who_stays_up_reports_alive(registry, cfg):
    ctx = aftermath_ctx(registry, cfg, ScriptedRng(d10=[3]))
    d = apply(ctx, req("damage", severity="nuisance", damage_type="fire"))
    assert d.result["hero_status"] == "alive"


def test_damage_that_ends_in_stable_saves_reports_stable(registry, cfg):
    rng = ScriptedRng(d10=[10], d20=[15, 15, 15], d4=[2])
    ctx = aftermath_ctx(registry, cfg, rng)
    d = apply(ctx, req("damage", severity="nuisance", damage_type="fire"))
    assert d.result["hero_status"] == "stable"
