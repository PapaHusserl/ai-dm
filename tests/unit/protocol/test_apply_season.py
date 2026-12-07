# Р3.3 (docs/plan-r3.md, п. 3): запросы режиссёра (режим direct_episode) -- season_plan,
# episode_review, episode_brief. Результат -- в ctx.season_plan / episode_review / season_after /
# episode_brief; сейв (bundle) не меняется. Причины отказа -- Invalid с кодами bad_plan,
# bad_review, bad_brief, order.
import pytest
from protocol_kit import dump, make_ctx

from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.requests import DIRECTOR_MODE, parse_request
from ai_dm.protocol.schema import MODE_TOOLS, tool_set
from ai_dm.state.season import Gun, Season


def req(type_name, **fields):
    return parse_request({"type": type_name, **fields}, mode=DIRECTOR_MODE)


def plan_fields(**fields):
    base = {
        "lead_npc_id": "aldric", "desire": " вернуть имя ", "obstacles": ["брат"],
        "endings": ["достиг", "отказался"], "guns": [{"id": "g1", "text": "нож"}],
    }
    return {**base, **fields}


def review_fields(**fields):
    base = {
        "progress_delta": 1, "fired_gun_ids": [], "dropped_gun_ids": [], "outcome": "none",
    }
    return {**base, **fields}


def brief_fields(**fields):
    base = {
        "kind": "story", "hook": "х", "goal": "цель", "done_when": "конец", "tone": "т",
        "npc_ids": ["grakh"], "a_thread": "А", "b_thread": "Б", "gun_ids": [],
    }
    return {**base, **fields}


def director_ctx(registry, cfg, episodes=0, **season_fields):
    # сезон 1 открыт, главный -- aldric, ружья g1 и g2 заряжены; episodes=None -- сезона нет
    ctx = make_ctx(registry, cfg, mode=DIRECTOR_MODE)
    if episodes is not None:
        ctx.bundle.world.season = Season(
            number=1, lead_npc_id="aldric", desire="d", episodes=episodes,
            guns=[Gun(id="g1", text="нож"), Gun(id="g2", text="письмо")], **season_fields,
        )
        ctx.bundle.world.season_seq = 1
    return ctx


# режим и схема

def test_mode_has_exactly_three_tools():
    assert MODE_TOOLS[DIRECTOR_MODE] == ("episode_review", "season_plan", "episode_brief")


def test_director_mode_name():
    assert DIRECTOR_MODE == "direct_episode"


def test_tool_set_returns_three_named_tools():
    names = sorted(tool["name"] for tool in tool_set(DIRECTOR_MODE))
    assert names == ["episode_brief", "episode_review", "season_plan"]


def test_tools_have_no_other_mode_names():
    assert "end_scene" not in [t["name"] for t in tool_set(DIRECTOR_MODE)]


def test_review_outcome_none_is_cut_to_none():
    assert req("episode_review", **review_fields()).outcome is None


def test_review_outcome_value_is_kept():
    assert req("episode_review", **review_fields(outcome="achieved")).outcome == "achieved"


def test_parse_request_in_director_mode_rejects_foreign_type():
    with pytest.raises(ValueError):
        parse_request({"type": "end_scene", "summary": ""}, mode=DIRECTOR_MODE)


def test_parse_request_season_plan_has_gun_specs():
    request = req("season_plan", **plan_fields())
    assert [(g.id, g.text) for g in request.guns] == [("g1", "нож")]


def test_parse_request_rejects_extra_field():
    with pytest.raises(ValueError):
        req("episode_brief", **brief_fields(bogus=1))


def test_foreign_request_in_director_mode_is_not_available(registry, cfg):
    from ai_dm.protocol.requests import parse_request as parse_explore

    ctx = director_ctx(registry, cfg)
    result = apply(ctx, parse_explore({"type": "end_scene", "summary": ""}))
    assert isinstance(result, Invalid)
    assert result.code == "not_available_in_mode"


# season_plan

