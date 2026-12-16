# Шаг К8.11 (docs/plan-k8.md, решение 20, «Тестовые сценарии» К8.11): догон боевого стиля Чемпиона 7
# и Тактики защиты Охотника 7 при старте и /load, как догон экспертизы К8с.
# Ожидание: нет pending_level -> после экспертизы pending "fighting_style" / "defensive_tactics",
# строки «Боевой стиль: выберите второй стиль Чемпиона.» / «Тактика защиты: выберите вариант.»,
# выбор пишется сразу в лист (feats / feature_choices), ответ «Боевой стиль: <имя>.» /
# «Тактика защиты: <имя>.»; порядок экспертиза -> стиль -> тактика.
from game_kit import ReactiveAdapter, make_app
from protocol_kit import make_bundle
from test_k8_10_hunter_rules import hunter_at

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.persistence.store import save_slot
from ai_dm.rules.progression import choice_options, expertise_owed, level_up
from ai_dm.state.hero import LevelChoices, PendingLevel

SAVED_AT = "2026-01-01T12:00:00Z"
STYLE_LINE = "Боевой стиль: выберите второй стиль Чемпиона."
TACTICS_LINE = "Тактика защиты: выберите вариант."


def bundle_with(registry, hero):
    bundle = make_bundle(registry)
    hero.location_id = bundle.heroes[0].location_id
    bundle.heroes[0] = hero
    return bundle


def champion(registry, level=7, one_style=True):
    hero = build_hero("fighter", 6, registry)
    while hero.sheet.level < level:
        level_up(hero, registry)
    if not one_style:
        hero.sheet.feats.append("archery")
    return hero


def hunter(registry, level=7, tactics=False):
    hero = hunter_at(level, registry)
    if not tactics:
        hero.sheet.feature_choices.pop("defensive_tactics", None)
    return hero


def loaded(registry, tmp_path, hero):
    save_slot(tmp_path, bundle_with(registry, hero), "manual-k8s", saved_at=SAVED_AT)
    app = make_app(registry, tmp_path, ReactiveAdapter())
    reply = app.handle("/load k8s")
    return app, reply


def styles(app, registry):
    feats = app.bundle.heroes[0].sheet.feats
    return [f for f in feats if registry.get("feat", f).category == "fighting_style"]


# --- 1: стиль Чемпиона 7 ---

def test_load_of_champion_7_with_one_style_asks_for_style(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    assert app.pending == "fighting_style"


def test_load_announces_style_choice(registry, tmp_path):
    _, reply = loaded(registry, tmp_path, champion(registry))
    assert STYLE_LINE in reply.lines


def test_style_menu_has_fighter_styles_without_taken(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    menu = app.menu_for("fighting_style")
    assert menu
    assert not set(menu) & set(styles(app, registry))
    assert all(registry.get("feat", key).category == "fighting_style" for key in menu)


def test_style_choice_is_written_to_feats(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    key = app.menu_for("fighting_style")[0]
    app.choose(key)
    assert key in app.bundle.heroes[0].sheet.feats


def test_style_choice_reports_name_and_clears_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    key = app.menu_for("fighting_style")[0]
    reply = app.choose(key)
    assert reply.lines == [f"Боевой стиль: {registry.get('feat', key).name}."]
    assert app.pending is None


def test_start_with_owing_champion_asks_for_style(registry, tmp_path):
    app = make_app(
        registry, tmp_path, ReactiveAdapter(), bundle=bundle_with(registry, champion(registry))
    )
    assert app.pending == "fighting_style"


# --- 2: догона стиля нет ---

def test_champion_7_with_two_styles_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry, one_style=False))
    assert app.pending is None


def test_champion_6_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry, level=6))
    assert app.pending is None


def test_other_subclass_fighter_7_gets_no_menu(registry, tmp_path):
    hero = champion(registry)
    hero.sheet.primary.subclass_id = "battle_master"
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending is None


# --- 3: Тактика защиты Охотника 7 ---

def test_load_of_hunter_7_without_tactics_asks_for_tactics(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    assert app.pending == "defensive_tactics"


def test_load_announces_tactics_choice(registry, tmp_path):
    _, reply = loaded(registry, tmp_path, hunter(registry))
    assert TACTICS_LINE in reply.lines


def test_tactics_menu_has_two_variants(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    assert set(app.menu_for("defensive_tactics")) == {"escape_the_horde", "multiattack_defense"}


def test_tactics_choice_is_written_to_feature_choices(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    app.choose("multiattack_defense")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["defensive_tactics"] == ["multiattack_defense"]


def test_tactics_choice_reports_label_and_clears_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    reply = app.choose("escape_the_horde")
    assert reply.lines == [f"Тактика защиты: {app.plain_label('escape_the_horde')}."]
    assert app.pending is None


# --- 4: догона тактики нет ---

def test_hunter_6_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry, level=6))
    assert app.pending is None


def test_beast_master_11_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, build_hero("ranger", 11, registry))
    assert app.pending is None


