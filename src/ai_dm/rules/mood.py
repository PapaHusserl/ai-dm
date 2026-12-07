"""Срок метки scene_mood: постановка, снятие, признак конца (plan-pk.md, решение 21; Му2)."""

# метка интим-сцены: только её ходы сворачивает fold_mood и только её снятие закрывает сцену
ROMANCE = "romance"


def start_mood(scene, mood, seq):
    # метка рассказчика на ходу seq; отрезок romance (mood_from_seq..mood_to_seq): повтор при живой
    # метке -- начало прежнее; после снятия -- новое начало (fold_mood сворачивает один непрерывный
    # отрезок); другая метка вместо romance кончает его отрезок. Состав NPC запомнит mood_watch
    if not scene.scene_mood:
        scene.mood_npcs = None
    if mood == ROMANCE:
        if scene.mood_from_seq is None or scene.mood_to_seq is not None:
            scene.mood_from_seq = seq
        scene.mood_to_seq = None
    elif scene.scene_mood == ROMANCE:
        scene.mood_to_seq = seq
    scene.scene_mood = mood


def end_mood(scene, seq):
    # метка снята на ходу seq; сцену не закрывает
    if not scene.scene_mood:
        return
    if scene.scene_mood == ROMANCE:
        scene.mood_to_seq = seq
    scene.scene_mood = ""


def mood_broken(scene, npcs, in_combat) -> bool:
    # метка кончилась: идёт бой или состав NPC локации не тот, что при постановке
    if not scene.scene_mood:
        return False
    if in_combat:
        return True
    return scene.mood_npcs is not None and set(npcs) != set(scene.mood_npcs)
