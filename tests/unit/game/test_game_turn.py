# Ожидаемый API: ai_dm.game.turn (TurnRunner, TurnResult) -- контракт в game_kit.py.
# Атомарный ход: commit (RNG, turn_seq, TurnRecord, журнал), abort при TurnFailed, меню 2.2,
# «повторить», ход -> сейв -> загрузка -> тот же следующий бросок.
import json

import pytest
from game_kit import (
    BAD_CHECK,
    SAVED_AT,
    CountingAdapter,
    advance_call,
    attack_or_move_number,
    core_dump,
    damage_call,
    drive,
    end_scene_call,
    flag_call,
    make_rig,
    run_records,
    script_then_react,
    scripted,
    skill_check_call,
    start_combat_call,
    state_of,
    text_step,
    tool_names,
    tools_step,
)
from protocol_kit import make_bundle, make_ctx, req
from slots_kit import saved_close_reason

from ai_dm.core.rng import Rng
from ai_dm.protocol.apply import apply
from ai_dm.protocol.schema import tool_set

MENU = ["retry", "switch_model", "save_and_quit"]


def dump(rig):
    return rig.runner.bundle.model_dump_json()


# commit

def test_text_turn_commits_narration(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Стражник кивает.")]))
    result = rig.runner.play("Здороваюсь")
    assert result.committed is True
    assert result.narration == "Стражник кивает."
    assert result.failure is None
    assert result.menu is None


def test_tool_effects_are_applied_on_commit(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("met_guard")), text_step("Стражник кивает вам.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("Здороваюсь")
    assert rig.runner.bundle.world.flags["met_guard"] is True
    assert result.requests == ["set_flag"]
    assert result.narration == "Стражник кивает вам."


def test_commit_increments_turn_seq(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Раз."), text_step("Два.")]))
    rig.runner.play("a")
    assert rig.runner.bundle.session.turn_seq == 1
    rig.runner.play("b")
    assert rig.runner.bundle.session.turn_seq == 2


def test_commit_adds_turn_record(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("f1")), text_step("Рассказ.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    rig.runner.play("Осматриваюсь")
    records = rig.runner.bundle.memory.recent_turns
    assert len(records) == 1
    record = records[0]
    assert record.turn_seq == 1
    assert record.player_input == "Осматриваюсь"
    assert record.narration == "Рассказ."
    assert record.requests == ["set_flag"]
    assert record.at_s == rig.runner.bundle.world.clock.now_s


def test_turn_record_keeps_roll_lines(registry, cfg, tmp_path):
    steps = [tools_step(skill_check_call()), text_step("Итог.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("Убеждаю")
    record = rig.runner.bundle.memory.recent_turns[0]
    assert len(record.rolls) == 1
    assert "СЛ 15" in record.rolls[0]
    assert record.requests == ["skill_check"]
    assert record.rolls[0] in result.lines


def test_commit_counts_scene_turn(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step(), text_step()]))
    rig.runner.play("a")
    rig.runner.play("b")
    assert rig.runner.bundle.session.current_scene.player_turns == 2


def test_commit_syncs_world_rng_with_turn_rng(registry, cfg, tmp_path):
    steps = [tools_step(skill_check_call()), text_step("Итог.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    before = rig.runner.bundle.world.rng
    ref = make_ctx(registry, cfg, bundle=make_bundle(registry))
    apply(ref, req("skill_check", skill="persuasion", category="medium", position="controlled"))
    rig.runner.play("Убеждаю")
    after = rig.runner.bundle.world.rng
    assert after.draws > before.draws
    assert after == ref.rng.state


def test_turn_without_rolls_keeps_rng(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step()]))
    before = rig.runner.bundle.world.rng
    rig.runner.play("Молчу")
    assert rig.runner.bundle.world.rng == before


def test_commit_marks_journal_records_committed(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("f1")), text_step("Рассказ.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("Осматриваюсь")
    records = run_records(rig.journal, result.run_id)
    assert len(records) == 2
    assert {r["turn_status"] for r in records} == {"committed"}


def test_run_id_is_new_for_every_turn(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step(), text_step()]))
    first = rig.runner.play("a")
    second = rig.runner.play("b")
    assert first.run_id
    assert second.run_id
    assert first.run_id != second.run_id


def test_all_calls_of_a_turn_share_run_id(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("a")), tools_step(flag_call("b")), text_step()]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("a")
    records = rig.journal.read_records()
    assert len(records) == 3
    assert {r["run_id"] for r in records} == {result.run_id}


def test_journal_turn_seq_is_value_before_commit(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step(), text_step()]))
    rig.runner.play("a")
    rig.runner.play("b")
    assert [r["turn_seq"] for r in rig.journal.read_records()] == [0, 1]


def test_cost_is_written_to_ledger(registry, cfg, tmp_path):
    steps = [{"text": "Рассказ.", "usage": {"input": 1000, "output": 100}}]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    rig.runner.play("a")
    assert len(rig.ledger.session_lines) == 1
    assert rig.ledger.session_lines[0]["role"] == "narrator"


# запрос к модели

def test_explore_request_uses_explore_tools_and_player_text(registry, cfg, tmp_path):
    adapter = scripted([text_step()])
    rig = make_rig(registry, cfg, tmp_path, adapter)
    rig.runner.play("Иду в лес")
    request = adapter.requests[0]
    assert tool_names(request) == {d["name"] for d in tool_set("explore")}
    assert state_of(request)["player_input"] == "Иду в лес"


def test_request_model_is_adapter_model(registry, cfg, tmp_path):
    adapter = scripted([text_step()])
    rig = make_rig(registry, cfg, tmp_path, adapter)
    rig.runner.play("a")
    assert adapter.requests[0].model == adapter.info().model


def test_world_text_goes_to_system_prompt(registry, cfg, tmp_path):
    adapter = scripted([text_step()])
    rig = make_rig(registry, cfg, tmp_path, adapter, world_text="Деревня Вейл у реки.")
    rig.runner.play("a")
    assert "Деревня Вейл у реки." in adapter.requests[0].system[1].text


def test_turn_does_not_call_adapter_count_tokens(registry, cfg, tmp_path):
    adapter = CountingAdapter(scripted([text_step(), text_step()]))
    rig = make_rig(registry, cfg, tmp_path, adapter)
    rig.runner.play("a")
    rig.runner.play("b")
    assert adapter.count_calls == 0


def test_recent_turns_reach_next_request(registry, cfg, tmp_path):
    adapter = scripted([text_step("Первый рассказ."), text_step()])
    rig = make_rig(registry, cfg, tmp_path, adapter)
    rig.runner.play("первый ввод")
    rig.runner.play("b")
    turns = state_of(adapter.requests[1])["recent_turns"]
    assert [t["narration"] for t in turns] == ["Первый рассказ."]


# abort: причины

NETWORK = [{"error": "transient", "message": "сеть"}] * 4
INVALID = [tools_step(BAD_CHECK)] * 3
# 13 раундов -- провал; с Л1 rounds даёт автоповтор, поэтому провал и в повторе: ещё 13
ROUNDS = [tools_step(flag_call(f"f{i}")) for i in range(26)]
REFUSAL = [{"stop": "refusal"}] * 2
FATAL = [{"error": "fatal", "message": "ключ отозван"}]
CASES = [
    ("network", NETWORK), ("invalid", INVALID), ("rounds", ROUNDS), ("refusal", REFUSAL),
    ("fatal", FATAL),
]


def failed(registry, cfg, tmp_path, steps):
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    before = dump(rig)
    result = rig.runner.play("Иду")
    return rig, before, result


@pytest.mark.parametrize(("reason", "steps"), CASES)
def test_failure_reason_and_no_commit(registry, cfg, tmp_path, reason, steps):
    _, _, result = failed(registry, cfg, tmp_path, steps)
    assert result.committed is False
    assert result.failure.reason == reason
    assert result.narration == ""


