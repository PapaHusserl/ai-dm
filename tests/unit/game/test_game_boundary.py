# Ожидаемый API (П2 этапа 3, STAGE3-PLAN A5, ARCHITECTURE D3): ai_dm.game.boundary.
# Граница сцены внутри TurnRunner: close_scene -> save_auto (boundary_pending=True) -> на копии
# start_scene и глава -> boundary_pending=False. Шпионы ставятся на имена модуля
# ai_dm.game.boundary: close_scene, save_auto, start_scene (как их импортирует game.turn).
# Допущения: ChapterState.scene_count считает сцены главы, включая текущую (у scene_1 главы -- 1);
# сцена закрывает главу, когда scene_count == cfg.scene.max_per_chapter; пустой summary
# в memory.scenes запись не добавляет.
import pytest
from game_kit import (
    advance_call,
    end_scene_call,
    make_app,
    make_rig,
    scripted,
    text_step,
    tools_step,
)
from protocol_kit import make_bundle
from slots_kit import list_slots, saved_close_reason

from ai_dm.persistence.store import load_slot, save_slot
from ai_dm.state.session import ChapterState

ERROR_MENU = ["retry", "switch_model", "save_and_quit"]


def chapter_bundle(registry, count=1):
    bundle = make_bundle(registry)
    bundle.session.current_chapter = ChapterState(
        id="chapter_1", number=1, started_at_s=0, scene_count=count
    )
    return bundle


def end_chapter_call(title="Конец пролога", call_id="ec-1"):
    return {
        "id": call_id, "name": "end_chapter",
        "input": {"type": "end_chapter", "title": title},
    }


def play_many(registry, cfg, tmp_path, steps, turns, bundle=None):
    rig = make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)
    results = [rig.runner.play(f"ход {n}") for n in range(turns)]
    return rig, results


# порядок границы

def test_boundary_order_close_then_autosave_then_new_scene(registry, cfg, tmp_path, monkeypatch):
    import ai_dm.game.boundary as boundary

    calls = []

    def spy(name, original, *, pending=False):
        def wrapper(*args, **kwargs):
            if pending:
                calls.append((name, args[1].session.boundary_pending))
            else:
                calls.append((name, None))
            return original(*args, **kwargs)

        return wrapper

    monkeypatch.setattr(boundary, "close_scene", spy("close", boundary.close_scene))
    monkeypatch.setattr(boundary, "save_auto", spy("save", boundary.save_auto, pending=True))
    monkeypatch.setattr(boundary, "start_scene", spy("start", boundary.start_scene))
    steps = [tools_step(end_scene_call()), text_step("Конец.")]
    play_many(registry, cfg, tmp_path, steps, 1)
    assert [name for name, _ in calls] == ["close", "save", "start"]
    assert calls[1][1] is True


def test_autosave_of_closed_scene_has_boundary_pending(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call()), text_step("Конец.")]
    play_many(registry, cfg, tmp_path, steps, 1)
    saved = load_slot(tmp_path, "w1", "auto")
    assert saved.session.boundary_pending is True
    assert saved.session.current_scene.closed_reason == "end_scene"


def test_finished_boundary_clears_pending_and_opens_scene(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call()), text_step("Конец.")]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1)
    session = rig.runner.bundle.session
    assert session.boundary_pending is False
    assert session.current_scene.id == "scene_2"


def test_quiet_turn_has_no_boundary(registry, cfg, tmp_path):
    rig, _ = play_many(registry, cfg, tmp_path, [text_step()], 1)
    assert rig.runner.bundle.session.boundary_pending is False
    assert rig.runner.bundle.memory.scenes == []


# выжимка сцены

def test_scene_summary_goes_to_memory_scenes(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call(summary="Герой договорился с трактирщиком.")), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    scenes = rig.runner.bundle.memory.scenes
    assert len(scenes) == 1
    assert scenes[0].id == "scene_1"
    assert scenes[0].summary == "Герой договорился с трактирщиком."
    assert scenes[0].chapter_id == "chapter_1"


def test_autosave_of_closed_scene_has_hint_not_memory_summary(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call(summary="Выжимка.")), text_step()]
    play_many(registry, cfg, tmp_path, steps, 1)
    # этап 4: выжимку пишет шаг 1 границы после автосейва; в сейве -- подсказка нарратора
    saved = load_slot(tmp_path, "w1", "auto")
    assert saved.memory.scenes == []
    assert saved.session.current_scene.summary == "Выжимка."


def test_scene_without_summary_gets_fallback_summary(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1)
    scenes = rig.runner.bundle.memory.scenes
    assert len(scenes) == 1
    assert scenes[0].source == "fallback"
    assert scenes[0].summary.startswith("Сцена 1")


def test_safety_closing_scene_without_summary_gets_fallback(registry, cfg, tmp_path):
    steps = [tools_step(advance_call(category="day")), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1)
    assert saved_close_reason(tmp_path, "w1") == "time_jump"
    assert [s.source for s in rig.runner.bundle.memory.scenes] == ["fallback"]


# главы

def test_end_chapter_with_end_scene_closes_chapter(registry, cfg, tmp_path):
    steps = [
        tools_step(end_scene_call(summary="Раз."), end_chapter_call("Пролог")), text_step(),
    ]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    bundle = rig.runner.bundle
    assert len(bundle.memory.chapters) == 1
    summary = bundle.memory.chapters[0]
    assert summary.id == "chapter_1"
    assert summary.number == 1
    assert summary.title == "Пролог"
    assert "Раз." in summary.summary
    chapter = bundle.session.current_chapter
    assert chapter.number == 2
    assert chapter.closed_reason is None
    assert chapter.id != "chapter_1"
    assert chapter.started_at_s == bundle.world.clock.now_s


def test_chapter_summary_joins_summaries_of_its_scenes(registry, cfg, tmp_path):
    steps = [
        tools_step(end_scene_call("e1", summary="Первая сцена.")), text_step(),
        tools_step(end_scene_call("e2", summary="Вторая сцена."), end_chapter_call("Глава")),
        text_step(),
    ]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 2, bundle=chapter_bundle(registry))
    summary = rig.runner.bundle.memory.chapters[0].summary
    assert "Первая сцена." in summary
    assert "Вторая сцена." in summary
    assert summary.index("Первая сцена.") < summary.index("Вторая сцена.")


