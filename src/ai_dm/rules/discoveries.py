# Магические открытия (бард Знаний 6, К9.8, решение 20): два заклинания из списков жреца, друида,
# волшебника -- заговор или круг, на который у барда есть ячейка; всегда подготовлены, вне лимита.
# Выбор на 6 -- список picks (feature_choices["magical_discoveries"]); на каждом следующем уровне
# барда -- необязательная замена одного (discovery_drop / discovery_new в выборах уровня, как
# замена воззвания).
from ai_dm.rules.derived import DISCOVERIES, SECRET_LISTS, always_prepared, class_circle

DROP = "discovery_drop"
NEW = "discovery_new"
KEEP = "discoveries_keep"
KEYS = (DROP, NEW)
TITLES = {
    DROP: "Магическое открытие на замену или «Нет»",
    NEW: "новое Магическое открытие вместо снятого",
}


def candidates(hero, registry, taken=()) -> list[str]:
    # заклинания жреца, друида, волшебника по ячейкам барда, которых у героя нет и нет в taken
    circle = class_circle(hero, registry, "bard")
    sheet = hero.sheet
    have = set(sheet.all_known()) | set(sheet.all_prepared()) | set(always_prepared(hero, registry))
    have |= set(taken)
    return [
        s.id for s in registry.all("spell")
        if any(c in s.classes for c in SECRET_LISTS) and s.level <= circle and s.id not in have
    ]


def current(hero) -> list[str]:
    return list(hero.sheet.feature_choices.get(DISCOVERIES, []))


def dropped(choices) -> list[str]:
    return [d for d in choices.feature_choices.get(DROP, []) if d != KEEP]


def swap_due(hero) -> bool:
    # замена -- при уровне барда, если Открытия уже выбраны
    return hero.sheet.leveled.class_id == "bard" and bool(current(hero))


def new_options(hero, registry, choices) -> list[str]:
    return candidates(hero, registry, dropped(choices))


def swap_next(hero, registry, choices) -> str | None:
    if not swap_due(hero):
        return None
    picks = choices.feature_choices
    if DROP not in picks:
        return DROP
    if dropped(choices) and NEW not in picks and new_options(hero, registry, choices):
        return NEW
    return None


def options(hero, registry, key, choices) -> list[str]:
    if key == DROP:
        return [KEEP, *current(hero)]
    return new_options(hero, registry, choices)


def missing(choices) -> list[str]:
    if dropped(choices) and NEW not in choices.feature_choices:
        return ["не выбрано: новое Магическое открытие вместо снятого"]
    return []


def errors(hero, registry, choices) -> list[tuple[str, str]]:
    result = []
    drop = choices.feature_choices.get(DROP)
    gone = dropped(choices)
    if gone and (not swap_due(hero) or len(drop) != 1 or gone[0] not in current(hero)):
        result.append(("option_invalid", "замена Открытия: это заклинание снять нельзя"))
    new = choices.feature_choices.get(NEW)
    bad_new = not gone or len(new or []) != 1
    if new is not None and (bad_new or new[0] not in new_options(hero, registry, choices)):
        result.append(("option_invalid", "замена Открытия: недопустимое новое заклинание"))
    return result


def apply(hero, choices) -> None:
    chosen = hero.sheet.feature_choices.get(DISCOVERIES, [])
    for drop in dropped(choices):
        chosen.remove(drop)
        chosen += choices.feature_choices.get(NEW, [])
