# К-мульти, КМ17 (docs/plan-k-multi.md, решение 5): /multiclass on|off -- settings["multiclass"]
#   в сейве, запись хроники, автосейв; без аргумента -- показ (по умолчанию включён);
#   неверное значение -- ошибка, состояние не меняется; строка в /help.
from game_kit import ReactiveAdapter, make_app
from protocol_kit import make_bundle

from ai_dm.persistence.store import load_slot


def app_of(registry, tmp_path, **settings):
    bundle = make_bundle(registry)
    bundle.world.settings.update(settings)
    return make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)


def text(app, line):
    return "\n".join(app.handle(line).lines)


def test_show_default_on(registry, tmp_path):
    assert text(app_of(registry, tmp_path), "/multiclass") == "Мультикласс: включён (по умолчанию)"


def test_off_saved_and_chronicled(registry, tmp_path):
    app = app_of(registry, tmp_path)
    assert text(app, "/multiclass off") == "Мультикласс: выключен"
    saved = load_slot(tmp_path, "w1", "auto")
    assert saved.world.settings["multiclass"] is False
    assert "Мультикласс: выключен" in [e.text for e in saved.chronicle.entries if e.kind == "event"]


def test_on_after_off(registry, tmp_path):
    app = app_of(registry, tmp_path, multiclass=False)
    assert text(app, "/multiclass") == "Мультикласс: выключен"
    app.handle("/multiclass on")
    assert load_slot(tmp_path, "w1", "auto").world.settings["multiclass"] is True
    assert text(app, "/multiclass") == "Мультикласс: включён"


def test_bad_value_keeps_state(registry, tmp_path):
    app = app_of(registry, tmp_path)
    assert "Значения: on, off" in text(app, "/multiclass maybe")
    assert "multiclass" not in app.bundle.world.settings


def test_help_lists_command(registry, tmp_path):
    assert "multiclass" in text(app_of(registry, tmp_path), "/help")