def test_end_chapter_alone_does_not_close_scene(registry, cfg, tmp_path):
    steps = [tools_step(end_chapter_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    assert saved_close_reason(tmp_path, "w1") is None
    assert rig.runner.bundle.session.current_scene.id == "scene_1"


def test_end_chapter_waits_for_nearest_boundary(registry, cfg, tmp_path):
    steps = [
        tools_step(end_chapter_call("Позже")), text_step(),
        tools_step(end_scene_call()), text_step(),
    ]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 2, bundle=chapter_bundle(registry))
    bundle = rig.runner.bundle
    assert [chapter.title for chapter in bundle.memory.chapters] == ["Позже"]
    assert bundle.session.current_chapter.number == 2


def test_chapter_stays_open_before_scene_limit(registry, cfg, tmp_path):
    cfg2 = cfg.model_copy(deep=True)
    cfg2.scene.max_per_chapter = 3
    steps = [tools_step(end_scene_call("e1")), text_step()]
    steps += [tools_step(end_scene_call("e2")), text_step()]
    rig, _ = play_many(registry, cfg2, tmp_path, steps, 2, bundle=chapter_bundle(registry))
    assert rig.runner.bundle.memory.chapters == []
    assert rig.runner.bundle.session.current_chapter.number == 1


def test_scene_limit_closes_chapter(registry, cfg, tmp_path):
    cfg2 = cfg.model_copy(deep=True)
    cfg2.scene.max_per_chapter = 3
    steps = []
    for n in range(3):
        steps += [tools_step(end_scene_call(f"e{n}", summary=f"Сцена {n}.")), text_step()]
    rig, _ = play_many(registry, cfg2, tmp_path, steps, 3, bundle=chapter_bundle(registry))
    bundle = rig.runner.bundle
    assert len(bundle.memory.chapters) == 1
    assert bundle.memory.chapters[0].number == 1
    assert bundle.session.current_chapter.number == 2
    assert bundle.session.current_scene.id == "scene_4"


def test_scene_limit_is_15_by_default(cfg):
    assert cfg.scene.max_per_chapter == 15


def test_scene_limit_chapter_closes_after_autosave(registry, cfg, tmp_path):
    # глава закрывается в шаге 3, после автосейва: в сейве она ещё прежняя
    cfg2 = cfg.model_copy(deep=True)
    cfg2.scene.max_per_chapter = 1
    steps = [tools_step(end_scene_call()), text_step()]
    rig, _ = play_many(registry, cfg2, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    saved = load_slot(tmp_path, "w1", "auto")
    assert saved.session.current_chapter.number == 1
    assert saved.session.boundary_pending is True
    assert rig.runner.bundle.session.current_chapter.number == 2


def test_new_chapter_starts_scene_count_with_new_scene(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call(), end_chapter_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    assert rig.runner.bundle.session.current_chapter.scene_count == 1


def test_scene_count_grows_with_scenes(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    assert rig.runner.bundle.session.current_chapter.scene_count == 2


# сбой границы и достройка

def test_failure_in_step_3_keeps_state_as_after_autosave(registry, cfg, tmp_path, monkeypatch):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(bundle, npcs_before=None):
        raise TurnFailed("fatal", "сбой границы")

    monkeypatch.setattr(boundary, "start_scene", broken)
    steps = [tools_step(end_scene_call(summary="Выжимка.")), text_step("Конец.")]
    rig, result = play_many(registry, cfg, tmp_path, steps, 1)
    bundle = rig.runner.bundle
    assert result[0].menu == ERROR_MENU
    assert bundle.session.boundary_pending is True
    assert bundle.session.current_scene.id == "scene_1"
    assert bundle.session.current_scene.closed_reason == "end_scene"
    assert bundle.session.turn_seq == 1
    assert load_slot(tmp_path, "w1", "auto").session.boundary_pending is True


def test_failure_in_step_3_keeps_the_clock_of_the_autosave(registry, cfg, tmp_path, monkeypatch):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(bundle, npcs_before=None):
        raise TurnFailed("fatal", "сбой границы")

    monkeypatch.setattr(boundary, "start_scene", broken)
    steps = [tools_step(end_scene_call(summary="Выжимка.")), text_step("Конец.")]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1)
    assert rig.runner.bundle.world.clock.now_s == load_slot(
        tmp_path, "w1", "auto"
    ).world.clock.now_s


def test_turn_interrupted_on_pending_boundary_does_not_move_the_clock(
    registry, cfg, tmp_path, monkeypatch
):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(bundle, npcs_before=None):
        raise TurnFailed("fatal", "сбой границы")

    monkeypatch.setattr(boundary, "start_scene", broken)
    steps = [tools_step(end_scene_call(summary="Выжимка.")), text_step("Конец."), text_step("Ещё.")]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1)
    assert rig.runner.bundle.session.boundary_pending is True
    after_first = rig.runner.bundle.world.clock.now_s
    result = rig.runner.play("ещё ход")
    assert result.committed is False
    assert rig.runner.bundle.session.boundary_pending is True
    assert rig.runner.bundle.world.clock.now_s == after_first


def test_failure_in_step_3_rolls_back_chapter(registry, cfg, tmp_path, monkeypatch):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(bundle, npcs_before=None):
        raise TurnFailed("fatal", "сбой границы")

    monkeypatch.setattr(boundary, "start_scene", broken)
    steps = [tools_step(end_scene_call(), end_chapter_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=chapter_bundle(registry))
    bundle = rig.runner.bundle
    assert bundle.session.current_chapter.number == 1
    assert bundle.memory.chapters == []


# Фикс dusk П2 (173): множество NPC сцены снимается до tick_days/call_world, метка переносится

def mood_pending(registry, cfg, mood="romance", reason="turn_limit"):
    # метку переносит только turn_limit (П3а ПК)
    from ai_dm.game.boundary import close_boundary

    bundle = chapter_bundle(registry)
    bundle.session.current_scene.scene_mood = mood
    close_boundary(bundle, cfg, reason)
    return bundle


def test_finish_boundary_passes_scene_npcs_to_start_scene(registry, cfg, monkeypatch):
    import ai_dm.game.boundary as boundary

    seen = {}

    def spy(bundle, npcs_before=None):
        seen["npcs"] = npcs_before
        return boundary_start(bundle, npcs_before=npcs_before)

    boundary_start = boundary.start_scene
    monkeypatch.setattr(boundary, "start_scene", spy)
    bundle = mood_pending(registry, cfg)
    boundary.finish_boundary(bundle, cfg, registry)
    assert seen["npcs"] == {"grakh"}


def test_finish_boundary_carries_mood_to_new_scene(registry, cfg):
    from ai_dm.game.boundary import finish_boundary

    bundle = mood_pending(registry, cfg)
    result = finish_boundary(bundle, cfg, registry)
    assert result.error is None
    assert result.bundle.session.current_scene.id == "scene_2"
    assert result.bundle.session.current_scene.scene_mood == "romance"


def test_finish_boundary_without_mood_leaves_new_scene_empty(registry, cfg):
    from ai_dm.game.boundary import finish_boundary

    bundle = mood_pending(registry, cfg, mood="")
    assert finish_boundary(bundle, cfg, registry).bundle.session.current_scene.scene_mood == ""


def test_npc_leaving_during_boundary_drops_mood(registry, cfg, monkeypatch):
    # снимок NPC взят до tick_days: ушедший за границу NPC снимает метку
    import ai_dm.game.boundary as boundary

    def tick(work, cfg, registry):
        work.world.npcs["grakh"].location_id = "forest"

    monkeypatch.setattr(boundary, "tick_days", tick)
    bundle = mood_pending(registry, cfg)
    scene = boundary.finish_boundary(bundle, cfg, registry).bundle.session.current_scene
    assert scene.scene_mood == ""


def test_npc_killed_during_boundary_drops_mood(registry, cfg, monkeypatch):
    import ai_dm.game.boundary as boundary

    def tick(work, cfg, registry):
        work.world.npcs["grakh"].status = "dead"

    monkeypatch.setattr(boundary, "tick_days", tick)
    bundle = mood_pending(registry, cfg)
    scene = boundary.finish_boundary(bundle, cfg, registry).bundle.session.current_scene
    assert scene.scene_mood == ""


def test_npc_arriving_during_boundary_drops_mood(registry, cfg, monkeypatch):
    # П3а ПК: новичок на ходе мира метку снимает (состав должен совпасть)
    import ai_dm.game.boundary as boundary

    def tick(work, cfg, registry):
        work.world.npcs["aldric"].location_id = "vale"

    monkeypatch.setattr(boundary, "tick_days", tick)
    bundle = mood_pending(registry, cfg)
    scene = boundary.finish_boundary(bundle, cfg, registry).bundle.session.current_scene
    assert scene.scene_mood == ""


@pytest.mark.parametrize("reason", ["time_jump", "combat_ended", "end_scene"])
def test_boundary_closed_not_by_turn_limit_drops_mood(registry, cfg, reason):
    from ai_dm.game.boundary import finish_boundary

    bundle = mood_pending(registry, cfg, reason=reason)
    assert finish_boundary(bundle, cfg, registry).bundle.session.current_scene.scene_mood == ""


def test_boundary_turn_limit_carries_mood_npcs_and_first_turn(registry, cfg):
    from ai_dm.game.boundary import finish_boundary

    bundle = chapter_bundle(registry)
    old = bundle.session.current_scene
    old.scene_mood = "romance"
    old.mood_npcs = ["grakh"]
    old.mood_from_seq = 1
    from ai_dm.game.boundary import close_boundary

    close_boundary(bundle, cfg, "turn_limit")
    bundle.session.turn_seq = 7
    scene = finish_boundary(bundle, cfg, registry).bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_npcs, scene.mood_from_seq) == ("romance", ["grakh"], 8)


def test_hero_moving_during_boundary_drops_mood(registry, cfg, monkeypatch):
    import ai_dm.game.boundary as boundary

    def tick(work, cfg, registry):
        work.heroes[0].location_id = "forest"

    monkeypatch.setattr(boundary, "tick_days", tick)
    bundle = mood_pending(registry, cfg)
    scene = boundary.finish_boundary(bundle, cfg, registry).bundle.session.current_scene
    assert scene.scene_mood == ""


# ПК П3б: граница сворачивает ходы метки закрытой сцены (решения 10, 22, 23)

def fold_pending(registry, cfg, tone="откровенно", reason="end_scene"):
    from ai_dm.game.boundary import close_boundary
    from ai_dm.state.scene import TurnRecord

    bundle = chapter_bundle(registry)
    bundle.world.tone.romance = tone
    scene = bundle.session.current_scene
    scene.scene_mood = "romance"
    scene.mood_from_seq = 3
    bundle.memory.recent_turns = [
        TurnRecord(turn_seq=n, at_s=n, scene_id="scene_1", player_input="", narration=f"р{n}",
                   money_delta_cp=n)
        for n in range(1, 8)
    ]
    close_boundary(bundle, cfg, reason)
    return bundle


def test_finish_boundary_folds_mood_turns_with_scene_summary(registry, cfg):
    from ai_dm.game.boundary import finish_boundary

    bundle = finish_boundary(fold_pending(registry, cfg), cfg, registry).bundle
    turns = bundle.memory.recent_turns
    assert [t.turn_seq for t in turns] == [1, 2, 7]
    assert turns[2].narration == f"Свёрнуты ходы 3–7. {bundle.memory.scenes[0].summary}"
    assert turns[2].money_delta_cp == 3 + 4 + 5 + 6 + 7


def test_finish_boundary_without_summarizer_folds_with_fallback_summary(registry, cfg):
    from ai_dm.game.boundary import finish_boundary

    result = finish_boundary(fold_pending(registry, cfg), cfg, registry, summarizer=None)
    assert result.error is None
    assert result.bundle.memory.recent_turns[2].narration.startswith("Свёрнуты ходы 3–7. Сцена 1:")


@pytest.mark.parametrize("tone", ["нет", "намёки"])
def test_finish_boundary_does_not_fold_for_quiet_tone(registry, cfg, tone):
    from ai_dm.game.boundary import finish_boundary

    bundle = finish_boundary(fold_pending(registry, cfg, tone=tone), cfg, registry).bundle
    assert [t.turn_seq for t in bundle.memory.recent_turns] == [1, 2, 3, 4, 5, 6, 7]


def pending_slot(registry, cfg, tmp_path):
    bundle = chapter_bundle(registry)
    bundle.session.current_scene.closed_reason = "end_scene"
    bundle.session.boundary_pending = True
    bundle.world.clock.advance(600)
    save_slot(tmp_path, bundle, "auto", saved_at="2026-01-01T12:00:00Z")


def test_load_finishes_pending_boundary(registry, cfg, tmp_path):
    pending_slot(registry, cfg, tmp_path)
    app = make_app(registry, tmp_path, scripted([text_step()]))
    app.load("auto")
    session = app.bundle.session
    assert session.boundary_pending is False
    assert session.current_scene.id == "scene_2"
    assert session.current_scene.closed_reason is None


def test_load_pending_boundary_closes_chapter_by_limit(registry, cfg, tmp_path):
    bundle = chapter_bundle(registry, count=cfg.scene.max_per_chapter)
    bundle.session.current_scene.closed_reason = "end_scene"
    bundle.session.boundary_pending = True
    save_slot(tmp_path, bundle, "auto", saved_at="2026-01-01T12:00:00Z")
    app = make_app(registry, tmp_path, scripted([text_step()]))
    app.load("auto")
    assert app.bundle.session.current_chapter.number == 2
    assert len(app.bundle.memory.chapters) == 1


# М0 П4, решение 135 (б): срок сработал до автосейва -- после загрузки строки срока нет,
# состояние на герое, очередь пуста

def test_load_pending_boundary_shows_no_line_of_the_already_applied_pending(
    registry, cfg, tmp_path
):
    from ai_dm.game.scene import close_scene
    from ai_dm.state.world import PendingEvent

    bundle = chapter_bundle(registry, count=cfg.scene.max_per_chapter)
    bundle.world.pending = [
        PendingEvent(
            at_s=300, target="hero", kind="condition", ref="diseased", text="Началась лихорадка"
        )
    ]
    assert close_scene(bundle, "end_scene", cfg) == ["Началась лихорадка"]
    bundle.session.boundary_pending = True
    save_slot(tmp_path, bundle, "auto", saved_at="2026-01-01T12:00:00Z")
    app = make_app(registry, tmp_path, scripted([text_step()]))
    lines = app.load("auto")
    assert lines[0] == "Загружено: auto."
    assert any(line.startswith("Глава 1") for line in lines)
    assert "Началась лихорадка" not in lines
    assert [c.id for c in app.bundle.heroes[0].creature.conditions] == ["diseased"]
    assert app.bundle.world.pending == []


def test_load_without_pending_boundary_changes_no_chapter(registry, cfg, tmp_path):
    bundle = chapter_bundle(registry)
    save_slot(tmp_path, bundle, "auto", saved_at="2026-01-01T12:00:00Z")
    app = make_app(registry, tmp_path, scripted([text_step()]))
    app.load("auto")
    assert app.bundle.session.current_chapter.number == 1
    assert app.bundle.session.current_scene.id == "scene_1"


# смерть героя

def test_hero_dead_runs_no_boundary(registry, cfg, tmp_path):
    bundle = make_bundle(registry)
    bundle.heroes[0].status = "dead"
    steps = [tools_step(end_scene_call()), text_step()]
    rig, _ = play_many(registry, cfg, tmp_path, steps, 1, bundle=bundle)
    assert saved_close_reason(tmp_path, "w1") is None
    assert rig.runner.bundle.session.boundary_pending is False
    assert rig.runner.bundle.session.current_scene.id == "scene_1"
    assert list_slots(tmp_path, "w1") == []


# ревью П2: B1, D2, D3, D5

def break_tick(monkeypatch, error):
    import ai_dm.game.boundary as boundary

    state = {"broken": True}

    def tick(work, cfg, registry):
        if state["broken"]:
            raise error

    monkeypatch.setattr(boundary, "tick_days", tick)
    return state


def pending_bundle(registry, cfg, summary="Выжимка первой."):
    from ai_dm.game.boundary import close_boundary

    bundle = chapter_bundle(registry)
    bundle.session.current_scene.summary = summary
    close_boundary(bundle, cfg, "end_scene")
    return bundle


def old_save_without_chapter(registry, tmp_path):
    bundle = make_bundle(registry)
    bundle.world.clock.advance(500)
    bundle.session.current_scene.started_at_s = 100
    assert bundle.session.current_chapter is None
    save_slot(tmp_path, bundle, "auto", saved_at="2026-01-01T12:00:00Z")


def test_old_save_without_chapter_gets_chapter_1_on_load(registry, cfg, tmp_path):
    old_save_without_chapter(registry, tmp_path)
    app = make_app(registry, tmp_path, scripted([text_step()]))
    app.load("auto")
    chapter = app.bundle.session.current_chapter
    assert chapter.number == 1
    assert chapter.id == "ch_1"
    assert chapter.started_at_s == 100
    assert chapter.scene_count == 1


def test_end_chapter_after_loading_old_save_writes_title_and_reason(registry, cfg, tmp_path):
    old_save_without_chapter(registry, tmp_path)
    steps = [tools_step(end_chapter_call("Старая")), text_step()]
    app = make_app(registry, tmp_path, scripted(steps))
    app.load("auto")
    app.runner.play("ход")
    chapter = app.bundle.session.current_chapter
    assert chapter.number == 1
    assert chapter.title == "Старая"
    assert chapter.closed_reason == "end_chapter"


def test_first_scene_summary_enters_summary_of_restored_chapter(registry, cfg, tmp_path):
    old_save_without_chapter(registry, tmp_path)
    steps = [
        tools_step(end_scene_call(summary="Первая сцена старого мира."), end_chapter_call("Т")),
        text_step(),
    ]
    app = make_app(registry, tmp_path, scripted(steps))
    app.load("auto")
    app.runner.play("ход")
    summary = app.bundle.memory.chapters[0]
    assert summary.number == 1
    assert "Первая сцена старого мира." in summary.summary
    assert app.bundle.session.current_chapter.number == 2


def test_close_boundary_restores_missing_chapter(registry, cfg):
    from ai_dm.game.boundary import close_boundary

    bundle = make_bundle(registry)
    close_boundary(bundle, cfg, "end_scene")
    assert bundle.session.current_chapter.number == 1
    assert bundle.session.boundary_pending is True


def test_unexpected_error_in_boundary_propagates(registry, cfg, tmp_path, monkeypatch):
    break_tick(monkeypatch, RuntimeError("баг"))
    steps = [tools_step(end_scene_call(summary="Выжимка.")), text_step("Конец.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    with pytest.raises(RuntimeError):
        rig.runner.play("ход")
    session = rig.runner.bundle.session
    assert session.boundary_pending is True
    assert session.current_scene.id == "scene_1"
    assert session.current_scene.closed_reason == "end_scene"
    assert load_slot(tmp_path, "w1", "auto").session.boundary_pending is True


def test_expected_error_in_boundary_goes_to_menu(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.master.session import TurnFailed

    break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    steps = [tools_step(end_scene_call()), text_step("Конец.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("ход")
    assert result.boundary_failed is True
    assert result.menu == ERROR_MENU
    assert rig.runner.bundle.session.boundary_pending is True


def test_input_is_not_lost_when_resume_fails_in_run_turn(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.master.session import TurnFailed

    state = break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    bundle = pending_bundle(registry, cfg)
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Ход сыгран.")]), bundle=bundle)
    result = rig.runner.play("Иду дальше")
    assert result.boundary_failed is True
    assert result.menu == ERROR_MENU
    assert rig.runner.deferred_input == "Иду дальше"
    assert rig.runner.bundle.session.turn_seq == 0
    state["broken"] = False
    retried = rig.runner.retry()
    session = rig.runner.bundle.session
    assert retried.committed is True
    assert retried.narration == "Ход сыгран."
    assert session.boundary_pending is False
    assert session.current_scene.id == "scene_2"
    assert session.turn_seq == 1
    assert session.current_scene.player_turns == 1
    assert len(rig.runner.bundle.memory.scenes) == 1
    assert rig.runner.deferred_input is None


def test_retry_after_boundary_failure_marks_journal(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.master.session import TurnFailed

    state = break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    bundle = pending_bundle(registry, cfg)
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Ход сыгран.")]), bundle=bundle)
    rig.runner.play("Иду")
    state["broken"] = False
    retried = rig.runner.retry()
    records = [r for r in rig.journal.read_records() if r["run_id"] == retried.run_id]
    assert records
    assert {r["turn_status"] for r in records} == {"committed"}


def test_retry_with_failing_boundary_stays_pending(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.master.session import TurnFailed

    break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    bundle = pending_bundle(registry, cfg)
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step()]), bundle=bundle)
    rig.runner.play("Иду")
    retried = rig.runner.retry()
    assert retried.boundary_failed is True
    assert retried.menu == ERROR_MENU
    assert rig.runner.bundle.session.boundary_pending is True
    assert rig.runner.bundle.session.turn_seq == 0


def test_retry_through_game_app_finishes_boundary_and_plays_input(
    registry, cfg, tmp_path, monkeypatch
):
    from ai_dm.master.session import TurnFailed

    state = break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    bundle = pending_bundle(registry, cfg)
    app = make_app(registry, tmp_path, scripted([text_step("Ход сыгран.")]), bundle=bundle)
    reply = app.handle("Иду")
    assert app.pending == "error_menu"
    assert reply.menu == ERROR_MENU
    state["broken"] = False
    reply = app.choose("retry")
    assert app.pending is None
    assert reply.narration == "Ход сыгран."
    assert app.bundle.session.boundary_pending is False
    assert app.bundle.session.turn_seq == 1


def test_load_with_failing_resume_shows_error_menu(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.master.session import TurnFailed

    break_tick(monkeypatch, TurnFailed("fatal", "нет связи"))
    save_slot(tmp_path, pending_bundle(registry, cfg), "auto", saved_at="2026-01-01T12:00:00Z")
    app = make_app(registry, tmp_path, scripted([text_step()]))
    app.load("auto")
    assert app.pending == "error_menu"
    assert app.bundle.session.boundary_pending is True


# откат: сбой после check_triggers (update_nudge / close_chapter) не оставляет следов триггеров
# в исходном бандле (граница идёт на копии)

def mini_for_rollback(registry, cfg):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "world_sim"))
    from world_sim_kit import mini_bundle

    bundle = mini_bundle(registry, cfg)
    bundle.world.flags.update({"grail_seen": True, "pilgrim_prayed": True})
    return bundle


@pytest.mark.parametrize("step", ["update_nudge", "close_chapter"])
def test_failure_after_check_triggers_leaves_no_trigger_traces(
    registry, cfg, tmp_path, monkeypatch, step
):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(*args, **kwargs):
        raise TurnFailed("network", "обрыв")

    monkeypatch.setattr(boundary, step, broken)
    bundle = mini_for_rollback(registry, cfg)
    boundary.close_boundary(bundle, cfg, "end_scene")
    result = boundary.finish_boundary(bundle, cfg, registry)
    assert result.error
    assert result.bundle is bundle
    assert bundle.world.fired == []
    assert bundle.chronicle.entries == []
    assert bundle.world.sim.god_checked_s == {}
    assert bundle.world.npcs["aldric"].opportunity[0].fired_count == 0
    assert bundle.world.pantheon["selune"].opportunity[0].fired_count == 0
    assert bundle.session.boundary_pending is True


# шаг 267, П2: шаг ответов на границе (docs/plan-267.md, «Тесты» 11–14, 16, 16а, 21).
# Контракт: finish_boundary после tick_days и до check_triggers обрабатывает world.reprisals;
# бросок к6 -- из world.rng бандла (rng.randbelow(6) + 1); строки отладки -- в result.lines.

DAY_S = 86400
RIPE_S = DAY_S
PACT = "[отладка] Ответ противника: Хранители Пакта — "
TROOP = "goblin_warrior ×3"


def d6_state(face):
    # состояние rng мира, первый бросок к6 которого равен face
    from ai_dm.core.rng import Rng

    seed = next(s for s in range(1000) if Rng(s).randbelow(6) + 1 == face)
    return Rng(seed).state


def reprisal_bundle(registry, *, now=RIPE_S, face=3, debug=True, hero_at="vale", **record):
    # «Подвал» побит, хозяин -- фракция pact; «Сторожка» того же хозяина не побита, гарнизон 2
    from ai_dm.state.world import Connection, Faction, GarrisonEntry, Location, Reprisal

    def troop(count):
        return [GarrisonEntry(monster_id="goblin_warrior", count=count)]

    bundle = chapter_bundle(registry)
    world = bundle.world
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")
    world.locations["cellar"] = Location(
        id="cellar", name="Подвал", hostile=True, owner="pact", garrison=troop(3), beaten_s=0,
        connections=[Connection(to="lodge", distance_m=4800)],
    )
    world.locations["lodge"] = Location(
        id="lodge", name="Сторожка", hostile=True, owner="pact", garrison=troop(2),
    )
    fields = {
        "owner": "pact", "cause": "garrison", "source_id": "cellar", "troop": troop(3),
        "ripe_s": RIPE_S, **record,
    }
    world.reprisals = [Reprisal(**fields)]
    world.clock.now_s = now
    world.rng = d6_state(face)
    world.settings["debug"] = debug
    bundle.heroes[0].location_id = hero_at
    return bundle


def run_reprisals(bundle, cfg, registry, monkeypatch):
    # граница без хода мира по дням: на бросок к6 влияет только шаг ответов
    import ai_dm.game.boundary as boundary

    monkeypatch.setattr(boundary, "tick_days", lambda work, cfg, registry: None)
    boundary.close_boundary(bundle, cfg, "end_scene")
    return boundary.finish_boundary(bundle, cfg, registry)


def record_of(result):
    return result.bundle.world.reprisals[0]


def lodge_of(result):
    return result.bundle.world.locations["lodge"]


def test_boundary_before_ripe_s_leaves_the_record_and_rolls_nothing(
    registry, cfg, monkeypatch
):
    bundle = reprisal_bundle(registry, now=RIPE_S - 1)
    before = bundle.world.rng.model_copy()
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind is None
    assert result.bundle.world.rng == before
    assert [line for line in result.lines if "Ответ противника" in line] == []


@pytest.mark.parametrize("now", [RIPE_S, RIPE_S + 5000])
def test_boundary_at_ripe_s_and_later_ripens_the_record(registry, cfg, monkeypatch, now):
    bundle = reprisal_bundle(registry, now=now, face=3)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "reinforce"


def test_ripened_record_does_not_ripen_again_on_the_next_boundary(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=5)
    first = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(first).kind == "ambush"
    second = run_reprisals(first.bundle, cfg, registry, monkeypatch)
    assert second.bundle.world.rng == first.bundle.world.rng
    assert record_of(second) == record_of(first)


def test_ripening_draws_exactly_one_die(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3)
    draws = bundle.world.rng.draws
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.bundle.world.rng.draws == draws + 1


@pytest.mark.parametrize("face", [1, 2])
def test_low_roll_drops_the_record_and_leaves_garrisons(registry, cfg, monkeypatch, face):
    bundle = reprisal_bundle(registry, face=face)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.bundle.world.reprisals == []
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 2)]
    assert PACT + f"бросок к6: {face} — без ответа" in result.lines


def test_low_roll_line_is_hidden_without_debug(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=1, debug=False)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.bundle.world.reprisals == []
    assert [line for line in result.lines if "[отладка]" in line] == []


@pytest.mark.parametrize("face, kind", [(3, "reinforce"), (4, "reinforce"), (5, "ambush"),
                                        (6, "ambush")])
def test_roll_picks_the_kind_of_answer(registry, cfg, monkeypatch, face, kind):
    bundle = reprisal_bundle(registry, face=face)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == kind


@pytest.mark.parametrize("face, kind", [(1, None), (2, "reinforce"), (3, "reinforce"),
                                        (4, "ambush")])
def test_thresholds_of_the_roll_come_from_config(registry, cfg, monkeypatch, face, kind):
    tuned = cfg.model_copy(deep=True)
    tuned.reprisal.help_from = 2
    tuned.reprisal.ambush_from = 4
    bundle = reprisal_bundle(registry, face=face)
    result = run_reprisals(bundle, tuned, registry, monkeypatch)
    reprisals = result.bundle.world.reprisals
    assert (reprisals[0].kind if reprisals else None) == kind


# подмога

def test_reinforcement_adds_the_beaten_troop_to_the_other_lair(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=3), cfg, registry, monkeypatch)
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 5)]
    assert record_of(result).target_id == "lodge"


def test_reinforcement_keeps_other_monsters_as_separate_entries(registry, cfg, monkeypatch):
    from ai_dm.state.world import GarrisonEntry

    bundle = reprisal_bundle(registry, face=3)
    bundle.world.locations["lodge"].garrison = [GarrisonEntry(monster_id="zombie", count=1)]
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    counts = {e.monster_id: e.count for e in lodge_of(result).garrison}
    assert counts == {"zombie": 1, "goblin_warrior": 3}


def test_reinforcement_clears_the_ambush_of_the_target(registry, cfg, monkeypatch):
    from ai_dm.state.world import Ambush, Hidden

    bundle = reprisal_bundle(registry, face=3)
    bundle.world.locations["lodge"].hidden = Hidden(level=1, ambush=Ambush(stealth=12))
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert lodge_of(result).hidden.ambush is None


def test_reinforcement_line_names_the_place_and_the_troop(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=3), cfg, registry, monkeypatch)
    assert PACT + f"бросок к6: 3 — подмога в «Сторожка»: {TROOP}" in result.lines


