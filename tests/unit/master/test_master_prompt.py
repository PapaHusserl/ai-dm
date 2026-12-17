# Ожидаемый API: ai_dm.master.prompt.PromptBuilder -- контракт в master_kit.py.
# Порядок: tools -> system[0] (правила) -> system[1] (мир) -> messages[0] (переменное).
# Главное -- стабильность кэшируемого префикса между ходами (llm-notes/claude-api-facts.md).
import json
import re
from importlib import resources

import pytest
from master_kit import app_cfg, combat_ctx, make_bundle, make_ctx, turn_record

from ai_dm.llm.types import ChatRequest, SystemBlock, Text, ToolSpec
from ai_dm.master.prompt import PromptBuilder
from ai_dm.protocol.schema import tool_set
from ai_dm.rules.time_ops import DAY_PART_NAMES

MODES = ["explore", "combat_classify", "combat_narrate", "npc_choice"]
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def build(ctx, text="Осматриваюсь.", mode="explore", app=None, **kwargs):
    return PromptBuilder(app or app_cfg(), **kwargs).build(ctx, text, mode)


def data_of(request):
    return json.loads(request.messages[0].content[0].text)


def rules_text():
    return (resources.files("ai_dm.master") / "prompts" / "narrator_rules.md").read_text(
        encoding="utf-8"
    )


# форма запроса

def test_build_returns_chat_request(registry, cfg):
    assert isinstance(build(make_ctx(registry, cfg)), ChatRequest)


def test_request_role_model_and_limits_come_from_config(registry, cfg):
    app = app_cfg()
    request = build(make_ctx(registry, cfg))
    assert request.role == "narrator"
    assert request.model == app.roles.narrator.model
    assert request.max_tokens == app.roles.narrator.max_tokens
    assert request.effort == app.roles.narrator.effort


def test_explicit_model_overrides_role_model(registry, cfg):
    request = build(make_ctx(registry, cfg), model="claude-sonnet-5-5")
    assert request.model == "claude-sonnet-5-5"


@pytest.mark.parametrize("mode", MODES)
def test_tools_are_tool_set_of_mode(registry, cfg, mode):
    request = build(make_ctx(registry, cfg, mode=mode), mode=mode)
    assert request.tools == [ToolSpec.model_validate(d) for d in tool_set(mode)]


@pytest.mark.parametrize("mode", MODES)
def test_tools_are_sorted_by_name(registry, cfg, mode):
    names = [t.name for t in build(make_ctx(registry, cfg, mode=mode), mode=mode).tools]
    assert names == sorted(names)


def test_system_has_three_cached_blocks(registry, cfg):
    system = build(make_ctx(registry, cfg)).system
    assert len(system) == 3
    assert all(isinstance(b, SystemBlock) for b in system)
    assert [b.cache for b in system] == [True, True, True]


def test_turn_message_has_cache_point(registry, cfg):
    messages = build(make_ctx(registry, cfg)).messages
    assert len(messages) == 1
    assert messages[0].cache is True


def test_system_0_is_narrator_rules(registry, cfg):
    assert build(make_ctx(registry, cfg)).system[0].text == rules_text()


def test_system_1_has_monster_and_item_ids_from_registry(registry, cfg):
    text = build(make_ctx(registry, cfg)).system[1].text
    assert "goblin_warrior" in text
    assert "guard" in text
    assert "crowbar" in text


def test_system_1_has_all_registry_monster_ids(registry, cfg):
    text = build(make_ctx(registry, cfg)).system[1].text
    assert [m for m in enemy_ids(registry) if m not in text] == []


def test_system_1_has_world_id_and_tone(registry, cfg):
    bundle = make_bundle(registry)
    bundle.world.tone.mood = "мрачное фэнтези"
    text = build(make_ctx(registry, cfg, bundle=bundle)).system[1].text
    assert "w1" in text
    assert "мрачное фэнтези" in text


def test_one_user_message_with_one_text_block(registry, cfg):
    messages = build(make_ctx(registry, cfg)).messages
    assert len(messages) == 1
    assert messages[0].role == "user"
    assert len(messages[0].content) == 1
    assert isinstance(messages[0].content[0], Text)


def test_message_is_json_with_sorted_keys_on_all_levels(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    ctx.bundle.memory.recent_turns = [turn_record(1)]
    text = build(ctx, mode="combat_narrate").messages[0].content[0].text
    assert text == json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False)


# содержимое messages[0]

def test_message_has_player_input(registry, cfg):
    assert data_of(build(make_ctx(registry, cfg), "Бью стражника!"))["player_input"] == (
        "Бью стражника!"
    )


