# Р3.5 (docs/plan-r3.md, п. 5): режиссёр в TurnRunner и GameApp. Критерии 6-8: реальный
# DirectorSession на ScriptedAdapter, журнал роли director, проводка в run и resume_boundary.
from types import SimpleNamespace

from game_kit import make_app, make_rig, scripted
from summarizer_kit import make_summ_rig, summ_steps
from world_kit import end_turn, narrator_turns

from ai_dm.game import boundary
from ai_dm.master.director import DirectorSession

REFUSAL = [{"stop": "refusal"}]
FATAL = [{"error": "fatal", "message": "сбой сети"}]


def plan_call():
    return {"id": "sp-1", "name": "season_plan", "input": {
        "type": "season_plan", "lead_npc_id": "aldric", "desire": "вернуть имя",
        "obstacles": ["брат"], "endings": ["достиг", "отказался"],
        "guns": [{"id": "g1", "text": "нож"}],
    }}


def brief_call(goal="найти след"):
    return {"id": "eb-1", "name": "episode_brief", "input": {
        "type": "episode_brief", "kind": "story", "hook": "х", "goal": goal,
        "done_when": "след найден", "tone": "т", "npc_ids": ["grakh"],
        "a_thread": "А", "b_thread": "Б", "gun_ids": [],
    }}


def good_steps(goal="найти след"):
    return [{"tool_calls": [plan_call(), brief_call(goal)]}, {"text": "Готово."}]


def director_rig(registry, cfg, tmp_path, director_steps, turns=1, bundle=None):
    rig = make_rig(
        registry, cfg, tmp_path, scripted(narrator_turns(*[end_turn(n + 1) for n in range(turns)])),
        bundle=bundle,
    )
    rig.runner.director = True
    rig.runner.director_adapter = scripted(director_steps)
    return rig


def director_statuses(rig):
    return [r["turn_status"] for r in rig.journal.read_records() if r["role"] == "director"]


# критерий 6-7: полный путь

def test_boundary_with_director_puts_brief_on_chapter(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, good_steps("цель серии"))
    result = rig.runner.play("ход")
    assert result.boundary_failed is False
    assert rig.runner.bundle.session.current_chapter.brief.goal == "цель серии"


def test_boundary_with_director_opens_season_in_saved_world(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, good_steps())
    rig.runner.play("ход")
    season = rig.runner.bundle.world.season
    assert (season.number, season.lead_npc_id) == (1, "aldric")
    assert rig.runner.bundle.world.season_seq == 1


def test_director_records_are_committed_on_success(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, good_steps())
    rig.runner.play("ход")
    statuses = director_statuses(rig)
    assert statuses
    assert set(statuses) == {"committed"}


def test_director_records_share_boundary_run_id(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, good_steps())
    result = rig.runner.play("ход")
    run_ids = {r["run_id"] for r in rig.journal.read_records() if r["role"] == "director"}
    assert len(run_ids) == 1
    run_id = run_ids.pop()
    assert run_id.startswith("bnd-")
    assert run_id in result.run_ids


def test_soft_failure_marks_director_records_aborted(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, REFUSAL)
    rig.runner.play("ход")
    statuses = director_statuses(rig)
    assert statuses
    assert set(statuses) == {"aborted"}


def test_soft_failure_of_director_keeps_other_roles_of_boundary_run_committed(
    registry, cfg, tmp_path
):
    rig = make_summ_rig(
        registry, cfg, tmp_path, narrator_turns(end_turn()), summ_steps("Выжимка."),
    )
    rig.runner.director = True
    rig.runner.director_adapter = scripted(REFUSAL)
    rig.runner.play("ход")
    others = [
        r["turn_status"] for r in rig.journal.read_records()
        if r["run_id"].startswith("bnd-") and r["role"] == "summarizer"
    ]
    assert others
    assert set(others) == {"committed"}


def test_soft_failure_finishes_boundary_without_brief(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, REFUSAL)
    result = rig.runner.play("ход")
    bundle = rig.runner.bundle
    assert result.boundary_failed is False
    assert result.menu is None
    assert "director_skipped" in result.report_tags
    assert bundle.session.boundary_pending is False
    assert bundle.session.current_chapter.brief is None
    assert bundle.world.season is None


def test_soft_failure_of_director_does_not_abort_other_boundary_roles(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, REFUSAL)
    rig.runner.play("ход")
    others = {r["turn_status"] for r in rig.journal.read_records() if r["role"] == "narrator"}
    assert "aborted" not in others