def test_reinforcement_writes_a_trigger_entry_to_the_chronicle(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=3), cfg, registry, monkeypatch)
    entries = [e for e in result.bundle.chronicle.entries if e.kind == "trigger"]
    assert len(entries) == 1
    assert "Хранители Пакта" in entries[0].text
    assert "Подвал" in entries[0].text


def trigger_entries(result):
    return [e for e in result.bundle.chronicle.entries if e.kind == "trigger"]


def test_ambush_writes_one_trigger_entry_to_the_chronicle(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=5), cfg, registry, monkeypatch)
    entries = trigger_entries(result)
    assert len(entries) == 1
    assert "Хранители Пакта" in entries[0].text
    assert "Подвал" in entries[0].text


def test_no_answer_roll_writes_no_chronicle_entry(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=1), cfg, registry, monkeypatch)
    assert trigger_entries(result) == []


def test_ambush_dropped_by_the_term_writes_no_chronicle_entry(registry, cfg, monkeypatch):
    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert trigger_entries(result) == []


def test_chief_reprisal_entry_says_chief_murder_not_rout(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3, cause="chief")
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    entries = trigger_entries(result)
    assert len(entries) == 1
    assert "убийство главаря" in entries[0].text
    assert "разгром" not in entries[0].text


def test_chief_chronicle_entry_starts_with_the_owner_name(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3, cause="chief")
    entry = trigger_entries(run_reprisals(bundle, cfg, registry, monkeypatch))[0]
    assert entry.text.startswith("Хранители Пакта: ответ на убийство главаря — ")


