# Шаг 150.8 (docs/plan-150.md): окно повышения при настройке мира growth. Варианты шага идут через
#   rules.growth.ordered (отыгранное выше), подпись -- «<прежняя подпись> — <пометка>»
#   (GameApp.menu_label); при выкл. порядок и подписи прежние; шаг класса и меню HP не меняются;
#   мультикласс -- общий счёт героя.
from game_kit import ReactiveAdapter, make_app, scripted, state_of
from protocol_kit import make_bundle

from ai_dm.game.starter import ranger_choices
from ai_dm.rules.builder import build_character
from ai_dm.rules.level_up import step_options
from ai_dm.rules.names import ABILITY_NAMES
from ai_dm.rules.progression import apply_level_choices, level_up, xp_for_level
from ai_dm.state.hero import GrowthMark, LearnedSpell, LevelChoices

SEP = " — "


def ranger_app(registry, tmp_path, level=1, target=2, **settings):
    # рейнджер с опытом на уровень target; settings -- настройки мира (growth, multiclass)
    bundle = make_bundle(registry)
    hero = build_character(ranger_choices("hero"), registry)
    hero.location_id = bundle.heroes[0].location_id
    hero.sheet.xp = xp_for_level(target, registry)
    if level >= 2:
        level_up(hero, registry)
        apply_level_choices(
            hero, registry, LevelChoices(level=2, fighting_style="archery", expertise=["survival"])
        )
    if level >= 3:
        hero.sheet.primary.level = level
        hero.sheet.level_history = ["ranger"] * level
        hero.sheet.primary.subclass_id = "beast_master"
        hero.sheet.prepared_of()[:] = ["cure_wounds", "fog_cloud", "goodberry", "alarm"]
    bundle.heroes[0] = hero
    bundle.world.settings.update({"multiclass": False, **settings})
    return make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)


def asi_app(registry, tmp_path, **settings):
    app = ranger_app(registry, tmp_path, level=3, target=4, **settings)
    app.handle("Осматриваюсь")
    app.choose("average")
    assert "dex+2" in app.menu_for("level_up")
    return app


def spells_app(registry, tmp_path, **settings):
    app = ranger_app(registry, tmp_path, level=2, target=3, **settings)
    app.handle("Осматриваюсь")
    app.choose("average")
    app.choose("beast_master")
    assert "cure_wounds" in app.menu_for("level_up")
    return app


def hero(app):
    return app.bundle.heroes[0]


def menu(app):
    return app.menu_for("level_up")


def labels(app):
    return [app.menu_label(key) for key in menu(app)]


def test_off_keeps_order_and_plain_labels_on_asi_step(registry, tmp_path):
    app = asi_app(registry, tmp_path)
    hero(app).growth.rolls["save:wis"] = 5
    assert menu(app) == step_options(hero(app), registry)
    assert not any(SEP in label for label in labels(app))
    assert app.menu_label("wis+2") == f"{ABILITY_NAMES['wis']} +2"


def test_off_explicit_false_equals_missing_key(registry, tmp_path):
    missing = asi_app(registry, tmp_path)
    explicit = asi_app(registry, tmp_path, growth=False)
    for app in (missing, explicit):
        hero(app).growth.rolls["save:wis"] = 5
    assert (menu(explicit), labels(explicit)) == (menu(missing), labels(missing))


def test_on_without_marks_keeps_order_and_adds_unplayed_note(registry, tmp_path):
    before = asi_app(registry, tmp_path)
    plain = menu(before)
    plain_labels = labels(before)
    app = asi_app(registry, tmp_path, growth=True)
    assert menu(app) == plain
    assert labels(app) == [f"{label}{SEP}нужно обоснование мастера" for label in plain_labels]


