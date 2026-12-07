# Р3.4 (docs/plan-r3.md, п. 4): DirectorSession -- один вызов режиссёра на серию (run_episode) и
# мягкий сбой (try_episode). Критерии 5, 6, 8. Адаптер -- ScriptedAdapter, живых вызовов нет.
from datetime import UTC, datetime

import pytest
from master_kit import app_cfg as make_app_cfg
from master_kit import make_bundle, scripted

from ai_dm.master.session import TurnFailed
from ai_dm.state.season import Gun, Season
from ai_dm.state.session import ChapterState

REFUSAL = [{"stop": "refusal"}]


@pytest.fixture
def app_cfg():
    return make_app_cfg()


def director(adapter, app_cfg, **kwargs):
    from ai_dm.master.director import DirectorSession

    return DirectorSession(adapter, app_cfg, sleeper=lambda s: None, **kwargs)


def closed_bundle(registry, season=None):
    bundle = make_bundle(registry)
    bundle.session.current_chapter = ChapterState(
        id="chapter_1", number=1, title="Дорога", scene_count=1, closed_reason="end_chapter"
    )
    if season is not None:
        bundle.world.season = season
        bundle.world.season_seq = season.number
    return bundle


def open_season(cfg, **fields):
    base = {
        "number": 1, "lead_npc_id": "aldric", "desire": "вернуть имя",
        "guns": [Gun(id="g1", text="нож")],
    }
    base.update(fields)
    return Season(**base)


def plan_call():
    return {"id": "sp-1", "name": "season_plan", "input": {
        "type": "season_plan", "lead_npc_id": "aldric", "desire": "вернуть имя",
        "obstacles": ["брат"], "endings": ["достиг", "отказался"],
        "guns": [{"id": "g1", "text": "нож"}],
    }}


def review_call(outcome="none"):
    return {"id": "er-1", "name": "episode_review", "input": {
        "type": "episode_review", "progress_delta": 1, "fired_gun_ids": [],
        "dropped_gun_ids": [], "outcome": outcome,
    }}


def brief_call(goal="найти след"):
    return {"id": "eb-1", "name": "episode_brief", "input": {
        "type": "episode_brief", "kind": "story", "hook": "х", "goal": goal,
        "done_when": "след найден", "tone": "т", "npc_ids": ["grakh"],
        "a_thread": "А", "b_thread": "Б", "gun_ids": [],
    }}


def steps(*calls):
    # вызовы режима и финальный текст после результатов инструментов
    return [{"tool_calls": list(calls)}, {"text": "Готово."}]


# критерий 8 / 5: run_episode на ScriptedAdapter

def test_run_episode_without_season_opens_season_and_writes_brief(registry, cfg, app_cfg):
    session = director(scripted(steps(plan_call(), brief_call())), app_cfg)
    ctx = session.run_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert ctx.mode == "direct_episode"
    assert ctx.season_after.number == 1 and ctx.season_after.lead_npc_id == "aldric"
    assert ctx.season_plan is not None
    assert ctx.episode_brief.goal == "найти след"
    assert ctx.episode_review is None


def test_run_episode_with_season_gives_review_and_brief(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, open_season(cfg))
    session = director(scripted(steps(review_call(), brief_call())), app_cfg)
    ctx = session.run_episode(bundle, registry, cfg, "bnd-1")
    assert ctx.episode_review.progress_delta == 1
    assert ctx.season_plan is None
    assert ctx.season_after.episodes == 1 and ctx.season_after.number == 1
    assert ctx.episode_brief.goal == "найти след"


def test_run_episode_review_with_outcome_plan_and_brief_gives_new_season(registry, cfg, app_cfg):
    season = open_season(cfg, episodes=cfg.season.episodes_min)
    bundle = closed_bundle(registry, season)
    calls = steps(review_call("achieved"), plan_call(), brief_call())
    ctx = director(scripted(calls), app_cfg).run_episode(bundle, registry, cfg, "bnd-1")
    assert ctx.episode_review.outcome == "achieved"
    assert ctx.season_after.number == 2
    assert ctx.season_after.outcome is None
    assert ctx.episode_brief is not None


def test_run_episode_does_not_change_bundle(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, open_season(cfg))
    before = bundle.model_dump_json()
    director(scripted(steps(review_call(), brief_call())), app_cfg).run_episode(
        bundle, registry, cfg, "bnd-1"
    )
    assert bundle.model_dump_json() == before


def test_run_episode_returns_context_over_given_bundle(registry, cfg, app_cfg):
    bundle = closed_bundle(registry)
    ctx = director(scripted(steps(plan_call(), brief_call())), app_cfg).run_episode(
        bundle, registry, cfg, "bnd-1"
    )
    assert ctx.bundle is bundle