def test_reinforcement_chronicle_entry_says_what_the_answer_was(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=3), cfg, registry, monkeypatch)
    assert trigger_entries(result)[0].text == (
        "Хранители Пакта: ответ на разгром «Подвал» — подмога в «Сторожка»"
    )


@pytest.mark.parametrize("face", [3, 5])
def test_ambush_chronicle_entry_says_what_the_answer_was(registry, cfg, monkeypatch, face):
    # face 3 -- подмоге некуда (герой в единственной «Сторожке»), 5 -- засада по броску
    bundle = reprisal_bundle(registry, face=face, hero_at="lodge")
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert trigger_entries(result)[0].text == (
        "Хранители Пакта: ответ на разгром «Подвал» — засада на дороге"
    )


def test_reinforcement_target_without_a_route_from_the_beaten_place_is_still_reached(
    registry, cfg, monkeypatch
):
    bundle = reprisal_bundle(registry, face=3)
    bundle.world.locations["cellar"].connections = []
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "reinforce"
    assert record_of(result).target_id == "lodge"


# шаг 267, П2, «Тесты» 14а (Р14 (а) = (1)): ответившее логово (source_id) целью подмоги не бывает

def chief_bundle(registry, *, other_lair=True):
    # «Берлога» (source_id) не побита; «Сторожка» -- другое логово хозяина, если other_lair
    from ai_dm.state.world import Connection, GarrisonEntry, Location

    bundle = reprisal_bundle(registry, face=3, cause="chief", source_id="den")
    world = bundle.world
    world.locations["den"] = Location(
        id="den", name="Берлога", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=3)],
        connections=[Connection(to="lodge", distance_m=1000)],
    )
    if not other_lair:
        world.locations["lodge"].beaten_s = 100
    return bundle


