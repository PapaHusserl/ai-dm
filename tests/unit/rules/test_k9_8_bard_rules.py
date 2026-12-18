# К9.8 (docs/plan-k9.md, критерии 1–5; решения 19–20): бард 6–10.
#   * Магические открытия (Знания 6): два заклинания жреца/друида/волшебника в меню 6-го уровня,
#     всегда подготовлены, вне лимита, считаются заклинаниями барда; замена одного на 7–10;
#   * Контрочарование (7) вне боя: проваленный спасбросок от очарования/испуга -- переброс
#     с преимуществом, если в партии есть дееспособный бард;
#   * Магические тайны (10): подготовка и смена -- из списков барда, жреца, друида, волшебника.
from combat_kit import ScriptedRng

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules import checks, discoveries
from ai_dm.rules.derived import (
    always_prepared,
    class_circle,
    granting_class,
    hero_feature_ids,
    saving_throw_bonus,
)
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
    spell_candidates,
)
from ai_dm.state.hero import LevelChoices

KEY = "magical_discoveries"
OTHER_LISTS = ("cleric", "druid", "wizard")


def bard_leveling_to(registry, level):
    hero = build_hero("bard", level - 1, registry)
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def fill(hero, registry, choices, stop=None):
    # первые варианты до шага stop (не включая) или до конца
    from ai_dm.devtools.grid_heroes import fitting, pick

    key = next_choice(hero, registry, choices)
    while key is not None and key != stop:
        options = choice_options(hero, registry, key, choices)
        pick(choices, key, fitting(hero, key, options, registry))
        key = next_choice(hero, registry, choices)
    return key


# --- Магические открытия: выбор на 6 ---

def test_lore_bard_six_is_asked_for_two_discoveries(registry):
    hero, choices = bard_leveling_to(registry, 6)
    assert fill(hero, registry, choices, stop=KEY) == KEY
    assert "не выбрано: Магическое открытие" in missing_choices(hero, registry, choices)


def test_discovery_options_are_other_lists_within_bard_circles(registry):
    hero, choices = bard_leveling_to(registry, 6)
    options = choice_options(hero, registry, KEY, choices)
    circle = class_circle(hero, registry, "bard")
    assert options
    for spell_id in options:
        spell = registry.get("spell", spell_id)
        assert any(c in spell.classes for c in OTHER_LISTS)
        assert spell.level <= circle
    assert any(registry.get("spell", s).level == 0 for s in options)
    assert not any(registry.get("spell", s).level == 4 for s in options)


def test_known_and_prepared_spells_are_not_offered(registry):
    hero, choices = bard_leveling_to(registry, 6)
    options = set(choice_options(hero, registry, KEY, choices))
    assert not options & set(hero.sheet.all_known())
    assert not options & set(hero.sheet.all_prepared())


def test_wizard_only_spell_is_offered(registry):
    hero, choices = bard_leveling_to(registry, 6)
    assert "fireball" in choice_options(hero, registry, KEY, choices)


def chosen_bard_six(registry, picks=("fireball", "guidance")):
    hero, choices = bard_leveling_to(registry, 6)
    fill(hero, registry, choices, stop=KEY)
    choices.feature_choices[KEY] = list(picks)
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    return hero


def test_discoveries_are_always_prepared_and_outside_the_limit(registry):
    hero = chosen_bard_six(registry)
    assert {"fireball", "guidance"} <= set(always_prepared(hero, registry))
    assert "fireball" not in hero.sheet.prepared_of("bard")


def test_discoveries_are_bard_spells(registry):
    hero = chosen_bard_six(registry)
    assert granting_class(hero, registry, "fireball") == "bard"


def test_three_discoveries_are_rejected(registry):
    hero, choices = bard_leveling_to(registry, 6)
    fill(hero, registry, choices, stop=KEY)
    choices.feature_choices[KEY] = ["fireball", "guidance", "bless"]
    assert any(code == "option_invalid" for code, _ in choice_errors(hero, registry, choices))


def test_bard_list_only_spell_is_rejected(registry):
    hero, choices = bard_leveling_to(registry, 6)
    fill(hero, registry, choices, stop=KEY)
    choices.feature_choices[KEY] = ["vicious_mockery", "guidance"]
    assert choice_errors(hero, registry, choices)


def test_bard_five_has_no_discoveries(registry):
    hero, choices = bard_leveling_to(registry, 5)
    fill(hero, registry, choices)
    assert KEY not in choices.feature_choices


# --- замена Открытия на 7–10 ---

def leveling_after_six(registry, level=7):
    hero = chosen_bard_six(registry)
    while hero.sheet.level < level - 1:
        level_up(hero, registry)
        choices = LevelChoices(level=hero.sheet.level)
        fill(hero, registry, choices)
        assert apply_level_choices(hero, registry, choices) is None
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def test_swap_step_offers_keep_and_current_discoveries(registry):
    hero, choices = leveling_after_six(registry)
    assert fill(hero, registry, choices, stop=discoveries.DROP) == discoveries.DROP
    options = choice_options(hero, registry, discoveries.DROP, choices)
    assert options == [discoveries.KEEP, "fireball", "guidance"]


