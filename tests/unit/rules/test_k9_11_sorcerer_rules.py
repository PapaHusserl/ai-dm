# К9.11 (docs/plan-k9.md, «К9.11 — критерии и тестовые сценарии», решения 5, 27): чародей 6–10.
#   * Родство со стихией (Дракон 6): выбор типа в меню 6-го уровня (`elemental_affinity`,
#     варианты affinity_<тип>), выбор в feature_choices, виден в /sheet; сопротивление типу;
#   * Воплощённое чародейство (7): умение класса `sorcery_incarnate`;
#   * Метамагия 10: меню уровня 10 даёт ещё 2 варианта (всего 4).
import pytest

from ai_dm.devtools.grid_heroes import build_hero, fitting, pick
from ai_dm.game.sheet_text import feature_groups
from ai_dm.rules.damage import apply_damage
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
)
from ai_dm.state.hero import LevelChoices

AFFINITY = "elemental_affinity"
INCARNATE = "sorcery_incarnate"
TYPES = ("acid", "cold", "fire", "lightning", "poison")


def option_of(damage_type):
    return f"affinity_{damage_type}"


def sorcerer_at(registry, level, choice=None):
    hero = build_hero("sorcerer", level, registry)
    if choice is None:
        hero.sheet.feature_choices.pop(AFFINITY, None)
    else:
        hero.sheet.feature_choices[AFFINITY] = [option_of(choice)]
    return hero


def sorcerer_leveling_to(registry, level):
    hero = build_hero("sorcerer", level - 1, registry)
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def fill(hero, registry, choices, stop=None):
    # первые варианты до шага stop (не включая) или до конца; возвращает остановивший шаг
    key = next_choice(hero, registry, choices)
    while key is not None and key != stop:
        options = choice_options(hero, registry, key, choices)
        pick(choices, key, fitting(hero, key, options, registry))
        key = next_choice(hero, registry, choices)
    return key


# --- Данные ---

def test_elemental_affinity_options_are_the_five_types(registry):
    options = registry.get("feature", AFFINITY).options
    assert sorted(options) == sorted(option_of(t) for t in TYPES)


def test_every_affinity_option_is_a_feature(registry):
    for damage_type in TYPES:
        assert registry.has("feature", option_of(damage_type))


def test_draconic_sorcery_gives_the_affinity_at_six(registry):
    rows = registry.get("subclass", "draconic_sorcery").features
    assert [r.level for r in rows if r.feature == AFFINITY] == [6]


def test_the_sorcerer_class_gives_the_incarnate_at_seven(registry):
    rows = registry.get("class", "sorcerer").features
    assert [r.level for r in rows if r.feature == INCARNATE] == [7]


def test_the_affinity_comes_at_six(registry):
    assert AFFINITY in hero_feature_ids(sorcerer_at(registry, 6, "fire"), registry)
    assert AFFINITY not in hero_feature_ids(sorcerer_at(registry, 5), registry)


def test_the_incarnate_comes_at_seven(registry):
    assert INCARNATE in hero_feature_ids(sorcerer_at(registry, 7), registry)
    assert INCARNATE not in hero_feature_ids(sorcerer_at(registry, 6), registry)


# --- Родство со стихией: выбор на 6 уровне ---

def test_sorcerer_six_is_asked_for_the_affinity(registry):
    hero, choices = sorcerer_leveling_to(registry, 6)
    assert fill(hero, registry, choices, stop=AFFINITY) == AFFINITY
    assert any(AFFINITY in m for m in missing_choices(hero, registry, choices))


def test_the_affinity_menu_offers_the_five_types(registry):
    hero, choices = sorcerer_leveling_to(registry, 6)
    assert sorted(choice_options(hero, registry, AFFINITY, choices)) == sorted(
        option_of(t) for t in TYPES
    )


def test_the_affinity_pick_lands_in_feature_choices(registry):
    hero, choices = sorcerer_leveling_to(registry, 6)
    fill(hero, registry, choices, stop=AFFINITY)
    choices.feature_choices[AFFINITY] = [option_of("cold")]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices[AFFINITY] == [option_of("cold")]