def test_chief_reinforcement_goes_to_the_other_lair_not_to_the_answering_one(
    registry, cfg, monkeypatch
):
    result = run_reprisals(chief_bundle(registry), cfg, registry, monkeypatch)
    assert record_of(result).kind == "reinforce"
    assert record_of(result).target_id == "lodge"
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 5)]
    den = result.bundle.world.locations["den"]
    assert [(e.monster_id, e.count) for e in den.garrison] == [("goblin_warrior", 3)]


def test_chief_reinforcement_without_another_lair_is_an_ambush_with_the_reason(
    registry, cfg, monkeypatch
):
    result = run_reprisals(chief_bundle(registry, other_lair=False), cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert PACT + f"бросок к6: 3 — подмоге некуда, засада на дороге: {TROOP}" in result.lines
    den = result.bundle.world.locations["den"]
    assert [(e.monster_id, e.count) for e in den.garrison] == [("goblin_warrior", 3)]


# «Тесты» 14б (Р14 (б) = (1)): на одной границе строка снятия выше строки броска

def test_term_drop_line_goes_above_the_roll_line_of_another_owner(registry, cfg, monkeypatch):
    from ai_dm.state.world import Faction, GarrisonEntry, Reprisal

    bundle = reprisal_bundle(registry, face=5, kind="ambush", gone_s=RIPE_S)
    bundle.world.factions["rivals"] = Faction(id="rivals", name="Соперники")
    bundle.world.reprisals.append(Reprisal(
        owner="rivals", cause="garrison", source_id="cellar", ripe_s=RIPE_S,
        troop=[GarrisonEntry(monster_id="goblin_warrior", count=3)],
    ))
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    drop = PACT + "засада снята: не дождалась за 7 дн."
    roll = f"[отладка] Ответ противника: Соперники — бросок к6: 5 — засада на дороге: {TROOP}"
    assert drop in result.lines
    assert roll in result.lines
    assert result.lines.index(drop) < result.lines.index(roll)


def test_reinforcement_skips_the_lair_where_the_hero_stands(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3, hero_at="lodge")
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 2)]


