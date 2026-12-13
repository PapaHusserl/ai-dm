# Рост по отыгранному (шаг 150, docs/plan-150.md): счёт бросков героя за уровень.
from ai_dm.state.hero import HeroState

COUNTED_KINDS = ("check", "save", "attack")


def enabled(world) -> bool:
    # ключа нет -- выключено (решение 4 plan-150.md)
    return world.settings.get("growth", False) is True


def roll_key(request) -> str | None:
    if request.kind not in COUNTED_KINDS or not request.ability:
        return None
    if request.kind == "check" and request.skill:
        return f"check:{request.ability}:{request.skill}"
    return f"{request.kind}:{request.ability}"


def note_roll(hero, request) -> None:
    # счёт копится при любом положении настройки мира growth (критерий 3)
    if not isinstance(hero, HeroState):
        return
    key = roll_key(request)
    if key is None:
        return
    rolls = hero.growth.rolls
    rolls[key] = rolls.get(key, 0) + 1