def test_keep_leaves_discoveries(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices)
    assert choices.feature_choices[discoveries.DROP] == [discoveries.KEEP]
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices[KEY] == ["fireball", "guidance"]


def test_swap_replaces_one_discovery(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices, stop=discoveries.DROP)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    assert next_choice(hero, registry, choices) == discoveries.NEW
    new = choice_options(hero, registry, discoveries.NEW, choices)
    assert "fireball" not in new and "guidance" not in new and "lightning_bolt" in new
    choices.feature_choices[discoveries.NEW] = ["lightning_bolt"]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert sorted(hero.sheet.feature_choices[KEY]) == ["guidance", "lightning_bolt"]
    assert "fireball" not in always_prepared(hero, registry)


def test_drop_without_new_is_missing(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices, stop=discoveries.DROP)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    assert "не выбрано: новое Магическое открытие вместо снятого" in missing_choices(
        hero, registry, choices
    )


def test_dropping_a_foreign_spell_is_rejected(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices, stop=discoveries.DROP)
    choices.feature_choices[discoveries.DROP] = ["bless"]
    choices.feature_choices[discoveries.NEW] = ["lightning_bolt"]
    texts = [text for _, text in choice_errors(hero, registry, choices)]
    assert "замена Открытия: это заклинание снять нельзя" in texts


def test_new_discovery_must_be_allowed(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices, stop=discoveries.DROP)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    choices.feature_choices[discoveries.NEW] = ["guidance"]
    texts = [text for _, text in choice_errors(hero, registry, choices)]
    assert "замена Открытия: недопустимое новое заклинание" in texts


def test_new_without_drop_is_rejected(registry):
    hero, choices = leveling_after_six(registry)
    fill(hero, registry, choices, stop=discoveries.DROP)
    choices.feature_choices[discoveries.DROP] = [discoveries.KEEP]
    choices.feature_choices[discoveries.NEW] = ["lightning_bolt"]
    texts = [text for _, text in choice_errors(hero, registry, choices)]
    assert "замена Открытия: недопустимое новое заклинание" in texts


def test_swap_is_offered_on_each_bard_level_up_to_ten(registry):
    hero, choices = leveling_after_six(registry, 10)
    assert fill(hero, registry, choices, stop=discoveries.DROP) == discoveries.DROP


def test_bard_without_discoveries_has_no_swap(registry):
    hero = build_hero("bard", 6, registry)
    hero.sheet.feature_choices[KEY] = []
    level_up(hero, registry)
    choices = LevelChoices(level=7)
    fill(hero, registry, choices)
    assert discoveries.DROP not in choices.feature_choices


# --- Контрочарование вне боя ---

def outside_save(registry, hero, party, faces, against=("frightened",)):
    face = 5 - saving_throw_bonus(hero, registry, "wis")
    return checks.saving_throw(
        hero, registry, ScriptedRng(d20=[face, *faces]), "wis", dc=15, party=party, against=against,
    )


def test_bard_in_party_rerolls_a_failed_fear_save(registry):
    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    result = outside_save(registry, fighter, [bard], [2, 19])
    assert (result.outcome, result.natural) == ("success", 19)
    assert "Контрочарование" in result.log.text


def test_bard_helps_himself_outside(registry):
    bard = build_hero("bard", 7, registry)
    assert outside_save(registry, bard, None, [19, 2]).outcome == "success"


def test_no_bard_no_reroll_outside(registry):
    fighter = build_hero("fighter", 3, registry)
    assert outside_save(registry, fighter, [build_hero("bard", 6, registry)], [19, 19]).outcome \
        == "fail"


def test_downed_bard_does_not_help_outside(registry):
    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    bard.creature.hp_current = 0
    assert outside_save(registry, fighter, [bard], [19, 19]).outcome == "fail"


def test_other_save_is_not_helped_outside(registry):
    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    assert outside_save(registry, fighter, [bard], [19, 19], against=()).outcome == "fail"


def test_protocol_save_passes_against(registry):
    from ai_dm.protocol.requests import SavingThrow

    request = SavingThrow(type="saving_throw", ability="wis", category="medium", against="charmed")
    assert request.against == "charmed"
    assert SavingThrow(type="saving_throw", ability="wis", category="medium").against == "none"


# --- Магические тайны ---

def test_bard_ten_has_secrets_and_countercharm(registry):
    ids = set(hero_feature_ids(build_hero("bard", 10, registry), registry))
    assert {"countercharm", "magical_secrets", "magical_discoveries"} <= ids
    assert "magical_secrets" not in hero_feature_ids(build_hero("bard", 9, registry), registry)


def test_secrets_open_other_lists_when_preparing_at_ten(registry):
    hero, choices = bard_leveling_to(registry, 10)
    candidates = set(spell_candidates(hero, registry, choices))
    lists = {c for s in candidates for c in registry.get("spell", s).classes}
    assert {"cleric", "druid", "wizard"} & lists
    assert "cone_of_cold" in candidates or "fireball" in candidates