def test_reinforcement_skips_a_beaten_lair(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3)
    bundle.world.locations["lodge"].beaten_s = 100
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 2)]


def test_reinforcement_skips_a_lair_of_another_owner(registry, cfg, monkeypatch):
    from ai_dm.state.world import Faction

    bundle = reprisal_bundle(registry, face=3)
    bundle.world.factions["rivals"] = Faction(id="rivals", name="Соперники")
    bundle.world.locations["lodge"].owner = "rivals"
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 2)]


def test_reinforcement_goes_to_the_nearest_lair_from_the_beaten_one(registry, cfg, monkeypatch):
    from ai_dm.state.world import Connection, GarrisonEntry, Location

    bundle = reprisal_bundle(registry, face=3)
    world = bundle.world
    world.locations["keep"] = Location(
        id="keep", name="Крепость", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=1)],
    )
    world.locations["cellar"].connections.append(Connection(to="keep", distance_m=20000))
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).target_id == "lodge"
    assert world.locations["keep"].garrison[0].count == 1


# подмоге некуда -- засада

@pytest.mark.parametrize("face", [3, 4])
def test_no_target_makes_an_ambush_with_the_reason_in_the_line(registry, cfg, monkeypatch, face):
    bundle = reprisal_bundle(registry, face=face, hero_at="lodge")
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert PACT + f"бросок к6: {face} — подмоге некуда, засада на дороге: {TROOP}" in result.lines


