# К-мульти, КМ12 (docs/plan-k-multi.md): подготовка и известные -- по каждому классу: лимит,
#   заговоры, круг по таблице класса на уровне класса, книга волшебника, смена после отдыха;
#   списки классов не смешиваются; каст -- из списков всех классов.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import cantrip_limit, class_circle, prepared_limit
from ai_dm.rules.progression import (
    apply_spell_choices,
    spell_candidates,
    spell_errors,
    spells_left,
)
from ai_dm.rules.spellbook import book_candidates, cantrip_candidates, known_cantrips
from ai_dm.rules.spellcasting import cast_problem, swap_class, swap_prepared, swap_problem
from ai_dm.state.hero import ClassLevel, LevelChoices


def cleric_wizard(registry):
    # жрец 3, затем волшебник 2: поднимаемый класс -- волшебник
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [
        ClassLevel(class_id="cleric", level=3), ClassLevel(class_id="wizard", level=2),
    ]
    hero.sheet.level_history = ["cleric"] * 3 + ["wizard"] * 2
    hero.sheet.abilities.update({"wis": 16, "int": 14})
    hero.sheet.spells_prepared = {"cleric": ["bless"], "wizard": ["magic_missile"]}
    hero.sheet.spells_known = {
        "cleric": ["guidance"], "wizard": ["fire_bolt", "magic_missile", "sleep", "misty_step"],
    }
    return hero


def test_circle_and_limits_by_class_level(registry):
    hero = cleric_wizard(registry)
    assert class_circle(hero, registry, "cleric") == 2
    assert class_circle(hero, registry, "wizard") == 1
    assert prepared_limit(hero, registry, "cleric") == 6
    assert prepared_limit(hero, registry, "wizard") == 5
    assert prepared_limit(hero, registry) == 6
    assert cantrip_limit(hero, registry, "wizard") == 3


def test_wizard_prepares_first_circle_from_book_only(registry):
    hero = cleric_wizard(registry)
    choices = LevelChoices(level=5)
    assert spell_candidates(hero, registry, choices) == ["sleep"]
    assert spells_left(hero, registry, choices) == 4


def test_book_candidates_wizard_list_first_circle(registry):
    hero = cleric_wizard(registry)
    found = book_candidates(hero, registry, None)
    assert found and all(registry.get("spell", s).level == 1 for s in found)
    assert all("wizard" in registry.get("spell", s).classes for s in found)
    assert "sleep" not in found and "bless" not in found


def test_cantrips_of_leveled_class(registry):
    hero = cleric_wizard(registry)
    assert known_cantrips(hero, registry) == ["fire_bolt"]
    assert known_cantrips(hero, registry, "cleric") == ["guidance"]
    found = cantrip_candidates(hero, registry, None)
    assert "fire_bolt" not in found and "guidance" not in found
    assert all("wizard" in registry.get("spell", s).classes for s in found)


def test_spell_errors_lists_not_mixed(registry):
    hero = cleric_wizard(registry)
    faith = LevelChoices(level=5, spells_add=["shield_of_faith"])
    wrong_class = spell_errors(hero, registry, faith)
    assert any("не из списка" in text or "нет в книге" in text for _, text in wrong_class)
    too_high = spell_errors(hero, registry, LevelChoices(level=5, spells_add=["misty_step"]))
    assert any("круг" in text for _, text in too_high)
    assert spell_errors(hero, registry, LevelChoices(level=5, spells_add=["sleep"])) == []


def test_apply_goes_to_leveled_class(registry):
    hero = cleric_wizard(registry)
    choices = LevelChoices(level=5, spells_add=["sleep"], feature_choices={"spellbook": ["shield"]})
    apply_spell_choices(hero, registry, choices)
    assert hero.sheet.spells_prepared["wizard"] == ["magic_missile", "sleep"]
    assert "shield" in hero.sheet.spells_known["wizard"]
    assert hero.sheet.spells_prepared["cleric"] == ["bless"]
    assert hero.sheet.spells_known["cleric"] == ["guidance"]


def test_cast_from_any_class_list(registry):
    hero = cleric_wizard(registry)
    checks = type("Checks", (), {"check": lambda self, *a: []})()
    for spell_id in ("bless", "magic_missile", "fire_bolt", "guidance"):
        spell = registry.get("spell", spell_id)
        problem = cast_problem(hero, spell, spell.level, False, registry, checks)
        assert problem is None or problem[0] not in ("not_prepared", "not_known"), spell_id


def test_swap_by_class(registry):
    hero = cleric_wizard(registry)
    assert swap_class(hero, registry, ["bless"], []) == "cleric"
    assert swap_class(hero, registry, [], ["spiritual_weapon"]) == "cleric"
    assert swap_class(hero, registry, ["magic_missile"], ["sleep"]) == "wizard"
    assert swap_problem(hero, registry, ["bless"], ["spiritual_weapon"]) is None
    # волшебник 2: 2-й круг недоступен, хотя ячейки 2-го круга у героя есть
    assert swap_problem(hero, registry, ["magic_missile"], ["misty_step"])[0] == "bad_spell"
    swap_prepared(hero, registry, ["bless"], ["spiritual_weapon"])
    assert hero.sheet.spells_prepared["cleric"] == ["spiritual_weapon"]
    assert hero.sheet.spells_prepared["wizard"] == ["magic_missile"]


def test_all_lists_without_repeats(registry):
    hero = cleric_wizard(registry)
    hero.sheet.spells_prepared["ghost"] = ["aid"]  # класса нет у героя -- не читается
    assert hero.sheet.all_prepared() == ["bless", "magic_missile"]
    known = ["guidance", "fire_bolt", "magic_missile", "sleep", "misty_step"]
    assert hero.sheet.all_known() == known