def test_season_plan_without_season_opens_new_one(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    ctx.bundle.world.season_seq = 4
    ctx.bundle.world.clock.now_s = 900
    request = req("season_plan", **plan_fields())
    decision = apply(ctx, request)
    assert isinstance(decision, Decision) and decision.status == "accepted"
    season = ctx.season_after
    assert (season.number, season.started_at_s, season.progress, season.episodes) == (5, 900, 0, 0)
    assert (season.lead_npc_id, season.desire) == ("aldric", "вернуть имя")
    assert ctx.season_plan is request


def test_season_plan_does_not_change_bundle(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    before = dump(ctx)
    apply(ctx, req("season_plan", **plan_fields()))
    assert dump(ctx) == before


def test_season_plan_log_mentions_number(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    decision = apply(ctx, req("season_plan", **plan_fields()))
    assert decision.log == ["Сезон 1 открыт"]


def test_season_plan_refused_while_season_open(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("season_plan", **plan_fields()))
    assert isinstance(result, Invalid) and result.code == "bad_plan"
    assert "не разрешён" in result.message
    assert ctx.season_plan is None and ctx.season_after is None


def test_season_plan_allowed_after_resolved_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=6, outcome="achieved")
    assert apply(ctx, req("season_plan", **plan_fields())).status == "accepted"
    assert ctx.season_after.number == 2


def test_season_plan_unknown_lead(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("season_plan", **plan_fields(lead_npc_id="nobody")))
    assert isinstance(result, Invalid) and result.code == "bad_plan"


def test_season_plan_dead_lead(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    ctx.bundle.world.npcs["aldric"].status = "dead"
    result = apply(ctx, req("season_plan", **plan_fields()))
    assert isinstance(result, Invalid) and "не жив" in result.message


def test_season_plan_blank_desire(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("season_plan", **plan_fields(desire=" ")))
    assert isinstance(result, Invalid) and "желание" in result.message


@pytest.mark.parametrize("count", [1, 5])
def test_season_plan_endings_out_of_range(registry, cfg, count):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("season_plan", **plan_fields(endings=["e"] * count)))
    assert isinstance(result, Invalid) and "финалов" in result.message


@pytest.mark.parametrize("count", [2, 4])
def test_season_plan_endings_at_bounds(registry, cfg, count):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("season_plan", **plan_fields(endings=["e"] * count)))
    assert result.status == "accepted"


def test_season_plan_guns_at_max_is_accepted(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    guns = [{"id": f"g{i}", "text": "t"} for i in range(cfg.season.guns_max)]
    assert apply(ctx, req("season_plan", **plan_fields(guns=guns))).status == "accepted"


def test_season_plan_guns_over_max(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    guns = [{"id": f"g{i}", "text": "t"} for i in range(cfg.season.guns_max + 1)]
    result = apply(ctx, req("season_plan", **plan_fields(guns=guns)))
    assert isinstance(result, Invalid) and "ружей" in result.message


def test_season_plan_duplicate_gun_id(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    guns = [{"id": "g1", "text": "a"}, {"id": "g1", "text": "b"}]
    result = apply(ctx, req("season_plan", **plan_fields(guns=guns)))
    assert isinstance(result, Invalid) and "повторяются" in result.message


# episode_review

def test_episode_review_applies_to_copy_of_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=2, progress=3)
    before = dump(ctx)
    request = req(
        "episode_review", **review_fields(progress_delta=2, fired_gun_ids=["g1"])
    )
    decision = apply(ctx, request)
    assert decision.status == "accepted"
    assert (ctx.season_after.episodes, ctx.season_after.progress) == (3, 5)
    assert ctx.season_after.guns[0].state == "fired"
    assert ctx.episode_review is request
    assert dump(ctx) == before
    assert ctx.bundle.world.season.episodes == 2


def test_episode_review_log_mentions_episode_number(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=2)
    decision = apply(ctx, req("episode_review", **review_fields()))
    assert decision.log == ["Разбор серии 3 принят"]


def test_episode_review_outcome_resolves_season_after(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_min - 1)
    apply(ctx, req("episode_review", **review_fields(outcome="achieved")))
    assert ctx.season_after.outcome == "achieved"
    assert ctx.bundle.world.season.outcome is None


def test_episode_review_without_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("episode_review", **review_fields()))
    assert isinstance(result, Invalid) and result.code == "bad_review"
    assert ctx.episode_review is None and ctx.season_after is None


@pytest.mark.parametrize("delta", [0, 2])
def test_episode_review_delta_at_bounds(registry, cfg, delta):
    ctx = director_ctx(registry, cfg)
    assert apply(ctx, req("episode_review", **review_fields(progress_delta=delta))).status == (
        "accepted"
    )


@pytest.mark.parametrize("delta", [-1, 3])
def test_episode_review_delta_out_of_range(registry, cfg, delta):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_review", **review_fields(progress_delta=delta)))
    assert isinstance(result, Invalid) and result.code == "bad_review"


def test_episode_review_unknown_gun(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_review", **review_fields(dropped_gun_ids=["zzz"])))
    assert isinstance(result, Invalid) and "zzz" in result.message


def test_episode_review_outcome_too_early(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_min - 2)
    result = apply(ctx, req("episode_review", **review_fields(outcome="achieved")))
    assert isinstance(result, Invalid) and "рано" in result.message


def test_episode_review_early_outcome_when_lead_dead(registry, cfg):
    ctx = director_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].status = "dead"
    result = apply(ctx, req("episode_review", **review_fields(outcome="abandoned")))
    assert result.status == "accepted"


def test_episode_review_last_episode_without_outcome(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_max - 1)
    result = apply(ctx, req("episode_review", **review_fields()))
    assert isinstance(result, Invalid) and "outcome" in result.message


def test_episode_review_before_last_episode_without_outcome(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_max - 2)
    assert apply(ctx, req("episode_review", **review_fields())).status == "accepted"


def test_episode_review_after_plan_is_refused(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    apply(ctx, req("season_plan", **plan_fields()))
    result = apply(ctx, req("episode_review", **review_fields()))
    assert isinstance(result, Invalid) and result.code == "order"
    assert ctx.episode_review is None


# episode_brief

def test_episode_brief_accepted_into_context(registry, cfg):
    ctx = director_ctx(registry, cfg)
    before = dump(ctx)
    decision = apply(ctx, req("episode_brief", **brief_fields(goal=" цель ")))
    assert decision.status == "accepted"
    assert ctx.episode_brief.goal == "цель"
    assert ctx.episode_brief.kind == "story"
    assert dump(ctx) == before


def test_episode_brief_log_mentions_kind(registry, cfg):
    ctx = director_ctx(registry, cfg)
    decision = apply(ctx, req("episode_brief", **brief_fields(kind="respite", b_thread="")))
    assert decision.log == ["Бриф серии (respite) принят"]


def test_episode_brief_without_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    result = apply(ctx, req("episode_brief", **brief_fields()))
    assert isinstance(result, Invalid) and result.code == "bad_brief"
    assert ctx.episode_brief is None


def test_episode_brief_blank_goal(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(goal="")))
    assert isinstance(result, Invalid) and "цель" in result.message


def test_episode_brief_blank_done_when(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(done_when="")))
    assert isinstance(result, Invalid) and "завершения" in result.message


def test_episode_brief_story_needs_b_thread(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(b_thread="")))
    assert isinstance(result, Invalid) and "нить B" in result.message