def test_no_target_when_the_only_other_lair_is_beaten(registry, cfg, monkeypatch):
    bundle = reprisal_bundle(registry, face=3)
    bundle.world.locations["lodge"].beaten_s = 100
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"


def test_roll_5_ambush_line_has_no_reason(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=5), cfg, registry, monkeypatch)
    assert PACT + f"бросок к6: 5 — засада на дороге: {TROOP}" in result.lines
    assert not any("подмоге некуда" in line for line in result.lines)


def test_roll_6_ambush_line_has_no_reason(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=6), cfg, registry, monkeypatch)
    assert PACT + f"бросок к6: 6 — засада на дороге: {TROOP}" in result.lines


def test_ambush_leaves_garrisons_untouched(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=5), cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert [(e.monster_id, e.count) for e in lodge_of(result).garrison] == [("goblin_warrior", 2)]


# срок засады

def test_ambush_gone_s_counts_from_ripening_by_ambush_days(registry, cfg, monkeypatch):
    result = run_reprisals(reprisal_bundle(registry, face=5), cfg, registry, monkeypatch)
    assert record_of(result).gone_s == RIPE_S + 7 * DAY_S


def test_ambush_days_come_from_config(registry, cfg, monkeypatch):
    tuned = cfg.model_copy(deep=True)
    tuned.reprisal.ambush_days = 3
    result = run_reprisals(reprisal_bundle(registry, face=5), tuned, registry, monkeypatch)
    assert record_of(result).gone_s == RIPE_S + 3 * DAY_S