def test_message_has_date_and_time(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.advance(100_000)
    time = data_of(build(ctx))["time"]
    assert time["date"] == ctx.bundle.world.clock.to_date()
    assert time["now_s"] == 100_000


def test_message_time_part_is_night_at_22(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = 22 * 3600
    assert data_of(build(ctx))["time"]["part"] == "ночь"


def test_message_time_hour_is_hh_mm(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = 3 * 86400 + 14 * 3600 + 45 * 60
    assert data_of(build(ctx))["time"]["hour"] == "14:45"


def test_message_time_part_is_morning_at_6(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = 6 * 3600
    assert data_of(build(ctx))["time"]["part"] == "утро"


def test_message_has_hero_location(registry, cfg):
    assert data_of(build(make_ctx(registry, cfg)))["location"] == {"id": "vale", "name": "Вейл"}


def test_message_hero_block(registry, cfg):
    ctx = make_ctx(registry, cfg)
    hero = ctx.hero
    hero.creature.hp_current = 150
    hero.money_cp = 345
    hero.sheet.xp = 40
    data = data_of(build(ctx))["hero"]
    assert data["name"] == "Арн"
    assert data["hp"] == 150
    assert data["hp_max"] == 200
    assert data["gold_cp"] == 345
    assert data["xp"] == 40
    assert data["level"] == 1
    assert {"item_id": "longsword", "cost_cp": 1500, "name": "Длинный меч"} in (
        data["inventory"]
    )
    assert data["conditions"] == []


def test_message_hero_conditions_are_ids(registry, cfg):
    from ai_dm.state.creature import AppliedCondition

    ctx = make_ctx(registry, cfg)
    ctx.hero.creature.conditions.append(AppliedCondition(id="poisoned"))
    assert data_of(build(ctx))["hero"]["conditions"] == ["poisoned"]


def test_message_scene_npcs_are_alive_npcs_of_hero_location(registry, cfg):
    npcs = data_of(build(make_ctx(registry, cfg)))["scene_npcs"]
    assert [n["id"] for n in npcs] == ["grakh"]
    assert npcs[0]["name"] == "Гракх"
    assert npcs[0]["attitude"] == 0


def test_message_scene_npcs_skip_dead(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].status = "dead"
    assert data_of(build(ctx))["scene_npcs"] == []


def test_message_without_combat_has_null_combat(registry, cfg):
    assert data_of(build(make_ctx(registry, cfg)))["combat"] is None


def test_message_combat_summary(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_narrate", outcome="victory")
    combat = data_of(build(ctx, mode="combat_narrate"))["combat"]
    assert combat["id"] == ctx.bundle.session.active_combat.id
    assert combat["outcome"] == "victory"
    refs = [p["ref"] for p in combat["participants"]]
    assert "g1" in refs
    assert "g2" in refs


def combat_participants(ctx):
    combat = data_of(build(ctx, mode="combat_narrate"))["combat"]
    return {p["ref"]: p for p in combat["participants"]}


def test_combat_participant_with_conditions_lists_their_ids(registry, cfg):
    from ai_dm.state.creature import AppliedCondition

    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    target = next(p for p in ctx.bundle.session.active_combat.participants if p.ref == "g1")
    target.creature.conditions.append(AppliedCondition(id="unconscious"))
    target.creature.conditions.append(AppliedCondition(id="poisoned"))
    assert combat_participants(ctx)["g1"]["conditions"] == ["unconscious", "poisoned"]


def test_combat_participant_without_conditions_has_no_key(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    assert "conditions" not in combat_participants(ctx)["g2"]


def test_combat_conditions_of_a_named_npc_are_listed(registry, cfg):
    from ai_dm.state.creature import AppliedCondition, CreatureState

    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    target = next(p for p in ctx.bundle.session.active_combat.participants if p.ref == "g1")
    target.creature = None
    npc = ctx.bundle.world.npcs["grakh"]
    target.ref = "grakh"
    npc.creature = CreatureState(hp_current=5, hp_max=5)
    npc.creature.conditions.append(AppliedCondition(id="unconscious"))
    assert combat_participants(ctx)["grakh"]["conditions"] == ["unconscious"]


def test_message_has_offered_choices(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.session.offered_choices = ["Поговорить", "Уйти"]
    assert data_of(build(ctx))["offered_choices"] == ["Поговорить", "Уйти"]


def test_message_has_recent_turns_in_order(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(1), turn_record(2)]
    turns = data_of(build(ctx))["recent_turns"]
    assert [t["turn_seq"] for t in turns] == [1, 2]
    assert turns[0]["player_input"] == "ввод 1"
    assert turns[1]["narration"] == "Ход. 2"


def test_recent_turns_window_is_8_by_default(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 13)]
    turns = data_of(build(ctx))["recent_turns"]
    assert [t["turn_seq"] for t in turns] == [5, 6, 7, 8, 9, 10, 11, 12]


def test_recent_turns_window_comes_from_config(registry, cfg):
    app = app_cfg().model_copy(deep=True)
    app.master.recent_turns = 3
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 13)]
    turns = data_of(build(ctx, app=app))["recent_turns"]
    assert [t["turn_seq"] for t in turns] == [10, 11, 12]


# бюджет контекста (P3: детерминированная оценка, подробно -- test_master_context*.py)

def small_window_app(window):
    app = app_cfg().model_copy(deep=True)
    app.context_windows["claude-opus-5-5"] = window
    return app


def test_over_budget_drops_oldest_turns_down_to_floor(registry, cfg):
    app = small_window_app(700)
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 9)]
    seqs = [t["turn_seq"] for t in data_of(build(ctx, app=app))["recent_turns"]]
    assert seqs == [6, 7, 8]


def test_within_budget_nothing_is_dropped(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 5)]
    assert len(data_of(build(ctx))["recent_turns"]) == 4


def test_model_change_changes_budget(registry, cfg):
    app = small_window_app(100_000)
    app.context_windows["claude-haiku-4-5"] = 500
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 5)]
    on_opus = build(ctx, app=app)
    on_haiku = build(ctx, app=app, model="claude-haiku-4-5")
    assert len(data_of(on_opus)["recent_turns"]) == 4
    assert len(data_of(on_haiku)["recent_turns"]) < 4


