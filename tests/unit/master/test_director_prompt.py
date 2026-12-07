# Р3.4 (docs/plan-r3.md, п. 4): DirectorPromptBuilder -- запрос роли director. Критерии 1-4 и 7:
# сборка запроса, вход серии (episode_data), поводы поворота, кандидаты/главный НПС, правила.
import json
from importlib import resources

import pytest
from master_kit import app_cfg as make_app_cfg
from master_kit import make_bundle, make_ctx

from ai_dm.core.clock import GameClock
from ai_dm.protocol.schema import tool_set
from ai_dm.state.memory import ChapterSummary, ChronicleEntry, SceneSummary, add_entry
from ai_dm.state.relations import NpcAim
from ai_dm.state.season import EpisodeBrief, Gun, Season
from ai_dm.state.session import ChapterState
from ai_dm.state.world import NPC

SONNET = "claude-sonnet-5-5"


@pytest.fixture
def app_cfg():
    return make_app_cfg()


def builder_of(app_cfg, **kwargs):
    from ai_dm.master.director import DirectorPromptBuilder

    return DirectorPromptBuilder(app_cfg, **kwargs)


def closed_bundle(registry, number=1, started_at_s=0):
    bundle = make_bundle(registry)
    bundle.session.current_chapter = ChapterState(
        id=f"chapter_{number}", number=number, title="Дорога", started_at_s=started_at_s,
        scene_count=2, closed_reason="end_chapter",
    )
    return bundle


def add_npc(bundle, npc_id, **fields):
    data = {"id": npc_id, "name": npc_id, "named": True, "means": ["m"]}
    data.update(fields)
    bundle.world.npcs[npc_id] = NPC(**data)


def data_of(registry, cfg, app_cfg, bundle):
    from ai_dm.master.director import DirectorPromptBuilder

    ctx = make_ctx(registry, cfg, bundle=bundle, mode="direct_episode")
    return DirectorPromptBuilder(app_cfg).episode_data(ctx)


def season_of(**fields):
    base = {"number": 1, "lead_npc_id": "aldric", "desire": "вернуть имя"}
    base.update(fields)
    return Season(**base)


def open_season(bundle, **fields):
    bundle.world.season = season_of(**fields)
    bundle.world.season_seq = 1


# критерий 1: запрос

def test_constants():
    from ai_dm.master.director import CANDIDATES_MAX, EVENTS_MAX

    assert (EVENTS_MAX, CANDIDATES_MAX) == (20, 12)


def test_builder_role_is_director(app_cfg):
    assert builder_of(app_cfg).role == "director"


def test_builder_default_model_is_narrator_model(app_cfg):
    builder = builder_of(app_cfg)
    assert builder.model == app_cfg.roles.narrator.model
    assert builder.role_cfg == app_cfg.roles.narrator


def test_builder_explicit_model_is_used(app_cfg):
    assert builder_of(app_cfg, model=SONNET).model == SONNET


