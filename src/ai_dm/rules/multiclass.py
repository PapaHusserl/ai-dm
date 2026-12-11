# мультикласс: какие классы открыты для нового уровня (SRD 5.2) и настройка мира
from ai_dm.rules.names import ABILITY_SHORT

MIN_SCORE = 13
OFF_REASON = "мультикласс выключен в этом мире"


def enabled(world) -> bool:
    # ключа нет -- включено (решение 1 plan-k-multi.md)
    return world.settings.get("multiclass", True) is not False


def _group_gap(hero, group) -> str | None:
    # None -- группа выполнена (любая характеристика 13+); иначе текст недобора
    scores = hero.sheet.abilities
    if any(scores[ability] >= MIN_SCORE for ability in group):
        return None
    need = " или ".join(ABILITY_SHORT[ability] for ability in group)
    have = ", ".join(f"{ABILITY_SHORT[ability]} {scores[ability]}" for ability in group)
    if len(group) == 1:
        have = str(scores[group[0]])
    return f"нужно {need} {MIN_SCORE}: у героя {have}"


def _requirement_gap(hero, character_class) -> str | None:
    for group in character_class.multiclass_requires:
        gap = _group_gap(hero, group)
        if gap is not None:
            return gap
    return None


def closed_reason(hero, registry, class_id, *, allowed=True) -> str | None:
    # None -- класс можно поднять; иначе причина для игрока
    held = [entry.class_id for entry in hero.sheet.classes]
    if class_id in held:
        return None
    if not allowed:
        return OFF_REASON
    gap = _requirement_gap(hero, registry.get("class", class_id))
    if gap is not None:
        return gap
    for own_id in held:
        own = registry.get("class", own_id)
        gap = _requirement_gap(hero, own)
        if gap is not None:
            return f"не выполнено требование своего класса {own.name}: {gap}"
    return None


def class_options(hero, registry, *, allowed=True) -> list[tuple[str, str | None]]:
    # [(id класса, причина закрытия или None)]: имеющиеся классы первыми, затем остальные по id
    held = [entry.class_id for entry in hero.sheet.classes]
    others = [class_id for class_id in registry.ids("class") if class_id not in held]
    return [
        (class_id, closed_reason(hero, registry, class_id, allowed=allowed))
        for class_id in held + others
    ]