def test_next_boundary_calls_director_again_after_soft_failure(registry, cfg, tmp_path):
    # решение 7: сбой режиссёра повторяется на следующей границе сцены
    rig = director_rig(registry, cfg, tmp_path, REFUSAL + good_steps("со второй"), turns=2)
    rig.runner.play("ход 1")
    assert rig.runner.bundle.session.current_chapter.brief is None
    rig.runner.play("ход 2")
    assert rig.runner.bundle.session.current_chapter.brief.goal == "со второй"
    assert director_statuses(rig)[0] == "aborted"
    assert director_statuses(rig)[-1] == "committed"


def test_hard_failure_fails_boundary_with_director_role(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, FATAL)
    result = rig.runner.play("ход")
    assert result.boundary_failed is True
    assert rig.runner.failed_role == "director"
    assert rig.runner.bundle.session.boundary_pending is True
    assert rig.runner.bundle.session.current_chapter.brief is None


def test_hard_failure_marks_director_records_aborted(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, FATAL)
    rig.runner.play("ход")
    assert set(director_statuses(rig)) == {"aborted"}


def test_retry_after_hard_failure_resumes_boundary_with_director(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, FATAL + good_steps("после retry"))
    rig.runner.play("ход")
    rig.runner.retry()
    bundle = rig.runner.bundle
    assert bundle.session.boundary_pending is False
    assert bundle.session.current_chapter.brief.goal == "после retry"
    assert director_statuses(rig)[0] == "aborted"
    assert director_statuses(rig)[-1] == "committed"


def test_resume_boundary_soft_skip_marks_by_role(registry, cfg, tmp_path):
    rig = director_rig(registry, cfg, tmp_path, FATAL + REFUSAL)
    rig.runner.play("ход")
    rig.runner.retry()
    assert rig.runner.bundle.session.boundary_pending is False
    assert director_statuses(rig)[-1] == "aborted"


def test_director_off_makes_no_director_calls(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted(narrator_turns(end_turn())))
    rig.runner.director_adapter = scripted(good_steps())
    result = rig.runner.play("ход")
    assert result.boundary_failed is False
    assert director_statuses(rig) == []
    assert rig.runner.bundle.session.current_chapter.brief is None
    assert rig.runner.bundle.world.season is None


# критерий 8: new_director_session и проводка