@pytest.mark.parametrize(("reason", "steps"), CASES)
def test_abort_leaves_bundle_byte_identical(registry, cfg, tmp_path, reason, steps):
    rig, before, _ = failed(registry, cfg, tmp_path, steps)
    assert dump(rig) == before


@pytest.mark.parametrize(("reason", "steps"), CASES)
def test_abort_marks_journal_aborted(registry, cfg, tmp_path, reason, steps):
    rig, _, result = failed(registry, cfg, tmp_path, steps)
    records = run_records(rig.journal, result.run_id)
    assert records
    assert {r["turn_status"] for r in records} == {"aborted"}


@pytest.mark.parametrize(("reason", "steps"), CASES)
def test_abort_returns_error_menu(registry, cfg, tmp_path, reason, steps):
    _, _, result = failed(registry, cfg, tmp_path, steps)
    assert result.menu == MENU


def test_network_failure_pauses_one_three_ten(registry, cfg, tmp_path):
    rig, _, _ = failed(registry, cfg, tmp_path, NETWORK)
    assert rig.sleeps == [1, 3, 10]


def test_three_transient_errors_then_success_commits(registry, cfg, tmp_path):
    steps = [{"error": "transient"}] * 3 + [text_step("Наконец-то ответ.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("a")
    assert result.committed is True
    assert rig.sleeps == [1, 3, 10]
    assert result.narration == "Наконец-то ответ."


def test_two_invalid_answers_then_success_commits(registry, cfg, tmp_path):
    steps = [tools_step(BAD_CHECK), tools_step(BAD_CHECK), text_step("Ну ладно.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    assert rig.runner.play("a").committed is True


def test_fatal_does_not_retry_or_sleep(registry, cfg, tmp_path):
    adapter = scripted(FATAL + [text_step()])
    rig = make_rig(registry, cfg, tmp_path, adapter)
    result = rig.runner.play("a")
    assert result.failure.reason == "fatal"
    assert len(adapter.requests) == 1
    assert rig.sleeps == []


def test_refusal_adds_hint_about_model_and_tone_and_tag(registry, cfg, tmp_path):
    _, _, result = failed(registry, cfg, tmp_path, REFUSAL)
    assert "tone" in result.hint
    assert "модел" in result.hint
    assert result.report_tags == ["refusal_retry", "refusal"]


def test_other_failures_have_no_tone_hint(registry, cfg, tmp_path):
    for _, steps in CASES:
        if steps is REFUSAL:
            continue
        _, _, result = failed(registry, cfg, tmp_path / str(id(steps)), steps)
        assert "tone" not in (result.hint or "")


def test_failure_after_state_change_rolls_back_inventory_and_rng(registry, cfg, tmp_path):
    # первый ответ меняет состояние (предмет, бросок), второй -- fatal: ничего не применено
    give = {
        "id": "gi", "name": "give_item",
        "input": {"type": "give_item", "item_id": "potion_of_healing", "qty": 2},
    }
    steps = [tools_step(give, skill_check_call(), flag_call("half_done"))] + FATAL
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    before = dump(rig)
    rng_before = rig.runner.bundle.world.rng
    result = rig.runner.play("a")
    assert result.committed is False
    assert dump(rig) == before
    assert rig.runner.bundle.world.rng == rng_before
    assert "half_done" not in rig.runner.bundle.world.flags


def test_deadly_damage_failure_leaves_hero_alive_after_abort(registry, cfg, tmp_path):
    steps = [tools_step(damage_call())] + FATAL
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    hp = rig.runner.bundle.heroes[0].creature.hp_current
    rig.runner.play("a")
    assert rig.runner.bundle.heroes[0].creature.hp_current == hp


def test_unexpected_exception_aborts_and_reraises(registry, cfg, tmp_path):
    from ai_dm.llm.mock import ScriptExhausted

    rig = make_rig(registry, cfg, tmp_path, scripted([]))
    before = dump(rig)
    with pytest.raises(ScriptExhausted):
        rig.runner.play("a")
    assert dump(rig) == before


def test_failed_turn_does_not_count_for_scene(registry, cfg, tmp_path):
    rig, _, _ = failed(registry, cfg, tmp_path, FATAL)
    assert rig.runner.bundle.session.current_scene.player_turns == 0
    assert rig.runner.bundle.session.turn_seq == 0


# «повторить»

def test_retry_gives_same_rolls_as_turn_without_failure(registry, cfg, tmp_path):
    good = [tools_step(skill_check_call()), text_step("Стражник кивает.")]
    # сбой после того, как бросок уже сделан на рабочей копии
    bad = [tools_step(skill_check_call())] + NETWORK
    rig = make_rig(registry, cfg, tmp_path / "a", scripted(bad))
    failed_result = rig.runner.play("Убеждаю")
    assert failed_result.committed is False
    rig.runner.set_adapter(scripted(good))
    retried = rig.runner.retry()
    reference = make_rig(registry, cfg, tmp_path / "b", scripted(good))
    reference.runner.play("Убеждаю")
    assert retried.committed is True
    assert core_dump(rig.runner.bundle) == core_dump(reference.runner.bundle)
    assert rig.runner.bundle.world.rng == reference.runner.bundle.world.rng


def test_retry_uses_new_run_id(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL))
    first = rig.runner.play("Иду")
    rig.runner.set_adapter(scripted([text_step("Дошли.")]))
    second = rig.runner.retry()
    assert second.run_id != first.run_id
    assert {r["turn_status"] for r in run_records(rig.journal, first.run_id)} == {"aborted"}
    assert {r["turn_status"] for r in run_records(rig.journal, second.run_id)} == {"committed"}


def test_retry_repeats_same_player_input(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL))
    rig.runner.play("Иду в Лес")
    adapter = scripted([text_step("Дошли.")])
    rig.runner.set_adapter(adapter)
    rig.runner.retry()
    assert state_of(adapter.requests[0])["player_input"] == "Иду в Лес"


def test_set_adapter_switches_request_model(registry, cfg, tmp_path):
    from game_kit import SONNET, ReactiveAdapter

    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL))
    rig.runner.play("a")
    other = ReactiveAdapter(model=SONNET)
    rig.runner.set_adapter(other)
    rig.runner.retry()
    assert other.requests[0].model == SONNET


def test_set_adapter_openai_provider_adds_rules_extra_even_for_non_openai_model(
    registry, cfg, tmp_path
):
    from game_kit import SONNET, ReactiveAdapter

    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL))
    rig.runner.play("a")
    other = ReactiveAdapter(provider="openai", model=SONNET)
    rig.runner.set_adapter(other)
    rig.runner.retry()
    assert rig.runner.builder.rules_extra
    assert other.requests[0].system[0].text.endswith(rig.runner.builder.rules_extra)


def test_set_adapter_anthropic_provider_has_no_rules_extra(registry, cfg, tmp_path):
    from game_kit import ReactiveAdapter

    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL))
    rig.runner.set_adapter(ReactiveAdapter(provider="anthropic"))
    assert rig.runner.builder.rules_extra == ""


# ход -> сейв -> загрузка -> следующий бросок

def test_save_load_next_roll_matches_continuous_play(registry, cfg, tmp_path):
    from ai_dm.persistence.store import load_slot, save_slot

    step_a = [tools_step(skill_check_call("a")), text_step("Первый.")]
    step_b = [tools_step(skill_check_call("b", skill="perception")), text_step("Второй.")]
    live = make_rig(registry, cfg, tmp_path / "live", scripted(step_a + step_b))
    live.runner.play("первый")
    save_slot(tmp_path, live.runner.bundle, "manual-t", saved_at=SAVED_AT)
    loaded = load_slot(tmp_path, "w1", "manual-t")
    assert loaded.world.rng == live.runner.bundle.world.rng
    resumed = make_rig(registry, cfg, tmp_path / "res", scripted(step_b), bundle=loaded)
    live.runner.play("второй")
    resumed.runner.play("второй")
    assert core_dump(resumed.runner.bundle) == core_dump(live.runner.bundle)
    assert resumed.runner.bundle.world.rng.draws > loaded.world.rng.draws


