# ПК П3а (docs/plan-pk.md, «Тесты» -> «П3а:», «Умолчания»): game.mood_fold.mood_watch(bundle) --
# после хода: метка есть и mood_npcs пуст -> запомнить состав NPC локации героя (sorted list);
# метка есть и идёт бой или состав не равен mood_npcs -> end_mood(scene, session.turn_seq).
import pytest
from protocol_kit import make_bundle

from ai_dm.game.mood_fold import mood_watch
from ai_dm.state.combat import CombatState


def romantic(registry, **fields):
    # сцена в «vale» с меткой; в локации героя живёт grakh; ход, что только что закоммичен, -- 5
    bundle = make_bundle(registry)
    bundle.session.turn_seq = 5
    scene = bundle.session.current_scene
    scene.scene_mood = "romance"
    scene.mood_from_seq = 3
    for name, value in fields.items():
        setattr(scene, name, value)
    return bundle


def test_watch_remembers_npcs_when_label_has_no_snapshot(registry):
    bundle = romantic(registry)
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert scene.mood_npcs == ["grakh"]
    assert scene.scene_mood == "romance"


def test_watch_snapshot_is_sorted_list(registry):
    bundle = romantic(registry)
    bundle.world.npcs["aldric"].location_id = "vale"
    mood_watch(bundle)
    assert bundle.session.current_scene.mood_npcs == ["aldric", "grakh"]


def test_watch_snapshot_skips_dead_and_other_location(registry):
    bundle = romantic(registry)
    bundle.world.npcs["aldric"].location_id = "forest"
    bundle.world.npcs["grakh"].status = "dead"
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert scene.mood_npcs == []
    assert scene.scene_mood == "romance"


def test_watch_same_npcs_keeps_label(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_to_seq) == ("romance", None)


def test_watch_does_not_overwrite_existing_snapshot(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["aldric"].location_id = "vale"
    mood_watch(bundle)
    assert bundle.session.current_scene.mood_npcs == ["grakh"]


def test_watch_newcomer_ends_label_at_current_turn(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["aldric"].location_id = "vale"
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_to_seq) == ("", 5)


def test_watch_npc_left_ends_label(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["grakh"].location_id = "forest"
    mood_watch(bundle)
    assert bundle.session.current_scene.scene_mood == ""


def test_watch_npc_died_ends_label(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["grakh"].status = "dead"
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_to_seq) == ("", 5)


def test_watch_combat_ends_label_at_current_turn(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.session.active_combat = CombatState.model_construct()
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_to_seq) == ("", 5)


def test_watch_combat_ends_label_even_without_snapshot(registry):
    bundle = romantic(registry)
    bundle.session.active_combat = CombatState.model_construct()
    mood_watch(bundle)
    assert bundle.session.current_scene.scene_mood == ""


def test_watch_keeps_first_turn_of_label(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["grakh"].status = "dead"
    mood_watch(bundle)
    assert bundle.session.current_scene.mood_from_seq == 3


def test_watch_does_not_close_scene(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["grakh"].status = "dead"
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert bundle.session.current_scene is scene
    assert scene.closed_reason is None


def test_watch_without_label_changes_nothing(registry):
    bundle = romantic(registry, scene_mood="")
    bundle.session.active_combat = CombatState.model_construct()
    before = bundle.model_dump_json()
    mood_watch(bundle)
    assert bundle.model_dump_json() == before


def test_watch_without_scene_is_silent(registry):
    bundle = make_bundle(registry, with_scene=False)
    mood_watch(bundle)
    assert bundle.session.current_scene is None


def test_repeat_romance_and_newcomer_in_same_turn_ends_label(registry):
    from ai_dm.rules.mood import start_mood

    bundle = romantic(registry, mood_npcs=["grakh"])
    start_mood(bundle.session.current_scene, "romance", 5)
    bundle.world.npcs["aldric"].location_id = "vale"
    mood_watch(bundle)
    scene = bundle.session.current_scene
    assert (scene.scene_mood, scene.mood_to_seq) == ("", 5)


def test_watch_after_end_does_not_touch_end_turn_again(registry):
    bundle = romantic(registry, mood_npcs=["grakh"])
    bundle.world.npcs["grakh"].status = "dead"
    mood_watch(bundle)
    bundle.session.turn_seq = 6
    mood_watch(bundle)
    assert bundle.session.current_scene.mood_to_seq == 5


# ПК П3б (решения 10, 22, 23): fold_mood(work) -- ходы метки romance закрытой сцены -> одна запись

def turn(seq, scene_id="scene_1", requests=(), money=0, at_s=None):
    from ai_dm.state.scene import TurnRecord

    return TurnRecord(
        turn_seq=seq, at_s=seq * 10 if at_s is None else at_s, scene_id=scene_id,
        player_input=f"ввод {seq}", narration=f"рассказ {seq}", requests=list(requests),
        money_delta_cp=money,
    )


def foldable(registry, seqs, from_seq=3, to_seq=None, tone="откровенно", summary="Выжимка сцены."):
    bundle = make_bundle(registry)
    bundle.world.tone.romance = tone
    scene = bundle.session.current_scene
    scene.mood_from_seq = from_seq
    scene.mood_to_seq = to_seq
    scene.summary = summary
    bundle.memory.recent_turns = [turn(n) for n in seqs]
    return bundle


def seqs_of(bundle):
    return [t.turn_seq for t in bundle.memory.recent_turns]


def test_fold_five_turns_become_one_record(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 8))
    assert fold_mood(bundle) is True
    assert seqs_of(bundle) == [1, 2, 7]
    assert bundle.memory.recent_turns[2].narration == "Свёрнуты ходы 3–7. Выжимка сцены."


@pytest.mark.parametrize("tone", ["чувственно", "откровенно"])
def test_fold_works_for_sensual_and_explicit_tone(registry, tone):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(3, 6), tone=tone)
    assert fold_mood(bundle) is True
    assert seqs_of(bundle) == [5]


@pytest.mark.parametrize("tone", ["", "нет", "намёки"])
def test_fold_skips_other_tones(registry, tone):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 8), tone=tone)
    assert fold_mood(bundle) is False
    assert seqs_of(bundle) == [1, 2, 3, 4, 5, 6, 7]


