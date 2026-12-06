import copy


def migrate_v22_to_v23(data: dict, context=None) -> dict:
    # схема v23: SceneState.full_text (ПК П4); поле с default, данных не меняет
    return copy.deepcopy(data)