def test_hunter_with_tactics_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry, tactics=True))
    assert app.pending is None


# --- 5: порядок ---

def test_expertise_comes_before_style(registry, tmp_path):
    # Чемпион 7 + плут 1: недобор экспертизы плута и стиля Чемпиона
    hero = champion(registry)
    level_up(hero, registry, class_id="rogue")
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "expertise"


def test_style_follows_expertise(registry, tmp_path):
    hero = champion(registry)
    level_up(hero, registry, class_id="rogue")
    app, _ = loaded(registry, tmp_path, hero)
    while app.pending == "expertise":
        app.choose(app.menu_for("expertise")[0])
    assert app.pending == "fighting_style"


def multi_hero(registry):
    # Чемпион 7 (два стиля) + следопыт-Охотник 7: третий стиль -- от следопыта, тактики нет
    hero = champion(registry, one_style=False)
    for _ in range(7):
        level_up(hero, registry, class_id="ranger")
    hero.sheet.classes[1].subclass_id = "hunter"
    hero.sheet.feature_choices.pop("defensive_tactics", None)
    while expertise_owed(hero, registry) > 0:
        hero.sheet.skill_expertise.append(choice_options(hero, registry, "expertise")[0])
    return hero


def test_style_comes_before_tactics(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, multi_hero(registry))
    assert app.pending == "fighting_style"


def test_style_choice_reply_announces_the_next_debt(registry, tmp_path):
    from ai_dm.game.app import CATCHUP_LINES

    app, _ = loaded(registry, tmp_path, multi_hero(registry))
    key = app.menu_for("fighting_style")[0]
    reply = app.choose(key)
    assert reply.lines == [
        f"Боевой стиль: {registry.get('feat', key).name}.",
        CATCHUP_LINES["defensive_tactics"],
    ]


def test_tactics_follows_style(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, multi_hero(registry))
    app.choose(app.menu_for("fighting_style")[0])
    assert app.pending == "defensive_tactics"


# --- 6: окно уровня, текст, неверный пункт, сейв ---

def test_pending_level_comes_before_style(registry, tmp_path):
    hero = champion(registry)
    hero.pending_level = PendingLevel(
        class_id="fighter", hp_gain=5, draft=LevelChoices(level=8)
    )
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "level_up"


def test_text_turn_is_refused_while_style_is_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    assert app.handle("Осматриваюсь").lines == ["Сначала нужно сделать выбор в меню."]


def test_text_turn_is_refused_while_tactics_is_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    assert app.handle("Осматриваюсь").lines == ["Сначала нужно сделать выбор в меню."]


def test_wrong_style_item_is_refused(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    reply = app.choose("no_such_style")
    assert reply.lines == ["Нет такого варианта."]
    assert app.pending == "fighting_style"


def test_wrong_tactics_item_is_refused(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    reply = app.choose("no_such_tactic")
    assert reply.lines == ["Нет такого варианта."]
    assert app.pending == "defensive_tactics"


def test_style_pick_survives_save_and_load_without_new_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    app.choose(app.menu_for("fighting_style")[0])
    save_slot(tmp_path, app.bundle, "manual-done", saved_at=SAVED_AT)
    other = make_app(registry, tmp_path, ReactiveAdapter())
    other.handle("/load done")
    assert other.pending is None


def test_unanswered_style_is_asked_again_after_save_and_load(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, champion(registry))
    save_slot(tmp_path, app.bundle, "manual-half", saved_at=SAVED_AT)
    other = make_app(registry, tmp_path, ReactiveAdapter())
    other.handle("/load half")
    assert other.pending == "fighting_style"


# --- 7: мультикласс ---

def test_multiclass_champion_7_plus_ranger_gets_fighter_styles(registry, tmp_path):
    hero = champion(registry)
    level_up(hero, registry, class_id="ranger")
    app, _ = loaded(registry, tmp_path, hero)
    menu = app.menu_for("fighting_style")
    assert app.pending == "fighting_style"
    assert menu
    assert not set(menu) & set(styles(app, registry))
