# Л1, П1 (docs/plan-l1.md): команды /go и /where (ai_dm.game.travel_actions).
# Мир ui_kit.text_app: герой в таверне «Хромой гусь» (lame_goose); соседи по id -- подвал таверны
# (cellar, 20 м) и Вейл (vale, 150 м); Старая крипта (old_crypt) -- за подвалом, 15 м от него.
# Движок тот же, что у travel_to рассказчика: время, спутники, лента «Путь в …»; пометка
# «пришёл в …» уходит рассказчику префиксом следующего словесного хода.
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))

from game_kit import (  # noqa: E402
    SAVED_AT,
    player_action_input,
    script_then_react,
    settings,
    start_combat_call,
    tools_step,
)
from slots_kit import list_slots  # noqa: E402
from ui_kit import build_app, state_of, text_app, text_step  # noqa: E402

from ai_dm.game import travel_actions  # noqa: E402
from ai_dm.game.scene import hero_of  # noqa: E402
from ai_dm.persistence.store import save_auto  # noqa: E402
from ai_dm.protocol.decision import Invalid  # noqa: E402
from ai_dm.state.creature import AppliedCondition  # noqa: E402
from ai_dm.state.world import NPC, Connection, Hidden, Location, PlacedTrap  # noqa: E402

PREFIX = "Перед этим герой сам: "
HERE = "Таверна «Хромой гусь»"


def make_app(registry, tmp_path, steps=None):
    return text_app(registry, tmp_path, steps or [text_step()])


def location_of(app):
    return hero_of(app.bundle).location_id


def now_s(app):
    return app.bundle.world.clock.now_s


def visit(app, *location_ids):
    for location_id in location_ids:
        app.bundle.world.locations[location_id].visited = True


def add_place(app, place_id, name, near="lame_goose", distance=100):
    world = app.bundle.world
    world.locations[place_id] = Location(id=place_id, name=name)
    world.locations[near].connections.append(Connection(to=place_id, distance_m=distance))


# neighbours / known

def test_neighbours_are_sorted_by_id_with_distance(registry, tmp_path):
    app = make_app(registry, tmp_path)
    near = travel_actions.neighbours(app)
    assert [(p.id, d) for p, d in near] == [("cellar", 20), ("vale", 150)]