def test_a_foreign_option_is_rejected_for_the_affinity(registry):
    hero, choices = sorcerer_leveling_to(registry, 6)
    fill(hero, registry, choices, stop=AFFINITY)
    choices.feature_choices[AFFINITY] = ["affinity_thunder"]
    assert any(code == "option_invalid" for code, _ in choice_errors(hero, registry, choices))


def test_sorcerer_five_is_not_asked_for_the_affinity(registry):
    hero, choices = sorcerer_leveling_to(registry, 5)
    assert fill(hero, registry, choices, stop=AFFINITY) is None


def test_sorcerer_seven_is_not_asked_for_the_affinity_again(registry):
    hero, choices = sorcerer_leveling_to(registry, 7)
    assert fill(hero, registry, choices, stop=AFFINITY) is None


def test_the_sheet_shows_the_chosen_type_under_the_affinity(registry):
    hero = sorcerer_at(registry, 6, "lightning")
    groups = dict(feature_groups(hero, registry))
    ids = groups["Драконье чародейство"]
    assert ids[ids.index(AFFINITY) + 1] == option_of("lightning")


# --- Сопротивление выбранному типу (вне боя, без движка боя) ---

@pytest.mark.parametrize("damage_type", TYPES)
def test_the_chosen_type_is_halved(registry, damage_type):
    hero = sorcerer_at(registry, 6, damage_type)
    assert apply_damage(hero, 10, damage_type, registry).final == 5


@pytest.mark.parametrize("damage_type", TYPES)
def test_another_type_is_not_resisted(registry, damage_type):
    hero = sorcerer_at(registry, 6, "fire" if damage_type != "fire" else "cold")
    assert apply_damage(hero, 10, damage_type, registry).final == 10


def test_the_resistance_follows_the_choice(registry):
    hero = sorcerer_at(registry, 6, "fire")
    hero.sheet.feature_choices[AFFINITY] = [option_of("cold")]
    assert apply_damage(hero, 10, "fire", registry).final == 10
    assert apply_damage(hero, 10, "cold", registry).final == 5


def test_sorcerer_without_a_choice_has_no_resistance(registry):
    hero = sorcerer_at(registry, 6)
    assert apply_damage(hero, 10, "fire", registry).final == 10


def test_sorcerer_five_has_no_resistance_even_with_a_choice(registry):
    hero = sorcerer_at(registry, 5, "fire")
    assert apply_damage(hero, 10, "fire", registry).final == 10


def test_the_resistance_note_names_the_affinity(registry):
    hero = sorcerer_at(registry, 6, "fire")
    notes = apply_damage(hero, 10, "fire", registry).notes
    assert any("Сопротивление (Родство со стихией): 10 → 5" in n for n in notes)


def test_sorcerer_without_a_choice_has_an_empty_resistance_list(registry):
    from ai_dm.rules import elemental_affinity

    assert elemental_affinity.resistances(sorcerer_at(registry, 6), registry) == []


# --- Метамагия 10: ещё два варианта (всего четыре) ---

def test_metamagic_table_gives_four_at_ten(registry):
    table = registry.get("feature", "metamagic").picks_by_level
    assert max(n for lvl, n in table.items() if lvl <= 9) == 2
    assert max(n for lvl, n in table.items() if lvl <= 10) == 4


def test_sorcerer_ten_knows_four_metamagic_options(registry):
    assert len(build_hero("sorcerer", 10, registry).sheet.feature_choices["metamagic"]) == 4


def test_sorcerer_ten_is_asked_for_two_more_options_not_known_yet(registry):
    hero, choices = sorcerer_leveling_to(registry, 10)
    known = list(hero.sheet.feature_choices["metamagic"])
    assert len(known) == 2
    options = choice_options(hero, registry, "metamagic", choices)
    assert options
    assert not set(options) & set(known)
    choices.feature_choices["metamagic"] = options[:2]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices["metamagic"] == known + options[:2]


def test_sorcerer_nine_is_not_asked_for_metamagic(registry):
    hero, choices = sorcerer_leveling_to(registry, 9)
    assert fill(hero, registry, choices, stop="metamagic") is None
