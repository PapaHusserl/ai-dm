# Шаг К9.14 (docs/plan-k9.md, решения 5 и 21, «К9.14 — критерии и тестовые сценарии»): догон
# пропущенных выборов заклинателей 6-10 при старте и /load, как догон К8.11.
# Ожидание: нет выбора в feature_choices -> pending = id умения (blessed_strikes, elemental_fury,
# elemental_affinity, fiendish_resilience) или ключ списка (metamagic, eldritch_invocations,
# magical_discoveries) / подвыбора воззвания; строки «<Умение>: выберите вариант.» /
# «<Умение>: выберите ещё N.», ответ «<Умение>: <вариант>.»; выбор сразу пишется в
# sheet.feature_choices; порядок: экспертиза -> стиль -> Тактика -> новые пункты по уровню умения.
from game_kit import ReactiveAdapter, make_app
from test_k8_11_catchup import bundle_with, champion, hunter

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.persistence.store import save_slot
from ai_dm.rules.progression import choice_options, expertise_owed, level_up

SAVED_AT = "2026-01-01T12:00:00Z"
LIST_FEATURE = {
    "metamagic": "metamagic",
    "eldritch_invocations": "eldritch_invocations",
    "magical_discoveries": "magical_discoveries",
}


def name_of(registry, feature_id):
    return registry.get("feature", feature_id).name


def invite(registry, feature_id):
    return f"{name_of(registry, feature_id)}: выберите вариант."


def invite_more(registry, key, count):
    return f"{name_of(registry, LIST_FEATURE[key])}: выберите ещё {count}."


def loaded(registry, tmp_path, hero):
    save_slot(tmp_path, bundle_with(registry, hero), "manual-k9", saved_at=SAVED_AT)
    app = make_app(registry, tmp_path, ReactiveAdapter())
    reply = app.handle("/load k9")
    return app, reply


def without(registry, class_id, level, key, keep=0):
    # герой с пропущенным выбором key: ключ снят целиком или оставлено keep первых вариантов
    hero = build_hero(class_id, level, registry)
    if keep:
        hero.sheet.feature_choices[key] = hero.sheet.feature_choices[key][:keep]
    else:
        hero.sheet.feature_choices.pop(key)
    return hero


def cleric_strikes(registry):
    return without(registry, "cleric", 7, "blessed_strikes")


def druid_fury(registry):
    return without(registry, "druid", 7, "elemental_fury")


def dragon_affinity(registry):
    return without(registry, "sorcerer", 6, "elemental_affinity")


def fiend_resilience(registry):
    return without(registry, "warlock", 10, "fiendish_resilience")


def lore_bard(registry):
    return without(registry, "bard", 6, "magical_discoveries")


def metamagic_sorcerer(registry):
    return without(registry, "sorcerer", 10, "metamagic", keep=3)


def invocation_warlock(registry, level=9, keep=6):
    return without(registry, "warlock", level, "eldritch_invocations", keep=keep)


def add_class(registry, hero, class_id, levels, subclass_id=None):
    for _ in range(levels):
        level_up(hero, registry, class_id=class_id)
    if subclass_id is not None:
        hero.sheet.classes[-1].subclass_id = subclass_id
    while expertise_owed(hero, registry) > 0:
        hero.sheet.skill_expertise.append(choice_options(hero, registry, "expertise")[0])
    return hero


# --- 1: меню при старте и /load, выбор пишется сразу ---

def test_start_with_owing_cleric_asks_for_strikes(registry, tmp_path):
    bundle = bundle_with(registry, cleric_strikes(registry))
    app = make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)
    assert app.pending == "blessed_strikes"


