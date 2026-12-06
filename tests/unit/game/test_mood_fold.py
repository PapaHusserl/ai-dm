# ПК П3а (docs/plan-pk.md, «Тесты» -> «П3а:», «Умолчания»): game.mood_fold.mood_watch(bundle) --
# после хода: метка есть и mood_npcs пуст -> запомнить состав NPC локации героя (sorted list);
# метка есть и идёт бой или состав не равен mood_npcs -> end_mood(scene, session.turn_seq).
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