def test_turn_runs_on_copy_original_rng_matches_state(registry, cfg, tmp_path):
    # RNG хода собирается из world.rng: те же исходные данные -- те же броски
    steps = [tools_step(skill_check_call()), text_step()]
    one = make_rig(registry, cfg, tmp_path / "1", scripted(steps))
    two = make_rig(registry, cfg, tmp_path / "2", scripted(steps))
    one.runner.play("a")
    two.runner.play("a")
    assert one.runner.bundle.world.rng == two.runner.bundle.world.rng
    assert Rng.from_state(one.runner.bundle.world.rng).draws == one.runner.bundle.world.rng.draws


def test_tool_result_carries_roll_line_and_dc(registry, cfg, tmp_path):
    adapter = scripted([tools_step(skill_check_call()), text_step("Итог.")])
    rig = make_rig(registry, cfg, tmp_path, adapter)
    rig.runner.play("Убеждаю")
    block = adapter.requests[1].messages[-1].content[0]
    body = json.loads(block.content)
    assert body["result"]["dc"] == 15
    assert "СЛ 15" in body["log"][0]


# B3: run_id уникален между перезапусками

def test_run_id_differs_between_runners_with_same_clock_without_tag(registry, cfg, tmp_path):
    one = make_rig(registry, cfg, tmp_path, scripted([text_step()]), run_tag=None)
    two = make_rig(registry, cfg, tmp_path, scripted([text_step()]), run_tag=None)
    first = one.runner.play("a")
    second = two.runner.play("a")
    assert first.run_id != second.run_id
    assert len(run_records(two.journal, first.run_id)) == 1
    assert len(run_records(two.journal, second.run_id)) == 1


def test_fixed_run_tag_makes_run_ids_deterministic(registry, cfg, tmp_path):
    one = make_rig(registry, cfg, tmp_path / "a", scripted([text_step()]), run_tag="fix")
    two = make_rig(registry, cfg, tmp_path / "b", scripted([text_step()]), run_tag="fix")
    first = one.runner.play("a")
    second = two.runner.play("a")
    assert first.run_id == second.run_id
    assert "fix" in first.run_id


def test_different_run_tags_give_different_run_ids(registry, cfg, tmp_path):
    one = make_rig(registry, cfg, tmp_path, scripted([text_step()]), run_tag="aa")
    two = make_rig(registry, cfg, tmp_path, scripted([text_step()]), run_tag="bb")
    assert one.runner.play("a").run_id != two.runner.play("a").run_id


# B5: в сейве последние recent_turns_keep записей, окно промпта отдельно

def test_51st_turn_pushes_out_the_first(registry, cfg, tmp_path):
    from game_kit import ReactiveAdapter

    rig = make_rig(registry, cfg, tmp_path, ReactiveAdapter())
    for number in range(1, 52):
        rig.runner.play(f"ход {number}")
    records = rig.runner.bundle.memory.recent_turns
    assert len(records) == 50
    assert records[0].turn_seq == 2
    assert records[0].player_input == "ход 2"
    assert records[-1].turn_seq == 51
    assert rig.runner.bundle.session.turn_seq == 51


def test_prompt_window_stays_8_with_50_records(registry, cfg, tmp_path):
    from game_kit import ReactiveAdapter

    adapter = ReactiveAdapter()
    rig = make_rig(registry, cfg, tmp_path, adapter)
    for number in range(1, 52):
        rig.runner.play(f"ход {number}")
    turns = state_of(adapter.requests[-1])["recent_turns"]
    assert [t["turn_seq"] for t in turns] == list(range(43, 51))


def test_recent_turns_keep_comes_from_config(registry, cfg, tmp_path):
    from game_kit import ReactiveAdapter

    rig = make_rig(registry, cfg, tmp_path, ReactiveAdapter())
    rig.runner.app_cfg.master.recent_turns_keep = 3
    for number in range(1, 6):
        rig.runner.play(f"ход {number}")
    assert [r.turn_seq for r in rig.runner.bundle.memory.recent_turns] == [3, 4, 5]


# B1: смерть героя вне боя

def test_hero_death_outside_combat_does_not_close_scene_or_autosave(registry, cfg, tmp_path):
    from slots_kit import list_slots

    bundle = make_bundle(registry)
    bundle.heroes[0].creature.hp_max = 1
    bundle.heroes[0].creature.hp_current = 1
    steps = [tools_step(damage_call()), text_step("Огонь поглотил вас.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)
    result = rig.runner.play("Прыгаю в огонь")
    assert result.hero_dead is True
    assert saved_close_reason(tmp_path, "w1") is None
    assert rig.runner.bundle.session.current_scene.closed_reason is None
    assert list_slots(tmp_path, "w1") == []


# D7: итоги сцены и главы из TurnContext

def test_end_scene_summary_reaches_turn_result(registry, cfg, tmp_path):
    from game_kit import end_scene_call

    call = end_scene_call(summary="Герой договорился со стражей.")
    steps = [tools_step(call), text_step("Конец.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    result = rig.runner.play("закончим")
    assert result.scene_summary == "Герой договорился со стражей."


def test_turn_without_summary_has_none(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step()]))
    result = rig.runner.play("a")
    assert result.scene_summary is None
    assert result.chapter_title is None


# P3: бюджет контекста в ходе, meta и тег context_overflow

def narrator_records(rig):
    return [r for r in rig.journal.read_records() if r["role"] == "narrator"]


def test_roomy_turn_has_meta_without_overflow_tag(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step()]))
    result = rig.runner.play("a")
    record = narrator_records(rig)[0]
    assert record["meta"]["context"]["raised"] is False
    assert record["meta"]["context"]["overflow"] is False
    assert record["report_tags"] == []
    assert "context_overflow" not in result.report_tags


def test_overflow_turn_has_tag_in_journal_and_result(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step()]))
    rig.app_cfg.master.context_cap = 1
    result = rig.runner.play("a")
    record = narrator_records(rig)[0]
    assert record["meta"]["context"]["raised"] is True
    assert record["report_tags"] == ["context_overflow"]
    assert result.report_tags == ["context_overflow"]
    assert result.committed is True


def test_overflow_tag_is_once_with_several_tool_rounds(registry, cfg, tmp_path):
    steps = [
        tools_step(flag_call("a", "c1")), tools_step(flag_call("b", "c2")), text_step("Конец."),
    ]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    rig.app_cfg.master.context_cap = 1
    result = rig.runner.play("a")
    assert result.report_tags.count("context_overflow") == 1
    assert result.requests == ["set_flag", "set_flag"]


def test_journal_meta_has_budget_and_dropped(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step(), text_step()]))
    rig.app_cfg.master.context_cap = 1
    rig.runner.play("a")
    rig.runner.play("b")
    meta = narrator_records(rig)[1]["meta"]["context"]
    assert meta["cap"] == 1
    assert meta["budget"] == 800_000
    assert meta["estimate"] > 1


def test_meta_has_api_tokens_from_usage(registry, cfg, tmp_path):
    usage = {"input": 100, "output": 5, "cache_read": 20, "cache_write": 7}
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step() | {"usage": usage}]))
    rig.runner.play("a")
    assert narrator_records(rig)[0]["meta"]["context"]["api_tokens"] == 127


