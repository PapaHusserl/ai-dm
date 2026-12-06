"""Метка romance после хода: состав NPC и снятие по событиям решения 21 (plan-pk.md)."""

from ai_dm.game.scene import scene_npc_ids
from ai_dm.rules.mood import end_mood, mood_broken


def mood_watch(bundle):
    # после хода: метка без состава -- запомнить NPC локации; бой или смена состава -- снять
    scene = bundle.session.current_scene
    if scene is None or not scene.scene_mood:
        return
    npcs = scene_npc_ids(bundle)
    if scene.mood_npcs is None:
        scene.mood_npcs = sorted(npcs)
    if mood_broken(scene, npcs, bundle.session.active_combat is not None):
        end_mood(scene, bundle.session.turn_seq)