def test_run_episode_request_is_director_role_in_direct_mode(registry, cfg, app_cfg):
    adapter = scripted(steps(plan_call(), brief_call()))
    director(adapter, app_cfg).run_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    request = adapter.requests[0]
    assert request.role == "director"
    assert sorted(t.name for t in request.tools) == [
        "episode_brief", "episode_review", "season_plan",
    ]


def test_run_episode_model_argument_goes_to_request(registry, cfg, app_cfg):
    adapter = scripted(steps(plan_call(), brief_call()))
    session = director(adapter, app_cfg, model="claude-sonnet-5-5")
    session.run_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert adapter.requests[0].model == "claude-sonnet-5-5"


def test_run_episode_refusal_raises_turn_failed(registry, cfg, app_cfg):
    session = director(scripted(REFUSAL), app_cfg)
    with pytest.raises(TurnFailed) as info:
        session.run_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert info.value.reason == "refusal"


# настройки сессии доходят до MasterSession (фейковые journal / ledger / sleeper)

NOW = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)


class FakeJournal:
    def __init__(self):
        self.calls = []
        self.starts = []

    def note_start(self, *fields):
        self.starts.append(fields)

    def record_call(self, **kwargs):
        self.calls.append(kwargs)


class FakeLedger:
    def __init__(self):
        self.rows = []

    def add(self, **kwargs):
        self.rows.append(kwargs)


def run_with(registry, cfg, app_cfg, run_id="bnd-1", script=None, **options):
    from ai_dm.master.director import DirectorSession

    adapter = scripted(script or steps(plan_call(), brief_call()))
    session = DirectorSession(adapter, app_cfg, **options)
    ctx = session.run_episode(closed_bundle(registry), registry, cfg, run_id)
    return ctx


def test_run_episode_journal_gets_each_call_with_run_id(registry, cfg, app_cfg):
    journal = FakeJournal()
    run_with(registry, cfg, app_cfg, journal=journal, sleeper=lambda s: None)
    assert [c["call_id"] for c in journal.calls] == ["bnd-1-1", "bnd-1-2"]
    assert {c["run_id"] for c in journal.calls} == {"bnd-1"}
    assert {s[1] for s in journal.starts} == {"bnd-1"}


def test_run_episode_journal_role_is_director(registry, cfg, app_cfg):
    journal = FakeJournal()
    run_with(registry, cfg, app_cfg, journal=journal, sleeper=lambda s: None)
    assert {c["role"] for c in journal.calls} == {"director"}
    assert {s[3] for s in journal.starts} == {"director"}


def test_run_episode_now_goes_to_journal(registry, cfg, app_cfg):
    journal = FakeJournal()
    run_with(registry, cfg, app_cfg, journal=journal, now=lambda: NOW, sleeper=lambda s: None)
    assert {c["ts"] for c in journal.calls} == {NOW.isoformat()}
    assert {s[0] for s in journal.starts} == {NOW.isoformat()}


def test_run_episode_ledger_gets_rows_of_director(registry, cfg, app_cfg):
    ledger = FakeLedger()
    run_with(registry, cfg, app_cfg, ledger=ledger, sleeper=lambda s: None)
    assert [r["call_id"] for r in ledger.rows] == ["bnd-1-1", "bnd-1-2"]
    assert {r["role"] for r in ledger.rows} == {"director"}


def test_run_episode_call_numbers_shared_dict_is_filled(registry, cfg, app_cfg):
    numbers = {}
    run_with(registry, cfg, app_cfg, call_numbers=numbers, sleeper=lambda s: None)
    assert numbers == {"bnd-1": 2}


def test_run_episode_call_numbers_continue_from_given(registry, cfg, app_cfg):
    journal = FakeJournal()
    run_with(
        registry, cfg, app_cfg, journal=journal, call_numbers={"bnd-1": 5},
        sleeper=lambda s: None,
    )
    assert [c["call_id"] for c in journal.calls] == ["bnd-1-6", "bnd-1-7"]


def test_run_episode_sleeper_gets_retry_pause(registry, cfg, app_cfg):
    sleeps = []
    script = [{"error": "transient", "message": "сеть"}] + steps(plan_call(), brief_call())
    run_with(registry, cfg, app_cfg, script=script, sleeper=sleeps.append)
    assert len(sleeps) == 1


def test_run_episode_policy_sets_retry_pauses(registry, cfg, app_cfg):
    sleeps = []
    policy = app_cfg.retry.model_copy(update={"delays": [77, 77]})
    script = [{"error": "transient", "message": "сеть"}] + steps(plan_call(), brief_call())
    run_with(registry, cfg, app_cfg, script=script, sleeper=sleeps.append, policy=policy)
    assert sleeps == [77]


