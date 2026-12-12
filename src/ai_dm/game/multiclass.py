# /multiclass on|off -- настройка мира settings["multiclass"] (К-мульти, решение 5, КМ17)
from ai_dm.rules.multiclass import enabled
from ai_dm.state.memory import add_entry

VALUES = {"on": True, "off": False}


def show_line(world) -> str:
    note = "" if "multiclass" in world.settings else " (по умолчанию)"
    state = "включён" if enabled(world) else "выключен"
    return f"Мультикласс: {state}{note}"


def parse(arg):
    # (значение, ошибка): ошибка -- строка игроку
    value = arg.strip()
    if value not in VALUES:
        return None, f"Неизвестное значение {value!r}. Значения: on, off."
    return VALUES[value], None


def apply(bundle, value: bool) -> str:
    # пишет настройку мира и хронику; возвращает строку для игрока
    bundle.world.settings["multiclass"] = value
    text = show_line(bundle.world)
    add_entry(bundle, "event", text)
    return text