def test_episode_brief_respite_without_b_thread(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(kind="respite", b_thread="")))
    assert result.status == "accepted"


def test_episode_brief_three_npcs_ok_four_refused(registry, cfg):
    ctx = director_ctx(registry, cfg)
    for npc_id in ("a", "b"):
        from ai_dm.state.world import NPC

        ctx.bundle.world.npcs[npc_id] = NPC(id=npc_id, name=npc_id, means=["m"])
    ok = apply(ctx, req("episode_brief", **brief_fields(npc_ids=["aldric", "grakh", "a"])))
    assert ok.status == "accepted"
    result = apply(
        ctx, req("episode_brief", **brief_fields(npc_ids=["aldric", "grakh", "a", "b"]))
    )
    assert isinstance(result, Invalid) and "НПС брифа 4" in result.message


def test_episode_brief_unknown_npc(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(npc_ids=["nobody"])))
    assert isinstance(result, Invalid) and "nobody" in result.message


def test_episode_brief_loaded_gun_accepted(registry, cfg):
    ctx = director_ctx(registry, cfg)
    assert apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g1", "g2"]))).status == (
        "accepted"
    )


def test_episode_brief_unknown_gun(registry, cfg):
    ctx = director_ctx(registry, cfg)
    result = apply(ctx, req("episode_brief", **brief_fields(gun_ids=["zzz"])))
    assert isinstance(result, Invalid) and "zzz" in result.message


