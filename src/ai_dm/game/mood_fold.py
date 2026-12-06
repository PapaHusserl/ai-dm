"""Метка romance после хода: состав NPC и снятие по событиям решения 21 (plan-pk.md)."""

from ai_dm.game.scene import scene_npc_ids
from ai_dm.rules.mood import end_mood, mood_broken
from ai_dm.state.scene import TurnRecord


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


FOLD_TONES = ("чувственно", "откровенно")


def mood_end(turns, scene) -> int:
    # последний ход интим-сцены: снятие метки, иначе конец сцены; ход со стартом боя -- уже бой
    end = scene.mood_to_seq if scene.mood_to_seq is not None else turns[-1].turn_seq
    fights = [t.turn_seq for t in turns if "start_combat" in t.requests]
    starts = [seq for seq in fights if seq >= scene.mood_from_seq]
    return min([end] + [seq - 1 for seq in starts])


def fold_mood(work) -> bool:
    # ходы с меткой romance закрытой сцены -> одна запись с выжимкой летописца (решения 10, 22, 23)
    scene = work.session.current_scene
    if work.world.tone.romance not in FOLD_TONES or not scene.summary:
        return False
    if scene.mood_from_seq is None:
        return False
    turns = work.memory.recent_turns
    own = [t for t in turns if t.scene_id == scene.id]
    if not own:
        return False
    end = mood_end(own, scene)
    folded = [t for t in own if scene.mood_from_seq <= t.turn_seq <= end]
    if not folded:
        return False
    first, last = folded[0], folded[-1]
    record = TurnRecord(
        turn_seq=last.turn_seq, at_s=last.at_s, scene_id=last.scene_id, player_input="",
        narration=f"Свёрнуты ходы {first.turn_seq}–{last.turn_seq}. {scene.summary}",
        money_delta_cp=sum(t.money_delta_cp for t in folded),
    )
    gone = {id(t) for t in folded}
    at = next(i for i, t in enumerate(turns) if t is first)
    work.memory.recent_turns = turns[:at] + [record] + [t for t in turns[at:] if id(t) not in gone]
    return True
