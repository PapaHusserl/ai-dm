# К-мульти, КМ18 (docs/plan-k-multi.md, решения 2, 3, 8): окно повышения начинается с шага
#   «какой класс поднять» -- открытые классы пунктами, текущий первым; закрытые -- строками
#   «закрыт: <класс> — <причина>» над меню и не выбираются; затем HP и выборы как раньше;
#   выбранный класс доходит до commit_level_up.
#   Открыт один класс или мультикласс выключен -- шага нет, первым HP.
from game_kit import ReactiveAdapter, make_app
from protocol_kit import make_bundle

from ai_dm.core.rng import Rng
from ai_dm.game.starter import ranger_choices
from ai_dm.rules.builder import build_character
from ai_dm.rules.progression import xp_for_level

MAX_STEPS = 30


def ranger_app(registry, tmp_path, **settings):
    bundle = make_bundle(registry)
    hero = build_character(ranger_choices("hero"), registry)
    hero.location_id = bundle.heroes[0].location_id
    hero.sheet.xp = xp_for_level(2, registry)
    bundle.heroes[0] = hero
    bundle.world.settings.update(settings)
    app = make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)
    return app, app.handle("Осматриваюсь")


def hero(app):
    return app.bundle.heroes[0]


def closed_ids(app):
    return [cid for cid, reason in app.class_choices() if reason is not None]


def test_class_step_comes_first_with_current_class_on_top(registry, tmp_path):
    app, reply = ranger_app(registry, tmp_path)
    assert reply.pending == "level_up"
    assert reply.menu[0] == "ranger"
    assert len(reply.menu) > 1
    assert "average" not in reply.menu
    assert "Опыта хватает на новый уровень: выберите, какой класс поднять." in reply.lines


def test_closed_classes_are_lines_with_reason_and_not_in_menu(registry, tmp_path):
    app, reply = ranger_app(registry, tmp_path)
    closed = closed_ids(app)
    assert closed
    for class_id in closed:
        assert class_id not in reply.menu
        name = registry.get("class", class_id).name
        assert any(line.startswith(f"закрыт: {name} — нужно ") for line in reply.lines)
    assert app.choose(closed[0]).lines == ["Нет такого варианта."]


def test_class_label_is_the_class_name(registry, tmp_path):
    app, _ = ranger_app(registry, tmp_path)
    assert app.menu_label("ranger") == registry.get("class", "ranger").name


def test_second_class_reaches_commit(registry, tmp_path):
    app, reply = ranger_app(registry, tmp_path)
    other = next(cid for cid in reply.menu if cid != "ranger")
    reply = app.choose(other)
    assert reply.menu == ["average", "roll"]
    assert reply.lines == [
        f"Класс нового уровня: {registry.get('class', other).name}. Выберите, как прибавить HP."
    ]
    reply = app.choose("average")
    assert hero(app).pending_level is None or hero(app).pending_level.class_id == other
    for _ in range(MAX_STEPS):
        if hero(app).pending_level is None:
            break
        reply = app.choose(reply.menu[0])
    assert hero(app).pending_level is None
    assert [(e.class_id, e.level) for e in hero(app).sheet.classes] == [("ranger", 1), (other, 1)]
    assert hero(app).sheet.level == 2


def test_current_class_goes_on_as_before(registry, tmp_path):
    app, _ = ranger_app(registry, tmp_path)
    app.choose("ranger")
    app.choose("average")
    assert hero(app).pending_level.class_id == "ranger"


def test_roll_after_class_choice_rolls_that_class_die_and_syncs_rng(registry, tmp_path):
    app, reply = ranger_app(registry, tmp_path)
    other = next(cid for cid in reply.menu if cid != "ranger")
    rng = Rng.from_state(app.bundle.world.rng)
    start = rng.state
    con_mod = (hero(app).sheet.abilities["con"] - 10) // 2
    expected = max(1, rng.d(registry.get("class", other).hit_die) + con_mod)
    app.choose(other)
    app.choose("roll")
    pending = hero(app).pending_level
    assert (pending.class_id, pending.hp_gain) == (other, expected)
    assert app.bundle.world.rng != start
    assert app.bundle.world.rng == rng.state


def test_off_skips_the_class_step(registry, tmp_path):
    app, reply = ranger_app(registry, tmp_path, multiclass=False)
    assert reply.menu == ["average", "roll"]
    assert "Опыта хватает на новый уровень: выберите, как прибавить HP." in reply.lines
    assert not any(line.startswith("закрыт:") for line in reply.lines)
    app.choose("average")
    assert hero(app).pending_level.class_id == "ranger"


def test_single_open_class_skips_the_step_but_shows_closed(registry, tmp_path):
    bundle = make_bundle(registry)
    single = build_character(ranger_choices("hero"), registry)
    single.location_id = bundle.heroes[0].location_id
    single.sheet.xp = xp_for_level(2, registry)
    single.sheet.abilities["wis"] = 10
    bundle.heroes[0] = single
    app = make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)
    reply = app.handle("Осматриваюсь")
    assert reply.menu == ["average", "roll"]
    assert reply.lines[-len(closed_ids(app)) - 1] == (
        "Опыта хватает на новый уровень: выберите, как прибавить HP."
    )
    assert any("не выполнено требование своего класса" in line for line in reply.lines)