def test_director_flag_is_off_by_default(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    assert rig.runner.director is False
    assert rig.runner.director_adapter is None
    assert rig.runner.new_director_session() is None


def test_new_director_session_uses_narrator_adapter_by_default(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    rig.runner.director = True
    session = rig.runner.new_director_session()
    assert isinstance(session, DirectorSession)
    assert session.adapter is rig.runner.adapter


def test_new_director_session_prefers_director_adapter(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    rig.runner.director = True
    own = scripted([])
    rig.runner.director_adapter = own
    assert rig.runner.new_director_session().adapter is own


def test_new_director_session_takes_model_of_narrator(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]), model="claude-sonnet-5-5")
    rig.runner.director = True
    session = rig.runner.new_director_session()
    assert session.model == rig.runner.builder.model == "claude-sonnet-5-5"


def test_new_director_session_has_journal_ledger_and_call_numbers(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    rig.runner.director = True
    session = rig.runner.new_director_session()
    assert session.journal is rig.runner.journal
    assert session.ledger is rig.runner.ledger
    assert session.call_numbers is rig.runner.call_numbers


def test_new_director_session_takes_app_cfg_sleeper_and_now(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    rig.runner.director = True
    session = rig.runner.new_director_session()
    assert session.app_cfg is rig.runner.app_cfg
    assert session.sleeper is rig.runner.sleeper
    assert session.now is rig.runner.now


def test_run_gets_director_session_from_runner(registry, cfg, tmp_path, monkeypatch):
    rig = make_rig(registry, cfg, tmp_path, scripted(narrator_turns(end_turn())))
    rig.runner.director = True
    rig.runner.director_adapter = scripted(good_steps())
    seen = []
    original = boundary.run

    def spy(*args, **kwargs):
        seen.append(kwargs.get("director"))
        return original(*args, **kwargs)

    monkeypatch.setattr(boundary, "run", spy)
    rig.runner.play("ход")
    assert len(seen) == 1
    assert isinstance(seen[0], DirectorSession)


def test_run_gets_none_director_when_flag_off(registry, cfg, tmp_path, monkeypatch):
    rig = make_rig(registry, cfg, tmp_path, scripted(narrator_turns(end_turn())))
    seen = []
    original = boundary.run

    def spy(*args, **kwargs):
        seen.append(kwargs["director"])
        return original(*args, **kwargs)

    monkeypatch.setattr(boundary, "run", spy)
    rig.runner.play("ход")
    assert seen == [None]


def test_resume_boundary_gets_director_session_from_runner(registry, cfg, tmp_path, monkeypatch):
    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    rig.runner.director = True
    seen = []

    def fake_finish(*args, **kwargs):
        seen.append(args[6])
        return SimpleNamespace(
            error=None, report_tags=[], summary_run_id=None, world_run_id=None,
            director_run_id=None, lines=[], bundle=rig.runner.bundle, failed_role=None,
            chapter_closed=None, season_closed=None, notices=[],
        )

    monkeypatch.setattr(boundary, "finish_boundary", fake_finish)
    assert rig.runner.resume_boundary(SimpleNamespace(run_ids=[], lines=[])) is True
    assert len(seen) == 1
    assert isinstance(seen[0], DirectorSession)


# Р3.7: строка финала сезона от границы к TurnResult и к загрузке (resume_boundary в GameApp.load)

FINAL = "Сезон 1: Олдрик — достиг желаемого"


def fake_done(rig, **fields):
    base = dict(
        error=None, report_tags=[], summary_run_id=None, world_run_id=None,
        director_run_id=None, lines=[], bundle=rig.runner.bundle, failed_role=None,
        chapter_closed=(1, "Пролог"), season_closed=FINAL, notices=[],
    )
    return SimpleNamespace(**{**base, **fields})


def test_take_boundary_carries_season_closed_to_result(registry, cfg, tmp_path):
    from ai_dm.game.turn import TurnResult

    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    result = TurnResult("t-1")
    rig.runner.take_boundary(fake_done(rig), result)
    assert result.season_closed == FINAL


def test_take_boundary_failure_leaves_season_closed_empty(registry, cfg, tmp_path):
    from ai_dm.game.turn import TurnResult

    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    result = TurnResult("t-1")
    rig.runner.take_boundary(fake_done(rig, error="TurnFailed: сбой"), result)
    assert result.boundary_failed is True
    assert result.season_closed is None


def test_turn_result_has_no_season_closed_by_default():
    from ai_dm.game.turn import TurnResult

    assert TurnResult("t-1").season_closed is None


def test_load_with_pending_boundary_prints_final_line_after_chapter_line(
    registry, cfg, tmp_path, monkeypatch
):
    from ai_dm.persistence.store import save_slot

    app = make_app(registry, tmp_path, scripted([]))
    app.bundle.session.boundary_pending = True
    save_slot(tmp_path, app.bundle, "auto", saved_at="2026-01-01T12:00:00Z")

    def fake_resume(result):
        result.chapter_closed = (1, "Пролог")
        result.season_closed = FINAL
        result.offscreen = ["упал камень"]
        return True

    monkeypatch.setattr(app.runner, "resume_boundary", fake_resume)
    lines = app.load("auto")
    start = lines.index("Глава 1: Пролог")
    assert lines[start:start + 4] == ["Глава 1: Пролог", FINAL, "За кадром:", "— упал камень"]


def test_load_with_pending_boundary_without_final_has_no_season_line(
    registry, cfg, tmp_path, monkeypatch
):
    from ai_dm.persistence.store import save_slot

    app = make_app(registry, tmp_path, scripted([]))
    app.bundle.session.boundary_pending = True
    save_slot(tmp_path, app.bundle, "auto", saved_at="2026-01-01T12:00:00Z")

    def fake_resume(result):
        result.chapter_closed = (1, "Пролог")
        return True

    monkeypatch.setattr(app.runner, "resume_boundary", fake_resume)
    assert not [line for line in app.load("auto") if line.startswith("Сезон")]


def test_load_with_failed_boundary_prints_no_final_line(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.persistence.store import save_slot

    app = make_app(registry, tmp_path, scripted([]))
    app.bundle.session.boundary_pending = True
    save_slot(tmp_path, app.bundle, "auto", saved_at="2026-01-01T12:00:00Z")

    def fake_resume(result):
        result.boundary_failed = True
        result.hint = "сбой границы"
        return False

    monkeypatch.setattr(app.runner, "resume_boundary", fake_resume)
    lines = app.load("auto")
    assert "сбой границы" in lines
    assert not [line for line in lines if line.startswith("Сезон")]


# GameApp

def test_game_app_director_flag_is_off_by_default(registry, tmp_path):
    app = make_app(registry, tmp_path, scripted([]))
    assert app.runner.director is False
    assert app.runner.director_adapter is None


def test_game_app_passes_director_flag_and_adapter_to_runner(registry, tmp_path):
    from game_kit import make_bundle, settings

    from ai_dm.game.app import GameApp

    own = scripted([])
    app = GameApp(
        settings(), registry, make_bundle(registry), scripted([]), saves_root=tmp_path,
        sleeper=lambda s: None, director=True, director_adapter=own,
    )
    assert app.runner.director is True
    assert app.runner.director_adapter is own
