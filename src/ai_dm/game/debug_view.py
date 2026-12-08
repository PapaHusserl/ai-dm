from ai_dm.game import season_debug
from ai_dm.game.scene import hero_of
from ai_dm.rules import reprisal, tension
from ai_dm.rules.hidden import hidden_lines

OFF_HINT = "Отладка: выключена. Включить: /debug on"


def cmd_debug(app, arg):
    world = app.bundle.world
    value = arg.strip()
    if value in ("on", "off"):
        world.settings["debug"] = value == "on"
        return app.reply(["Отладка: включена" if value == "on" else "Отладка: выключена"])
    if value:
        return app.reply([f"Неизвестный параметр {value!r}. Параметры: on, off."])
    if not world.settings.get("debug"):
        return app.reply([OFF_HINT])
    hero = hero_of(app.bundle)
    lines = hidden_lines(app.registry, hero, world.locations[hero.location_id])
    zone = tension.zone_of(world, hero.location_id)
    if zone is not None and zone.tension is not None:
        lines += tension.debug_lines(zone, app.settings.rules)
    lines += reprisal.debug_lines(world)
    lines += season_debug.debug_lines(app.bundle, app.settings.rules.season)
    return app.reply(lines)
