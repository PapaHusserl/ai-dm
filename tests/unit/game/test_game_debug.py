# Шаг 262, П5: отладка скрытого, команда /debug (docs/plan-262.md, «Тесты» П5; «Решения» п. 20, 21,
# 27, 60-68; Р10, Р38 = (1), Р39-Р44).
# API: ai_dm.game.debug_view.cmd_debug(app, arg) -- команда /debug, настройка
#   world.settings["debug"] (bool); rules.hidden.hidden_lines -- строки «[отладка] ...» по скрытому
#   локации героя; при включённой отладке те же строки идут в конец Decision.log при первом входе
#   во враждебную локацию (Р39). Выключена -- строк «[отладка]» нет. «замечена» у засады --
#   «Решения» п. 56 (Р35 = 1) и Р38, не Р10.
import pytest
from game_kit import ReactiveAdapter, make_app
from protocol_kit import ScriptedRng, make_bundle, make_ctx, req

from ai_dm.persistence.store import load_slot
from ai_dm.protocol.apply import apply
from ai_dm.rules.derived import passive_perception
from ai_dm.state.world import Ambush, GarrisonEntry, Hidden, PlacedTrap

NEEDLE_LINE = (
    "[отладка] Ловушка t1: Отравленная игла — скрыта; найти: Внимательность СЛ 15 "
    "(пассивная 13); обезвредить: Ловкость рук СЛ 15"
)
AMBUSH_LINE = (
    "[отладка] Засада: goblin_warrior ×3 — Скрытность 17 против пассивной 13, не замечена"
)

# Р3.7: в конце /debug всегда блоки сезона и серии; без сезона и брифа -- эти две строки
NO_SEASON = ["Сезон: нет", "Серия: брифа нет"]


def text_of(reply):
    return "\n".join(reply.lines)


def with_season_tail(*lines):
    return "\n".join([*lines, *NO_SEASON])


def set_passive(hero, registry, target):
    for score in range(1, 31):
        hero.sheet.abilities["wis"] = score
        if passive_perception(hero, registry) == target:
            return
    raise AssertionError(f"пассивную {target} не набрать")


def debug_app(registry, tmp_path, *, traps=(), ambush=None, debug=None, bundle=None):
    # герой в «Лесу»; traps -- [(trap_id, state)], ambush -- Ambush или None; пассивная 13
    bundle = bundle or make_bundle(registry)
    if debug is not None:
        bundle.world.settings["debug"] = debug
    hero = bundle.heroes[0]
    hero.location_id = "forest"
    set_passive(hero, registry, 13)
    if traps or ambush is not None:
        placed = [
            PlacedTrap(id=f"t{n}", trap_id=trap_id, state=state)
            for n, (trap_id, state) in enumerate(traps, 1)
        ]
        forest = bundle.world.locations["forest"]
        forest.hidden = Hidden(level=1, traps=placed, ambush=ambush)
        if ambush is not None:
            forest.garrison = [GarrisonEntry(monster_id="goblin_warrior", count=3)]
    return make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)


def entry_ctx(registry, cfg, *, debug, garrison=False, d20=()):
    # Вейл -> Лес (враждебный, игла от пака); пассивная 13
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=list(d20)))
    forest = ctx.bundle.world.locations["forest"]
    forest.hostile = True
    forest.traps = ["poisoned_needle"]
    if garrison:
        forest.garrison = [GarrisonEntry(monster_id="goblin_warrior", count=3)]
    if debug is not None:
        ctx.bundle.world.settings["debug"] = debug
    set_passive(ctx.hero, registry, 13)
    return ctx


def enter_forest(ctx):
    return apply(ctx, req("advance_time", travel_to="forest"))


# включение

def test_debug_when_off(registry, tmp_path):
    app = debug_app(registry, tmp_path)
    assert text_of(app.handle("/debug")) == "Отладка: выключена. Включить: /debug on"


def test_debug_on(registry, tmp_path):
    app = debug_app(registry, tmp_path)
    assert text_of(app.handle("/debug on")) == "Отладка: включена"
    assert app.bundle.world.settings["debug"] is True