def test_load_of_owing_cleric_asks_for_strikes(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    assert app.pending == "blessed_strikes"


def test_choice_is_written_to_feature_choices_at_once(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    app.choose("potent_spellcasting")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["blessed_strikes"] == ["potent_spellcasting"]


def test_answered_choice_clears_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    app.choose("divine_strike")
    assert app.pending is None


def test_text_turn_is_refused_while_catchup_is_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    assert app.handle("Осматриваюсь").lines == ["Сначала нужно сделать выбор в меню."]


def test_wrong_item_is_refused_and_pending_stays(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    reply = app.choose("no_such_option")
    assert reply.lines == ["Нет такого варианта."]
    assert app.pending == "blessed_strikes"


def test_choice_survives_save_and_load_without_new_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    app.choose("divine_strike")
    save_slot(tmp_path, app.bundle, "manual-done", saved_at=SAVED_AT)
    other = make_app(registry, tmp_path, ReactiveAdapter())
    other.handle("/load done")
    assert other.pending is None


def test_unanswered_choice_is_asked_again_after_save_and_load(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    save_slot(tmp_path, app.bundle, "manual-half", saved_at=SAVED_AT)
    other = make_app(registry, tmp_path, ReactiveAdapter())
    other.handle("/load half")
    assert other.pending == "blessed_strikes"


# --- 2: умения с одним вариантом ---

def test_cleric_7_menu_has_both_strikes(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    assert set(app.menu_for("blessed_strikes")) == {"divine_strike", "potent_spellcasting"}


def test_druid_7_asks_for_elemental_fury(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, druid_fury(registry))
    assert app.pending == "elemental_fury"


def test_druid_fury_menu_and_write(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, druid_fury(registry))
    assert set(app.menu_for("elemental_fury")) == {"potent_spellcasting", "primal_strike"}
    app.choose("primal_strike")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["elemental_fury"] == ["primal_strike"]


def test_dragon_sorcerer_6_asks_for_affinity(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, dragon_affinity(registry))
    assert app.pending == "elemental_affinity"


def test_dragon_affinity_menu_and_write(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, dragon_affinity(registry))
    assert "affinity_fire" in app.menu_for("elemental_affinity")
    app.choose("affinity_fire")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["elemental_affinity"] == ["affinity_fire"]


def test_fiend_warlock_10_asks_for_resilience(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, fiend_resilience(registry))
    assert app.pending == "fiendish_resilience"


def test_fiend_resilience_menu_and_write(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, fiend_resilience(registry))
    assert "fiendish_fire" in app.menu_for("fiendish_resilience")
    app.choose("fiendish_fire")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["fiendish_resilience"] == ["fiendish_fire"]


def test_hunter_7_without_tactics_still_asks_for_tactics(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, hunter(registry))
    assert app.pending == "defensive_tactics"


# --- 3: списки с недобором ---

def test_sorcerer_10_with_three_metamagic_asks_for_one(registry, tmp_path):
    app, reply = loaded(registry, tmp_path, metamagic_sorcerer(registry))
    assert app.pending == "metamagic"
    assert invite_more(registry, "metamagic", 1) in reply.lines


def test_metamagic_menu_has_no_taken_and_choice_is_appended(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, metamagic_sorcerer(registry))
    taken = set(app.bundle.heroes[0].sheet.feature_choices["metamagic"])
    menu = app.menu_for("metamagic")
    assert menu
    assert not set(menu) & taken
    app.choose(menu[0])
    chosen = app.bundle.heroes[0].sheet.feature_choices["metamagic"]
    assert chosen == [*sorted(taken, key=chosen.index), menu[0]]
    assert len(chosen) == 4
    assert app.pending is None


def test_warlock_9_with_six_invocations_asks_for_one(registry, tmp_path):
    app, reply = loaded(registry, tmp_path, invocation_warlock(registry))
    assert app.pending == "eldritch_invocations"
    assert invite_more(registry, "eldritch_invocations", 1) in reply.lines


def test_warlock_7_with_five_invocations_asks_for_one(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry, level=7, keep=5))
    assert app.pending == "eldritch_invocations"


def test_invocation_menu_has_no_taken_and_only_met_prerequisites(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    owned = set(app.bundle.heroes[0].sheet.feature_choices["eldritch_invocations"])
    menu = app.menu_for("eldritch_invocations")
    assert "fiendish_vigor" in menu
    assert not set(menu) & owned
    for key in menu:
        feature = registry.get("feature", key)
        assert feature.min_level is None or feature.min_level <= 9
        assert all(required in owned for required in feature.requires)


def test_invocation_choice_is_written_and_reported(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    reply = app.choose("fiendish_vigor")
    sheet = app.bundle.heroes[0].sheet
    assert "fiendish_vigor" in sheet.feature_choices["eldritch_invocations"]
    assert len(sheet.feature_choices["eldritch_invocations"]) == 7
    assert reply.lines == [
        f"{name_of(registry, 'eldritch_invocations')}: {app.plain_label('fiendish_vigor')}."
    ]
    assert app.pending is None


def test_invocation_debt_without_options_gives_no_menu(registry, tmp_path, monkeypatch):
    hero = invocation_warlock(registry)
    owned = hero.sheet.feature_choices["eldritch_invocations"]
    monkeypatch.setattr(registry.get("feature", "eldritch_invocations"), "options", list(owned))
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending is None


def test_lore_bard_6_with_no_discoveries_asks_for_two(registry, tmp_path):
    app, reply = loaded(registry, tmp_path, lore_bard(registry))
    assert app.pending == "magical_discoveries"
    assert invite_more(registry, "magical_discoveries", 2) in reply.lines


def test_second_discovery_follows_the_first(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, lore_bard(registry))
    menu = app.menu_for("magical_discoveries")
    reply = app.choose(menu[0])
    assert app.pending == "magical_discoveries"
    assert reply.lines == [
        f"{name_of(registry, 'magical_discoveries')}: {app.plain_label(menu[0])}.",
        invite_more(registry, "magical_discoveries", 1),
    ]


def test_discoveries_are_written_one_by_one_without_repeat(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, lore_bard(registry))
    first = app.menu_for("magical_discoveries")[0]
    app.choose(first)
    second_menu = app.menu_for("magical_discoveries")
    assert first not in second_menu
    app.choose(second_menu[0])
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["magical_discoveries"] == [first, second_menu[0]]
    assert app.pending is None


def test_one_discovery_missing_asks_for_one(registry, tmp_path):
    hero = without(registry, "bard", 6, "magical_discoveries", keep=1)
    app, reply = loaded(registry, tmp_path, hero)
    assert invite_more(registry, "magical_discoveries", 1) in reply.lines


# --- 4: подвыбор воззвания ---

def test_invocation_with_subpick_is_followed_by_its_subpick(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    app.choose("repelling_blast")
    assert app.pending == "repelling_blast_cantrip"
    assert "eldritch_blast" in app.menu_for("repelling_blast_cantrip")


def test_subpick_choice_is_written_and_clears_pending(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    app.choose("repelling_blast")
    app.choose("eldritch_blast")
    sheet = app.bundle.heroes[0].sheet
    assert sheet.feature_choices["repelling_blast_cantrip"] == ["eldritch_blast"]
    assert "repelling_blast" in sheet.feature_choices["eldritch_invocations"]
    assert app.pending is None


def test_first_ones_subpick_offers_origin_feats(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    app.choose("lessons_of_the_first_ones")
    menu = app.menu_for("first_ones_feat")
    assert app.pending == "first_ones_feat"
    assert menu
    assert all(registry.get("feat", f).category == "origin" for f in menu)


def test_plain_invocation_has_no_subpick(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, invocation_warlock(registry))
    app.choose("fiendish_vigor")
    assert app.pending is None


# --- 5: порядок ---

def test_new_item_comes_after_tactics(registry, tmp_path):
    hero = add_class(registry, hunter(registry), "cleric", 7)
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "defensive_tactics"
    app.choose("escape_the_horde")
    assert app.pending == "blessed_strikes"


def test_new_item_comes_after_champion_style(registry, tmp_path):
    hero = add_class(registry, champion(registry), "cleric", 7)
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "fighting_style"
    app.choose(app.menu_for("fighting_style")[0])
    assert app.pending == "blessed_strikes"


def test_new_item_comes_after_expertise(registry, tmp_path):
    hero = champion(registry, one_style=False)
    add_class(registry, hero, "cleric", 7)
    level_up(hero, registry, class_id="rogue")
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "expertise"
    while app.pending == "expertise":
        app.choose(app.menu_for("expertise")[0])
    assert app.pending == "blessed_strikes"


def test_lower_ability_level_goes_first(registry, tmp_path):
    # Драконье родство (6) раньше Благословенных ударов (7), хотя класс чародея у героя вторым
    hero = add_class(registry, cleric_strikes(registry), "sorcerer", 6, "draconic_sorcery")
    hero.sheet.feature_choices["metamagic"] = ["careful_spell", "distant_spell"]
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "elemental_affinity"
    app.choose("affinity_fire")
    assert app.pending == "blessed_strikes"


def test_same_ability_level_goes_by_class_order(registry, tmp_path):
    # чародей (Родство 6) первым классом, бард Знаний (Открытия 6) вторым
    hero = add_class(registry, dragon_affinity(registry), "bard", 6, "college_of_lore")
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "elemental_affinity"
    app.choose("affinity_fire")
    assert app.pending == "magical_discoveries"


def test_same_ability_level_goes_by_class_order_reversed(registry, tmp_path):
    hero = add_class(registry, lore_bard(registry), "sorcerer", 6, "draconic_sorcery")
    hero.sheet.feature_choices["metamagic"] = ["careful_spell", "distant_spell"]
    hero.sheet.feature_choices.pop("elemental_affinity", None)
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending == "magical_discoveries"


def test_reply_announces_the_next_debt(registry, tmp_path):
    hero = add_class(registry, cleric_strikes(registry), "sorcerer", 6, "draconic_sorcery")
    hero.sheet.feature_choices["metamagic"] = ["careful_spell", "distant_spell"]
    app, _ = loaded(registry, tmp_path, hero)
    reply = app.choose("affinity_fire")
    assert reply.lines == [
        f"{name_of(registry, 'elemental_affinity')}: {app.plain_label('affinity_fire')}.",
        invite(registry, "blessed_strikes"),
    ]


# --- 6: строки ---

def test_invitation_line_uses_registry_name(registry, tmp_path):
    _, reply = loaded(registry, tmp_path, cleric_strikes(registry))
    assert invite(registry, "blessed_strikes") in reply.lines


def test_invitation_for_each_single_choice_ability(registry, tmp_path):
    cases = {
        "elemental_fury": druid_fury(registry),
        "elemental_affinity": dragon_affinity(registry),
        "fiendish_resilience": fiend_resilience(registry),
    }
    for feature_id, hero in cases.items():
        _, reply = loaded(registry, tmp_path, hero)
        assert invite(registry, feature_id) in reply.lines


def test_answer_line_has_name_and_label(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, cleric_strikes(registry))
    reply = app.choose("divine_strike")
    assert reply.lines == [
        f"{name_of(registry, 'blessed_strikes')}: {app.plain_label('divine_strike')}."
    ]


# --- 7: догона нет ---

def test_built_heroes_have_no_menu(registry, tmp_path):
    heroes = [
        build_hero("cleric", 7, registry), build_hero("druid", 7, registry),
        build_hero("sorcerer", 10, registry), build_hero("warlock", 10, registry),
        build_hero("bard", 6, registry),
    ]
    for hero in heroes:
        app, _ = loaded(registry, tmp_path, hero)
        assert app.pending is None


def test_cleric_6_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, build_hero("cleric", 6, registry))
    assert app.pending is None


def test_bard_5_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, build_hero("bard", 5, registry))
    assert app.pending is None


def test_sorcerer_9_without_new_metamagic_gets_no_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, build_hero("sorcerer", 9, registry))
    assert app.pending is None


def test_warlock_6_gets_no_invocation_menu(registry, tmp_path):
    app, _ = loaded(registry, tmp_path, build_hero("warlock", 6, registry))
    assert app.pending is None


def test_sorcerer_without_subclass_gets_no_affinity_menu(registry, tmp_path):
    hero = build_hero("sorcerer", 6, registry)
    hero.sheet.feature_choices.pop("elemental_affinity")
    hero.sheet.primary.subclass_id = None
    app, _ = loaded(registry, tmp_path, hero)
    assert app.pending is None


# --- 8: добор выживших мутантов (модуль caster_catchup напрямую) ---

def test_list_owed_without_table_is_step_zero_and_nothing_owed(registry):
    from types import SimpleNamespace

    from ai_dm.rules.caster_catchup import list_owed

    feature = SimpleNamespace(id="metamagic", picks_by_level=None)
    assert list_owed(build_hero("sorcerer", 10, registry), registry, feature, 10) == (0, 0)


def test_single_option_debt_counts_one(registry):
    from ai_dm.rules.caster_catchup import debts

    assert debts(cleric_strikes(registry), registry) == [("blessed_strikes", 1)]


def test_subpick_without_candidates_is_not_owed(registry, monkeypatch):
    from ai_dm.rules.caster_catchup import sub_owed
    from ai_dm.rules.invocations import origin_feats

    hero = build_hero("warlock", 9, registry)
    choices = hero.sheet.feature_choices
    choices["eldritch_invocations"].append("lessons_of_the_first_ones")
    choices.pop("first_ones_feat", None)
    assert sub_owed(hero, registry, "first_ones_feat") == 1
    for feat_id in origin_feats(registry):
        monkeypatch.setattr(registry.get("feat", feat_id), "repeatable", False)
    hero.sheet.feats = [*hero.sheet.feats, *origin_feats(registry)]
    assert sub_owed(hero, registry, "first_ones_feat") == 0


def test_subpick_options_exclude_already_chosen(registry):
    from ai_dm.rules.caster_catchup import options

    hero = build_hero("warlock", 9, registry)
    key = "repelling_blast_cantrip"
    assert "eldritch_blast" in options(hero, registry, key)
    hero.sheet.feature_choices[key] = ["eldritch_blast"]
    assert "eldritch_blast" not in options(hero, registry, key)


def test_subpick_title_is_capitalized_whole(registry):
    from ai_dm.rules.caster_catchup import title

    assert title(registry, "first_ones_feat") == "Черту происхождения (Уроки Первых)"
    assert title(registry, "repelling_blast_cantrip") == "Заговор для Отталкивающего взрыва"


def test_apply_appends_subpick_and_replaces_single_choice(registry):
    from ai_dm.rules.caster_catchup import apply

    hero = build_hero("warlock", 9, registry)
    apply(hero, "tome_cantrips", "a")
    apply(hero, "tome_cantrips", "b")
    assert hero.sheet.feature_choices["tome_cantrips"] == ["a", "b"]
    apply(hero, "blessed_strikes", "x")
    apply(hero, "blessed_strikes", "y")
    assert hero.sheet.feature_choices["blessed_strikes"] == ["y"]
