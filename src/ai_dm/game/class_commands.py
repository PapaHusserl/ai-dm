# Команды умений классов вне боя: Магическая хитрость колдуна (К6 К5).
from ai_dm.game.scene import hero_of
from ai_dm.rules.rests import CUNNING_S, magical_cunning


def cmd_cunning(app, arg):
    if app.bundle.session.active_combat is not None:
        return app.reply(["Магическая хитрость — минута обряда, в бою нельзя."])
    lines = magical_cunning(hero_of(app.bundle), app.registry)
    if not lines:
        return app.reply(["Магическая хитрость: возвращать нечего или уже использована."])
    app.bundle.world.clock.advance(CUNNING_S)
    return app.reply(lines)
