# Шаг 150, 150.4 (docs/plan-150.md): /growth on|off -- settings["growth"] в сейве, запись хроники,
#   автосейв; без аргумента -- показ (по умолчанию выключен); неверное значение -- ошибка,
#   состояние не меняется; строка в /help; rules.growth.enabled(world).
from game_kit import ReactiveAdapter, make_app
from protocol_kit import make_bundle

from ai_dm.persistence.store import load_slot


def app_of(registry, tmp_path, **settings):
    bundle = make_bundle(registry)
    bundle.world.settings.update(settings)
    return make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)


def text(app, line):
    return "\n".join(app.handle(line).lines)


def test_show_default_off(registry, tmp_path):
    shown = text(app_of(registry, tmp_path), "/growth")
    assert "выключен" in shown
    assert "по умолчанию" in shown


def test_on_saved_and_chronicled(registry, tmp_path):
    app = app_of(registry, tmp_path)
    reply = text(app, "/growth on")
    assert "включён" in reply
    saved = load_slot(tmp_path, "w1", "auto")
    assert saved.world.settings["growth"] is True
    events = [e.text for e in saved.chronicle.entries if e.kind == "event"]
    assert any("включён" in line for line in events)


def test_off_after_on(registry, tmp_path):
    app = app_of(registry, tmp_path, growth=True)
    assert "включён" in text(app, "/growth")
    reply = text(app, "/growth off")
    assert "выключен" in reply
    assert load_slot(tmp_path, "w1", "auto").world.settings["growth"] is False
    shown = text(app, "/growth")
    assert "выключен" in shown
    assert "по умолчанию" not in shown


def test_bad_value_keeps_state(registry, tmp_path):
    app = app_of(registry, tmp_path)
    assert "Значения: on, off" in text(app, "/growth maybe")
    assert "growth" not in app.bundle.world.settings


def test_show_line_exact_texts(registry):
    from ai_dm.game.growth import show_line

    world = make_bundle(registry).world
    assert show_line(world) == "Рост по отыгранному: выключен (по умолчанию)"
    world.settings["growth"] = True
    assert show_line(world) == "Рост по отыгранному: включён"
    world.settings["growth"] = False
    assert show_line(world) == "Рост по отыгранному: выключен"


def test_help_lists_command(registry, tmp_path):
    assert "growth" in text(app_of(registry, tmp_path), "/help")


def test_enabled_default_false(registry):
    from ai_dm.rules.growth import enabled

    assert enabled(make_bundle(registry).world) is False


def test_enabled_true_after_setting(registry):
    from ai_dm.rules.growth import enabled

    world = make_bundle(registry).world
    world.settings["growth"] = True
    assert enabled(world) is True
