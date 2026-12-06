"""Срок метки scene_mood: постановка, снятие, признак конца (plan-pk.md, решение 21)."""


def start_mood(scene, mood, seq):
    # метка рассказчика на ходу seq; повтор в той же сцене -- начало прежнее; после снятия
    # состав NPC запомнит mood_watch заново, при живой метке состав прежний
    if not scene.scene_mood:
        scene.mood_npcs = None
    scene.scene_mood = mood
    if scene.mood_from_seq is None:
        scene.mood_from_seq = seq
    scene.mood_to_seq = None


def end_mood(scene, seq):
    # метка снята на ходу seq; сцену не закрывает
    if not scene.scene_mood:
        return
    scene.scene_mood = ""
    scene.mood_to_seq = seq


def mood_broken(scene, npcs, in_combat) -> bool:
    # метка кончилась: идёт бой или состав NPC локации не тот, что при постановке
    if not scene.scene_mood:
        return False
    if in_combat:
        return True
    return scene.mood_npcs is not None and set(npcs) != set(scene.mood_npcs)