def test_on_played_ability_goes_first_with_roll_count_note(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.rolls.update({"save:wis": 2, "check:wis:survival": 1})
    assert menu(app)[0] == "wis+2"
    assert app.menu_label("wis+2") == f"{ABILITY_NAMES['wis']} +2{SEP}отыграно: 3 бросков Мудрость"


def test_on_more_played_ability_goes_above_less_played(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    # вес = броски × прибавка: wis+2 = 8, con+wis = 5, con+2 = 2
    hero(app).growth.rolls.update({"save:con": 1, "save:wis": 4})
    items = menu(app)
    assert items[0] == "wis+2"
    assert items.index("con+wis") < items.index("con+2")


def test_on_pair_note_names_both_abilities(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.rolls.update({"save:dex": 1, "save:wis": 1})
    base = f"{ABILITY_NAMES['dex']} +1, {ABILITY_NAMES['wis']} +1"
    assert app.menu_label("dex+wis") == f"{base}{SEP}отыграно: 2 бросков Ловкость и Мудрость"


def test_on_master_mark_goes_above_unplayed_with_reason_note(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.marks.append(GrowthMark(kind="ability", id="cha", reason="уговорил стражу"))
    assert menu(app)[0] == "cha+2"
    assert app.menu_label("cha+2") == (
        f"{ABILITY_NAMES['cha']} +2{SEP}отмечено мастером: уговорил стражу"
    )


def test_on_does_not_change_foreign_step_fighting_style(registry, tmp_path):
    off = ranger_app(registry, tmp_path)
    off.handle("Осматриваюсь")
    off.choose("average")
    on = ranger_app(registry, tmp_path, growth=True)
    on.handle("Осматриваюсь")
    on.choose("average")
    assert "archery" in menu(on)
    assert menu(on) == menu(off)
    assert labels(on) == labels(off)
    assert not any(SEP in label for label in labels(on))


def test_on_does_not_change_hp_menu_or_its_labels(registry, tmp_path):
    app = ranger_app(registry, tmp_path, growth=True)
    reply = app.handle("Осматриваюсь")
    assert reply.menu == ["average", "roll"]
    assert [app.menu_label(key) for key in reply.menu] == [
        app.menu_label("average"), app.menu_label("roll"),
    ]
    assert not any(SEP in app.menu_label(key) for key in reply.menu)


def test_on_does_not_change_class_step_menu_or_labels(registry, tmp_path):
    app = ranger_app(registry, tmp_path, growth=True, multiclass=True)
    hero(app).growth.rolls["save:wis"] = 5
    reply = app.handle("Осматриваюсь")
    assert reply.menu[0] == "ranger"
    assert len(reply.menu) > 1
    for class_id in reply.menu:
        assert app.menu_label(class_id) == registry.get("class", class_id).name


def test_on_learned_spell_goes_first_on_spells_step_with_source_note(registry, tmp_path):
    app = spells_app(registry, tmp_path, growth=True)
    last = menu(app)[-1]
    assert menu(app)[0] != last
    name = registry.get("spell", last).name
    hero(app).growth.learned.append(LearnedSpell(spell_id=last, source="scroll"))
    assert menu(app)[0] == last
    assert app.menu_label(last) == f"{name}{SEP}узнано: свиток"


def test_on_other_spells_keep_order_and_unplayed_note(registry, tmp_path):
    app = spells_app(registry, tmp_path, growth=True)
    order = menu(app)
    last = order[-1]
    hero(app).growth.learned.append(LearnedSpell(spell_id=last, source="teacher"))
    assert menu(app) == [last, *order[:-1]]
    first = order[0]
    assert app.menu_label(first) == (
        f"{registry.get('spell', first).name}{SEP}нужно обоснование мастера"
    )


def test_off_learned_spell_does_not_move_or_change_label(registry, tmp_path):
    app = spells_app(registry, tmp_path)
    order = menu(app)
    plain = labels(app)
    hero(app).growth.learned.append(LearnedSpell(spell_id=order[-1], source="scroll"))
    assert (menu(app), labels(app)) == (order, plain)


def test_on_learned_spell_outside_step_options_does_not_appear(registry, tmp_path):
    app = spells_app(registry, tmp_path, growth=True)
    order = menu(app)
    assert "magic_missile" not in order
    hero(app).growth.learned.append(LearnedSpell(spell_id="magic_missile", source="book"))
    assert menu(app) == order


# 150.9: подтверждение повышения -- GameApp передаёт growth.enabled(world) в commit_level_up


def choose_asi_and_finish(app, key):
    # у следопыта 4 после ASI -- шаг заклинаний: доигрывается узнанным заклинанием,
    # чтобы долг обоснования был только за ASI
    app.choose(key)
    while hero(app).pending_level is not None:
        first = app.menu_for("level_up")[0]
        hero(app).growth.learned.append(LearnedSpell(spell_id=first, source="book"))
        app.choose(first)


def test_on_confirm_writes_owed_and_scene_and_clears_rolls_and_marks(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.rolls["save:wis"] = 2
    hero(app).growth.marks.append(GrowthMark(kind="skill", id="stealth", reason="прокрался"))
    choose_asi_and_finish(app, "str+2")
    assert hero(app).pending_level is None
    assert hero(app).growth.owed == ["asi_or_feat: Сила +2"]
    assert "уровень 4" in hero(app).growth.scene
    assert "Сила +2" in hero(app).growth.scene
    assert "прокрался" in hero(app).growth.scene
    assert hero(app).growth.rolls == {}
    assert hero(app).growth.marks == []


def test_on_confirm_of_played_choice_owes_nothing(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.rolls["save:wis"] = 2
    choose_asi_and_finish(app, "wis+2")
    assert hero(app).growth.owed == []
    assert "Мудрость" in hero(app).growth.scene


def test_off_confirm_clears_rolls_and_marks_but_writes_no_owed_or_scene(registry, tmp_path):
    app = asi_app(registry, tmp_path)
    hero(app).growth.rolls["save:wis"] = 2
    hero(app).growth.marks.append(GrowthMark(kind="skill", id="stealth", reason="прокрался"))
    choose_asi_and_finish(app, "str+2")
    assert hero(app).sheet.level == 4
    assert hero(app).growth.rolls == {}
    assert hero(app).growth.marks == []
    assert hero(app).growth.owed == []
    assert hero(app).growth.scene == ""


def test_on_confirm_removes_chosen_spells_from_learned(registry, tmp_path):
    app = spells_app(registry, tmp_path, growth=True)
    spell = menu(app)[-1]
    other = "magic_missile"
    hero(app).growth.learned.extend(
        [LearnedSpell(spell_id=spell, source="scroll"), LearnedSpell(spell_id=other, source="book")]
    )
    app.choose(spell)
    while hero(app).pending_level is not None:
        app.choose(menu(app)[0])
    assert [item.spell_id for item in hero(app).growth.learned] == [other]


def test_multiclass_second_class_sees_same_growth_data_on_cantrip_step(registry, tmp_path):
    app = ranger_app(registry, tmp_path, growth=True, multiclass=True)
    hero(app).growth.learned.append(LearnedSpell(spell_id="sacred_flame", source="seen"))
    app.handle("Осматриваюсь")
    app.choose("cleric")
    app.choose("average")
    assert hero(app).pending_level.class_id == "cleric"
    assert menu(app)[0] == "sacred_flame"
    name = registry.get("spell", "sacred_flame").name
    assert app.menu_label("sacred_flame") == f"{name}{SEP}узнано: увидено"
    light = registry.get("spell", "light").name
    assert app.menu_label("light") == f"{light}{SEP}нужно обоснование мастера"


# 150.10: ход после повышения -- owed/scene уходят в контекст мастера (state.growth) и очищаются

FATAL = [{"error": "fatal", "message": "ключ отозван"}]


def turn_state(app, text):
    # ход игрока; state первого запроса мастера в этом ходу (а не первого хода игры)
    start = len(app.adapter.requests)
    app.handle(text)
    return state_of(app.adapter.requests[start])


def test_on_next_turn_gives_master_justify_and_scene_then_clears(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    choose_asi_and_finish(app, "str+2")
    owed = list(hero(app).growth.owed)
    scene = hero(app).growth.scene
    assert owed and scene
    growth = turn_state(app, "Иду дальше")["growth"]
    assert growth["justify"] == owed
    assert growth["scene"] == scene
    assert hero(app).growth.owed == []
    assert hero(app).growth.scene == ""


def test_on_second_turn_has_no_justify_or_scene(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    choose_asi_and_finish(app, "str+2")
    app.handle("Иду дальше")
    app.handle("Иду ещё")
    growth = state_of(app.adapter.requests[-1])["growth"]
    assert "justify" not in growth
    assert "scene" not in growth


def test_on_played_choice_turn_has_scene_but_no_justify(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    hero(app).growth.rolls["save:wis"] = 2
    choose_asi_and_finish(app, "wis+2")
    growth = turn_state(app, "Иду дальше")["growth"]
    assert "justify" not in growth
    assert "Мудрость" in growth["scene"]


def test_off_next_turn_has_no_growth_key(registry, tmp_path):
    app = asi_app(registry, tmp_path)
    choose_asi_and_finish(app, "str+2")
    assert "growth" not in turn_state(app, "Иду дальше")


def test_on_failed_turn_keeps_owed_and_scene(registry, tmp_path):
    app = asi_app(registry, tmp_path, growth=True)
    choose_asi_and_finish(app, "str+2")
    app.runner.set_adapter(scripted(FATAL))
    owed = list(hero(app).growth.owed)
    scene = hero(app).growth.scene
    reply = app.handle("Иду дальше")
    assert reply.turn.committed is False
    assert hero(app).growth.owed == owed
    assert hero(app).growth.scene == scene
