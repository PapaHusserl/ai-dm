import copy


def migrate_v25_to_v26(data: dict, context=None) -> dict:
    # схема v26: HeroState.growth (рост по отыгранному) и HeroState.appearance (шаг 150);
    # поля с default, данных не меняет
    return copy.deepcopy(data)