def test_bard_nine_prepares_only_bard_spells(registry):
    hero, choices = bard_leveling_to(registry, 9)
    for spell_id in spell_candidates(hero, registry, choices):
        assert "bard" in registry.get("spell", spell_id).classes


def test_secret_spell_is_accepted_as_a_level_choice(registry):
    hero, choices = bard_leveling_to(registry, 10)
    fill(hero, registry, choices, stop="spells")
    secret = next(
        s for s in spell_candidates(hero, registry, choices)
        if "bard" not in registry.get("spell", s).classes
    )
    choices.spells_add = [secret]
    assert not [e for e in choice_errors(hero, registry, choices) if e[0] == "spells_invalid"]


def test_sheet_of_lore_bard_ten_shows_discoveries(registry):
    from ai_dm.game.sheet_text import CLASS_CHOICES

    assert ("magical_discoveries", "Магические открытия") in CLASS_CHOICES


# --- добивка выживших мутантов ---

def test_discovery_candidates_use_bard_circle_of_a_multiclass_hero(registry):
    from ai_dm.state.hero import ClassLevel

    hero = build_hero("fighter", 6, registry)
    hero.sheet.classes.append(ClassLevel(class_id="bard", level=6))
    levels = {registry.get("spell", s).level for s in discoveries.candidates(hero, registry)}
    assert 3 in levels


def test_new_options_exclude_the_dropped_spell(registry):
    hero, choices = leveling_after_six(registry)
    assert "bless" in choice_options(hero, registry, discoveries.NEW, choices)
    choices.feature_choices[discoveries.DROP] = ["bless"]
    assert "bless" not in choice_options(hero, registry, discoveries.NEW, choices)


def test_keep_does_not_ask_for_a_new_discovery(registry):
    hero, choices = leveling_after_six(registry)
    choices.feature_choices[discoveries.DROP] = [discoveries.KEEP]
    assert discoveries.swap_next(hero, registry, choices) is None


def test_chosen_new_discovery_is_not_asked_again(registry):
    hero, choices = leveling_after_six(registry)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    choices.feature_choices[discoveries.NEW] = ["lightning_bolt"]
    assert discoveries.swap_next(hero, registry, choices) is None


def test_dropping_both_discoveries_is_rejected(registry):
    hero, choices = leveling_after_six(registry)
    choices.feature_choices[discoveries.DROP] = ["fireball", "guidance"]
    choices.feature_choices[discoveries.NEW] = ["lightning_bolt"]
    errors = choice_errors(hero, registry, choices)
    assert ("option_invalid", "замена Открытия: это заклинание снять нельзя") in errors


def test_bad_drop_error_has_code_option_invalid(registry):
    hero, choices = leveling_after_six(registry)
    choices.feature_choices[discoveries.DROP] = ["bless"]
    errors = discoveries.errors(hero, registry, choices)
    assert errors == [("option_invalid", "замена Открытия: это заклинание снять нельзя")]


def test_bad_new_error_has_code_option_invalid(registry):
    hero, choices = leveling_after_six(registry)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    choices.feature_choices[discoveries.NEW] = ["guidance"]
    errors = discoveries.errors(hero, registry, choices)
    assert errors == [("option_invalid", "замена Открытия: недопустимое новое заклинание")]


def test_apply_drop_without_new_only_removes(registry):
    hero = chosen_bard_six(registry)
    choices = LevelChoices(level=7)
    choices.feature_choices[discoveries.DROP] = ["fireball"]
    discoveries.apply(hero, choices)
    assert hero.sheet.feature_choices[KEY] == ["guidance"]


def test_secrets_do_not_open_lists_outside_the_four(registry):
    from ai_dm.rules.derived import on_class_list

    hero = build_hero("bard", 10, registry)
    assert not on_class_list(hero, registry, "bard", registry.get("spell", "divine_smite"))


def test_countercharm_log_joins_both_rolls_with_bard_name(registry):
    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    result = outside_save(registry, fighter, [bard], [2, 19])
    assert f"; Контрочарование ({bard.name}): " in result.log.text


def test_bard_with_one_hp_still_helps_outside(registry):
    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    bard.creature.hp_current = 1
    assert outside_save(registry, fighter, [bard], [2, 19]).outcome == "success"


def test_reroll_uses_same_modifiers_and_rerollers(registry):
    collected = []
    rerolled = []

    class Spy:
        def collect(self, request, reg):
            collected.append(request.base_adv)
            return []

    def spy_reroller(request, pair, rng, reg):
        rerolled.append(request.base_adv)

    fighter = build_hero("fighter", 3, registry)
    bard = build_hero("bard", 7, registry)
    face = 5 - saving_throw_bonus(fighter, registry, "wis")
    checks.saving_throw(
        fighter, registry, ScriptedRng(d20=[face, 2, 19]), "wis", dc=15, party=[bard],
        against=("frightened",), modifiers=Spy(), rerollers=[spy_reroller],
    )
    assert len(collected) == 2
    assert collected[-1] == "advantage"
    assert len(rerolled) == 2