def test_budget_never_drops_state_or_rules(registry, cfg):
    app = small_window_app(10)
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 9)]
    request = build(ctx, app=app)
    data = data_of(request)
    assert data["hero"]["name"] == "Арн"
    assert request.system[0].text == rules_text()


def test_budget_floor_zero_can_drop_every_turn(registry, cfg):
    app = small_window_app(10)
    app.master.recent_turns_floor = 0
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 9)]
    assert data_of(build(ctx, app=app))["recent_turns"] == []


def test_build_does_not_change_the_bundle(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 13)]
    before = ctx.bundle.model_dump_json()
    build(ctx)
    assert ctx.bundle.model_dump_json() == before


# стабильность префикса

def second_turn_ctx(registry, cfg):
    # другое время, HP, ввод, история и варианты
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.advance(4321)
    ctx.hero.creature.hp_current = 17
    ctx.hero.money_cp = 999
    ctx.bundle.memory.recent_turns = [turn_record(1), turn_record(2)]
    ctx.bundle.session.offered_choices = ["Да", "Нет"]
    return ctx


@pytest.mark.parametrize("mode", MODES)
def test_tools_bytes_equal_between_turns(registry, cfg, mode):
    one = build(make_ctx(registry, cfg, mode=mode), "Раз", mode)
    two = build(second_turn_ctx(registry, cfg), "Два совсем другое", mode)
    dump_one = json.dumps([t.model_dump() for t in one.tools], sort_keys=True)
    dump_two = json.dumps([t.model_dump() for t in two.tools], sort_keys=True)
    assert dump_one.encode() == dump_two.encode()


def test_system_bytes_equal_between_turns(registry, cfg):
    one = build(make_ctx(registry, cfg), "Раз")
    two = build(second_turn_ctx(registry, cfg), "Два совсем другое")
    assert [b.model_dump_json() for b in one.system] == [b.model_dump_json() for b in two.system]


def test_cacheable_prefix_equal_but_messages_differ(registry, cfg):
    one = build(make_ctx(registry, cfg), "Раз")
    two = build(second_turn_ctx(registry, cfg), "Два совсем другое")
    prefix_one = (one.model_dump_json(include={"tools", "system"}))
    prefix_two = (two.model_dump_json(include={"tools", "system"}))
    assert prefix_one == prefix_two
    assert one.messages != two.messages


def test_last_cache_block_is_last_system_block(registry, cfg):
    system = build(make_ctx(registry, cfg)).system
    cached = [i for i, b in enumerate(system) if b.cache]
    assert max(cached) == len(system) - 1


def test_prefix_is_stable_when_world_flags_and_npcs_change(registry, cfg):
    one = build(make_ctx(registry, cfg))
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.flags["met_aldric"] = True
    ctx.bundle.world.npcs["aldric"].attitude = 15
    two = build(ctx)
    assert [b.text for b in one.system] == [b.text for b in two.system]


def test_two_builds_of_same_state_are_byte_equal(registry, cfg):
    one = build(make_ctx(registry, cfg))
    two = build(make_ctx(registry, cfg))
    assert one.model_dump_json() == two.model_dump_json()


@pytest.mark.parametrize("index", [0, 1])
def test_system_has_no_time_dates_or_uuid(registry, cfg, index):
    ctx = second_turn_ctx(registry, cfg)
    text = build(ctx).system[index].text
    assert not DATE_RE.search(text)
    assert not TIME_RE.search(text)
    assert not UUID_RE.search(text)
    assert ctx.bundle.world.clock.to_date() not in text


def test_system_has_no_hero_state_or_player_input(registry, cfg):
    text = "".join(b.text for b in build(second_turn_ctx(registry, cfg), "Секретный ввод").system)
    assert "Секретный ввод" not in text
    assert "Гракх" not in text


# D1: world_text

def test_world_text_is_in_system_1(registry, cfg):
    request = PromptBuilder(app_cfg()).build(
        make_ctx(registry, cfg), "Иду.", "explore", world_text="Лор Вейла: древний лес"
    )
    assert "Лор Вейла: древний лес" in request.system[1].text


def test_world_text_does_not_touch_system_0(registry, cfg):
    request = PromptBuilder(app_cfg()).build(
        make_ctx(registry, cfg), "Иду.", "explore", world_text="Лор"
    )
    assert request.system[0].text == rules_text()


def test_system_with_world_text_is_stable_between_turns(registry, cfg):
    builder = PromptBuilder(app_cfg())
    ctx = make_ctx(registry, cfg)
    first = builder.build(ctx, "Первый ход.", "explore", world_text="Лор Вейла")
    ctx.bundle.world.clock.advance(7000)
    ctx.bundle.memory.recent_turns = [turn_record(1)]
    second = builder.build(ctx, "Второй ход.", "explore", world_text="Лор Вейла")
    assert first.system == second.system
    assert first.tools == second.tools


# оценка бюджета: без count_tokens адаптера

def test_builder_has_no_count_tokens_parameter(registry, cfg):
    with pytest.raises(TypeError):
        PromptBuilder(app_cfg(), count_tokens=lambda request: 1)


def test_default_count_tokens_helper_is_gone():
    import ai_dm.master.prompt as prompt

    assert not hasattr(prompt, "default_count_tokens")