def test_fold_without_label_does_nothing(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 8), from_seq=None)
    assert fold_mood(bundle) is False
    assert seqs_of(bundle) == [1, 2, 3, 4, 5, 6, 7]


def test_fold_without_turns_does_nothing(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    assert fold_mood(bundle) is False
    assert bundle.memory.recent_turns == []


def test_fold_keeps_turns_before_label_including_previous_one(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [2, 3, 4], from_seq=3)
    fold_mood(bundle)
    assert seqs_of(bundle) == [2, 4]


def test_fold_includes_turn_at_from_seq(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [3, 4], from_seq=3)
    fold_mood(bundle)
    assert bundle.memory.recent_turns[0].narration.startswith("Свёрнуты ходы 3–4.")


def test_fold_label_ended_by_engine_keeps_later_turns_verbatim(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 21), from_seq=8, to_seq=12)
    fold_mood(bundle)
    assert seqs_of(bundle) == [1, 2, 3, 4, 5, 6, 7, 12, *range(13, 21)]
    assert bundle.memory.recent_turns[7].narration.startswith("Свёрнуты ходы 8–12.")
    assert bundle.memory.recent_turns[8].narration == "рассказ 13"


def test_fold_includes_turn_at_mood_to_seq_not_the_next(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [3, 4, 5, 6], from_seq=3, to_seq=5)
    fold_mood(bundle)
    assert seqs_of(bundle) == [5, 6]


def test_fold_single_turn_label_folds_one_turn(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [2, 3, 4], from_seq=3, to_seq=3)
    assert fold_mood(bundle) is True
    assert seqs_of(bundle) == [2, 3, 4]
    assert bundle.memory.recent_turns[1].narration == "Свёрнуты ходы 3–3. Выжимка сцены."


def test_fold_without_end_goes_to_last_turn_of_scene(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(2, 10), from_seq=4, to_seq=None)
    fold_mood(bundle)
    assert seqs_of(bundle) == [2, 3, 9]


