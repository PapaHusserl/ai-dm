"""Команда /dialog: короткие ответы в беседе или подробный рассказ до конца сцены (ПК, 20 и 30)."""

SHORT = "Беседа: короткие ответы в разговоре."
FULL = "Беседа: подробный рассказ до конца сцены."


def cmd_dialog(app, arg):
    scene = app.bundle.session.current_scene
    value = arg.strip()
    if value in ("on", "off"):
        scene.full_text = value == "off"
    elif value:
        return app.reply([f"Неизвестный параметр {value!r}. Параметры: on, off."])
    return app.reply([FULL if scene.full_text else SHORT])