def test_ambush_gone_s_counts_from_the_boundary_time_not_from_ripe_s(registry, cfg, monkeypatch):
    now = RIPE_S + 5000
    bundle = reprisal_bundle(registry, now=now, face=5)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).gone_s == RIPE_S + 5000 + 7 * DAY_S


def test_dropped_ambush_line_names_the_days_from_config(registry, cfg, monkeypatch):
    tuned = cfg.model_copy(deep=True)
    tuned.reprisal.ambush_days = 3
    bundle = reprisal_bundle(
        registry, now=RIPE_S + 3 * DAY_S, kind="ambush", gone_s=RIPE_S + 3 * DAY_S,
    )
    result = run_reprisals(bundle, tuned, registry, monkeypatch)
    assert PACT + "засада снята: не дождалась за 3 дн." in result.lines


def waiting_bundle(registry, *, now, debug=True):
    gone_s = RIPE_S + 7 * DAY_S
    return reprisal_bundle(registry, now=now, debug=debug, kind="ambush", gone_s=gone_s)


def test_waiting_ambush_stays_before_gone_s_and_rolls_nothing(registry, cfg, monkeypatch):
    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S - 1)
    before = bundle.world.rng.model_copy()
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert record_of(result).kind == "ambush"
    assert result.bundle.world.rng == before
    assert [line for line in result.lines if "Ответ противника" in line] == []


@pytest.mark.parametrize("extra", [0, 3 * DAY_S])
def test_waiting_ambush_is_dropped_at_gone_s_and_later(registry, cfg, monkeypatch, extra):
    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S + extra)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.bundle.world.reprisals == []


def test_dropped_ambush_says_so_in_the_feed_with_debug(registry, cfg, monkeypatch):
    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert PACT + "засада снята: не дождалась за 7 дн." in result.lines


def test_dropped_ambush_is_silent_without_debug(registry, cfg, monkeypatch):
    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S, debug=False)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.bundle.world.reprisals == []
    assert [line for line in result.lines if "[отладка]" in line] == []


def test_new_strike_after_the_drop_gives_a_record(registry, cfg, monkeypatch):
    from ai_dm.rules import reprisal

    bundle = waiting_bundle(registry, now=RIPE_S + 7 * DAY_S)
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    world = result.bundle.world
    assert world.reprisals == []
    reprisal.strike(world, cfg, "pact", world.locations["cellar"])
    assert [r.owner for r in world.reprisals] == ["pact"]


# сбой границы

def test_failed_boundary_keeps_the_record_and_the_rng(registry, cfg, monkeypatch):
    import ai_dm.game.boundary as boundary
    from ai_dm.master.session import TurnFailed

    def broken(*args, **kwargs):
        raise TurnFailed("network", "обрыв")

    monkeypatch.setattr(boundary, "close_chapter", broken)
    bundle = reprisal_bundle(registry, face=5)
    rng_before = bundle.world.rng.model_copy()
    result = run_reprisals(bundle, cfg, registry, monkeypatch)
    assert result.error
    assert result.bundle is bundle
    assert bundle.world.reprisals[0].kind is None
    assert bundle.world.reprisals[0].gone_s is None
    assert bundle.world.rng == rng_before
    assert [line for line in result.lines if "Ответ противника" in line] == []


# шаг 267, П2, «Тесты» 21а: boundary.run -- строка срока от close_boundary и строка ответа,
# строка срока первой

def test_run_gives_the_term_line_first_and_the_reprisal_line_after_it(
    registry, cfg, monkeypatch, tmp_path
):
    import ai_dm.game.boundary as boundary
    from ai_dm.state.world import PendingEvent

    bundle = reprisal_bundle(registry, face=5)
    bundle.world.pending = [
        PendingEvent(at_s=300, target="hero", kind="condition", ref="diseased", text="Лихорадка")
    ]
    monkeypatch.setattr(boundary, "tick_days", lambda work, cfg, registry: None)
    done = boundary.run(
        bundle, cfg, registry, "end_scene", saves_root=tmp_path,
        saved_at="2026-01-01T12:00:00Z",
    )
    reprisal_line = PACT + f"бросок к6: 5 — засада на дороге: {TROOP}"
    assert reprisal_line in done.lines
    assert "Лихорадка" in done.lines
    assert done.lines.index("Лихорадка") < done.lines.index(reprisal_line)