def test_fold_money_is_sum_of_folded_turns(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [
        turn(2, money=100), turn(3, money=-5), turn(4, money=20), turn(5, money=7),
    ]
    fold_mood(bundle)
    assert [t.money_delta_cp for t in bundle.memory.recent_turns] == [100, 22]


def test_fold_record_takes_fields_of_last_folded_turn(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [turn(3, at_s=30), turn(4, at_s=44), turn(5, at_s=55)]
    fold_mood(bundle)
    (record,) = bundle.memory.recent_turns
    assert (record.turn_seq, record.at_s, record.scene_id) == (5, 55, "scene_1")
    assert (record.player_input, record.requests, record.rolls, record.outcomes) == ("", [], [], [])


def test_fold_record_stands_at_place_of_first_folded_turn(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 7), from_seq=3, to_seq=4)
    fold_mood(bundle)
    assert [t.narration[:8] for t in bundle.memory.recent_turns] == [
        "рассказ ", "рассказ ", "Свёрнуты", "рассказ ", "рассказ ",
    ]
    assert seqs_of(bundle) == [1, 2, 4, 5, 6]


def test_fold_leaves_turns_of_other_scenes(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [
        turn(3, "scene_0"), turn(4, "scene_0"), turn(3), turn(4), turn(5, "scene_2"),
    ]
    fold_mood(bundle)
    assert [(t.scene_id, t.turn_seq) for t in bundle.memory.recent_turns] == [
        ("scene_0", 3), ("scene_0", 4), ("scene_1", 4), ("scene_2", 5),
    ]


def test_fold_without_own_turns_in_range_does_nothing(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [1, 2], from_seq=5, to_seq=7)
    assert fold_mood(bundle) is False
    assert seqs_of(bundle) == [1, 2]


def test_fold_relabelled_after_engine_end_folds_only_last_stretch(registry):
    # метка 5, снята 12, снова 18 (новое начало), конец сцены 20 -> свёрнуты 18-20, 5-17 дословно
    from ai_dm.game.mood_fold import fold_mood
    from ai_dm.rules.mood import end_mood, start_mood

    bundle = foldable(registry, range(1, 21), from_seq=None)
    scene = bundle.session.current_scene
    start_mood(scene, "romance", 5)
    end_mood(scene, 12)
    start_mood(scene, "romance", 18)
    fold_mood(bundle)
    assert seqs_of(bundle) == [*range(1, 18), 20]
    assert bundle.memory.recent_turns[17].narration.startswith("Свёрнуты ходы 18–20.")


def test_fold_empty_scene_summary_folds_nothing(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, range(1, 8), summary="")
    assert fold_mood(bundle) is False
    assert seqs_of(bundle) == [1, 2, 3, 4, 5, 6, 7]


def test_fold_start_combat_turn_and_later_stay_out(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [
        turn(2), turn(3), turn(4), turn(5, requests=["start_combat"]), turn(6), turn(7),
    ]
    fold_mood(bundle)
    assert seqs_of(bundle) == [2, 4, 5, 6, 7]
    assert bundle.memory.recent_turns[1].narration.startswith("Свёрнуты ходы 3–4.")


def test_fold_start_combat_with_label_end_after_it(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [], to_seq=7)
    bundle.memory.recent_turns = [turn(3), turn(4), turn(5, requests=["start_combat"]), turn(6)]
    fold_mood(bundle)
    assert seqs_of(bundle) == [4, 5, 6]


def test_fold_start_combat_on_first_label_turn_folds_nothing(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [turn(2), turn(3, requests=["start_combat"]), turn(4)]
    assert fold_mood(bundle) is False
    assert seqs_of(bundle) == [2, 3, 4]


def test_fold_start_combat_before_label_does_not_matter(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [turn(1, requests=["start_combat"]), turn(2), turn(3), turn(4)]
    fold_mood(bundle)
    assert seqs_of(bundle) == [1, 2, 4]


def test_fold_start_combat_in_other_scene_does_not_matter(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [turn(4, "scene_0", requests=["start_combat"]), turn(3), turn(4)]
    fold_mood(bundle)
    assert seqs_of(bundle) == [4, 4]
    assert bundle.memory.recent_turns[1].narration.startswith("Свёрнуты ходы 3–4.")


def test_fold_other_requests_do_not_stop_fold(registry):
    from ai_dm.game.mood_fold import fold_mood

    bundle = foldable(registry, [])
    bundle.memory.recent_turns = [
        turn(3, requests=["scene_mood"]), turn(4, requests=["advance_time"]),
    ]
    fold_mood(bundle)
    assert [t.narration[:8] for t in bundle.memory.recent_turns] == ["Свёрнуты"]


# summarizer_rules.md: подробности близости не пересказывать (по образцу test_narrator_memory_rules)

def test_summarizer_rules_forbid_retelling_intimacy():
    from importlib import resources

    path = resources.files("ai_dm.master") / "prompts" / "summarizer_rules.md"
    text = path.read_text(encoding="utf-8")
    assert "подробности близости тоже не пересказывай" in text