def test_estimate_is_deterministic_between_builds(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.memory.recent_turns = [turn_record(n) for n in range(1, 9)]
    first = PromptBuilder(app_cfg())
    second = PromptBuilder(app_cfg())
    first.build(ctx, "а", "explore")
    second.build(ctx, "а", "explore")
    assert first.last_plan.estimate == second.last_plan.estimate


# варианты боя в state-JSON (TurnContext.combat_options), в system их нет

OPTIONS = [
    {"id": "move:hall", "label": "Шаг в зал"},
    {"id": "attack:longsword:g1", "label": "Атака мечом"},
    {"id": "end_turn", "label": "Закончить ход"},
]


def test_combat_options_go_to_state_json(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_classify")
    ctx.combat_options = OPTIONS
    combat = data_of(build(ctx, mode="combat_classify"))["combat"]
    assert combat["options"] == OPTIONS


def test_combat_options_none_gives_empty_list(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_classify")
    combat = data_of(build(ctx, mode="combat_classify"))["combat"]
    assert combat["options"] == []


def test_combat_narrate_has_no_options_key(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    combat = data_of(build(ctx, mode="combat_narrate"))["combat"]
    assert "options" not in combat


def test_combat_narrate_ignores_given_combat_options(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_narrate")
    ctx.combat_options = OPTIONS
    combat = data_of(build(ctx, mode="combat_narrate"))["combat"]
    assert "options" not in combat


def test_combat_options_are_not_in_system_blocks(registry, cfg):
    ctx = combat_ctx(registry, cfg, mode="combat_classify")
    ctx.combat_options = OPTIONS
    request = build(ctx, mode="combat_classify")
    system = "\n".join(block.text for block in request.system)
    assert "attack:longsword:g1" not in system
    assert "Шаг в зал" not in system


def test_system_prefix_does_not_depend_on_combat_options(registry, cfg):
    first = combat_ctx(registry, cfg, mode="combat_classify")
    first.combat_options = OPTIONS
    second = combat_ctx(registry, cfg, mode="combat_classify")
    second.combat_options = OPTIONS[:1]
    one = build(first, mode="combat_classify")
    two = build(second, mode="combat_classify")
    assert [b.model_dump_json() for b in one.system] == [b.model_dump_json() for b in two.system]


def test_rules_say_to_use_only_ids_from_combat_options():
    text = rules_text()
    assert "combat.options" in text
    assert "player_action" in text


# E2: id для travel_to и ref в state-JSON

def test_message_locations_have_current_and_linked_with_distance(registry, cfg):
    locations = data_of(build(make_ctx(registry, cfg)))["locations"]
    by_id = {place["id"]: place for place in locations}
    assert set(by_id) == {"vale", "forest"}
    assert by_id["forest"]["name"] == "Лес"
    assert by_id["forest"]["distance_m"] == 4800


def test_message_locations_include_reverse_links(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.hero.location_id = "forest"
    ids = [place["id"] for place in data_of(build(ctx))["locations"]]
    assert "vale" in ids


def test_message_locations_skip_unconnected(registry, cfg):
    ids = [place["id"] for place in data_of(build(make_ctx(registry, cfg)))["locations"]]
    assert "goblin_den" not in ids


# Фикс ЖП4 (132): known_locations -- известные не соседние места, цели travel_to по карте

def known_locations_of(ctx, mode="explore"):
    return data_of(build(ctx, mode=mode)).get("known_locations")


def test_known_locations_has_visited_far_place(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    assert known_locations_of(ctx) == [{"id": "goblin_den", "name": "Логово"}]


def test_known_locations_has_place_with_visited_flag(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.flags["visited:goblin_den"] = True
    assert known_locations_of(ctx) == [{"id": "goblin_den", "name": "Логово"}]


def test_known_locations_place_with_field_and_flag_is_listed_once(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    ctx.bundle.world.flags["visited:goblin_den"] = True
    assert known_locations_of(ctx) == [{"id": "goblin_den", "name": "Логово"}]


def test_known_locations_key_absent_when_nothing_known(registry, cfg):
    data = data_of(build(make_ctx(registry, cfg)))
    assert "known_locations" not in data


def test_known_locations_false_flag_does_not_count(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.flags["visited:goblin_den"] = False
    assert known_locations_of(ctx) is None


def test_known_locations_skip_visited_neighbor(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["forest"].visited = True
    ctx.bundle.world.flags["visited:forest"] = True
    assert known_locations_of(ctx) is None


def test_known_locations_skip_current_place(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["vale"].visited = True
    ctx.bundle.world.flags["visited:vale"] = True
    assert known_locations_of(ctx) is None


def test_known_locations_are_sorted_by_id(registry, cfg):
    from ai_dm.state.world import Location

    ctx = make_ctx(registry, cfg)
    world = ctx.bundle.world
    world.locations["zeta"] = Location(id="zeta", name="Зета", visited=True)
    world.locations["alpha"] = Location(id="alpha", name="Альфа")
    world.flags["visited:alpha"] = True
    world.locations["goblin_den"].visited = True
    ids = [x["id"] for x in known_locations_of(ctx)]
    assert ids == ["alpha", "goblin_den", "zeta"]


def test_known_locations_items_have_only_id_and_name(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    assert set(known_locations_of(ctx)[0]) == {"id", "name"}


def test_known_locations_absent_without_hero_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    ctx.hero.location_id = None
    assert known_locations_of(ctx) is None


def test_known_locations_survive_any_cap(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    app = app_cfg().model_copy(deep=True)
    app.master.context_cap = 1
    request = PromptBuilder(app).build(ctx, "Осматриваюсь.", "explore")
    assert data_of(request)["known_locations"] == [{"id": "goblin_den", "name": "Логово"}]


def test_message_known_npcs_are_named_alive_with_id_name_location_key(registry, cfg):
    npcs = data_of(build(make_ctx(registry, cfg)))["known_npcs"]
    by_id = {n["id"]: n for n in npcs}
    # с этапа 3 (П3) только релевантные: Олдрик без локации и триггеров не попадает (relevance)
    assert set(by_id) == {"grakh"}
    assert by_id["grakh"]["name"] == "Гракх"
    assert by_id["grakh"]["location_id"] == "vale"
    assert by_id["grakh"]["key"] is True


def test_message_known_npcs_skip_dead_and_unnamed(registry, cfg):
    from ai_dm.state.world import NPC

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].status = "dead"
    ctx.bundle.world.npcs["rat"] = NPC(id="rat", name="Крыса", means=["зубы"])
    ids = [n["id"] for n in data_of(build(ctx))["known_npcs"]]
    assert ids == ["grakh"]


def test_message_known_npcs_do_not_leak_motive_or_secrets(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].motive = "ТАЙНЫЙ-МОТИВ"
    text = build(ctx).messages[0].content[0].text
    assert "ТАЙНЫЙ-МОТИВ" not in text
    for npc in data_of(build(ctx))["known_npcs"]:
        assert set(npc) == {"id", "name", "location_id", "key", "attitude_tier"}


def test_message_known_npc_shows_tier_word_without_number(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].attitude = 40
    [npc] = data_of(build(ctx))["known_npcs"]
    assert npc["attitude_tier"] == "приятель"
    assert "attitude" not in npc


def test_message_known_npc_tier_neutral_at_zero(registry, cfg):
    [npc] = data_of(build(make_ctx(registry, cfg)))["known_npcs"]
    assert npc["attitude_tier"] == "нейтрален"


def test_message_scene_npc_has_tier_next_to_the_number(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].attitude = 40
    [npc] = data_of(build(ctx))["scene_npcs"]
    assert (npc["attitude"], npc["attitude_tier"]) == (40, "приятель")


def test_message_scene_npc_tier_neutral_at_zero(registry, cfg):
    [npc] = data_of(build(make_ctx(registry, cfg)))["scene_npcs"]
    assert (npc["attitude"], npc["attitude_tier"]) == (0, "нейтрален")


def test_message_scene_npc_tier_enemy_at_minus_50(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].attitude = -50
    [npc] = data_of(build(ctx))["scene_npcs"]
    assert npc["attitude_tier"] == "враг"


def olgerd_ctx(
    registry, cfg, narration="Вы вспомнили Ольгерда.", scene_id="scene_1", where="forest"
):
    # Ольгерд назван в прошлом ходу; where -- его локация
    from ai_dm.state.world import NPC

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["olgerd"] = NPC(
        id="olgerd", name="Ольгерд", named=True, means=["меч"], location_id=where
    )
    record = turn_record(1, narration)
    record.scene_id = scene_id
    ctx.bundle.memory.recent_turns.append(record)
    return ctx


def test_absent_npcs_lists_npc_named_in_previous_turn_of_scene(registry, cfg):
    data = data_of(build(olgerd_ctx(registry, cfg)))
    assert data["absent_npcs"] == [{"id": "olgerd", "name": "Ольгерд", "location_id": "forest"}]


def test_absent_npc_is_in_known_npcs_with_location(registry, cfg):
    known = {n["id"]: n for n in data_of(build(olgerd_ctx(registry, cfg)))["known_npcs"]}
    assert known["olgerd"]["location_id"] == "forest"


def test_no_absent_npcs_when_previous_turn_is_of_other_scene(registry, cfg):
    data = data_of(build(olgerd_ctx(registry, cfg, scene_id="scene_0")))
    assert "absent_npcs" not in data


def test_no_absent_npcs_when_npc_is_in_hero_location(registry, cfg):
    data = data_of(build(olgerd_ctx(registry, cfg, where="vale")))
    assert "absent_npcs" not in data


def test_no_absent_npcs_when_npc_is_not_named_in_previous_turn(registry, cfg):
    data = data_of(build(olgerd_ctx(registry, cfg, narration="Тихо.")))
    assert "absent_npcs" not in data


def place_ctx(registry, cfg, narration="Вы думаете про лес.", scene_id="scene_1", **fields):
    # Л1: место (Лес, сосед Вейла) названо в прошлом ходу; fields -- поля записи хода
    ctx = make_ctx(registry, cfg)
    record = turn_record(1, narration)
    record.scene_id = scene_id
    for key, value in fields.items():
        setattr(record, key, value)
    ctx.bundle.memory.recent_turns.append(record)
    return ctx


def test_absent_location_lists_place_named_in_previous_turn_of_scene(registry, cfg):
    data = data_of(build(place_ctx(registry, cfg)))
    assert data["absent_location"] == [{"id": "forest", "name": "Лес"}]


def test_no_absent_location_when_previous_turn_is_of_other_scene(registry, cfg):
    data = data_of(build(place_ctx(registry, cfg, scene_id="scene_0")))
    assert "absent_location" not in data


def test_no_absent_location_when_the_place_is_the_current_one(registry, cfg):
    data = data_of(build(place_ctx(registry, cfg, narration="Вы стоите в Вейле.")))
    assert "absent_location" not in data


def test_no_absent_location_when_nothing_is_named(registry, cfg):
    assert "absent_location" not in data_of(build(place_ctx(registry, cfg, narration="Тихо.")))


def test_no_absent_location_after_a_travel_outcome_in_previous_turn(registry, cfg):
    ctx = place_ctx(registry, cfg, outcomes=["Путь в «Лес»: 60 с"])
    assert "absent_location" not in data_of(build(ctx))


NOTE_INPUT = "(Перед этим герой сам: пришёл в «Лес» (60 с).) Осматриваюсь"


def test_no_absent_location_on_the_turn_with_an_arrival_note(registry, cfg):
    # ход перехода: покинутое место из прозы прошлого хода не сигналит
    data = data_of(build(place_ctx(registry, cfg), NOTE_INPUT))
    assert "absent_location" not in data


def test_absent_location_stays_for_input_without_an_arrival_note(registry, cfg):
    data = data_of(build(place_ctx(registry, cfg), "Осматриваюсь"))
    assert data["absent_location"] == [{"id": "forest", "name": "Лес"}]


def test_absent_npcs_stay_on_the_turn_with_an_arrival_note(registry, cfg):
    data = data_of(build(olgerd_ctx(registry, cfg), NOTE_INPUT))
    assert [n["id"] for n in data["absent_npcs"]] == ["olgerd"]


def test_absent_location_and_absent_npcs_are_both_present(registry, cfg):
    from ai_dm.state.world import NPC

    ctx = place_ctx(registry, cfg, narration="Вы думаете про лес и Ольгерда.")
    ctx.bundle.world.npcs["olgerd"] = NPC(
        id="olgerd", name="Ольгерд", named=True, means=["меч"], location_id="forest"
    )
    data = data_of(build(ctx))
    assert data["absent_location"] == [{"id": "forest", "name": "Лес"}]
    assert [n["id"] for n in data["absent_npcs"]] == ["olgerd"]


def test_scene_npcs_have_npc_moved_to_hero_location(registry, cfg):
    from protocol_kit import req

    from ai_dm.protocol.apply import apply

    ctx = olgerd_ctx(registry, cfg)
    apply(ctx, req("npc_update", npc_id="olgerd", location_id="vale"))
    data = data_of(build(ctx))
    assert "olgerd" in [n["id"] for n in data["scene_npcs"]]
    assert "absent_npcs" not in data


def test_gone_npc_is_not_in_scene_npcs(registry, cfg):
    from protocol_kit import req

    from ai_dm.protocol.apply import apply

    ctx = olgerd_ctx(registry, cfg, where="vale")
    apply(ctx, req("npc_update", npc_id="olgerd", status="gone"))
    assert "olgerd" not in [n["id"] for n in data_of(build(ctx))["scene_npcs"]]


def test_vale_start_world_fits_state_json_with_cellar_and_grakh(registry, cfg):
    from ai_dm.config.settings import load_rules_config
    from ai_dm.game.starter import new_world

    bundle = new_world(
        registry, load_rules_config(), hero="arn", seed=1, world_id="w9", saved_at="2026-10-03"
    )
    data = data_of(build(make_ctx(registry, cfg, bundle=bundle)))
    assert "cellar" in [place["id"] for place in data["locations"]]
    grakh = [n for n in data["known_npcs"] if n["id"] == "grakh"][0]
    assert grakh["key"] is True
    assert grakh["location_id"] == "cellar"


# T1: effort и max_tokens по роли выбранной модели

def test_gemini_model_takes_gemini_profile_limits(registry, cfg):
    app = app_cfg()
    profile = app.profiles["gemini"].narrator
    request = build(make_ctx(registry, cfg), model=profile.model)
    assert request.model == profile.model
    assert request.max_tokens == profile.max_tokens
    assert request.effort == profile.effort


def test_alternative_model_takes_alternative_limits(registry, cfg):
    app = app_cfg()
    alt = app.alternatives.narrator
    request = build(make_ctx(registry, cfg), model=alt.model)
    assert (request.max_tokens, request.effort) == (alt.max_tokens, alt.effort)


def test_narrator_max_tokens_is_16000_for_every_narrator_model(registry, cfg):
    app = app_cfg()
    models = [app.roles.narrator.model, app.alternatives.narrator.model]
    models.append(app.profiles["gemini"].narrator.model)
    for model in models:
        assert build(make_ctx(registry, cfg), model=model).max_tokens == 16000



# ТБ #56 (docs/plan-tb.md п.2): рассказчик видит в monster_ids только монстров пака

def scoped(registry, scope):
    reg = registry.with_items({})
    reg.monster_scope = scope
    return reg


def world_data(registry, cfg, reg):
    bundle = make_bundle(registry)
    return json.loads(build(make_ctx(reg, cfg, bundle=bundle)).system[1].text)


def test_system_1_monster_ids_are_scope_only(registry, cfg):
    data = world_data(registry, cfg, scoped(registry, ["wolf", "boar", "guard"]))
    assert data["monster_ids"] == ["boar", "guard", "wolf"]


def test_system_1_without_scope_has_all_monster_ids(registry, cfg):
    assert world_data(registry, cfg, registry)["monster_ids"] == enemy_ids(registry)


def test_system_1_scope_keeps_item_ids(registry, cfg):
    scoped_data = world_data(registry, cfg, scoped(registry, ["wolf"]))
    assert scoped_data["item_ids"] == world_data(registry, cfg, registry)["item_ids"]


def test_system_1_scope_is_shorter_than_full_list(registry, cfg):
    short = build(make_ctx(scoped(registry, ["wolf"]), cfg)).system[1].text
    full = build(make_ctx(registry, cfg)).system[1].text
    assert len(short) < len(full)


def test_system_1_scope_is_stable_between_builds(registry, cfg):
    reg = scoped(registry, ["wolf", "boar"])
    first = build(make_ctx(reg, cfg)).system[1].text
    assert build(make_ctx(reg, cfg)).system[1].text == first


# Ж2 коммит 3: divine.deity -- текущий бог героя

def divine_of(registry, cfg, deity):
    ctx = make_ctx(registry, cfg)
    ctx.hero.deity_id = deity
    return data_of(build(ctx))["divine"]


def test_divine_data_has_current_deity(registry, cfg):
    assert divine_of(registry, cfg, "morrah")["deity"] == "morrah"


def test_divine_data_deity_is_none_for_hero_without_god(registry, cfg):
    divine = divine_of(registry, cfg, None)
    assert "deity" in divine
    assert divine["deity"] is None


# П4 шага 202: состав state_data -- ключи, места, секреты, аргументы помощников

STATE_TOP_KEYS = [
    "time", "location", "locations", "known_npcs", "hero", "scene_npcs", "secrets", "divine",
    "nudge", "combat", "recent_turns", "offered_choices", "player_input",
]


@pytest.mark.parametrize("key", STATE_TOP_KEYS)
def test_state_has_top_level_key(registry, cfg, key):
    assert key in data_of(build(make_ctx(registry, cfg)))


@pytest.mark.parametrize("key", ["date", "now_s", "hour", "part"])
def test_state_time_has_key(registry, cfg, key):
    assert key in data_of(build(make_ctx(registry, cfg)))["time"]


@pytest.mark.parametrize(
    "key", ["name", "hp", "hp_max", "conditions", "inventory", "gold_cp", "level", "xp"]
)
def test_state_hero_has_key(registry, cfg, key):
    assert key in data_of(build(make_ctx(registry, cfg)))["hero"]


def test_state_time_now_s_and_part_have_values(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = 3 * 86400 + 14 * 3600
    time = data_of(build(ctx))["time"]
    assert time["now_s"] == 3 * 86400 + 14 * 3600
    assert time["hour"] == "14:00"
    assert time["part"] == DAY_PART_NAMES["day"]
    assert time["date"] == ctx.bundle.world.clock.to_date()


def test_state_location_has_id_and_name_only(registry, cfg):
    assert data_of(build(make_ctx(registry, cfg)))["location"] == {"id": "vale", "name": "Вейл"}


def test_state_locations_are_the_hero_place_and_its_neighbour(registry, cfg):
    locations = data_of(build(make_ctx(registry, cfg)))["locations"]
    assert [x["id"] for x in locations] == ["vale", "forest"]


def test_state_hero_without_location_has_null_location_and_no_places(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.hero.location_id = None
    data = data_of(build(ctx))
    assert data["location"] is None
    assert data["locations"] == []
    assert "known_locations" not in data


def test_state_known_locations_skip_unvisited_far_place(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["goblin_den"].visited = True
    ids = [x["id"] for x in known_locations_of(ctx)]
    assert "vale_tavern" not in ids


def test_state_known_npc_has_id_name_location_and_key(registry, cfg):
    ctx = make_ctx(registry, cfg)
    npc = ctx.bundle.world.npcs["grakh"]
    known = {n["id"]: n for n in data_of(build(ctx))["known_npcs"]}["grakh"]
    assert known["name"] == "Гракх"
    assert known["location_id"] == npc.location_id
    assert known["key"] == npc.key


def hidden_secret_ctx(registry, cfg):
    from ai_dm.state.triggers import Secret

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["grakh"].secrets = [
        Secret(id="s1", text="Тайна кузни", reveal_if={"flag": "x"})
    ]
    return ctx


def test_state_secret_has_npc_id_id_and_text(registry, cfg):
    secret = data_of(build(hidden_secret_ctx(registry, cfg)))["secrets"][0]
    assert secret["npc_id"] == "grakh"
    assert secret["id"] == "s1"
    assert secret["text"] == "Тайна кузни"


def test_state_secret_note_says_hidden_and_points_to_reveal_secret(registry, cfg):
    note = data_of(build(hidden_secret_ctx(registry, cfg)))["secrets"][0]["note"]
    assert "скрыто" in note
    assert "reveal_secret" in note


def test_state_secret_note_keeps_both_halves_in_lower_case(registry, cfg):
    note = data_of(build(hidden_secret_ctx(registry, cfg)))["secrets"][0]["note"]
    assert note.startswith("скрыто:")
    assert note.endswith("только через reveal_secret")


def test_state_without_secrets_has_empty_list(registry, cfg):
    assert data_of(build(make_ctx(registry, cfg)))["secrets"] == []


def test_state_last_combat_gear_names_come_from_the_registry(registry, cfg):
    from ai_dm.state.hero import InventoryEntry
    from ai_dm.state.session import LastCombat

    ctx = make_ctx(registry, cfg)
    gear = [InventoryEntry(item_id="scimitar", qty=1, cost_cp=15, quality="junk")]
    ctx.bundle.session.last_combat = LastCombat(defeated=["goblin_warrior"], gear=gear)
    names = data_of(build(ctx))["last_combat"]["gear"]
    assert "скимитар" in names[0].casefold()


# М0 П3б: блок journey в состоянии мастеру (умолчания п. 23, решение 39) -- только при hero.journey

def far_tower_ctx(registry, cfg):
    from ai_dm.state.world import Connection, Location

    ctx = make_ctx(registry, cfg)
    world = ctx.bundle.world
    world.locations["tower"] = Location(id="tower", name="Старая башня")
    world.locations["vale"].connections.append(Connection(to="tower", distance_m=24000))
    return ctx


def in_the_road(ctx):
    # герой на ребре Вейл -> Старая башня, пройдено 7200 с
    from ai_dm.state.hero import Journey
    from ai_dm.state.world import Location

    ctx.bundle.world.locations["road_x"] = Location(
        id="road_x", name="Дорога: Вейл — Старая башня", temporary=True, origin="engine",
        visited=True,
    )
    ctx.hero.location_id = "road_x"
    ctx.hero.journey = Journey(
        to="tower", pace="normal", start_id="vale", road_id="road_x", from_id="vale",
        edge_to="tower", edge_done_s=7200,
    )


def test_state_without_journey_has_no_journey_key(registry, cfg):
    assert "journey" not in data_of(build(make_ctx(registry, cfg)))


def test_state_journey_in_the_road_is_the_whole_block(registry, cfg):
    ctx = far_tower_ctx(registry, cfg)
    in_the_road(ctx)
    assert data_of(build(ctx))["journey"] == {
        "to": {"id": "tower", "name": "Старая башня"},
        "pace": "normal",
        "left_s": 10800,
        "edge": [
            {"id": "vale", "name": "Вейл", "seconds": 7200},
            {"id": "tower", "name": "Старая башня", "seconds": 10800},
        ],
    }


def test_state_journey_in_a_route_node_has_no_edge(registry, cfg):
    from ai_dm.state.hero import Journey
    from ai_dm.state.world import Connection

    ctx = far_tower_ctx(registry, cfg)
    forest = ctx.bundle.world.locations["forest"]
    forest.connections.append(Connection(to="tower", distance_m=12000))
    ctx.hero.location_id = "forest"
    ctx.hero.journey = Journey(to="tower", pace="normal", start_id="vale", road_id="road_x")
    journey = data_of(build(ctx))["journey"]
    assert set(journey) == {"to", "pace", "left_s"}
    assert journey["left_s"] == 9000


def test_state_journey_block_is_gone_after_the_hero_stays_in_a_route_node(registry, cfg):
    # решения 114, 116: мастер узнаёт об «остаюсь» по исчезнувшему блоку journey
    from ai_dm.protocol.apply import apply
    from ai_dm.protocol.requests import AdvanceTime
    from ai_dm.state.hero import Journey
    from ai_dm.state.world import Connection

    ctx = far_tower_ctx(registry, cfg)
    forest = ctx.bundle.world.locations["forest"]
    forest.connections.append(Connection(to="tower", distance_m=12000))
    ctx.hero.location_id = "forest"
    ctx.hero.journey = Journey(to="tower", pace="normal", start_id="vale")
    assert "journey" in data_of(build(ctx))
    d = apply(ctx, AdvanceTime(type="advance_time", travel_to="forest"))
    assert d.status == "accepted"
    assert "journey" not in data_of(build(ctx))


def test_state_location_in_the_road_is_the_road_record(registry, cfg):
    ctx = far_tower_ctx(registry, cfg)
    in_the_road(ctx)
    location = data_of(build(ctx))["location"]
    assert location == {"id": "road_x", "name": "Дорога: Вейл — Старая башня"}


def test_state_known_locations_skip_a_visited_temporary_place(registry, cfg):
    from ai_dm.state.world import Location

    ctx = far_tower_ctx(registry, cfg)
    in_the_road(ctx)
    ctx.bundle.world.locations["road_old"] = Location(
        id="road_old", name="Дорога: Старая", temporary=True, origin="engine", visited=True
    )
    ctx.bundle.world.locations["goblin_den"].visited = True
    known = data_of(build(ctx)).get("known_locations") or []
    assert [x["id"] for x in known] == ["goblin_den"]


def test_state_journey_in_the_road_edge_uses_the_hero_transport(registry, cfg):
    from ai_dm.state.hero import Transport

    ctx = far_tower_ctx(registry, cfg)
    link = next(c for c in ctx.bundle.world.locations["vale"].connections if c.to == "tower")
    link.kind, link.needs_transport = "water", True
    ctx.hero.transport = Transport(kind="water", name="ялик")
    in_the_road(ctx)
    assert [e["id"] for e in data_of(build(ctx))["journey"]["edge"]] == ["vale", "tower"]


def enemy_ids(registry):
    # монстры без блоков призывов (К9.6б): их рассказчик не видит
    return [i for i in registry.ids("monster") if registry.get("monster", i).summon is None]