def test_turn_with_dropped_turns_replays_without_divergence(registry, cfg, tmp_path):
    from ai_dm.llm.replay import ReplayAdapter

    live = make_rig(registry, cfg, tmp_path / "live", scripted([text_step()] * 4))
    live.app_cfg.master.context_cap = 1
    live.app_cfg.master.recent_turns_floor = 1
    for number in range(4):
        live.runner.play(f"ход {number}")
    assert narrator_records(live)[-1]["meta"]["context"]["dropped"]
    replay = ReplayAdapter(live.journal.read_records(), role="narrator")
    again = make_rig(
        registry, cfg, tmp_path / "again", replay, model="claude-opus-5-5",
    )
    again.app_cfg.master.context_cap = 1
    again.app_cfg.master.recent_turns_floor = 1
    for number in range(4):
        assert again.runner.play(f"ход {number}").committed is True


# П2 ДН: ход без сдвига часов мастером = +turn_s (15 минут)

TICK = 900
REST_CALL = {"id": "r1", "name": "rest", "input": {"type": "rest", "kind": "long"}}


def clock_after(registry, cfg, tmp_path, steps, now_s=0):
    bundle = make_bundle(registry)
    bundle.world.clock.advance(now_s)
    rig = make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)
    result = rig.runner.play("Иду")
    return rig, result


def test_plain_turn_adds_a_quarter_hour(registry, cfg, tmp_path):
    rig, result = clock_after(registry, cfg, tmp_path, [text_step("Тихо.")])
    assert result.committed is True
    assert rig.runner.bundle.world.clock.now_s == TICK


def test_tick_comes_from_config(registry, cfg, tmp_path):
    cfg2 = cfg.model_copy(deep=True)
    cfg2.time.turn_s = 120
    rig, _ = clock_after(registry, cfg2, tmp_path, [text_step("Тихо.")])
    assert rig.runner.bundle.world.clock.now_s == 120


