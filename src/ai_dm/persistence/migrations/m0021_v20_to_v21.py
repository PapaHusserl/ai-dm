import copy


def migrate_v20_to_v21(data: dict, context=None) -> dict:
    # схема v21: Location.owner, Location.beaten_s и WorldState.reprisals (шаг 267 П1); поля с
    # default, данных не меняет
    return copy.deepcopy(data)