def test_episode_brief_fired_gun_refused(registry, cfg):
    ctx = director_ctx(registry, cfg)
    ctx.bundle.world.season.guns[0].state = "fired"
    result = apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g1"])))
    assert isinstance(result, Invalid) and "g1" in result.message


# порядок review -> plan -> brief и повторы

def test_review_with_outcome_then_plan_opens_new_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_min - 1)
    review = apply(ctx, req("episode_review", **review_fields(outcome="achieved")))
    plan = apply(ctx, req("season_plan", **plan_fields()))
    assert review.status == "accepted" and plan.status == "accepted"
    assert ctx.season_after.number == 2
    assert ctx.season_after.outcome is None


def test_review_without_outcome_then_plan_is_refused(registry, cfg):
    ctx = director_ctx(registry, cfg)
    apply(ctx, req("episode_review", **review_fields()))
    result = apply(ctx, req("season_plan", **plan_fields()))
    assert isinstance(result, Invalid) and result.code == "bad_plan"


def test_refused_plan_keeps_season_after_from_review(registry, cfg):
    ctx = director_ctx(registry, cfg)
    apply(ctx, req("episode_review", **review_fields()))
    after = ctx.season_after
    apply(ctx, req("season_plan", **plan_fields()))
    assert ctx.season_after is after


def test_brief_checked_against_season_after_review(registry, cfg):
    ctx = director_ctx(registry, cfg)
    apply(ctx, req("episode_review", **review_fields(fired_gun_ids=["g1"])))
    result = apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g1"])))
    assert isinstance(result, Invalid) and "g1" in result.message


def test_brief_after_review_with_unfired_gun_is_accepted(registry, cfg):
    ctx = director_ctx(registry, cfg)
    apply(ctx, req("episode_review", **review_fields(fired_gun_ids=["g1"])))
    assert apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g2"]))).status == "accepted"


def test_brief_checked_against_season_after_plan(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    apply(ctx, req("season_plan", **plan_fields()))
    ok = apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g1"])))
    assert ok.status == "accepted"
    bad = apply(ctx, req("episode_brief", **brief_fields(gun_ids=["g2"])))
    assert isinstance(bad, Invalid)


def test_brief_after_resolving_review_without_plan_is_refused(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_min - 1)
    apply(ctx, req("episode_review", **review_fields(outcome="achieved")))
    result = apply(ctx, req("episode_brief", **brief_fields()))
    assert isinstance(result, Invalid) and result.code == "bad_brief"


def test_brief_after_resolving_review_and_plan_is_accepted(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=cfg.season.episodes_min - 1)
    apply(ctx, req("episode_review", **review_fields(outcome="achieved")))
    apply(ctx, req("season_plan", **plan_fields()))
    assert apply(ctx, req("episode_brief", **brief_fields())).status == "accepted"


def test_repeated_brief_overwrites(registry, cfg):
    ctx = director_ctx(registry, cfg)
    apply(ctx, req("episode_brief", **brief_fields(goal="первая")))
    apply(ctx, req("episode_brief", **brief_fields(goal="вторая")))
    assert ctx.episode_brief.goal == "вторая"


def test_repeated_plan_overwrites(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=None)
    apply(ctx, req("season_plan", **plan_fields(desire="первое")))
    apply(ctx, req("season_plan", **plan_fields(desire="второе")))
    assert ctx.season_plan.desire == "второе"
    assert ctx.season_after.desire == "второе"


def test_repeated_review_overwrites_from_original_season(registry, cfg):
    ctx = director_ctx(registry, cfg, episodes=1)
    apply(ctx, req("episode_review", **review_fields(progress_delta=2)))
    apply(ctx, req("episode_review", **review_fields(progress_delta=1)))
    assert (ctx.season_after.episodes, ctx.season_after.progress) == (2, 1)
    assert ctx.episode_review.progress_delta == 1


def test_context_fields_default_to_none(registry, cfg):
    ctx = director_ctx(registry, cfg)
    assert (ctx.episode_review, ctx.season_plan, ctx.season_after, ctx.episode_brief) == (
        None, None, None, None
    )