def test_neighbours_exclude_the_current_place(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert "lame_goose" not in [p.id for p, _ in travel_actions.neighbours(app)]


def test_known_is_empty_when_nothing_is_visited(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.known(app) == []


def test_known_lists_visited_places_beyond_the_neighbours(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    assert [p.id for p in travel_actions.known(app)] == ["old_crypt"]


def test_known_skips_visited_neighbours_and_the_current_place(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "cellar", "lame_goose")
    assert travel_actions.known(app) == []


def test_known_counts_visited_flag(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.bundle.world.flags["visited:old_crypt"] = True
    assert [p.id for p in travel_actions.known(app)] == ["old_crypt"]


# where_lines

def test_where_shows_here_and_numbered_neighbours_with_meters_and_minutes(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.where_lines(app) == [
        f"Ты в «{HERE}».",
        "Рядом:",
        "  1. Подвал таверны — 20 м, 1 мин",
        "  2. Вейл — 150 м, 2 мин",
    ]


def test_where_known_places_continue_numbering_without_minutes(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    lines = travel_actions.where_lines(app)
    assert lines[-1] == "Знакомые места: 3. Старая крипта"


def test_where_without_known_places_has_no_known_header(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert "Знакомые места:" not in travel_actions.where_lines(app)


def test_where_in_a_dead_end_says_nowhere_to_go(registry, tmp_path):
    app = make_app(registry, tmp_path)
    for place in app.bundle.world.locations.values():
        place.connections.clear()
    assert travel_actions.where_lines(app) == [f"Ты в «{HERE}».", "Отсюда некуда идти."]


def test_where_hides_a_visited_place_without_a_route(registry, tmp_path):
    app = make_app(registry, tmp_path)
    for place in app.bundle.world.locations.values():
        place.connections.clear()
    visit(app, "old_crypt")
    assert travel_actions.where_lines(app) == [f"Ты в «{HERE}».", "Отсюда некуда идти."]


def test_where_hides_an_unreachable_visited_place_but_shows_a_reachable_one(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.bundle.world.locations["island"] = Location(id="island", name="Остров")
    visit(app, "island", "old_crypt")
    lines = travel_actions.where_lines(app)
    assert lines[-1] == "Знакомые места: 3. Старая крипта"


def test_where_never_prints_the_go_hint(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    assert not any("Идти:" in line or "/go" in line for line in travel_actions.where_lines(app))


def add_kinded_place(app, place_id, name, distance, kind, needs_transport=False):
    # М0 П2: сосед таверны с родом пути; id после «vale», чтобы номера в /where шли по порядку
    world = app.bundle.world
    world.locations[place_id] = Location(id=place_id, name=name)
    world.locations["lame_goose"].connections.append(
        Connection(to=place_id, distance_m=distance, kind=kind, needs_transport=needs_transport)
    )


def test_where_trail_neighbour_shows_kind_and_time(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_tower", "Старая башня", 3218, "trail")
    assert "  3. Старая башня — 3218 м, тропа, 1 ч 1 мин" in travel_actions.where_lines(app)


def test_where_trail_takes_longer_than_road_at_equal_metres(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_tower", "Старая башня", 3218, "trail")
    add_kinded_place(app, "zz_mill", "Мельница", 3218, "road")
    lines = travel_actions.where_lines(app)
    road = next(line for line in lines if "Мельница" in line)
    trail = next(line for line in lines if "Старая башня" in line)
    assert (road.endswith("41 мин"), trail.endswith("1 ч 1 мин")) == (True, True)


def test_where_closed_water_neighbour_says_transport_needed(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_isle", "Остров", 1000, "water", needs_transport=True)
    lines = travel_actions.where_lines(app)
    assert "  3. Остров — 1000 м, водный путь — нужен транспорт" in lines


def test_where_road_neighbour_does_not_print_the_word_road(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_mill", "Мельница", 20, "road")
    assert "  3. Мельница — 20 м, 1 мин" in travel_actions.where_lines(app)


def add_ferry(app, name="Финн"):
    from ai_dm.config.settings import ServiceKind

    app.settings.rules.services.kinds["ferry"] = ServiceKind(
        name="перевозка", price_cp=50, unit="once", effect="passage", transport="water"
    )
    app.bundle.world.npcs["finn"] = NPC(
        id="finn", name=name, named=True, means=["лодка"], services=["ferry"],
        location_id=location_of(app),
    )


def test_go_to_closed_neighbour_shows_the_masters_reason_with_ferryman(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_isle", "Остров", 1000, "water", needs_transport=True)
    add_ferry(app)
    before = (location_of(app), now_s(app))
    text = " ".join(app.handle("/go Остров").lines)
    assert "только по воде" in text
    assert "Финн" in text
    assert (location_of(app), now_s(app)) == before


def test_go_to_closed_neighbour_without_ferryman_shows_reason_only(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_isle", "Остров", 1000, "water", needs_transport=True)
    text = " ".join(app.handle("/go Остров").lines)
    assert "только по воде" in text
    assert "перевозят" not in text


def test_where_water_neighbour_with_transport_has_no_closed_note(registry, tmp_path):
    from ai_dm.state.hero import Transport

    app = make_app(registry, tmp_path)
    add_kinded_place(app, "zz_isle", "Остров", 1000, "water", needs_transport=True)
    hero_of(app.bundle).transport = Transport(kind="water", name="ялик")
    line = next(line for line in travel_actions.where_lines(app) if "Остров" in line)
    # 1000 м водой: 375 с
    assert "нужен транспорт" not in line
    assert line.endswith("7 мин")


def test_where_known_places_are_one_paragraph_joined_by_semicolons(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_place(app, "mill", "Мельница", near="cellar")
    visit(app, "old_crypt", "mill")
    lines = travel_actions.where_lines(app)
    assert lines[-1] == "Знакомые места: 3. Мельница; 4. Старая крипта"
    assert sum(line.startswith("Знакомые места") for line in lines) == 1


def test_go_to_visited_place_without_route_says_unknown_place(registry, tmp_path):
    app = make_app(registry, tmp_path)
    for place in app.bundle.world.locations.values():
        place.connections.clear()
    visit(app, "old_crypt")
    before = app.bundle.world.model_dump()
    reply = app.handle("/go Старая крипта")
    assert reply.lines[0].startswith("Не знаю такого места: Старая крипта.")
    assert app.bundle.world.model_dump() == before


def test_known_skips_visited_place_without_route(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.bundle.world.locations["island"] = Location(id="island", name="Остров")
    visit(app, "island")
    assert travel_actions.known(app) == []


def add_far_isle(app):
    # дальний остров за соседним Погребом: водное ребро, нужен транспорт; посещён
    world = app.bundle.world
    world.locations["far_isle"] = Location(id="far_isle", name="Дальний остров")
    world.locations["cellar"].connections.append(
        Connection(to="far_isle", distance_m=1000, kind="water", needs_transport=True)
    )
    visit(app, "far_isle")


def test_known_skips_far_place_behind_a_closed_water_edge(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_far_isle(app)
    assert travel_actions.known(app) == []


def test_known_lists_far_place_behind_water_edge_when_hero_has_the_boat(registry, tmp_path):
    from ai_dm.state.hero import Transport

    app = make_app(registry, tmp_path)
    add_far_isle(app)
    hero_of(app.bundle).transport = Transport(kind="water", name="ялик")
    assert [p.id for p in travel_actions.known(app)] == ["far_isle"]


def test_where_command_does_not_spend_time_or_change_state(registry, tmp_path):
    app = make_app(registry, tmp_path)
    before = app.bundle.world.model_dump()
    reply = app.handle("/where")
    assert reply.turn is None
    assert app.bundle.world.model_dump() == before
    assert app.inv_notes == []
    assert app.adapter.requests == []


def test_where_command_prints_the_lines(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert app.handle("/where").lines == travel_actions.where_lines(app)


# pick

def test_pick_by_number_follows_where_order(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "1") == ("cellar", None)
    assert travel_actions.pick(app, "2") == ("vale", None)


def test_pick_known_place_by_its_number(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    assert travel_actions.pick(app, "3") == ("old_crypt", None)


def test_pick_number_out_of_range_is_refused(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "3") == (None, "Нет места с номером 3. Список: /where")


def test_pick_zero_is_refused(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "0") == (None, "Нет места с номером 0. Список: /where")


def test_pick_by_exact_name_ignores_case(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "вейл") == ("vale", None)


def test_pick_by_single_part_of_the_name(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "подвал") == ("cellar", None)


def test_pick_exact_name_wins_over_longer_names_containing_it(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_place(app, "vale_north", "Вейл-Север")
    assert travel_actions.pick(app, "Вейл") == ("vale", None)


def test_pick_part_matching_several_places_asks_to_clarify(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_place(app, "cellar_two", "Подвал мельницы")
    target, problem = travel_actions.pick(app, "подвал")
    assert target is None
    assert problem == "Уточни, куда: «Подвал таверны», «Подвал мельницы»"


def test_pick_current_place_by_name_says_already_here(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "хромой гусь") == (None, f"Ты уже в «{HERE}».")


def test_pick_current_place_by_part_of_the_name_says_already_here(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "гусь") == (None, f"Ты уже в «{HERE}».")


def test_pick_unknown_place_names_only_neighbours(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    target, problem = travel_actions.pick(app, "Атлантида")
    assert target is None
    assert problem == (
        "Не знаю такого места: Атлантида. Рядом: «Подвал таверны», «Вейл». Остальное — /where"
    )
    assert "Старая крипта" not in problem


def test_pick_unknown_place_without_neighbours_says_nothing_is_near(registry, tmp_path):
    app = make_app(registry, tmp_path)
    for place in app.bundle.world.locations.values():
        place.connections.clear()
    assert travel_actions.pick(app, "Атлантида") == (
        None, "Не знаю такого места: Атлантида. Рядом ничего нет. Знакомые места — /where"
    )


def test_pick_superscript_digit_is_not_a_number(registry, tmp_path):
    app = make_app(registry, tmp_path)
    target, problem = travel_actions.pick(app, "²")
    assert target is None
    assert problem.startswith("Не знаю такого места: ².")


def test_go_superscript_digit_does_not_crash(registry, tmp_path):
    app = make_app(registry, tmp_path)
    reply = app.handle("/go ²")
    assert reply.lines[0].startswith("Не знаю такого места: ².")
    assert location_of(app) == "lame_goose"


def test_pick_does_not_offer_a_place_never_seen_beyond_the_neighbours(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "крипта")[0] is None


# run: /go

def test_go_to_neighbour_moves_hero_and_spends_travel_time(registry, tmp_path):
    app = make_app(registry, tmp_path)
    start = now_s(app)
    reply = app.handle("/go подвал")
    assert location_of(app) == "cellar"
    assert now_s(app) == start + 15
    assert reply.lines == ["Путь в «Подвал таверны»: 15 с"]


def test_go_by_number_after_where(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.handle("/where")
    app.handle("/go 2")
    assert location_of(app) == "vale"


def test_go_to_known_far_place_goes_by_the_map(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    start = now_s(app)
    reply = app.handle("/go Старая крипта")
    assert location_of(app) == "old_crypt"
    # 35 м: 20 м -- 15 с, 15 м -- 12 с; сумма по рёбрам
    assert now_s(app) == start + 27
    assert reply.lines == ["Путь в «Старая крипта»: 27 с (через Подвал таверны)"]


def test_go_moves_the_follower_along(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.bundle.world.npcs["bran"] = NPC(
        id="bran", name="Бран", named=True, means=["m"], location_id="lame_goose",
        follows=app.bundle.manifest.current_hero_id,
    )
    app.handle("/go подвал")
    assert app.bundle.world.npcs["bran"].location_id == "cellar"


def test_go_marks_the_place_visited(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.handle("/go подвал")
    assert app.bundle.world.flags["visited:cellar"] is True


def test_go_leaves_a_note_for_the_narrator(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.handle("/go подвал")
    assert app.inv_notes == ["пришёл в «Подвал таверны» (15 с)"]


def test_go_note_names_the_stops_on_the_way(registry, tmp_path):
    app = make_app(registry, tmp_path)
    visit(app, "old_crypt")
    app.handle("/go Старая крипта")
    assert app.inv_notes == ["пришёл в «Старая крипта» (27 с, через Подвал таверны)"]


def test_go_note_lists_all_stops_on_the_way_separated_by_commas(registry, tmp_path):
    app = make_app(registry, tmp_path)
    add_place(app, "mill", "Мельница", near="cellar")
    add_place(app, "farm", "Ферма", near="mill")
    visit(app, "farm")
    app.handle("/go Ферма")
    assert app.inv_notes[0].endswith(", через Подвал таверны, Мельница)")


def test_go_shows_the_engine_refusal_when_travel_is_not_accepted(registry, tmp_path, monkeypatch):
    app = make_app(registry, tmp_path)
    refusal = Invalid(code="x", message="нет пути")
    monkeypatch.setattr(travel_actions, "apply_shop", lambda app, request: refusal)
    assert app.handle("/go подвал").lines == ["нет пути"]


def test_go_note_reaches_the_narrator_input_of_the_next_turn(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("В подвале сыро.")])
    app.handle("/go подвал")
    app.handle("Осматриваюсь")
    assert state_of(app.adapter.requests[0])["player_input"] == (
        f"({PREFIX}пришёл в «Подвал таверны» (15 с).) Осматриваюсь"
    )
    assert app.inv_notes == []


def test_go_note_is_given_to_the_narrator_once(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Раз."), text_step("Два.")])
    app.handle("/go подвал")
    app.handle("Осматриваюсь")
    app.handle("Иду дальше")
    assert sum(PREFIX in state_of(r)["player_input"] for r in app.adapter.requests) == 1


def test_go_without_argument_shows_usage(registry, tmp_path):
    app = make_app(registry, tmp_path)
    start = now_s(app)
    assert app.handle("/go").lines == [travel_actions.USAGE]
    assert location_of(app) == "lame_goose"
    assert now_s(app) == start


def test_go_to_unknown_place_is_refused_and_nothing_changes(registry, tmp_path):
    app = make_app(registry, tmp_path)
    before = app.bundle.world.model_dump()
    reply = app.handle("/go Атлантида")
    assert reply.lines[0].startswith("Не знаю такого места: Атлантида.")
    assert "«Подвал таверны»" in reply.lines[0]
    assert app.bundle.world.model_dump() == before
    assert app.inv_notes == []


def test_go_to_current_place_says_hero_is_already_there(registry, tmp_path):
    app = make_app(registry, tmp_path)
    start = now_s(app)
    reply = app.handle("/go хромой гусь")
    assert reply.lines == [f"Ты уже в «{HERE}»."]
    assert location_of(app) == "lame_goose"
    assert now_s(app) == start
    assert app.inv_notes == []


def test_go_is_refused_while_a_menu_is_pending(registry, tmp_path):
    app = make_app(registry, tmp_path)
    app.pending = "error_menu"
    reply = app.handle("/go подвал")
    assert reply.lines == ["Сначала нужно сделать выбор в меню."]
    assert location_of(app) == "lame_goose"


def test_go_is_refused_in_combat(registry, tmp_path):
    steps = [tools_step(start_combat_call(intent="kill")), text_step("Гоблины бросаются на вас.")]
    app = build_app(registry, tmp_path, script_then_react(steps))
    assert app.handle("Бью ногой дверь").turn.committed is True
    assert app.bundle.session.active_combat is not None
    where = location_of(app)
    reply = app.handle("/go подвал")
    assert reply.lines == [travel_actions.IN_COMBAT]
    assert location_of(app) == where


# шаг 262, П3 (п. 48, 50): опутанного ловушкой герой не идёт

NETTED = "герой опутан: сначала освободись"


def netted_app(registry, tmp_path, steps=None):
    app = make_app(registry, tmp_path, steps)
    add_place(app, "thicket", "Чаща")
    hero_of(app.bundle).creature.conditions.append(
        AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    return app


def test_go_netted_by_a_trap_shows_the_refusal_reason_in_one_line(registry, tmp_path):
    app = netted_app(registry, tmp_path)
    assert app.handle("/go Чаща").lines == [NETTED]


def test_go_netted_by_a_trap_keeps_hero_and_clock_in_place(registry, tmp_path):
    app = netted_app(registry, tmp_path)
    start = now_s(app)
    app.handle("/go Чаща")
    assert location_of(app) == "lame_goose"
    assert now_s(app) == start


def test_go_netted_by_a_trap_leaves_no_note_for_the_narrator(registry, tmp_path):
    app = netted_app(registry, tmp_path)
    app.handle("/go Чаща")
    assert app.inv_notes == []


def trapped_app(registry, tmp_path, steps=None):
    # на пути из таверны скрытая яма; пришёл герой «из Вейла», не из Чащи
    app = make_app(registry, tmp_path, steps)
    add_place(app, "thicket", "Чаща")
    app.bundle.world.locations["lame_goose"].hidden = Hidden(
        level=1, traps=[PlacedTrap(id="t1", trap_id="hidden_pit", state="hidden")],
        entered_from="vale",
    )
    return app


def test_go_with_a_hidden_trap_on_the_way_shows_the_spring_and_the_cut_lines(registry, tmp_path):
    app = trapped_app(registry, tmp_path)
    lines = app.handle("/go Чаща").lines
    assert any(line.startswith("Сработала ловушка: Скрытая яма") for line in lines)
    assert f"Путь к «Чаща» прерван: остаёшься в «{HERE}»" in lines
    assert location_of(app) == "lame_goose"


# Р32 (п. 53): гибель героя от ловушки на /go -- строка и меню сразу, без рассказчика и автосейва

DEATH_LINE = "Герой погиб. Можно загрузить последнее сохранение."


def doomed_app(registry, tmp_path, steps=None, saved=False):
    # герой с 1 HP: яма (2d10) убивает сразу, без спасбросков от смерти
    app = text_app(registry, tmp_path, steps or [text_step()], hp=1)
    add_place(app, "thicket", "Чаща")
    app.bundle.world.locations["lame_goose"].hidden = Hidden(
        level=1, traps=[PlacedTrap(id="t1", trap_id="hidden_pit", state="hidden")],
        entered_from="vale",
    )
    if saved:
        save_auto(tmp_path, copy.deepcopy(app.bundle), saved_at=SAVED_AT, cfg=settings().rules)
    return app


def test_go_killed_by_a_hidden_trap_offers_the_death_menu(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    reply = app.handle("/go Чаща")
    assert hero_of(app.bundle).status == "dead"
    assert reply.pending == "hero_dead"
    assert app.pending == "hero_dead"
    assert reply.menu == ["load_last_save", "quit"]


def test_go_killed_by_a_hidden_trap_shows_the_lines_in_order(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    name = hero_of(app.bundle).name
    lines = app.handle("/go Чаща").lines
    spring = next(
        i for i, line in enumerate(lines) if line.startswith("Сработала ловушка: Скрытая яма")
    )
    assert lines.index(f"{name} погиб") > spring
    cut = lines.index(f"Путь к «Чаща» прерван: остаёшься в «{HERE}»")
    assert cut > lines.index(f"{name} погиб")
    assert lines[-1] == DEATH_LINE


def test_go_killed_by_a_hidden_trap_leaves_no_note_for_the_narrator(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.handle("/go Чаща")
    assert app.inv_notes == []


def test_go_killed_by_a_hidden_trap_keeps_the_auto_slot_with_the_living_hero(registry, tmp_path):
    app = doomed_app(registry, tmp_path, saved=True)
    app.handle("/go Чаща")
    reply = app.choose("load_last_save")
    assert app.bundle.heroes[0].status == "active"
    assert reply.pending is None
    assert app.pending is None


def test_go_killed_by_a_hidden_trap_without_a_save_writes_no_auto_slot(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.handle("/go Чаща")
    reply = app.choose("load_last_save")
    assert "нет сохранений" in "\n".join(reply.lines)
    assert reply.pending == "hero_dead"


def test_go_after_the_trap_death_asks_for_the_menu_choice(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.handle("/go Чаща")
    assert app.handle("/go Чаща").lines == ["Сначала нужно сделать выбор в меню."]


def test_save_after_the_trap_death_is_refused(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.handle("/go Чаща")
    assert app.handle("/save").lines == [
        "Герой погиб: сохранять нельзя. Загрузите последнее сохранение."
    ]


def test_go_with_a_trap_and_a_living_hero_autosaves_and_leaves_a_note(registry, tmp_path):
    # сторож условия: гибель -- единственная причина не звать finish
    app = trapped_app(registry, tmp_path)
    reply = app.handle("/go Чаща")
    assert reply.pending is None
    assert len(app.inv_notes) == 1
    assert list_slots(tmp_path, app.bundle.world.world_id)


def test_text_intent_killed_by_a_hidden_trap_offers_the_death_menu(registry, tmp_path):
    app = doomed_app(registry, tmp_path, [text_step("Яма.")], saved=True)
    reply = app.handle("Иду в Чащу")
    assert reply.pending == "hero_dead"
    assert reply.menu == ["load_last_save", "quit"]
    app.choose("load_last_save")
    assert app.bundle.heroes[0].status == "active"


# Ш402: при погибшем герое ни команда, ни пункт меню не пишут слот

REFUSAL = "Сначала нужно сделать выбор в меню."
FATAL_STEP = [{"error": "fatal", "message": "ключ отозван"}]


def slot_statuses(app, tmp_path):
    from ai_dm.persistence.store import load_slot

    world_id = app.bundle.world.world_id
    return {
        slot: load_slot(tmp_path, world_id, slot).heroes[0].status
        for slot in list_slots(tmp_path, world_id)
    }


def dead_menu_app(registry, tmp_path):
    app = doomed_app(registry, tmp_path, saved=True)
    app.handle("/go Чаща")
    assert app.pending == "hero_dead"
    return app


def test_difficulty_change_in_the_death_menu_is_refused_without_a_write(registry, tmp_path):
    app = dead_menu_app(registry, tmp_path)
    before = app.bundle.world.settings.get("difficulty")
    reply = app.handle("/difficulty hard")
    assert reply.lines == [REFUSAL]
    assert app.pending == "hero_dead"
    assert app.bundle.world.settings.get("difficulty") == before
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_tone_change_in_the_death_menu_is_refused_without_a_write(registry, tmp_path):
    app = dead_menu_app(registry, tmp_path)
    reply = app.handle("/tone hard_limits +пытки")
    assert reply.lines == [REFUSAL]
    assert "пытки" not in app.bundle.world.tone.hard_limits
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


@pytest.mark.parametrize("line", ["/difficulty hard", "/tone hard_limits +пытки"])
def test_load_last_save_after_a_refused_setting_returns_the_living_hero(registry, tmp_path, line):
    app = dead_menu_app(registry, tmp_path)
    app.handle(line)
    reply = app.choose("load_last_save")
    assert app.bundle.heroes[0].status == "active"
    assert app.pending is None
    assert reply.pending is None


def test_difficulty_without_an_argument_in_the_death_menu_still_shows_it(registry, tmp_path):
    app = dead_menu_app(registry, tmp_path)
    lines = app.handle("/difficulty").lines
    assert lines != [REFUSAL]
    assert lines
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_tone_without_an_argument_in_the_death_menu_still_shows_it(registry, tmp_path):
    app = dead_menu_app(registry, tmp_path)
    lines = app.handle("/tone").lines
    assert lines != [REFUSAL]
    assert len(lines) > 1
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_weakening_a_hard_limit_in_the_death_menu_is_refused_not_confirmed(registry, tmp_path):
    app = doomed_app(registry, tmp_path, saved=True)
    app.bundle.world.tone.hard_limits.append("пытки")
    app.handle("/go Чаща")
    reply = app.handle("/tone hard_limits -пытки")
    assert reply.lines == [REFUSAL]
    assert app.pending == "hero_dead"
    assert reply.menu == ["load_last_save", "quit"]
    assert "пытки" in app.bundle.world.tone.hard_limits


def test_difficulty_with_a_living_hero_still_writes_the_auto_slot(registry, tmp_path):
    app = trapped_app(registry, tmp_path)
    app.handle("/difficulty hard")
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_tone_with_a_living_hero_still_writes_the_auto_slot(registry, tmp_path):
    app = trapped_app(registry, tmp_path)
    app.handle("/tone hard_limits +пытки")
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_failed_turn_after_a_trap_death_on_text_intent_opens_the_death_menu(registry, tmp_path):
    app = doomed_app(registry, tmp_path, FATAL_STEP, saved=True)
    name = hero_of(app.bundle).name
    reply = app.handle("Иду в Чащу")
    assert reply.pending == "hero_dead"
    assert app.pending == "hero_dead"
    assert reply.menu == ["load_last_save", "quit"]
    assert reply.lines[-1] == DEATH_LINE
    assert any(line.startswith("Сработала ловушка: Скрытая яма") for line in reply.lines)
    assert f"{name} погиб" in reply.lines
    assert f"Путь к «Чаща» прерван: остаёшься в «{HERE}»" in reply.lines
    assert not reply.hint
    assert not reply.narration
    assert reply.turn is not None
    assert reply.turn.committed is False


def test_save_after_a_failed_turn_trap_death_is_refused(registry, tmp_path):
    app = doomed_app(registry, tmp_path, FATAL_STEP, saved=True)
    app.handle("Иду в Чащу")
    reply = app.handle("/save y")
    assert reply.lines == ["Герой погиб: сохранять нельзя. Загрузите последнее сохранение."]
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_quit_after_a_failed_turn_trap_death_writes_nothing(registry, tmp_path):
    app = doomed_app(registry, tmp_path, FATAL_STEP, saved=True)
    app.handle("Иду в Чащу")
    reply = app.handle("/quit")
    assert reply.lines == ["До встречи."]
    assert reply.quit
    assert slot_statuses(app, tmp_path) == {"auto": "active"}


def test_load_last_save_after_a_failed_turn_trap_death_returns_the_living_hero(
    registry, tmp_path
):
    app = doomed_app(registry, tmp_path, FATAL_STEP, saved=True)
    app.handle("Иду в Чащу")
    app.choose("load_last_save")
    assert app.bundle.heroes[0].status == "active"
    assert app.pending is None


def test_save_current_with_a_dead_hero_writes_nothing(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.handle("/go Чаща")
    app.save_current("auto")
    app.save_current("manual-x")
    assert list_slots(tmp_path, app.bundle.world.world_id) == []


def test_save_current_with_a_living_hero_writes_the_slot(registry, tmp_path):
    app = doomed_app(registry, tmp_path)
    app.save_current("manual-x")
    assert list_slots(tmp_path, app.bundle.world.world_id) == ["manual-x"]


def test_go_with_a_hidden_trap_on_the_way_leaves_a_note_naming_the_trap(registry, tmp_path):
    app = trapped_app(registry, tmp_path)
    app.handle("/go Чаща")
    assert len(app.inv_notes) == 1
    assert "Скрытая яма" in app.inv_notes[0]
    assert "пришёл в" not in app.inv_notes[0]


def test_text_intent_with_a_hidden_trap_on_the_way_leaves_a_note_naming_the_trap(
    registry, tmp_path
):
    app = trapped_app(registry, tmp_path)
    travel_actions.go_by_text(app, "Иду в Чащу")
    assert len(app.inv_notes) == 1
    assert "Скрытая яма" in app.inv_notes[0]
    assert not any("пришёл в" in note for note in app.inv_notes)


def test_text_intent_netted_by_a_trap_does_not_move(registry, tmp_path):
    app = netted_app(registry, tmp_path)
    assert travel_actions.go_by_text(app, "Иду в Чащу") == []
    assert location_of(app) == "lame_goose"
    assert app.inv_notes == []


# Л1 П2: «иду в X» в тексте игрока (go_by_text через app.handle)

def test_text_intent_moves_hero_before_the_narrator_turn(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Вейл шумит.")])
    start = now_s(app)
    app.handle("Иду в Вейл")
    assert location_of(app) == "vale"
    assert now_s(app) > start
    request = app.adapter.requests[0]
    assert state_of(request)["location"]["id"] == "vale"
    assert state_of(request)["player_input"].startswith(f"({PREFIX}пришёл в «Вейл» (")
    assert state_of(request)["player_input"].endswith(".) Иду в Вейл")


def test_text_intent_shows_the_path_line_before_the_story(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Вейл шумит.")])
    reply = app.handle("Иду в Вейл")
    assert reply.lines[0].startswith("Путь в «Вейл»: ")
    assert reply.narration == "Вейл шумит."


def test_text_intent_path_line_names_the_companion(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Вейл шумит.")])
    app.bundle.world.npcs["bran"] = NPC(
        id="bran", name="Бран", named=True, means=["m"], location_id="lame_goose",
        follows=app.bundle.manifest.current_hero_id,
    )
    reply = app.handle("Иду в Вейл")
    assert app.bundle.world.npcs["bran"].location_id == "vale"
    assert any(line.startswith("С тобой:") and "Бран" in line for line in reply.lines)


def test_text_intent_to_the_first_word_of_a_long_name(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Тихо.")])
    add_place(app, "wharf", "Причал Каменных Гнёзд")
    app.handle("Иду на причал")
    assert location_of(app) == "wharf"


def test_text_intent_without_a_move_verb_does_not_move(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Тихо.")])
    reply = app.handle("Расспрашиваю трактирщика о Вейле")
    assert location_of(app) == "lame_goose"
    assert app.adapter.requests[0].messages[0].content[0].text.count(PREFIX) == 0
    assert not any(line.startswith("Путь в") for line in reply.lines)


def test_text_intent_with_two_places_does_not_move(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Тихо.")])
    app.handle("Иду из подвала в Вейл")
    assert location_of(app) == "lame_goose"


def test_text_intent_with_same_first_word_of_two_places_does_not_move(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Тихо.")])
    add_place(app, "wharf", "Причал Каменных Гнёзд")
    add_place(app, "wharf_two", "Причал Рыбаков")
    app.handle("Иду на причал")
    assert location_of(app) == "lame_goose"


def test_text_intent_to_unknown_place_does_not_move(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Тихо.")])
    app.handle("Иду в замок")
    assert location_of(app) == "lame_goose"
    assert app.inv_notes == []


def test_text_intent_to_known_far_place_goes_by_the_map(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Мельница.")])
    add_place(app, "mill", "Мельница", near="cellar", distance=35)
    visit(app, "mill")
    reply = app.handle("Иду на мельницу")
    assert location_of(app) == "mill"
    assert reply.lines[0].endswith("(через Подвал таверны)")


def test_text_intent_to_adjective_name_in_accusative(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Крипта.")])
    visit(app, "old_crypt")
    app.handle("Иду в Старую крипту")
    assert location_of(app) == "old_crypt"


def test_text_intent_in_combat_does_not_move(registry, tmp_path):
    steps = [tools_step(start_combat_call(intent="kill")), text_step("Гоблины бросаются на вас.")]
    adapter = script_then_react(steps, classify=[player_action_input(["end_turn"])])
    app = build_app(registry, tmp_path, adapter)
    assert app.handle("Бью ногой дверь").turn.committed is True
    assert app.bundle.session.active_combat is not None
    where = location_of(app)
    app.handle("Иду в Вейл")
    assert location_of(app) == where
    assert app.inv_notes == []


def test_narrator_travel_to_the_same_place_after_text_intent_is_rejected(registry, tmp_path):
    from game_kit import advance_call

    steps = [tools_step(advance_call(travel_to="vale")), text_step("Вы в Вейле.")]
    app = make_app(registry, tmp_path, steps)
    app.handle("Иду в Вейл")
    start = now_s(app)
    outcomes = app.bundle.memory.recent_turns[-1].outcomes
    assert location_of(app) == "vale"
    assert any("advance_time" in o and "уже в «Вейл»" in o for o in outcomes)
    assert now_s(app) == start


# Л1 П2: absent_location в состоянии следующего хода

TAVERN_PROSE = f"{HERE} осталась позади."


def test_place_named_without_a_move_is_absent_next_turn(registry, tmp_path):
    steps = [text_step("Вы вспоминаете Вейл."), text_step("Тихо.")]
    app = make_app(registry, tmp_path, steps)
    app.handle("Жду")
    app.handle("Жду ещё")
    state = state_of(app.adapter.requests[-1])
    assert state["absent_location"] == [{"id": "vale", "name": "Вейл"}]


def test_narrator_travel_then_old_place_named_is_not_absent_next_turn(registry, tmp_path):
    from game_kit import advance_call

    steps = [
        tools_step(advance_call(travel_to="vale")), text_step(TAVERN_PROSE), text_step("Тихо."),
    ]
    app = make_app(registry, tmp_path, steps)
    app.handle("Жду")
    assert location_of(app) == "vale"
    app.handle("Жду ещё")
    assert "absent_location" not in state_of(app.adapter.requests[-1])


def test_go_command_then_old_place_named_is_not_absent_next_turn(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step(TAVERN_PROSE), text_step("Тихо.")])
    app.handle("/go вейл")
    app.handle("Осматриваюсь")
    app.handle("Жду ещё")
    assert "absent_location" not in state_of(app.adapter.requests[-1])


def test_text_intent_turn_itself_has_no_absent_location_for_the_old_place(registry, tmp_path):
    # ход N: прозой N-1 названа таверна, где герой стоял; «иду в Вейл» -- таверна не «отсутствует»
    steps = [text_step(f"Вы в зале: {HERE}."), text_step("Вейл шумит.")]
    app = make_app(registry, tmp_path, steps)
    app.handle("Осматриваюсь")
    app.handle("Иду в Вейл")
    assert "absent_location" not in state_of(app.adapter.requests[-1])


def test_text_intent_turn_does_not_tag_the_old_place_as_ignored(registry, tmp_path):
    steps = [text_step(f"Вы в зале: {HERE}."), text_step(f"{HERE} осталась позади.")]
    app = make_app(registry, tmp_path, steps)
    app.handle("Осматриваюсь")
    reply = app.handle("Иду в Вейл")
    assert "location_absent_ignored" not in reply.turn.report_tags


def test_go_by_text_with_hero_outside_known_places_does_nothing(registry, tmp_path):
    app = make_app(registry, tmp_path)
    hero_of(app.bundle).location_id = "nowhere"
    assert travel_actions.go_by_text(app, "Иду в Вейл") == []
    assert app.inv_notes == []


def test_there_and_back_in_one_scene_old_place_is_not_absent_next_turn(registry, tmp_path):
    # герой вернулся в локацию сцены: сцена не закрылась, защищает только moved_last_turn
    steps = [text_step("Вы вспоминаете Вейл."), text_step("Тихо.")]
    app = make_app(registry, tmp_path, steps)
    app.handle("/go вейл")
    app.handle("/go гусь")
    assert location_of(app) == "lame_goose"
    app.handle("Осматриваюсь")
    app.handle("Жду ещё")
    scenes = {t.scene_id for t in app.bundle.memory.recent_turns[-2:]}
    assert len(scenes) == 1
    assert "absent_location" not in state_of(app.adapter.requests[-1])


def test_text_intent_then_old_place_named_is_not_absent_next_turn(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step(TAVERN_PROSE), text_step("Тихо.")])
    app.handle("Иду в Вейл")
    app.handle("Жду ещё")
    assert "absent_location" not in state_of(app.adapter.requests[-1])


def test_text_intent_with_an_engine_refusal_adds_no_note_and_no_lines(
    registry, tmp_path, monkeypatch,
):
    app = make_app(registry, tmp_path)
    refusal = Invalid(code="x", message="нет пути")
    monkeypatch.setattr(travel_actions, "apply_shop", lambda app, request: refusal)
    assert travel_actions.go_by_text(app, "Иду в Вейл") == []
    assert app.inv_notes == []


def test_combat_menu_number_keeps_inv_notes_and_reaches_the_runner_as_is(
    registry, tmp_path, monkeypatch,
):
    steps = [tools_step(start_combat_call(intent="kill")), text_step("Гоблины бросаются на вас.")]
    adapter = script_then_react(steps, classify=[player_action_input(["end_turn"])])
    app = build_app(registry, tmp_path, adapter)
    app.handle("Бью ногой дверь")
    assert app.bundle.session.active_combat is not None
    app.inv_notes = ["снял «Щит»"]
    seen = []

    def fake_play(line):
        seen.append(line)
        raise RuntimeError("stop")

    monkeypatch.setattr(app.runner, "preview_turn", lambda: [1, 2])
    monkeypatch.setattr(app.runner, "play", fake_play)
    with pytest.raises(RuntimeError):
        app.handle("1")
    assert seen == ["1"]
    assert app.inv_notes == ["снял «Щит»"]


# М0 П3: /go и /where в пути (решения 37, 48, 63). Старая башня -- 24000 м от таверны (5 ч):
# отрезки по 2 ч, на дороге герой в временной локации «Дорога: <откуда> — <куда>».

def far_tower(app):
    add_place(app, "tower", "Старая башня", distance=24000)


def journey_of(app):
    return hero_of(app.bundle).journey


def test_go_to_a_far_place_walks_only_one_leg(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    start = now_s(app)
    app.handle("/go башня")
    assert now_s(app) == start + 7200
    assert journey_of(app).to == "tower"


def test_go_in_the_road_continues_with_the_next_leg(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    start = now_s(app)
    app.handle("/go башня")
    app.handle("/go башня")
    assert now_s(app) == start + 14400
    assert journey_of(app) is not None


def test_go_third_leg_arrives_and_ends_the_journey(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    start = now_s(app)
    for _ in range(3):
        app.handle("/go башня")
    assert location_of(app) == "tower"
    assert journey_of(app) is None
    assert now_s(app) == start + 18000


def test_where_in_the_road_is_headed_by_the_road_name(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    assert travel_actions.where_lines(app)[0] == f"Ты в «Дорога: {HERE} — Старая башня»."


def test_where_in_the_road_shows_both_ends_with_the_time_left(registry, tmp_path):
    # решение 107: строки концов ребра целиком (отступ не сверяется), метров и рода пути нет
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    lines = travel_actions.where_lines(app)
    assert lines[1].strip() == f"1. {HERE} — назад, 2 ч"
    assert lines[2].strip() == "2. Старая башня — вперёд, 3 ч"


def test_where_in_the_road_ends_with_the_hint_to_continue(registry, tmp_path):
    # решение 112: подсказка -- последняя строка /where в пути
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    lines = travel_actions.where_lines(app)
    assert len(lines) == 4
    assert lines[-1] == "В пути: /go — дальше к «Старая башня»; /go <место> — свернуть"


def test_where_in_the_road_without_the_forward_edge_has_one_line_back(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    app.bundle.world.locations["lame_goose"].connections = [
        c for c in app.bundle.world.locations["lame_goose"].connections if c.to != "tower"
    ]
    lines = travel_actions.where_lines(app)
    assert lines[1].strip() == f"1. {HERE} — назад, 2 ч"
    assert len(lines) == 3


def test_where_hint_names_the_new_target_after_a_turn(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    add_place(app, "far", "Дальний хутор", distance=40000)
    visit(app, "far")
    app.handle("/go башня")
    app.handle("/go хутор")
    # решение 118: после двух команд герой ровно в узле «Таверна» (назад 7200 с)
    assert travel_actions.where_lines(app)[-1] == (
        "В пути: /go — дальше к «Дальний хутор»; /go <место> — свернуть; "
        f"/go {HERE} — остаться"
    )


def test_where_without_a_journey_has_no_hint(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert "В пути" not in "\n".join(travel_actions.where_lines(app))


def test_where_after_arrival_has_no_hint(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    for _ in range(3):
        app.handle("/go башня")
    assert "В пути" not in "\n".join(travel_actions.where_lines(app))


def start_journey(app, to="tower"):
    # путь начинает мастер запросом travel_to: у башни нет рёбер от героя, /go её ещё не знает
    from ai_dm.game.shop_actions import apply_shop
    from ai_dm.protocol.requests import AdvanceTime

    apply_shop(app, AdvanceTime(type="advance_time", travel_to=to))


def chain_places(app):
    # Таверна -7200 м- Брод -4800- Ключ -7200- Чернолесье -12000- Старая башня: отрезки по 2 ч
    add_place(app, "ford", "Брод", distance=7200)
    add_place(app, "spring", "Ключ", near="ford", distance=4800)
    add_place(app, "wood", "Чернолесье", near="spring", distance=7200)
    add_place(app, "tower", "Старая башня", near="wood", distance=12000)


def test_go_by_number_in_the_road_walks_back_to_the_start(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    start = now_s(app)
    app.handle("/go 1")
    assert location_of(app) == "lame_goose"
    assert now_s(app) == start + 7200
    assert journey_of(app) is None


def test_go_by_number_two_in_the_road_walks_the_next_leg_forward(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    start = now_s(app)
    app.handle("/go 2")
    assert now_s(app) == start + 7200
    assert journey_of(app).to == "tower"


def test_go_to_the_target_in_the_road_of_a_chain_walks_the_next_leg(registry, tmp_path):
    app = make_app(registry, tmp_path)
    chain_places(app)
    start_journey(app)
    start = now_s(app)
    app.handle("/go башня")
    assert now_s(app) == start + 7200
    assert location_of(app) == "wood"
    assert journey_of(app).to == "tower"


def test_text_intent_in_the_road_walks_the_next_leg(registry, tmp_path):
    app = make_app(registry, tmp_path, [text_step("Лес шумит.")])
    chain_places(app)
    start_journey(app)
    start = now_s(app)
    app.handle("иду к башне")
    assert now_s(app) >= start + 7200
    assert location_of(app) == "wood"


# решение 104: голый /go в пути -- следующий отрезок к journey.to

def test_bare_go_in_the_road_walks_the_next_leg(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    start = now_s(app)
    reply = app.handle("/go")
    assert now_s(app) == start + 7200
    assert "В пути к «Старая башня»: прошло 4 ч, осталось 1 ч" in reply.lines


def test_bare_go_in_a_route_node_walks_the_next_leg(registry, tmp_path):
    app = make_app(registry, tmp_path)
    chain_places(app)
    start_journey(app)
    start_journey(app)
    assert location_of(app) == "wood"
    start = now_s(app)
    reply = app.handle("/go")
    assert now_s(app) == start + 7200
    assert "В пути к «Старая башня»" in "\n".join(reply.lines)


def test_bare_go_last_leg_arrives_and_ends_the_journey(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    app.handle("/go")
    reply = app.handle("/go")
    assert location_of(app) == "tower"
    assert journey_of(app) is None
    assert "Путь в «Старая башня»: 3600 с" in reply.lines


def test_bare_go_without_a_journey_shows_usage_and_stays(registry, tmp_path):
    app = make_app(registry, tmp_path)
    start = now_s(app)
    assert app.handle("/go").lines == ["Куда идти: /go <название места или номер из /where>"]
    assert now_s(app) == start
    assert location_of(app) == "lame_goose"


def test_bare_go_in_the_road_is_refused_while_a_menu_is_pending(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    start = now_s(app)
    app.pending = "error_menu"
    reply = app.handle("/go")
    assert reply.lines == ["Сначала нужно сделать выбор в меню."]
    assert now_s(app) == start


def test_bare_go_in_the_road_is_refused_in_combat(registry, tmp_path):
    steps = [tools_step(start_combat_call(intent="kill")), text_step("Гоблины бросаются на вас.")]
    app = build_app(registry, tmp_path, script_then_react(steps))
    far_tower(app)
    app.handle("/go башня")
    assert app.handle("Бью ногой дверь").turn.committed is True
    assert app.bundle.session.active_combat is not None
    start = now_s(app)
    assert app.handle("/go").lines == [travel_actions.IN_COMBAT]
    assert now_s(app) == start


def test_where_in_the_road_does_not_list_the_road_among_known_places(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    assert "Знакомые места" not in "\n".join(travel_actions.where_lines(app))


def test_where_after_arrival_does_not_mention_a_road(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    for _ in range(3):
        app.handle("/go башня")
    assert "Дорога" not in "\n".join(travel_actions.where_lines(app))


def test_known_skips_a_temporary_place_even_when_visited(registry, tmp_path):
    app = make_app(registry, tmp_path)
    world = app.bundle.world
    world.locations["road_x"] = Location(
        id="road_x", name="Дорога: Вейл — Лес", temporary=True, origin="engine", visited=True
    )
    world.locations["old_crypt"].connections.append(Connection(to="road_x", distance_m=10))
    assert [p.id for p in travel_actions.known(app)] == []


# решения 114, 116, 118: «остаюсь» в узле пути

STAY_LINE = "Путь к «Старая башня» прерван: остаёшься в «Чернолесье»"


def in_the_wood(registry, tmp_path, steps=None):
    # два отрезка по цепочке: герой ровно в «Чернолесье», путь к башне не окончен
    app = make_app(registry, tmp_path, steps)
    chain_places(app)
    start_journey(app)
    start_journey(app)
    assert location_of(app) == "wood"
    assert journey_of(app) is not None
    return app


def test_go_own_place_in_a_route_node_ends_the_journey_with_the_stay_line(registry, tmp_path):
    app = in_the_wood(registry, tmp_path)
    start = now_s(app)
    reply = app.handle("/go чернолесье")
    assert journey_of(app) is None
    assert location_of(app) == "wood"
    assert now_s(app) == start
    assert STAY_LINE in reply.lines


def test_go_own_place_in_a_route_node_leaves_no_note_for_the_narrator(registry, tmp_path):
    # решение 116: пометки мастеру нет, слов «пришёл в» тоже
    app = in_the_wood(registry, tmp_path)
    app.handle("/go чернолесье")
    assert app.inv_notes == []


def test_pick_own_place_in_a_route_node_gives_the_target(registry, tmp_path):
    app = in_the_wood(registry, tmp_path)
    assert travel_actions.pick(app, "чернолесье") == ("wood", None)


def test_pick_own_place_without_a_journey_is_still_already_here(registry, tmp_path):
    app = make_app(registry, tmp_path)
    assert travel_actions.pick(app, "хромой") == (None, f"Ты уже в «{HERE}».")


def test_bare_go_after_staying_shows_usage(registry, tmp_path):
    app = in_the_wood(registry, tmp_path)
    app.handle("/go чернолесье")
    start = now_s(app)
    assert app.handle("/go").lines == [travel_actions.USAGE]
    assert now_s(app) == start


def test_stay_text_of_the_player_does_not_end_the_journey(registry, tmp_path):
    app = in_the_wood(registry, tmp_path)
    assert travel_actions.go_by_text(app, "Остаюсь в Чернолесье") == []
    assert journey_of(app) is not None
    assert location_of(app) == "wood"


def test_narrator_travel_to_the_own_node_costs_the_turn_fifteen_minutes(registry, tmp_path):
    from game_kit import advance_call

    steps = [tools_step(advance_call(travel_to="wood")), text_step("Ты остаёшься.")]
    app = in_the_wood(registry, tmp_path, steps)
    start = now_s(app)
    app.handle("Решаю никуда не идти")
    assert journey_of(app) is None
    assert now_s(app) - start == 900


def test_where_in_a_route_node_ends_the_hint_with_the_stay_option(registry, tmp_path):
    # решение 118: «…; /go <узел> — остаться» -- только в узле
    app = in_the_wood(registry, tmp_path)
    assert travel_actions.where_lines(app)[-1] == (
        "В пути: /go — дальше к «Старая башня»; /go <место> — свернуть; /go Чернолесье — остаться"
    )


def test_where_in_the_road_keeps_the_hint_without_the_stay_option(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    assert "остаться" not in travel_actions.where_lines(app)[-1]


# решение 123: имя дороги в «дороге» не место

def test_go_by_the_road_name_in_the_road_is_unknown_and_the_journey_stays(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    app.handle("/go башня")
    start = now_s(app)
    place = location_of(app)
    reply = app.handle("/go дорога")
    assert reply.lines[0].startswith("Не знаю такого места: дорога.")
    assert journey_of(app).to == "tower"
    assert location_of(app) == place
    assert now_s(app) == start


# решение 122: в «дороге» знакомые места -- строкой перед подсказкой, номера после концов ребра

def test_where_in_the_road_lists_a_visited_far_place_before_the_hint(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    add_place(app, "far", "Дальний хутор", distance=40000)
    visit(app, "far")
    app.handle("/go башня")
    lines = travel_actions.where_lines(app)
    assert lines[-2] == "Знакомые места: 3. Дальний хутор"
    assert lines[-1].startswith("В пути: /go")


def test_go_by_number_of_a_known_place_in_the_road_changes_the_target(registry, tmp_path):
    app = make_app(registry, tmp_path)
    far_tower(app)
    add_place(app, "far", "Дальний хутор", distance=40000)
    visit(app, "far")
    app.handle("/go башня")
    app.handle("/go 3")
    assert journey_of(app).to == "far"


def test_near_entries_in_the_road_use_the_hero_transport_for_the_forward_end(registry, tmp_path):
    # башня за водой: вперёд с ребра есть выход, только пока у героя есть водный транспорт
    from ai_dm.state.hero import Transport

    app = make_app(registry, tmp_path)
    far_tower(app)
    link = next(c for c in app.bundle.world.locations["lame_goose"].connections if c.to == "tower")
    link.kind, link.needs_transport = "water", True
    hero_of(app.bundle).transport = Transport(kind="water", name="ялик")
    app.handle("/go башня")
    assert [p.id for p, _ in travel_actions.near_entries(app)] == ["lame_goose", "tower"]
