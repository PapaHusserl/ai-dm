import copy


def migrate_v19_to_v20(data: dict, context=None) -> dict:
    # схема v20: Location.tension и Location.complications (шаг 266 П1); поля с default,
    # данных не меняет
    return copy.deepcopy(data)
