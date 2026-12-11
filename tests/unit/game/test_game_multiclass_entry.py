# К-мульти, КМ9 (docs/plan-k-multi.md): шаг выбора навыка при входе в класс не первым в меню
#   уровня GameApp -- подпись шага, подписи навыков и инструментов, запись выбора в черновик.
from game_kit import ReactiveAdapter, make_app
from protocol_kit import make_bundle

from ai_dm.game.starter import fighter_choices
from ai_dm.rules.builder import build_character
from ai_dm.rules.level_up import begin_level_up
from ai_dm.rules.progression import MC_INSTRUMENT, MC_SKILL, level_up


def rogue_entry_app(registry, tmp_path):
    bundle = make_bundle(registry)
    old = bundle.heroes[0]
    hero = build_character(fighter_choices("hero"), registry)
    hero.location_id = old.location_id
    level_up(hero, registry)
    begin_level_up(hero, registry, class_id="rogue")
    hero.pending_level.draft.expertise = hero.sheet.skill_proficiencies[:2]
    bundle.heroes[0] = hero
    app = make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)
    app.pending = "level_up"
    return app


def test_step_titles():
    from ai_dm.game.app import CHOICE_TITLES

    assert CHOICE_TITLES[MC_SKILL] == "навык нового класса"
    assert CHOICE_TITLES[MC_INSTRUMENT] == "музыкальный инструмент нового класса"


def test_rogue_skill_step_menu_and_choice(registry, tmp_path):
    app = rogue_entry_app(registry, tmp_path)
    menu = app.menu_for("level_up")
    assert menu and all(app.menu_label(key) != key for key in menu)
    app.choose(menu[0])
    hero = app.bundle.heroes[0]
    assert hero.pending_level is None
    assert menu[0] in hero.sheet.skill_proficiencies
    assert "thieves_tools" in hero.sheet.tool_proficiencies


def test_instrument_label_from_item(registry, tmp_path):
    app = rogue_entry_app(registry, tmp_path)
    assert app.menu_label("lute") == "Лютня"
