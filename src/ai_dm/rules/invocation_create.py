# Выборы колдуна при создании (К6 П4): заговоры и ритуалы Книги теней, если первое воззвание --
# Договор тома (решение 8), имя и облик покровителя (решение 5). Ключи feature_choices помимо
# умений 1 уровня; проверка -- из builder.feature_choice_problem.
INVOCATIONS = "eldritch_invocations"
TOME = {"tome_cantrips": 3, "tome_rituals": 2}
TOME_TITLES = {"tome_cantrips": "заговор Книги теней", "tome_rituals": "ритуал Книги теней"}
# [имя, облик], пусто -- придумывает движок
PATRON = "patron"
TEXT_MAX = 200


def tome_candidates(registry, key) -> list[str]:
    # заговоры любых классов (3) или ритуалы 1 круга любых классов (2)
    if key == "tome_cantrips":
        return sorted(s.id for s in registry.all("spell") if s.level == 0)
    return sorted(s.id for s in registry.all("spell") if s.level == 1 and s.ritual)


def creation_keys(feature_choices) -> dict[str, int]:
    # подвыборы первого воззвания: только Договор тома (у прочих с подвыбором есть предусловие)
    if "pact_of_the_tome" not in feature_choices.get(INVOCATIONS, []):
        return {}
    return dict(TOME)


def tome_problem(registry, feature_choices) -> str | None:
    for key, count in creation_keys(feature_choices).items():
        chosen = feature_choices.get(key, [])
        allowed = set(tome_candidates(registry, key))
        if len(set(chosen)) != count or len(chosen) != count or not set(chosen) <= allowed:
            return f"Книга теней: нужно {count} — {TOME_TITLES[key]}"
    return None


def creation_problem(registry, feature_choices) -> str | None:
    problem = tome_problem(registry, feature_choices)
    if problem is not None:
        return problem
    patron = feature_choices.get(PATRON)
    if patron is not None and (len(patron) > 2 or any(len(p) > TEXT_MAX for p in patron)):
        return f"покровитель: имя и облик, каждое до {TEXT_MAX} символов"
    return None


def extra_keys(feature_choices) -> set[str]:
    # ключи создания помимо умений 1 уровня
    keys = set(creation_keys(feature_choices))
    if PATRON in feature_choices:
        keys.add(PATRON)
    return keys