def test_tool_turn_without_time_call_adds_a_quarter_hour(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("met")), text_step("Тихо.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps)
    assert rig.runner.bundle.world.clock.now_s == TICK


def test_tick_moves_day_part_over_the_boundary(registry, cfg, tmp_path):
    from ai_dm.rules.time_ops import day_part

    start = 17 * 3600 + 50 * 60
    before = day_part(start, cfg)
    rig, _ = clock_after(registry, cfg, tmp_path, [text_step("Тихо.")], now_s=start)
    now = rig.runner.bundle.world.clock.now_s
    assert now == start + TICK
    assert now % 86400 == 18 * 3600 + 5 * 60
    assert day_part(now, cfg) != before


def test_two_turns_tick_twice(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Раз."), text_step("Два.")]))
    rig.runner.play("a")
    rig.runner.play("b")
    assert rig.runner.bundle.world.clock.now_s == 2 * TICK


def test_travel_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(advance_call(travel_to="forest")), text_step("Лес.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps)
    assert rig.runner.bundle.world.clock.now_s == 3600


def test_hour_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(advance_call(category="hour")), text_step("Час.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps)
    assert rig.runner.bundle.world.clock.now_s == 3600


def test_until_morning_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(advance_call(until="morning")), text_step("Утро.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps, now_s=2 * 3600)
    assert rig.runner.bundle.world.clock.now_s == 6 * 3600


def test_rest_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(REST_CALL), text_step("Сон.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps)
    assert rig.runner.bundle.world.clock.now_s == cfg.time.long_rest_s


def test_rejected_advance_time_still_ticks(registry, cfg, tmp_path):
    steps = [tools_step(advance_call(travel_to="nowhere")), text_step("Никуда.")]
    rig, result = clock_after(registry, cfg, tmp_path, steps)
    assert result.committed is True
    assert rig.runner.bundle.world.clock.now_s == TICK


def test_start_combat_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(start_combat_call()), text_step("Гоблины бросаются на вас.")]
    rig = make_rig(registry, cfg, tmp_path, script_then_react(steps))
    assert rig.runner.play("Иду").committed is True
    assert rig.runner.bundle.session.active_combat is not None
    assert rig.runner.bundle.world.clock.now_s == 0


def test_combat_turn_has_no_tick(registry, cfg, tmp_path):
    steps = [tools_step(start_combat_call()), text_step("Гоблины бросаются на вас.")]
    rig = make_rig(registry, cfg, tmp_path, script_then_react(steps))
    rig.runner.play("Иду")
    result = drive(rig.runner, attack_or_move_number, limit=1)[0]
    assert result.committed is True
    assert rig.runner.bundle.world.clock.now_s < TICK


def test_rejected_start_combat_still_ticks(registry, cfg, tmp_path):
    call = start_combat_call()
    call["input"]["enemies"][0]["monster_id"] = "no_such_monster"
    steps = [tools_step(call), text_step("Никого нет.")]
    rig, result = clock_after(registry, cfg, tmp_path, steps)
    assert result.committed is True
    assert "start_combat" not in result.requests
    assert rig.runner.bundle.session.active_combat is None
    assert rig.runner.bundle.world.clock.now_s == TICK


def test_combat_started_and_ended_in_one_turn_has_no_tick(registry, cfg, tmp_path, monkeypatch):
    import ai_dm.game.turn as turn_module

    def instant_end(ctx, session, run_id, world_text):
        ctx.bundle.session.active_combat = None
        return []

    monkeypatch.setattr(turn_module.combat_flow, "start_fight", instant_end)
    steps = [tools_step(start_combat_call()), text_step("Всё кончилось.")]
    rig, result = clock_after(registry, cfg, tmp_path, steps)
    assert result.requests == ["start_combat"]
    assert rig.runner.bundle.session.active_combat is None
    assert rig.runner.bundle.world.clock.now_s == 0


def test_auto_retry_ticks_once(registry, cfg, tmp_path):
    steps = [tools_step(flag_call("a")), text_step("Ок."), tools_step(flag_call("a")),
             text_step("Ты идёшь по тихой улице Вейла, и ветер несёт запах дыма из труб, "
                       "а в окнах гаснут огни.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    rig.runner.app_cfg.master.min_narration_chars = 80
    result = rig.runner.play("Иду")
    assert result.committed is True
    assert result.report_tags == ["short_retry"]
    assert rig.runner.bundle.world.clock.now_s == TICK


def test_failed_turn_does_not_move_the_clock(registry, cfg, tmp_path):
    rig, _, result = failed(registry, cfg, tmp_path, FATAL)
    assert result.committed is False
    assert rig.runner.bundle.world.clock.now_s == 0


def test_tick_does_not_wait_for_repeat_hour_guard(registry, cfg, tmp_path):
    # тик не пишет «Время идёт» в ленту хода, поэтому час после тик-хода не считается повтором
    steps = [text_step("Тихо."), tools_step(advance_call(category="hour")), text_step("Час.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps))
    rig.runner.play("a")
    result = rig.runner.play("b")
    assert result.requests == ["advance_time"]
    assert rig.runner.bundle.world.clock.now_s == TICK + 3600


def test_end_scene_turn_gets_tick_before_the_boundary(registry, cfg, tmp_path):
    steps = [tools_step(end_scene_call()), text_step("Конец.")]
    rig, _ = clock_after(registry, cfg, tmp_path, steps)
    assert rig.runner.bundle.world.clock.now_s == TICK


# шаг 255: чистка истёкших seconds после сдвига часов в attempt (docs/plan-255.md, «Тесты»)

def expiring_effect(effect_id, value, kind="buff"):
    from ai_dm.state.creature import ActiveEffect, Expiry

    return ActiveEffect(
        id=effect_id, source="x", kind=kind, expires=Expiry(kind="seconds", value=value)
    )


def test_tick_turn_purges_effect_and_condition_that_expire_with_the_tick(registry, cfg, tmp_path):
    from ai_dm.state.creature import AppliedCondition, Expiry

    bundle = make_bundle(registry)
    creature = bundle.heroes[0].creature
    creature.active_effects = [expiring_effect("elixir", TICK), expiring_effect("later", TICK + 1)]
    creature.conditions = [
        AppliedCondition(id="invisible", source="x", expires=Expiry(kind="seconds", value=TICK))
    ]
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Тихо.")]), bundle=bundle)
    rig.runner.play("Иду")
    hero = rig.runner.bundle.heroes[0]
    assert ([e.id for e in hero.creature.active_effects], hero.creature.conditions) == (
        ["later"], [],
    )


def test_tick_turn_aid_reverts_with_log_and_elixir_is_purged(registry, cfg, tmp_path):
    from ai_dm.rules.healing import grant_max_hp

    bundle = make_bundle(registry)
    creature = bundle.heroes[0].creature
    base = creature.hp_max
    creature.hp_current = base
    grant_max_hp(creature, "aid", "hero", 5, TICK)
    creature.active_effects.append(expiring_effect("elixir", TICK))
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Тихо.")]), bundle=bundle)
    result = rig.runner.play("Иду")
    hero = rig.runner.bundle.heroes[0]
    assert any(line.startswith("Помощь кончилась:") for line in result.lines)
    assert (hero.creature.hp_max, hero.creature.hp_current) == (base, base)
    assert hero.creature.active_effects == []


def test_travel_turn_purges_effect_expired_by_the_trip(registry, cfg, tmp_path):
    bundle = make_bundle(registry)
    bundle.heroes[0].creature.active_effects = [expiring_effect("elixir", 3000)]
    steps = [tools_step(advance_call(travel_to="forest")), text_step("Лес.")]
    rig = make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)
    rig.runner.play("Иду")
    assert rig.runner.bundle.heroes[0].creature.active_effects == []


def test_failed_turn_keeps_expired_entries_in_bundle(registry, cfg, tmp_path):
    bundle = make_bundle(registry)
    bundle.heroes[0].creature.active_effects = [expiring_effect("elixir", 0)]
    rig = make_rig(registry, cfg, tmp_path, scripted(FATAL), bundle=bundle)
    result = rig.runner.play("Иду")
    assert result.committed is False
    assert [e.id for e in rig.runner.bundle.heroes[0].creature.active_effects] == ["elixir"]


def test_invisibility_without_concentration_ends_by_clock_silently(
    registry, cfg, tmp_path, monkeypatch
):
    from test_utility_spells import wiz
    from test_wizard_rest_cast import cast

    monkeypatch.setattr(registry.get("spell", "invisibility"), "concentration", False)
    bundle = wiz(registry, "invisibility")
    cast(registry, cfg, bundle, "invisibility")
    hero = bundle.heroes[0]
    assert [c.id for c in hero.creature.conditions] == ["invisible"]
    until = hero.creature.conditions[0].expires.value
    bundle.world.clock.advance(until)
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Тихо.")]), bundle=bundle)
    result = rig.runner.play("Иду")
    assert rig.runner.bundle.heroes[0].creature.conditions == []
    assert not any("евидим" in line for line in result.lines)


def test_exploration_turn_with_start_combat_keeps_expired_minion_until_after_fight(
    registry, cfg, tmp_path
):
    from ai_dm.state.hero import Minion

    bundle = make_bundle(registry)
    bundle.heroes[0].minions = [
        Minion(monster_id="skeleton", spell_id="animate_dead", hp_current=9, until_s=0)
    ]
    steps = [tools_step(start_combat_call()), text_step("Гоблины бросаются на вас.")]
    rig = make_rig(registry, cfg, tmp_path, script_then_react(steps), bundle=bundle)
    assert rig.runner.play("Иду").committed is True
    assert rig.runner.bundle.session.active_combat is not None
    assert [m.hp_current for m in rig.runner.bundle.heroes[0].minions] == [9]
    assert not any(
        p.ref.startswith("minion:") for p in rig.runner.bundle.session.active_combat.participants
    )


# шаг 266, П1: пул напряжения в ходе (docs/plan-266.md, «Тесты» П1).
# Ожидаемо: TurnRunner.explore_turn зовёт tension.tick(ctx) до рассказчика; строки броска
# («Решения» п. 18) и эффекта (Р15) -- в result.lines; result.lost_s -- секунды, потерянные от
# осложнения; attempt: четверть часа хода считается от start_s + result.lost_s; блок рассказчику --
# state["tension"] (текст осложнения и note, признак «гарнизон настороже»).

HIT = [3, 1, 5, 2, 6, 4]


@pytest.fixture
def cfg(cfg):
    # cfg сессионный: тесты пула правят cfg.tension -- у каждого теста своя копия
    return cfg.model_copy(deep=True)


ROLL_LINE = "[отладка] Бросок напряжения 6к6: 3, 1, 5, 2, 6, 4 — осложнение: "


class PoolRng(Rng):
    def __init__(self, d6=(), d10=()):
        super().__init__(1)
        self.d6 = list(d6)
        self.d10 = list(d10)

    def randbelow(self, n):
        queue = {6: self.d6, 10: self.d10}.get(n)
        if queue:
            return queue.pop(0) - 1
        return super().randbelow(n)


def pool_rig(
    registry, cfg, tmp_path, monkeypatch, steps, *, d6=HIT, d10=(), table=(), place=(),
    debug=False, dice=5, now=900, alert=False,
):
    # герой во враждебном «Вейле»; пул на 5 кубиках, прошёл шаг -- шестой, бросок; кости по сценарию
    import ai_dm.game.turn as turn_module
    from ai_dm.content.models.complications import Complication
    from ai_dm.state.world import Tension

    class StubRng:
        @staticmethod
        def from_state(state):
            return PoolRng(d6=list(d6), d10=list(d10))

    monkeypatch.setattr(turn_module, "Rng", StubRng)
    cfg.tension.complications = [Complication(**entry) for entry in table]
    bundle = make_bundle(registry)
    vale = bundle.world.locations["vale"]
    vale.hostile = True
    vale.complications = [Complication(**entry) for entry in place]
    vale.tension = Tension(dice=dice, since_s=0, alert=alert)
    bundle.world.clock.advance(now)
    bundle.world.settings["debug"] = debug
    return make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)


def block_text(rig):
    return json.dumps(state_of(rig.adapter.requests[0]).get("tension"), ensure_ascii=False)


def play_pool(registry, cfg, tmp_path, monkeypatch, steps=None, **kwargs):
    steps = steps or [text_step("Тихо.")]
    rig = pool_rig(registry, cfg, tmp_path, monkeypatch, steps, **kwargs)
    return rig, rig.runner.play("Иду")


def test_pool_roll_line_in_the_feed_with_debug(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Свет гаснет: факел или лампа чадит и меркнет"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=True)
    assert ROLL_LINE + "Свет гаснет: факел или лампа чадит и меркнет" in result.lines


def test_pool_roll_line_without_one_says_no_complication(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(
        registry, cfg, tmp_path, monkeypatch, d6=[3, 2, 5, 2, 6, 4], debug=True,
    )
    assert "[отладка] Бросок напряжения 6к6: 3, 2, 5, 2, 6, 4 — без осложнения" in result.lines


def test_pool_roll_line_with_empty_tables(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, debug=True)
    assert ROLL_LINE + "текст за рассказчиком" in result.lines


def test_new_die_without_a_roll_gives_no_roll_line(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, dice=2, debug=True)
    assert [line for line in result.lines if "Бросок напряжения" in line] == []


def test_roll_line_is_absent_without_debug(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Свет гаснет"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=False)
    assert [line for line in result.lines if "[отладка]" in line] == []


def test_normal_play_feed_has_no_pool_words_or_numbers(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Свет гаснет"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    text = "\n".join(result.lines).lower()
    assert "напряжени" not in text
    assert "6к6" not in text
    assert "/6" not in text


# запись и пак рассказчика

NOTE_RECORD = (
    "случилось сейчас: опиши по факту, не отменяй и не смягчай; всё положенное движок уже "
    "применил — damage и advance_time за это не зови"
)
NOTE_INVENT = (
    "случилось сейчас: придумай досаду сам — не смерть и не бой с нуля; не отменяй и не смягчай"
)


def note_of(rig):
    return state_of(rig.adapter.requests[0])["tension"]["complication"]["note"]


def test_complication_text_and_note_reach_the_narrator(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Свет гаснет: факел или лампа чадит и меркнет"}]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert "Свет гаснет: факел или лампа чадит и меркнет" in block_text(rig)
    assert note_of(rig) == NOTE_RECORD
    assert "придумай досаду" not in block_text(rig)


def test_note_of_a_time_record_is_the_record_note(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert note_of(rig) == NOTE_RECORD
    assert "придумай досаду" not in block_text(rig)


def test_note_of_a_skipped_damage_is_the_record_note(registry, cfg, tmp_path, monkeypatch):
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Тихо.")], d10=[7], table=damage_table(),
    )
    rig.runner.bundle.heroes[0].creature.hp_current = 1
    rig.runner.play("Иду")
    assert note_of(rig) == NOTE_RECORD
    assert "придумай досаду" not in block_text(rig)


def test_debug_roll_line_comes_before_the_damage_line(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(
        registry, cfg, tmp_path, monkeypatch, d10=[7], table=damage_table(), debug=True,
    )
    lines = result.lines
    roll = next(i for i, line in enumerate(lines) if "Бросок напряжения" in line)
    damage = next(i for i, line in enumerate(lines) if "Урон (опасность)" in line)
    assert roll < damage


def test_debug_roll_line_comes_before_the_lost_time_line(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=True)
    lines = result.lines
    roll = next(i for i, line in enumerate(lines) if "Бросок напряжения" in line)
    assert roll < lines.index("Прошло минут: 10.")


def test_location_table_text_wins_in_the_narrator_block(registry, cfg, tmp_path, monkeypatch):
    rig, _ = play_pool(
        registry, cfg, tmp_path, monkeypatch, table=[{"text": "Общая"}], place=[{"text": "Своя"}],
    )
    assert "Своя" in block_text(rig)
    assert "Общая" not in block_text(rig)


def test_empty_tables_tell_the_narrator_to_invent_it(registry, cfg, tmp_path, monkeypatch):
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch)
    block = state_of(rig.adapter.requests[0])["tension"]["complication"]
    assert block["note"] == NOTE_INVENT
    assert "text" not in block
    assert "effect" not in block
    assert "не зови" not in block_text(rig)
    assert "всё положенное движок уже применил" not in block_text(rig)


def test_no_complication_block_has_only_the_stage(registry, cfg, tmp_path, monkeypatch):
    rig, _ = play_pool(
        registry, cfg, tmp_path, monkeypatch, d6=[3, 2, 5, 2, 6, 4], table=[{"text": "Свет"}],
    )
    assert "придумай" not in block_text(rig)
    assert "Свет" not in block_text(rig)


def test_alert_sign_stays_on_every_turn_in_the_zone(registry, cfg, tmp_path, monkeypatch):
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Раз."), text_step("Два.")], dice=0,
        now=0, alert=True,
    )
    rig.runner.play("a")
    rig.runner.play("b")
    blocks = [state_of(request).get("tension") for request in rig.adapter.requests]
    texts = [json.dumps(block, ensure_ascii=False) for block in blocks]
    assert all("гарнизон настороже" in text for text in texts)


# эффекты

def test_time_effect_does_not_eat_the_turn_quarter_hour(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert rig.runner.bundle.world.clock.now_s == 900 + 600 + TICK


def test_time_effect_with_300_seconds_from_config(registry, cfg, tmp_path, monkeypatch):
    cfg.tension.lost_time_s = 300
    table = [{"text": "Обвал", "effect": "time"}]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert rig.runner.bundle.world.clock.now_s == 900 + 300 + TICK


def test_narrator_time_shift_cancels_the_quarter_hour(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    steps = [tools_step(advance_call(category="hour")), text_step("Час.")]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, steps=steps, table=table)
    assert rig.runner.bundle.world.clock.now_s == 900 + 600 + 3600


def test_time_effect_line_in_normal_feed(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert "Прошло минут: 10." in result.lines


def test_time_effect_tail_in_debug_line(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Обвал", "effect": "time"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=True)
    assert ROLL_LINE + "Обвал; эффект: потеряно 10 мин" in result.lines


def damage_table():
    return [{"text": "Газ", "effect": "damage", "damage_type": "poison"}]


def test_damage_effect_line_in_normal_feed(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, d10=[7], table=damage_table())
    assert "Урон (опасность): 1d10 (7) ядовитый" in "\n".join(result.lines)


def test_damage_effect_hurts_the_hero_on_commit(registry, cfg, tmp_path, monkeypatch):
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, d10=[7], table=damage_table())
    assert rig.runner.bundle.heroes[0].creature.hp_current == 193


def test_damage_effect_tail_in_debug_line(registry, cfg, tmp_path, monkeypatch):
    _, result = play_pool(
        registry, cfg, tmp_path, monkeypatch, d10=[7], table=damage_table(), debug=True,
    )
    assert ROLL_LINE + "Газ; эффект: урон 7" in result.lines


def test_damage_effect_in_the_narrator_block_has_damage_and_rest(
    registry, cfg, tmp_path, monkeypatch,
):
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, d10=[7], table=damage_table())
    text = block_text(rig)
    assert "7" in text
    assert "193" in text


def test_floor_line_when_damage_would_kill(registry, cfg, tmp_path, monkeypatch):
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Тихо.")], d10=[7], table=damage_table(),
    )
    rig.runner.bundle.heroes[0].creature.hp_current = 4
    result = rig.runner.play("Иду")
    assert "Урон не добивает: остаётся 1 HP" in result.lines
    assert rig.runner.bundle.heroes[0].creature.hp_current == 1


def test_skipped_effect_for_a_hero_with_one_hp_in_debug_line(registry, cfg, tmp_path, monkeypatch):
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Тихо.")], d10=[7],
        table=damage_table(), debug=True,
    )
    rig.runner.bundle.heroes[0].creature.hp_current = 1
    result = rig.runner.play("Иду")
    assert ROLL_LINE + "Газ; эффект пропущен" in result.lines
    assert "Газ" in block_text(rig)


def test_alert_effect_has_no_line_in_normal_feed(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Шум", "effect": "alert"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert result.lines == []


def test_alert_effect_tail_in_debug_line(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Шум", "effect": "alert"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=True)
    assert ROLL_LINE + "Шум; эффект: гарнизон настороже" in result.lines


def test_alert_effect_is_saved_in_the_zone(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Шум", "effect": "alert"}]
    rig, _ = play_pool(registry, cfg, tmp_path, monkeypatch, table=table)
    assert rig.runner.bundle.world.locations["vale"].tension.alert is True


def test_record_without_effect_has_no_effect_tail(registry, cfg, tmp_path, monkeypatch):
    table = [{"text": "Свет гаснет"}]
    _, result = play_pool(registry, cfg, tmp_path, monkeypatch, table=table, debug=True)
    assert ROLL_LINE + "Свет гаснет" in result.lines


# автоповтор

def test_second_attempt_gives_the_same_pool_roll_and_effect(registry, cfg, tmp_path, monkeypatch):
    from ai_dm.game.turn import TurnResult

    table = [{"text": "Обвал", "effect": "time"}]
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Раз."), text_step("Два.")], table=table,
    )
    result = TurnResult("run-x")
    first, _, _ = rig.runner.attempt("Иду", "run-x", result)
    second, _, _ = rig.runner.attempt("Иду", "run-x", result)
    assert result.lost_s == 600
    assert first.world.clock.now_s == second.world.clock.now_s == 900 + 600 + TICK
    assert first.world.locations["vale"].tension == second.world.locations["vale"].tension


def test_pool_lines_are_appended_to_lines_already_in_the_result(
    registry, cfg, tmp_path, monkeypatch
):
    from ai_dm.game.turn import TurnResult

    table = [{"text": "Свет гаснет"}]
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, [text_step("Раз.")], table=table, debug=True,
    )
    result = TurnResult("run-x")
    result.lines = ["раньше"]
    rig.runner.attempt("Иду", "run-x", result)
    assert result.lines[0] == "раньше"
    assert ROLL_LINE + "Свет гаснет" in result.lines


# шаг 266, П2: безрассудство в ходу (docs/plan-266.md, «Тесты» П2; «Решения» п. 26, 29, 35).
# Ожидаемо: desperate-проверка и reckless_action бросают пул один раз за ход; строки эффекта и
# строка отладки -- в log решения: в result.lines все, в result.outcomes -- без «[отладка]».

SHIFT = "Что-то сдвинулось: скрип, осыпь, щелчок за спиной"
RECKLESS_ROLL = (
    f"[отладка] Бросок напряжения 3к6: 3, 1, 5 — осложнение: {SHIFT}; эффект: потеряно 10 мин"
)


def desperate_call(call_id="dc-1"):
    return {
        "id": call_id, "name": "skill_check",
        "input": {
            "type": "skill_check", "skill": "persuasion", "category": "medium",
            "position": "desperate",
        },
    }


def reckless_call(call_id="rk-1"):
    return {
        "id": call_id, "name": "reckless_action",
        "input": {"type": "reckless_action", "cause": "выбил дверь"},
    }


def reckless_turn(registry, cfg, tmp_path, monkeypatch, call, *, debug=False, table=None, **kw):
    # пул на 2 кубиках, часы на нуле: на старте хода броска нет, бросок -- от безрассудства
    table = [{"text": SHIFT, "effect": "time"}] if table is None else table
    steps = kw.pop("steps", [tools_step(call), text_step("Итог.")])
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, steps, d6=[3, 1, 5], dice=2, now=0, table=table,
        debug=debug, **kw,
    )
    return rig, rig.runner.play("Иду")


@pytest.mark.parametrize("call", [desperate_call(), reckless_call()], ids=["check", "action"])
def test_reckless_time_effect_line_is_in_the_feed_and_outcomes(
    registry, cfg, tmp_path, monkeypatch, call,
):
    _, result = reckless_turn(registry, cfg, tmp_path, monkeypatch, call)
    assert "Прошло минут: 10." in result.lines
    assert "Прошло минут: 10." in result.outcomes


@pytest.mark.parametrize("call", [desperate_call(), reckless_call()], ids=["check", "action"])
def test_reckless_time_effect_does_not_eat_the_turn_quarter_hour(
    registry, cfg, tmp_path, monkeypatch, call,
):
    rig, _ = reckless_turn(registry, cfg, tmp_path, monkeypatch, call)
    assert rig.runner.bundle.world.clock.now_s == 600 + TICK


def test_reckless_debug_line_comes_before_the_effect_line(registry, cfg, tmp_path, monkeypatch):
    _, result = reckless_turn(
        registry, cfg, tmp_path, monkeypatch, desperate_call(), debug=True,
    )
    assert RECKLESS_ROLL in result.lines
    assert result.lines.index(RECKLESS_ROLL) < result.lines.index("Прошло минут: 10.")


def test_reckless_action_debug_line_comes_before_the_effect_line(
    registry, cfg, tmp_path, monkeypatch,
):
    _, result = reckless_turn(registry, cfg, tmp_path, monkeypatch, reckless_call(), debug=True)
    assert result.lines.index(RECKLESS_ROLL) < result.lines.index("Прошло минут: 10.")


def test_reckless_debug_line_does_not_reach_outcomes(registry, cfg, tmp_path, monkeypatch):
    _, result = reckless_turn(
        registry, cfg, tmp_path, monkeypatch, desperate_call(), debug=True,
    )
    assert RECKLESS_ROLL in result.lines
    assert [line for line in result.outcomes if "[отладка]" in line] == []
    assert [line for line in result.outcomes if "Бросок напряжения" in line] == []


@pytest.mark.parametrize("call", [desperate_call(), reckless_call()], ids=["check", "action"])
def test_reckless_roll_line_is_absent_without_debug(registry, cfg, tmp_path, monkeypatch, call):
    _, result = reckless_turn(registry, cfg, tmp_path, monkeypatch, call)
    everything = "\n".join(result.lines + result.outcomes)
    assert "[отладка]" not in everything
    assert "напряжени" not in everything.lower()
    assert "3к6" not in everything


def test_reckless_cause_does_not_reach_the_feed(registry, cfg, tmp_path, monkeypatch):
    _, result = reckless_turn(registry, cfg, tmp_path, monkeypatch, reckless_call(), debug=True)
    assert "выбил дверь" not in "\n".join(result.lines)


def test_reckless_damage_line_is_in_the_feed(registry, cfg, tmp_path, monkeypatch):
    _, result = reckless_turn(
        registry, cfg, tmp_path, monkeypatch, desperate_call(), d10=[7], table=damage_table(),
    )
    assert "Урон (опасность): 1d10 (7) ядовитый" in "\n".join(result.lines)


def test_reckless_complication_is_the_start_of_turn_one_when_both_happen(
    registry, cfg, tmp_path, monkeypatch,
):
    # на старте хода полный пул -- бросок, осложнение из пака; безрассудство его не затирает
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch,
        [tools_step(reckless_call()), text_step("Итог.")], d6=HIT + [1], dice=5, now=900,
        table=[{"text": "Старт"}],
    )
    rig.runner.play("Иду")
    assert "Старт" in json.dumps(
        state_of(rig.adapter.requests[0]).get("tension"), ensure_ascii=False,
    )
    assert rig.runner.bundle.world.locations["vale"].tension.ticks == 2


def test_floor_line_after_a_bare_reckless_complication(registry, cfg, tmp_path, monkeypatch):
    steps = [
        tools_step(reckless_call(), damage_call("dm-1", severity="nuisance")), text_step("Итог."),
    ]
    rig = pool_rig(
        registry, cfg, tmp_path, monkeypatch, steps, d6=[3, 1, 5], d10=[7], dice=2, now=0,
        table=[],
    )
    rig.runner.bundle.heroes[0].creature.hp_current = 4
    result = rig.runner.play("Иду")
    assert rig.runner.bundle.heroes[0].creature.hp_current == 1
    assert "Урон не добивает: остаётся 1 HP" in result.lines


def test_recording_keeps_debug_lines_in_the_feed_but_not_in_outcomes(registry, cfg, tmp_path):
    from ai_dm.game.turn import TurnResult
    from ai_dm.protocol.decision import Decision

    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Тихо.")]))
    result = TurnResult("run-x")
    log = ["[отладка] Ловушка: яма", "Герой осторожен"]
    execute = rig.runner.recording(
        result, lambda ctx, request: Decision(status="accepted", log=list(log)),
    )
    execute(None, req("set_flag", name="f", value="true"))
    assert result.lines == log
    assert result.outcomes == ["Герой осторожен"]


# шаг 267, П2: слух -- блок reprisal во входе рассказчика (docs/plan-267.md, «Тесты» 18).
# Контракт: explore_turn после tension.tick зовёт reprisal.hint(ctx); созревшая запись (kind не
# None, hinted False) даёт блок state["reprisal"] один раз: ключи owner (имя), kind, note,
# place (только подмога), owner_dead (только True); подмога после слуха снимается, засада ждёт
# с hinted=True. Ход идёт на копии: сорванный ход блока не тратит.

def hint_rig(registry, cfg, tmp_path, steps, *, kind="reinforce", owner="pact", grok="alive"):
    from ai_dm.state.world import Faction, GarrisonEntry, Location, Reprisal

    bundle = make_bundle(registry)
    world = bundle.world
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")
    world.npcs["aldric"].status = grok
    world.locations["lodge"] = Location(id="lodge", name="Сторожка", hostile=True, owner="pact")
    world.reprisals = [Reprisal(
        owner=owner, cause="garrison", source_id="forest", ripe_s=0, kind=kind,
        target_id="lodge" if kind == "reinforce" else None,
        troop=[GarrisonEntry(monster_id="goblin_warrior", count=3)],
        gone_s=10**9 if kind == "ambush" else None,
    )]
    return make_rig(registry, cfg, tmp_path, scripted(steps), bundle=bundle)


def reprisal_block(rig, index=0):
    return state_of(rig.adapter.requests[index]).get("reprisal")


def test_ripened_reinforcement_gives_the_narrator_a_reprisal_block(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")])
    rig.runner.play("Иду")
    block = reprisal_block(rig)
    assert block["owner"] == "Хранители Пакта"
    assert block["kind"] == "reinforce"
    assert block["place"] == "Сторожка"
    assert block["note"] == "хозяин стянул подмогу в это место"


def test_reprisal_block_of_a_faction_owner_has_no_owner_dead_key(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")])
    rig.runner.play("Иду")
    assert "owner_dead" not in reprisal_block(rig)


def test_two_ripe_records_give_the_block_of_the_first_then_the_second_next_turn(
    registry, cfg, tmp_path
):
    from ai_dm.state.world import Reprisal

    rig = hint_rig(registry, cfg, tmp_path, [text_step("Раз."), text_step("Два.")])
    world = rig.runner.bundle.world
    world.reprisals.append(Reprisal(
        owner="aldric", cause="garrison", source_id="forest", ripe_s=0, kind="ambush",
        gone_s=10**9,
    ))
    rig.runner.play("a")
    rig.runner.play("b")
    assert reprisal_block(rig, 0)["owner"] == "Хранители Пакта"
    assert reprisal_block(rig, 1)["owner"] == "Олдрик"


def test_reprisal_block_is_given_only_once(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Раз."), text_step("Два.")])
    rig.runner.play("a")
    rig.runner.play("b")
    assert reprisal_block(rig, 0) is not None
    assert reprisal_block(rig, 1) is None


def test_hinted_reinforcement_record_is_dropped(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")])
    rig.runner.play("Иду")
    assert rig.runner.bundle.world.reprisals == []


def test_hinted_ambush_record_waits_marked_as_hinted(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], kind="ambush")
    rig.runner.play("Иду")
    records = rig.runner.bundle.world.reprisals
    assert [(r.kind, r.hinted) for r in records] == [("ambush", True)]


def test_ambush_reprisal_block_does_not_tell_the_troop_or_the_place(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], kind="ambush")
    rig.runner.play("Иду")
    text = json.dumps(reprisal_block(rig), ensure_ascii=False)
    assert "goblin" not in text.lower()
    assert "Сторожка" not in text
    assert "place" not in reprisal_block(rig)
    assert reprisal_block(rig)["kind"] == "ambush"
    assert reprisal_block(rig)["note"] == "хозяин выслал людей по следу героя"


def test_ambush_reprisal_block_is_given_once_while_the_ambush_waits(registry, cfg, tmp_path):
    rig = hint_rig(
        registry, cfg, tmp_path, [text_step("Раз."), text_step("Два.")], kind="ambush",
    )
    rig.runner.play("a")
    rig.runner.play("b")
    assert reprisal_block(rig, 0) is not None
    assert reprisal_block(rig, 1) is None


def test_failed_attempt_does_not_spend_the_reprisal_block(registry, cfg, tmp_path):
    from ai_dm.game.turn import TurnResult

    rig = hint_rig(registry, cfg, tmp_path, [text_step("Раз."), text_step("Два.")])
    result = TurnResult("run-x")
    rig.runner.attempt("Иду", "run-x", result)
    rig.runner.attempt("Иду", "run-x", result)
    assert reprisal_block(rig, 0) is not None
    assert reprisal_block(rig, 1) is not None
    assert len(rig.runner.bundle.world.reprisals) == 1


def test_unripe_record_gives_no_reprisal_block(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], kind=None)
    rig.runner.play("Иду")
    assert reprisal_block(rig) is None


def test_no_records_give_no_reprisal_block(registry, cfg, tmp_path):
    rig = make_rig(registry, cfg, tmp_path, scripted([text_step("Тихо.")]))
    rig.runner.play("Иду")
    assert reprisal_block(rig) is None


def test_reprisal_block_names_the_npc_owner(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], owner="aldric")
    rig.runner.play("Иду")
    assert reprisal_block(rig)["owner"] == "Олдрик"


def test_reprisal_block_of_a_living_owner_has_no_owner_dead_key(registry, cfg, tmp_path):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], owner="aldric")
    rig.runner.play("Иду")
    assert "owner_dead" not in reprisal_block(rig)


@pytest.mark.parametrize("status", ["dead", "gone", "changed"])
def test_reprisal_block_of_a_departed_npc_owner_says_owner_dead(registry, cfg, tmp_path, status):
    rig = hint_rig(registry, cfg, tmp_path, [text_step("Тихо.")], owner="aldric", grok=status)
    rig.runner.play("Иду")
    assert reprisal_block(rig)["owner_dead"] is True


# замечание мамы к П2: засада без слуха (hinted=False) на «дороге» не встаёт; слух о ней -- раньше

def two_ripe_rig(registry, cfg, tmp_path, steps):
    # подмога (слух о ней в первом ходу) и засада второго хозяина, обе созрели на одной границе
    from ai_dm.state.world import Connection, GarrisonEntry, Reprisal

    rig = hint_rig(registry, cfg, tmp_path, steps)
    world = rig.runner.bundle.world
    world.locations["tower"] = world.locations["forest"].model_copy(
        update={"id": "tower", "name": "Старая башня", "connections": []},
    )
    world.locations[rig.runner.bundle.heroes[0].location_id].connections.append(
        Connection(to="tower", distance_m=24000),
    )
    world.reprisals.append(Reprisal(
        owner="aldric", cause="garrison", source_id="forest", ripe_s=0, kind="ambush",
        gone_s=10**9, troop=[GarrisonEntry(monster_id="goblin_warrior", count=2)],
    ))
    return rig


def test_travel_in_the_turn_of_another_rumor_does_not_stand_an_unhinted_ambush(
    registry, cfg, tmp_path
):
    rig = two_ripe_rig(registry, cfg, tmp_path, [
        tools_step(advance_call(travel_to="tower")), text_step("Дорога."),
    ])
    rig.runner.play("Иду")
    world = rig.runner.bundle.world
    road = world.locations[rig.runner.bundle.heroes[0].location_id]
    assert road.temporary is True
    assert road.garrison == []
    assert [(r.owner, r.kind) for r in world.reprisals] == [("aldric", "ambush")]


def test_ambush_rumor_comes_before_the_ambush_stands_on_the_road(registry, cfg, tmp_path):
    rig = two_ripe_rig(registry, cfg, tmp_path, [
        tools_step(advance_call(travel_to="tower")), text_step("Дорога."),
        tools_step(advance_call(call_id="adv-2", travel_to="tower")), text_step("Дальше."),
    ])
    rig.runner.play("Иду")
    rig.runner.play("Ещё иду")
    world = rig.runner.bundle.world
    road = world.locations[rig.runner.bundle.heroes[0].location_id]
    assert reprisal_block(rig, 2)["owner"] == "Олдрик"
    assert road.hidden is not None
    assert road.hidden.ambush is not None
    assert world.reprisals == []
