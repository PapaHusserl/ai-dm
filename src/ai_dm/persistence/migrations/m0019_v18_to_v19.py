import copy


def migrate_v18_to_v19(data: dict, context=None) -> dict:
    # схема v19: Ambush.played (шаг 262 П4); поле с default, данных не меняет
    return copy.deepcopy(data)