def test_request_role_and_model(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    assert (request.role, request.model) == ("director", app_cfg.roles.narrator.model)


def test_request_max_tokens_and_effort_from_narrator(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    assert request.max_tokens == app_cfg.roles.narrator.max_tokens
    assert request.effort == app_cfg.roles.narrator.effort


def test_request_has_exactly_the_three_mode_tools(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    assert [t.name for t in request.tools] == [d["name"] for d in tool_set("direct_episode")]
    assert sorted(t.name for t in request.tools) == [
        "episode_brief", "episode_review", "season_plan",
    ]


def test_request_system_has_two_cached_blocks(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    assert [b.cache for b in request.system] == [True, True]


def test_builder_profile_model_takes_profile_role_cfg(app_cfg):
    profile = app_cfg.profiles["gemini"].narrator
    builder = builder_of(app_cfg, model=profile.model)
    assert builder.role_cfg == profile
    assert builder.role_cfg != app_cfg.roles.narrator


def test_builder_unknown_model_falls_back_to_default_role_cfg(app_cfg):
    builder = builder_of(app_cfg, model="no-such-model")
    assert builder.role_cfg == app_cfg.roles.narrator
    assert builder.model == "no-such-model"


def test_request_message_is_cached(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    assert request.messages[0].cache is True


def test_request_system0_is_rules_file(registry, cfg, app_cfg):
    ctx = make_ctx(registry, cfg, bundle=closed_bundle(registry), mode="direct_episode")
    builder = builder_of(app_cfg)
    request = builder.build(ctx, "", "direct_episode")
    text = (resources.files("ai_dm.master") / "prompts" / "director_rules.md").read_text(
        encoding="utf-8"
    )
    assert request.system[0].text == text == builder.rules


def test_request_system1_is_world_id_and_tone(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    ctx = make_ctx(registry, cfg, bundle=bundle, mode="direct_episode")
    request = builder_of(app_cfg).build(ctx, "", "direct_episode")
    world = json.loads(request.system[1].text)
    assert world == {
        "world_id": "w1", "tone": bundle.world.tone.model_dump(mode="json"),
    }


def test_request_message_is_episode_data_json(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    ctx = make_ctx(registry, cfg, bundle=bundle, mode="direct_episode")
    builder = builder_of(app_cfg)
    request = builder.build(ctx, "", "direct_episode")
    assert len(request.messages) == 1 and request.messages[0].role == "user"
    expected = json.dumps(builder.episode_data(ctx), sort_keys=True, ensure_ascii=False)
    assert request.messages[0].content[0].text == expected


# критерий 2: вход

def test_data_has_game_summary_and_hero_name(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.memory.game_summary = "Игра идёт."
    data = data_of(registry, cfg, app_cfg, bundle)
    assert data["game_summary"] == "Игра идёт."
    assert data["hero_name"] == bundle.heroes[0].name


def test_data_chapter_header(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, number=3)
    bundle.world.clock = GameClock(now_s=86400)
    chapter = data_of(registry, cfg, app_cfg, bundle)["chapter"]
    assert (chapter["number"], chapter["title"], chapter["closed_reason"]) == (
        3, "Дорога", "end_chapter",
    )
    assert chapter["date"] == bundle.world.clock.to_date()


def test_data_chapter_summary_of_same_number(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, number=2)
    bundle.memory.chapters = [
        ChapterSummary(id="c1", number=1, summary="Первая."),
        ChapterSummary(id="c2", number=2, summary="Вторая."),
    ]
    assert data_of(registry, cfg, app_cfg, bundle)["chapter"]["summary"] == "Вторая."


def test_data_chapter_summary_empty_without_match(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, number=2)
    bundle.memory.chapters = [ChapterSummary(id="c1", number=1, summary="Первая.")]
    assert data_of(registry, cfg, app_cfg, bundle)["chapter"]["summary"] == ""


def test_data_chapter_scenes_only_of_this_chapter(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, number=1)
    bundle.memory.scenes = [
        SceneSummary(id="s1", chapter_id="chapter_1", title="А", summary="Раз."),
        SceneSummary(id="s2", chapter_id="chapter_0", title="Б", summary="Чужая."),
        SceneSummary(id="s3", chapter_id="chapter_1", title="В", summary="Три."),
    ]
    scenes = data_of(registry, cfg, app_cfg, bundle)["chapter"]["scenes"]
    assert scenes == [{"title": "А", "summary": "Раз."}, {"title": "В", "summary": "Три."}]


def test_data_season_is_null_without_season(registry, cfg, app_cfg):
    assert data_of(registry, cfg, app_cfg, closed_bundle(registry))["season"] is None


def test_data_season_is_full_dump(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle, episodes=2, guns=[Gun(id="g1", text="нож")])
    data = data_of(registry, cfg, app_cfg, bundle)
    assert data["season"] == bundle.world.season.model_dump(mode="json")


def test_data_brief_is_null_without_brief(registry, cfg, app_cfg):
    assert data_of(registry, cfg, app_cfg, closed_bundle(registry))["brief"] is None


def test_data_brief_is_dump_of_chapter_brief(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    brief = EpisodeBrief(kind="story", goal="найти", done_when="нашли", b_thread="Б")
    bundle.session.current_chapter.brief = brief
    assert data_of(registry, cfg, app_cfg, bundle)["brief"] == brief.model_dump(mode="json")


def test_data_respite_due_false_without_season(registry, cfg, app_cfg):
    assert data_of(registry, cfg, app_cfg, closed_bundle(registry))["respite_due"] is False


def test_data_respite_due_true_when_next_episode_is_multiple(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle, episodes=cfg.season.respite_every - 1)
    assert data_of(registry, cfg, app_cfg, bundle)["respite_due"] is True


def test_data_respite_due_false_otherwise(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle, episodes=0)
    assert data_of(registry, cfg, app_cfg, bundle)["respite_due"] is False


def test_data_season_cfg_from_rules(registry, cfg, app_cfg):
    data = data_of(registry, cfg, app_cfg, closed_bundle(registry))
    assert data["season_cfg"] == {
        "episodes_min": cfg.season.episodes_min, "episodes_max": cfg.season.episodes_max,
        "guns_max": cfg.season.guns_max,
    }


# критерий 3: поводы поворота

def events_of(registry, cfg, app_cfg, bundle):
    return data_of(registry, cfg, app_cfg, bundle)["events"]


def test_events_empty_without_entries(registry, cfg, app_cfg):
    assert events_of(registry, cfg, app_cfg, closed_bundle(registry)) == []


def test_events_only_from_chapter_start(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, started_at_s=1000)
    add_entry(bundle, "event", "раньше", at_s=999)
    add_entry(bundle, "event", "на старте", at_s=1000)
    add_entry(bundle, "death", "позже", at_s=1500)
    assert events_of(registry, cfg, app_cfg, bundle) == [
        {"kind": "event", "text": "на старте"}, {"kind": "death", "text": "позже"},
    ]


def test_events_keep_only_kind_and_text(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    add_entry(bundle, "event", "x", refs=["aldric"], at_s=5)
    assert events_of(registry, cfg, app_cfg, bundle) == [{"kind": "event", "text": "x"}]


def test_events_capped_to_last_twenty(registry, cfg, app_cfg):
    from ai_dm.master.director import EVENTS_MAX

    bundle = closed_bundle(registry)
    for i in range(EVENTS_MAX + 5):
        bundle.chronicle.entries.append(ChronicleEntry(at_s=i, kind="event", text=f"e{i}"))
    events = events_of(registry, cfg, app_cfg, bundle)
    assert len(events) == EVENTS_MAX
    assert events[0]["text"] == "e5" and events[-1]["text"] == f"e{EVENTS_MAX + 4}"


# критерий 4: кандидаты и главный НПС

def candidates_of(registry, cfg, app_cfg, bundle):
    return data_of(registry, cfg, app_cfg, bundle)["candidates"]


def test_candidates_when_no_season_and_no_lead_key(registry, cfg, app_cfg):
    data = data_of(registry, cfg, app_cfg, closed_bundle(registry))
    assert "candidates" in data and "lead" not in data


def test_candidates_when_season_resolved(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle, outcome="achieved")
    data = data_of(registry, cfg, app_cfg, bundle)
    assert "candidates" in data and "lead" not in data


def test_lead_instead_of_candidates_when_season_open(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle)
    data = data_of(registry, cfg, app_cfg, bundle)
    assert "candidates" not in data
    assert data["lead"]["id"] == "aldric"


def test_lead_is_none_when_npc_missing(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    open_season(bundle, lead_npc_id="ghost")
    assert data_of(registry, cfg, app_cfg, bundle)["lead"] is None


def test_candidate_fields(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    add_npc(
        bundle, "mara", name="Мара", attitude=30, motive="месть", dream="трон",
        known_to_player=["s1"], aims=[NpcAim(text="достать ключ", since_s=0)],
    )
    assert candidates_of(registry, cfg, app_cfg, bundle) == [{
        "id": "mara", "name": "Мара", "attitude": 30, "known": True,
        "dream": "трон", "motive": "месть", "aims": ["достать ключ"],
    }]


def test_candidate_empty_fields_are_omitted(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    add_npc(bundle, "mara", name="Мара")
    assert candidates_of(registry, cfg, app_cfg, bundle) == [{
        "id": "mara", "name": "Мара", "attitude": 0, "known": False,
    }]


def test_candidate_aims_only_active(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    add_npc(bundle, "mara", name="Мара", aims=[
        NpcAim(text="сделано", since_s=0, status="done"),
        NpcAim(text="ведётся", since_s=0),
        NpcAim(text="брошено", since_s=0, status="dropped"),
    ])
    assert candidates_of(registry, cfg, app_cfg, bundle)[0]["aims"] == ["ведётся"]


def test_candidates_exclude_unnamed_and_not_alive(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    add_npc(bundle, "a_named")
    add_npc(bundle, "b_unnamed", named=False)
    add_npc(bundle, "c_dead", status="dead")
    add_npc(bundle, "d_gone", status="gone")
    add_npc(bundle, "e_changed", status="changed")
    ids = [c["id"] for c in candidates_of(registry, cfg, app_cfg, bundle)]
    assert ids == ["a_named"]


def test_candidates_known_first_then_by_id(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    add_npc(bundle, "a")
    add_npc(bundle, "c", known_to_player=["s"])
    add_npc(bundle, "b")
    add_npc(bundle, "d", known_to_player=["s"])
    ids = [c["id"] for c in candidates_of(registry, cfg, app_cfg, bundle)]
    assert ids == ["c", "d", "a", "b"]


def test_candidates_capped_to_twelve_keeping_known(registry, cfg, app_cfg):
    from ai_dm.master.director import CANDIDATES_MAX

    bundle = closed_bundle(registry)
    bundle.world.npcs.clear()
    for i in range(CANDIDATES_MAX + 3):
        add_npc(bundle, f"n{i:02d}")
    add_npc(bundle, "zz", known_to_player=["s"])
    ids = [c["id"] for c in candidates_of(registry, cfg, app_cfg, bundle)]
    assert len(ids) == CANDIDATES_MAX
    assert ids[0] == "zz" and ids[1] == "n00"


def test_lead_has_candidate_shape(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    add_npc(bundle, "mara", name="Мара", dream="трон", known_to_player=["s"])
    open_season(bundle, lead_npc_id="mara")
    lead = data_of(registry, cfg, app_cfg, bundle)["lead"]
    assert lead == {"id": "mara", "name": "Мара", "attitude": 0, "known": True, "dream": "трон"}


# критерий 7: правила

@pytest.fixture
def rules_text(app_cfg):
    return builder_of(app_cfg).rules.lower()


@pytest.mark.parametrize("word", ["ввод", "развитие", "поворот", "развязка"])
def test_rules_mention_episode_shape(rules_text, word):
    assert word in rules_text


@pytest.mark.parametrize("word", ["контраст", "открытие"])
def test_rules_mention_turn_is_contrast_or_discovery(rules_text, word):
    assert word in rules_text


def test_rules_mention_threads_a_and_b(rules_text):
    import re

    assert re.search(r"нит\S* [aа]\b", rules_text)
    assert re.search(r"\b[bб]\b", rules_text)


def test_rules_mention_respite(rules_text):
    assert "передышк" in rules_text and "respite_due" in rules_text


def test_rules_mention_season_length(rules_text):
    # границы либо числами 6-10, либо именами полей входа season_cfg
    assert ("6" in rules_text and "10" in rules_text) or (
        "episodes_min" in rules_text and "episodes_max" in rules_text
    )


def test_rules_finale_is_desire_resolution(rules_text):
    assert "желани" in rules_text
    for word in ("достиг", "отказ", "изменил"):
        assert word in rules_text


def test_rules_obstacle_has_own_interest(rules_text):
    assert "помех" in rules_text and "интерес" in rules_text


def test_rules_brief_is_guideline_hero_is_free(rules_text):
    assert "ориентир" in rules_text and "свобод" in rules_text


def test_rules_prefer_lead_known_to_hero(rules_text):
    assert "знаком" in rules_text


def test_rules_request_order_review_plan_brief(rules_text):
    review = rules_text.index("episode_review")
    plan = rules_text.index("season_plan")
    brief = rules_text.index("episode_brief")
    assert review < plan < brief
