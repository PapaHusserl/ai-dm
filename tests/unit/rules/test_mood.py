# ПК П3а (docs/plan-pk.md, «Тесты» -> «П3а:», решение 21): срок метки scene_mood -- чистые функции
# ai_dm.rules.mood: start_mood(scene, mood, seq), end_mood(scene, seq),
# mood_broken(scene, npcs, in_combat) -> bool.
from ai_dm.rules.mood import end_mood, mood_broken, start_mood
from ai_dm.state.scene import SceneState


def scene(**fields):
    return SceneState(id="s1", started_at_s=0, location_id="vale", **fields)


# start_mood

def test_start_mood_sets_label_and_first_turn():
    s = scene()
    start_mood(s, "romance", 4)
    assert (s.scene_mood, s.mood_from_seq) == ("romance", 4)


def test_start_mood_leaves_end_turn_and_npcs_empty():
    s = scene()
    start_mood(s, "romance", 4)
    assert s.mood_to_seq is None
    assert s.mood_npcs is None


def test_repeat_start_keeps_first_turn():
    s = scene()
    start_mood(s, "romance", 4)
    start_mood(s, "romance", 9)
    assert s.mood_from_seq == 4


def test_repeat_start_after_end_clears_end_turn_and_moves_start():
    # ПК П3б: после снятия -- новое начало (fold_mood сворачивает один непрерывный отрезок)
    s = scene()
    start_mood(s, "romance", 4)
    end_mood(s, 6)
    start_mood(s, "romance", 8)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("romance", 8, None)


def test_start_after_end_resets_npcs_for_new_snapshot():
    s = scene(mood_npcs=["grakh"])
    start_mood(s, "romance", 4)
    assert s.mood_npcs is None


def test_repeat_start_on_live_label_keeps_npcs():
    # ревью П3а: повтор romance при живой метке не прячет смену состава в том же ходу
    s = scene(scene_mood="romance", mood_npcs=["grakh"], mood_from_seq=2)
    start_mood(s, "romance", 4)
    assert (s.mood_npcs, s.mood_from_seq, s.mood_to_seq) == (["grakh"], 2, None)


# end_mood

def test_end_mood_clears_label_and_records_turn():
    s = scene(scene_mood="romance", mood_from_seq=2)
    end_mood(s, 5)
    assert (s.scene_mood, s.mood_to_seq, s.mood_from_seq) == ("", 5, 2)


def test_end_mood_without_label_changes_nothing():
    s = scene()
    end_mood(s, 5)
    assert s.mood_to_seq is None


def test_end_mood_twice_keeps_first_end_turn():
    s = scene(scene_mood="romance", mood_from_seq=2)
    end_mood(s, 5)
    end_mood(s, 7)
    assert s.mood_to_seq == 5


def test_end_mood_does_not_close_scene():
    s = scene(scene_mood="romance")
    end_mood(s, 5)
    assert s.closed_reason is None


# mood_broken

def test_not_broken_without_label_even_in_combat():
    assert mood_broken(scene(), {"grakh"}, True) is False


def test_broken_in_combat():
    assert mood_broken(scene(scene_mood="romance", mood_npcs=["grakh"]), {"grakh"}, True) is True


def test_broken_in_combat_even_without_npc_snapshot():
    assert mood_broken(scene(scene_mood="romance"), set(), True) is True


def test_not_broken_when_npcs_same():
    s = scene(scene_mood="romance", mood_npcs=["grakh"])
    assert mood_broken(s, {"grakh"}, False) is False


def test_broken_when_newcomer():
    s = scene(scene_mood="romance", mood_npcs=["grakh"])
    assert mood_broken(s, {"grakh", "aldric"}, False) is True


def test_broken_when_npc_left():
    s = scene(scene_mood="romance", mood_npcs=["grakh"])
    assert mood_broken(s, set(), False) is True


def test_broken_when_npc_replaced():
    s = scene(scene_mood="romance", mood_npcs=["grakh"])
    assert mood_broken(s, {"aldric"}, False) is True


def test_not_broken_without_snapshot_and_no_combat():
    assert mood_broken(scene(scene_mood="romance"), {"grakh"}, False) is False


def test_empty_snapshot_differs_from_present_npc():
    s = scene(scene_mood="romance", mood_npcs=[])
    assert mood_broken(s, {"grakh"}, False) is True


def test_npc_order_does_not_matter():
    s = scene(scene_mood="romance", mood_npcs=["b", "a"])
    assert mood_broken(s, {"a", "b"}, False) is False


def test_mood_broken_does_not_change_scene():
    s = scene(scene_mood="romance", mood_npcs=["grakh"])
    before = s.model_dump()
    mood_broken(s, set(), True)
    assert s.model_dump() == before


# Му2: метки музыки sea/sorrow/feast -- без отрезка romance
# (fold_mood и закрытие сцены -- только romance)

def test_start_other_mood_sets_label_without_romance_span():
    s = scene()
    start_mood(s, "sea", 4)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("sea", None, None)


def test_start_other_mood_resets_npcs_when_label_was_empty():
    s = scene(mood_npcs=["a"])
    start_mood(s, "feast", 4)
    assert s.mood_npcs is None


def test_switch_mood_keeps_npcs():
    s = scene()
    start_mood(s, "sea", 4)
    s.mood_npcs = ["a"]
    start_mood(s, "sorrow", 6)
    assert (s.scene_mood, s.mood_npcs) == ("sorrow", ["a"])


def test_other_mood_after_romance_ends_romance_span():
    s = scene()
    start_mood(s, "romance", 4)
    start_mood(s, "feast", 7)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("feast", 4, 7)


def test_end_other_mood_keeps_closed_romance_span():
    s = scene()
    start_mood(s, "romance", 4)
    end_mood(s, 6)
    start_mood(s, "sea", 8)
    end_mood(s, 12)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("", 4, 6)


def test_end_other_mood_without_romance_leaves_span_empty():
    s = scene()
    start_mood(s, "sorrow", 3)
    end_mood(s, 5)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("", None, None)


def test_romance_after_other_mood_starts_span():
    s = scene()
    start_mood(s, "sea", 2)
    start_mood(s, "romance", 5)
    assert (s.scene_mood, s.mood_from_seq, s.mood_to_seq) == ("romance", 5, None)
