# /growth on|off -- настройка мира settings["growth"]: рост по отыгранному (шаг 150.4)
from ai_dm.game.multiclass import parse
from ai_dm.rules.growth import enabled
from ai_dm.state.memory import add_entry

__all__ = ["apply", "parse", "show_line"]


def show_line(world) -> str:
    note = "" if "growth" in world.settings else " (по умолчанию)"
    state = "включён" if enabled(world) else "выключен"
    return f"Рост по отыгранному: {state}{note}"


def apply(bundle, value: bool) -> str:
    # пишет настройку мира и хронику; возвращает строку для игрока
    bundle.world.settings["growth"] = value
    text = show_line(bundle.world)
    add_entry(bundle, "event", text)
    return text
