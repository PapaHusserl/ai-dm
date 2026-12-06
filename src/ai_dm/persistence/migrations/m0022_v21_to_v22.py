import copy


def migrate_v21_to_v22(data: dict, context=None) -> dict:
    # схема v22: SceneState.mood_from_seq, mood_to_seq, mood_npcs (ПК П3а); поля с default,
    # данных не меняет
    return copy.deepcopy(data)