def test_run_episode_policy_without_retries_gives_up_at_once(registry, cfg, app_cfg):
    from ai_dm.master.director import DirectorSession

    policy = app_cfg.retry.model_copy(update={"delays": []})
    script = [{"error": "transient", "message": "сеть"}] + steps(plan_call(), brief_call())
    session = DirectorSession(scripted(script), app_cfg, sleeper=lambda s: None, policy=policy)
    with pytest.raises(TurnFailed) as info:
        session.run_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert info.value.reason == "network"


def test_run_episode_context_keeps_registry(registry, cfg, app_cfg):
    ctx = run_with(registry, cfg, app_cfg, sleeper=lambda s: None)
    assert ctx.registry is registry


def test_try_episode_run_id_goes_to_calls(registry, cfg, app_cfg):
    from ai_dm.master.director import DirectorSession

    journal = FakeJournal()
    session = DirectorSession(
        scripted(steps(plan_call(), brief_call())), app_cfg, journal=journal,
        sleeper=lambda s: None,
    )
    session.try_episode(closed_bundle(registry), registry, cfg, "bnd-7")
    assert [c["call_id"] for c in journal.calls] == ["bnd-7-1", "bnd-7-2"]


def test_try_episode_context_keeps_registry(registry, cfg, app_cfg):
    from ai_dm.master.director import DirectorSession

    session = DirectorSession(
        scripted(steps(plan_call(), brief_call())), app_cfg, sleeper=lambda s: None
    )
    ctx, _ = session.try_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert ctx.registry is registry


# настройки DirectorSession: умолчания и неизвестная настройка

def test_session_unknown_option_is_type_error(app_cfg):
    from ai_dm.master.director import DirectorSession

    with pytest.raises(TypeError) as info:
        DirectorSession(None, app_cfg, fallback=1, bogus=2)
    assert "['bogus', 'fallback']" in str(info.value)


def test_session_known_options_are_stored(app_cfg):
    from ai_dm.master.director import DirectorSession

    journal, ledger, numbers = FakeJournal(), FakeLedger(), {}
    session = DirectorSession(
        None, app_cfg, journal=journal, ledger=ledger, call_numbers=numbers, model="m",
        policy="p",
    )
    assert (session.journal, session.ledger, session.call_numbers) == (journal, ledger, numbers)
    assert (session.model, session.policy) == ("m", "p")


def test_session_defaults(app_cfg):
    import time

    from ai_dm.master.director import DirectorSession

    session = DirectorSession(None, app_cfg)
    assert session.sleeper is time.sleep
    assert session.journal is None and session.ledger is None
    assert session.model is None and session.call_numbers is None and session.policy is None


def test_session_default_now_is_utc_time(app_cfg):
    from ai_dm.master.director import DirectorSession

    moment = DirectorSession(None, app_cfg).now()
    assert isinstance(moment, datetime) and moment.tzinfo == UTC


def test_session_given_now_is_kept(app_cfg):
    from ai_dm.master.director import DirectorSession

    assert DirectorSession(None, app_cfg, now=lambda: NOW).now() == NOW


# критерий 6: try_episode

def test_try_episode_success_gives_ctx_and_no_fall(registry, cfg, app_cfg):
    session = director(scripted(steps(plan_call(), brief_call())), app_cfg)
    ctx, fell = session.try_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert fell is False
    assert ctx.episode_brief.goal == "найти след"


def test_try_episode_refusal_is_soft(registry, cfg, app_cfg):
    session = director(scripted(REFUSAL), app_cfg)
    assert session.try_episode(closed_bundle(registry), registry, cfg, "bnd-1") == (None, True)


def test_try_episode_network_is_soft(registry, cfg, app_cfg):
    network = [{"error": "transient", "message": "сеть"}] * 4
    session = director(scripted(network), app_cfg)
    assert session.try_episode(closed_bundle(registry), registry, cfg, "bnd-1") == (None, True)


def test_try_episode_without_brief_is_soft(registry, cfg, app_cfg):
    bundle = closed_bundle(registry, open_season(cfg))
    session = director(scripted(steps(review_call())), app_cfg)
    assert session.try_episode(bundle, registry, cfg, "bnd-1") == (None, True)


def test_try_episode_fatal_is_raised(registry, cfg, app_cfg):
    session = director(scripted([{"error": "fatal", "message": "x"}]), app_cfg)
    with pytest.raises(TurnFailed) as info:
        session.try_episode(closed_bundle(registry), registry, cfg, "bnd-1")
    assert info.value.reason == "fatal"
