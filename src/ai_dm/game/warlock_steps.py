# Шаги создания колдуна (К6 П4): Книга теней, если первое воззвание -- Договор тома (решение 8),
# имя и облик покровителя (решение 5). Функции шагов для hero_steps.STEPS.
from ai_dm.rules.invocation_create import PATRON, TEXT_MAX, TOME, tome_candidates


def needs_tome(draft, registry):
    return draft.class_id == "warlock" and draft.divine_order == "pact_of_the_tome"


def tome_options(key, taken, make):
    # варианты шага: заговоры/ритуалы без уже выбранных (make -- Option шагов)
    def options(draft, registry):
        skip = set(getattr(draft, key)) | set(getattr(draft, taken))
        return [
            make(s, registry.get("spell", s).name)
            for s in tome_candidates(registry, key) if s not in skip
        ]

    return options


def tome_count(key):
    return lambda draft, registry: TOME[key]


def needs_patron(draft, registry):
    return draft.class_id == "warlock"


def patron_put(attr):
    # «-» -- пропустить: имя или облик придумает движок
    def put(draft, value, registry):
        text = value.strip()
        if len(text) > TEXT_MAX:
            return f"не длиннее {TEXT_MAX} символов"
        setattr(draft, attr, "" if text == "-" else text)
        return None

    return put


def warlock_choices(draft, registry) -> dict[str, list[str]]:
    # feature_choices создания колдуна помимо порядка
    result = {}
    if needs_tome(draft, registry):
        result["tome_cantrips"] = list(draft.tome_cantrips)
        result["tome_rituals"] = list(draft.tome_rituals)
    if draft.patron_name or draft.patron_look:
        result[PATRON] = [draft.patron_name, draft.patron_look]
    return result