def test_debug_off(registry, tmp_path):
    app = debug_app(registry, tmp_path, debug=True)
    assert text_of(app.handle("/debug off")) == "Отладка: выключена"
    assert app.bundle.world.settings["debug"] is False


def test_debug_survives_save_and_load(registry, tmp_path):
    app = debug_app(registry, tmp_path, traps=[("poisoned_needle", "hidden")])
    app.handle("/debug on")
    app.save_current("auto")
    loaded = load_slot(tmp_path, "w1", "auto")
    again = debug_app(registry, tmp_path, bundle=loaded)
    assert text_of(again.handle("/debug")) == with_season_tail(NEEDLE_LINE)


# показ по команде

def test_debug_shows_hidden_needle(registry, tmp_path):
    app = debug_app(registry, tmp_path, traps=[("poisoned_needle", "hidden")], debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(NEEDLE_LINE)


def test_debug_shows_ambush(registry, tmp_path):
    app = debug_app(registry, tmp_path, ambush=Ambush(stealth=17, noticed=False), debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(AMBUSH_LINE)


def test_debug_shows_noticed_ambush(registry, tmp_path):
    app = debug_app(registry, tmp_path, ambush=Ambush(stealth=17, noticed=True), debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(
        "[отладка] Засада: goblin_warrior ×3 — Скрытность 17 против пассивной 13, замечена"
    )


@pytest.mark.parametrize("noticed", [False, True])
def test_debug_shows_played_ambush(registry, tmp_path, noticed):
    ambush = Ambush(stealth=17, noticed=noticed, played=True)
    app = debug_app(registry, tmp_path, ambush=ambush, debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(
        "[отладка] Засада: goblin_warrior ×3 — Скрытность 17 против пассивной 13, сыграна"
    )


def test_debug_without_hidden(registry, tmp_path):
    app = debug_app(registry, tmp_path, debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail("[отладка] Скрытого здесь нет")


def test_debug_shows_trap_and_ambush(registry, tmp_path):
    app = debug_app(
        registry, tmp_path, traps=[("poisoned_needle", "hidden")],
        ambush=Ambush(stealth=17, noticed=False), debug=True,
    )
    assert app.handle("/debug").lines == [NEEDLE_LINE, AMBUSH_LINE, *NO_SEASON]


def test_debug_off_with_hidden_shows_only_the_hint(registry, tmp_path):
    app = debug_app(registry, tmp_path, traps=[("poisoned_needle", "hidden")])
    assert app.handle("/debug").lines == ["Отладка: выключена. Включить: /debug on"]


def test_debug_unknown_argument(registry, tmp_path):
    app = debug_app(registry, tmp_path, debug=True)
    assert text_of(app.handle("/debug onn")) == "Неизвестный параметр 'onn'. Параметры: on, off."
    assert app.bundle.world.settings["debug"] is True


@pytest.mark.parametrize(
    ("state", "word"),
    [
        ("hidden", "скрыта"), ("found", "найдена"), ("disarmed", "обезврежена"),
        ("sprung", "сработала"),
    ],
)
def test_trap_state_changes_only_the_word(registry, tmp_path, state, word):
    app = debug_app(registry, tmp_path, traps=[("poisoned_needle", state)], debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(NEEDLE_LINE.replace("скрыта", word))


def test_trap_without_disarm_roll(registry, tmp_path):
    app = debug_app(registry, tmp_path, traps=[("falling_net", "hidden")], debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(
        "[отладка] Ловушка t1: Падающая сеть — скрыта; найти: Внимательность СЛ 11 "
        "(пассивная 13); обезвредить: без броска"
    )


def test_trap_found_by_investigation_has_no_passive(registry, tmp_path):
    app = debug_app(registry, tmp_path, traps=[("hidden_pit", "hidden")], debug=True)
    assert text_of(app.handle("/debug")) == with_season_tail(
        "[отладка] Ловушка t1: Скрытая яма — скрыта; найти: Расследование СЛ 15; обезвредить: без "
        "броска"
    )


def test_mixed_garrison_in_one_line(registry, tmp_path):
    app = debug_app(registry, tmp_path, ambush=Ambush(stealth=17, noticed=False), debug=True)
    app.bundle.world.locations["forest"].garrison = [
        GarrisonEntry(monster_id="goblin_warrior", count=2),
        GarrisonEntry(monster_id="zombie", count=1),
    ]
    assert text_of(app.handle("/debug")) == with_season_tail(
        "[отладка] Засада: goblin_warrior ×2, zombie ×1 — Скрытность 17 против пассивной 13, "
        "не замечена"
    )


# строки в ленте

def test_entry_with_debug_puts_trap_lines_in_the_feed(registry, cfg):
    ctx = entry_ctx(registry, cfg, debug=True)
    decision = enter_forest(ctx)
    assert NEEDLE_LINE in decision.log


def test_entry_with_debug_puts_ambush_line_in_the_feed(registry, cfg):
    ctx = entry_ctx(registry, cfg, debug=True, garrison=True, d20=(11,))
    decision = enter_forest(ctx)
    assert AMBUSH_LINE in decision.log


def test_feed_lines_come_last_after_the_path_line(registry, cfg):
    ctx = entry_ctx(registry, cfg, debug=True)
    decision = enter_forest(ctx)
    assert decision.log == ["Путь в «Лес»: 3600 с", NEEDLE_LINE]


def test_feed_trap_lines_come_before_the_ambush_line(registry, cfg):
    ctx = entry_ctx(registry, cfg, debug=True, garrison=True, d20=(11,))
    decision = enter_forest(ctx)
    assert decision.log.index(NEEDLE_LINE) + 1 == decision.log.index(AMBUSH_LINE)
    assert decision.log[-1] == AMBUSH_LINE


def test_feed_empty_first_entry_says_nothing_hidden(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d6=[1]))
    ctx.bundle.world.locations["forest"].hostile = True
    ctx.bundle.world.settings["debug"] = True
    decision = enter_forest(ctx)
    assert decision.log[-1] == "[отладка] Скрытого здесь нет"


def test_reentry_adds_no_debug_lines(registry, cfg):
    ctx = entry_ctx(registry, cfg, debug=True)
    enter_forest(ctx)
    ctx.hero.location_id = "vale"
    decision = enter_forest(ctx)
    assert [line for line in decision.log if "[отладка]" in line] == []


@pytest.mark.parametrize("debug", [False, None])
def test_entry_without_debug_has_no_debug_lines(registry, cfg, debug):
    ctx = entry_ctx(registry, cfg, debug=debug, garrison=True, d20=(11,))
    decision = enter_forest(ctx)
    assert [line for line in decision.log if "[отладка]" in line] == []


# /help

def test_help_lists_debug(registry, tmp_path):
    app = debug_app(registry, tmp_path)
    line = "/debug — [on|off] отладка: скрытые ловушки и засады локации"
    assert line in text_of(app.handle("/help"))


# шаг 266, П1: строки пула в /debug («Решения» п. 11, 12, 18; Р15 (г) = 1)

def tension_app(registry, tmp_path, *, dice=3, ticks=0, alert=False, hostile=True, **kwargs):
    from ai_dm.state.world import Tension

    app = debug_app(registry, tmp_path, debug=True, **kwargs)
    forest = app.bundle.world.locations["forest"]
    forest.hostile = hostile
    forest.tension = Tension(dice=dice, since_s=0, ticks=ticks, alert=alert)
    return app


def test_debug_shows_the_pool_line(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    assert "[отладка] Напряжение: 3/6" in app.handle("/debug").lines


def test_debug_pool_line_uses_full_from_config(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    app.settings.rules.tension.full = 4
    assert "[отладка] Напряжение: 3/4" in app.handle("/debug").lines


def test_debug_pool_line_is_after_hidden_without_hidden(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    assert app.handle("/debug").lines[:2] == [
        "[отладка] Скрытого здесь нет", "[отладка] Напряжение: 3/6",
    ]


def test_debug_pool_line_is_after_traps_and_ambush(registry, tmp_path):
    app = tension_app(
        registry, tmp_path, traps=[("poisoned_needle", "hidden")],
        ambush=Ambush(stealth=17, noticed=False),
    )
    assert app.handle("/debug").lines[:3] == [NEEDLE_LINE, AMBUSH_LINE, "[отладка] Напряжение: 3/6"]


def test_debug_ticks_line_follows_the_pool_line(registry, tmp_path):
    app = tension_app(registry, tmp_path, dice=0, ticks=2)
    assert app.handle("/debug").lines[-4:-2] == [
        "[отладка] Напряжение: 0/6", "[отладка] Тики часам угроз: 2",
    ]


def test_debug_ticks_line_is_shown_at_zero(registry, tmp_path):
    app = tension_app(registry, tmp_path, ticks=0)
    assert "[отладка] Тики часам угроз: 0" in app.handle("/debug").lines


def test_debug_alert_line_comes_last(registry, tmp_path):
    app = tension_app(registry, tmp_path, dice=0, ticks=1, alert=True)
    assert app.handle("/debug").lines[-5:-2] == [
        "[отладка] Напряжение: 0/6", "[отладка] Тики часам угроз: 1",
        "[отладка] Гарнизон настороже",
    ]


def test_debug_without_alert_has_no_alert_line(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    assert "[отладка] Гарнизон настороже" not in app.handle("/debug").lines


def test_debug_in_a_room_of_the_zone_shows_the_zone_pool(registry, tmp_path):
    from ai_dm.state.world import Location

    app = tension_app(registry, tmp_path)
    world = app.bundle.world
    world.locations["forest_hall"] = Location(id="forest_hall", name="Зал", parent_id="forest")
    app.bundle.heroes[0].location_id = "forest_hall"
    assert "[отладка] Напряжение: 3/6" in app.handle("/debug").lines


def test_debug_outside_a_hostile_zone_has_no_pool_lines(registry, tmp_path):
    app = tension_app(registry, tmp_path, hostile=False)
    lines = text_of(app.handle("/debug"))
    assert "Напряжение" not in lines
    assert "Тики" not in lines


def test_debug_off_hides_the_pool_line(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    app.handle("/debug off")
    assert app.handle("/debug").lines == ["Отладка: выключена. Включить: /debug on"]


# шаг 267, П1: строка ответа противника в /debug («Тесты» п. 9; «Решения» п. 19, 23)

def reprisal_app(registry, tmp_path, *, owner="pact"):
    from ai_dm.state.world import Faction, Reprisal

    app = tension_app(registry, tmp_path)
    world = app.bundle.world
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")
    world.reprisals = [
        Reprisal(owner=owner, cause="garrison", source_id="forest", troop=[], ripe_s=86400),
    ]
    return app


def test_debug_shows_the_reprisal_line_after_the_tension_lines(registry, tmp_path):
    app = reprisal_app(registry, tmp_path)
    assert app.handle("/debug").lines[-5:-2] == [
        "[отладка] Напряжение: 3/6", "[отладка] Тики часам угроз: 0",
        "[отладка] Ответ противника: Хранители Пакта — зреет",
    ]


def test_debug_reprisal_line_names_the_owner_npc(registry, tmp_path):
    app = reprisal_app(registry, tmp_path, owner="aldric")
    assert "[отладка] Ответ противника: Олдрик — зреет" in app.handle("/debug").lines


def test_debug_without_records_has_no_reprisal_line(registry, tmp_path):
    app = tension_app(registry, tmp_path)
    assert "Ответ противника" not in text_of(app.handle("/debug"))


def test_debug_off_hides_the_reprisal_line(registry, tmp_path):
    app = reprisal_app(registry, tmp_path)
    app.handle("/debug off")
    assert app.handle("/debug").lines == ["Отладка: выключена. Включить: /debug on"]


# шаг 267, П2: ждущая засада в /debug («Тесты» 19; «Решения» п. 27 -- без срока)

def waiting_ambush_app(registry, tmp_path):
    from ai_dm.state.world import GarrisonEntry

    app = reprisal_app(registry, tmp_path)
    record = app.bundle.world.reprisals[0]
    record.kind = "ambush"
    record.gone_s = 86400 * 8
    record.troop = [GarrisonEntry(monster_id="goblin_warrior", count=3)]
    return app


def test_debug_shows_the_waiting_ambush_line(registry, tmp_path):
    app = waiting_ambush_app(registry, tmp_path)
    assert (
        "[отладка] Ответ противника: Хранители Пакта — засада ждёт на дороге: goblin_warrior ×3"
        in app.handle("/debug").lines
    )


def test_debug_has_no_reprisal_line_for_a_reinforcement_waiting_for_the_hint(registry, tmp_path):
    # Р13 (в): подмога уже показана в ленте границы, запись ждёт только слуха
    app = reprisal_app(registry, tmp_path)
    record = app.bundle.world.reprisals[0]
    record.kind = "reinforce"
    record.target_id = "forest"
    assert "Ответ противника" not in text_of(app.handle("/debug"))


def test_debug_waiting_ambush_line_replaces_the_ripening_one(registry, tmp_path):
    app = waiting_ambush_app(registry, tmp_path)
    assert "[отладка] Ответ противника: Хранители Пакта — зреет" not in app.handle("/debug").lines


# Р3.7 (docs/plan-r3.md, п. 7), критерии 4-6: блоки «Сезон» и «Серия» в /debug (решение 11)

def season_app(registry, tmp_path, *, season=None, brief=None, debug=True):
    from ai_dm.state.season import Season
    from ai_dm.state.session import ChapterState

    app = debug_app(registry, tmp_path, debug=debug)
    world = app.bundle.world
    if season is not False:
        world.season = season or Season(number=2, lead_npc_id="aldric", desire="вернуть имя")
    app.bundle.session.current_chapter = ChapterState(
        id="ch_1", number=1, started_at_s=0, brief=brief,
    )
    return app


def full_season(**fields):
    from ai_dm.state.season import Gun, Season

    base = dict(
        number=2, lead_npc_id="aldric", desire="вернуть имя", obstacles=["брат", "долг"],
        endings=["вернул имя", "ушёл в тень"],
        guns=[
            Gun(id="g1", text="нож", state="loaded"),
            Gun(id="g2", text="письмо", state="fired"),
            Gun(id="g3", text="ключ", state="dropped"),
        ],
        progress=3, episodes=1,
    )
    return Season(**{**base, **fields})


def block(lines, head):
    # строки блока: от заголовка до следующего «верхнего» заголовка (без «— »)
    start = next(i for i, line in enumerate(lines) if line.startswith(head))
    end = start + 1
    while end < len(lines) and lines[end].startswith("— "):
        end += 1
    return lines[start:end]


def test_debug_without_season_says_no_season(registry, tmp_path):
    app = season_app(registry, tmp_path, season=False)
    assert "Сезон: нет" in app.handle("/debug").lines


def test_debug_season_block_has_lead_with_name_and_id_and_desire(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    lines = app.handle("/debug").lines
    assert block(lines, "Сезон 2")[:2] == ["Сезон 2: Олдрик (aldric)", "— желание: вернуть имя"]


def test_debug_season_block_shows_obstacles_and_endings(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    shown = block(app.handle("/debug").lines, "Сезон 2")
    assert "— помеха: брат" in shown
    assert "— помеха: долг" in shown
    assert "— финал: вернул имя" in shown
    assert "— финал: ушёл в тень" in shown


def test_debug_season_block_shows_guns_of_all_states(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    shown = block(app.handle("/debug").lines, "Сезон 2")
    assert "— ружьё g1 (заряжено): нож" in shown
    assert "— ружьё g2 (выстрелило): письмо" in shown
    assert "— ружьё g3 (снято): ключ" in shown


def test_debug_season_block_shows_progress_and_episodes(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(progress=3, episodes=1))
    assert "— прогресс 3, серий 1" in block(app.handle("/debug").lines, "Сезон 2")


@pytest.mark.parametrize(
    ("outcome", "word"),
    [("achieved", "достиг"), ("abandoned", "отказался"), ("changed", "желание изменилось")],
)
def test_debug_season_block_shows_outcome_when_set(registry, tmp_path, outcome, word):
    app = season_app(registry, tmp_path, season=full_season(outcome=outcome))
    assert f"— исход: {word}" in block(app.handle("/debug").lines, "Сезон 2")


def test_debug_season_block_has_no_outcome_while_open(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    assert "исход" not in text_of(app.handle("/debug"))


def test_debug_season_block_names_unknown_lead_by_id(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(lead_npc_id="ghost"))
    assert "Сезон 2: ghost" in app.handle("/debug").lines


def test_debug_season_block_keeps_dead_lead_name(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    app.bundle.world.npcs["aldric"].status = "dead"
    assert "Сезон 2: Олдрик (aldric)" in app.handle("/debug").lines


def test_debug_season_block_says_respite_due(registry, tmp_path):
    # respite_every = 4: следующая серия (четвёртая) -- передышка
    app = season_app(registry, tmp_path, season=full_season(episodes=3))
    assert "— пора передышку" in block(app.handle("/debug").lines, "Сезон 2")


def test_debug_season_block_has_no_respite_when_not_due(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(episodes=1))
    assert "пора передышку" not in text_of(app.handle("/debug"))


def test_debug_season_block_has_no_respite_when_resolved(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(episodes=3, outcome="achieved"))
    assert "пора передышку" not in text_of(app.handle("/debug"))


def test_debug_without_brief_says_no_brief(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season())
    assert "Серия: брифа нет" in app.handle("/debug").lines


def test_debug_without_season_and_with_brief_still_shows_brief(registry, tmp_path):
    from ai_dm.state.season import EpisodeBrief

    brief = EpisodeBrief(kind="story", goal="найти след")
    app = season_app(registry, tmp_path, season=False, brief=brief)
    lines = app.handle("/debug").lines
    assert "Сезон: нет" in lines
    assert "— цель: найти след" in lines


def full_brief(**fields):
    from ai_dm.state.season import EpisodeBrief

    base = dict(
        kind="story", hook="пропал гонец", goal="найти след", done_when="след найден",
        tone="тревожный", npc_ids=["grakh", "ghost"], a_thread="гонец", b_thread="долг",
        gun_ids=["g1", "g9"],
    )
    return EpisodeBrief(**{**base, **fields})


def test_debug_episode_block_shows_all_brief_fields(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief())
    assert block(app.handle("/debug").lines, "Серия") == [
        "Серия (сюжетная)", "— завязка: пропал гонец", "— цель: найти след",
        "— условие: след найден", "— тон: тревожный", "— нить A: гонец", "— нить B: долг",
        "— НПС: Гракх (grakh), ghost", "— ружьё g1: нож", "— ружьё g9: ?",
    ]


def test_debug_episode_block_marks_respite(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief(kind="respite"))
    assert "Серия (передышка)" in app.handle("/debug").lines


def test_debug_episode_block_skips_empty_fields(registry, tmp_path):
    from ai_dm.state.season import EpisodeBrief

    brief = EpisodeBrief(kind="story", goal="найти след")
    app = season_app(registry, tmp_path, season=full_season(), brief=brief)
    assert block(app.handle("/debug").lines, "Серия") == ["Серия (сюжетная)", "— цель: найти след"]


def test_debug_episode_block_comes_after_season_block_and_other_debug_lines(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief())
    lines = app.handle("/debug").lines
    assert lines[0] == "[отладка] Скрытого здесь нет"
    assert lines.index("Сезон 2: Олдрик (aldric)") < lines.index("Серия (сюжетная)")


def test_debug_off_hides_season_and_episode_blocks(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief())
    assert text_of(app.handle("/debug off")) == "Отладка: выключена"
    assert app.handle("/debug").lines == ["Отладка: выключена. Включить: /debug on"]


def test_debug_never_enabled_hides_season_and_episode_blocks(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief(), debug=None)
    assert app.handle("/debug").lines == ["Отладка: выключена. Включить: /debug on"]


def test_debug_on_command_does_not_print_season_blocks(registry, tmp_path):
    app = season_app(registry, tmp_path, season=full_season(), brief=full_brief(), debug=None)
    assert app.handle("/debug on").lines == ["Отладка: включена"]
