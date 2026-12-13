# К-мульти, КМ14 (docs/plan-k-multi.md): рассказчик видит классы -- ключ classes (класс,
#   подкласс, уровень) у всех героев рядом со стартовыми class/subclass; подготовленные всех
#   классов и по классам при 2+ заклинательских; ячейки договора -- только в pact_slots.
from master_kit import app_cfg
from protocol_kit import fighter_choices

from ai_dm.master.prompt import PromptBuilder
from ai_dm.rules.builder import build_character
from ai_dm.rules.progression import sync_resources
from ai_dm.state.hero import ClassLevel


def sheet_data(hero, registry):
    return PromptBuilder(app_cfg()).sheet_data(hero, registry)


def hero_of(registry, classes):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c, level=n, subclass_id=s) for c, n, s in classes]
    hero.sheet.level_history = [c for c, n, _ in classes for _ in range(n)]
    return hero


def warlock_wizard(registry):
    hero = hero_of(registry, [("warlock", 3, None), ("wizard", 2, None)])
    hero.sheet.abilities.update({"cha": 16, "int": 14})
    hero.sheet.spells_known = {
        "warlock": ["eldritch_blast", "hex"], "wizard": ["fire_bolt", "magic_missile", "sleep"],
    }
    hero.sheet.spells_prepared = {"wizard": ["magic_missile"], "warlock": ["hex"]}
    sync_resources(hero, registry)
    return hero


def test_single_class_hero_gets_classes_key(registry):
    data = sheet_data(build_character(fighter_choices("hero"), registry), registry)
    assert data["classes"] == [{"class": "fighter", "subclass": None, "level": 1}]
    assert data["class"] == "fighter"
    assert "spells_prepared" not in data


def test_sheet_data_has_appearance_when_set(registry):
    hero = build_character(fighter_choices("hero"), registry)
    hero.appearance = "Рыжая борода"
    assert sheet_data(hero, registry)["appearance"] == "Рыжая борода"


def test_sheet_data_has_no_appearance_when_empty(registry):
    hero = build_character(fighter_choices("hero"), registry)
    assert "appearance" not in sheet_data(hero, registry)


def test_two_classes_with_subclass_and_levels(registry):
    hero = hero_of(registry, [("fighter", 3, "champion"), ("rogue", 2, None)])
    data = sheet_data(hero, registry)
    assert data["classes"] == [
        {"class": "fighter", "subclass": "champion", "level": 3},
        {"class": "rogue", "subclass": None, "level": 2},
    ]
    assert data["class"] == "fighter" and data["subclass"] == "champion"
    assert "spells_prepared" not in data


def test_caster_second_class_counts(registry):
    hero = hero_of(registry, [("fighter", 1, None), ("wizard", 2, None)])
    hero.sheet.spells_prepared = {"wizard": ["magic_missile"]}
    data = sheet_data(hero, registry)
    assert data["spells_prepared"] == ["magic_missile"]
    assert "spells_by_class" not in data


def test_prepared_by_class_and_pact_apart(registry):
    data = sheet_data(warlock_wizard(registry), registry)
    assert data["spells_by_class"] == {"warlock": ["hex"], "wizard": ["magic_missile"]}
    assert set(data["spells_prepared"]) == {"hex", "magic_missile"}
    assert data["spell_slots"] == {"1": {"current": 3, "max": 3}}
    assert data["pact_slots"] == {"circle": 2, "current": 2, "max": 2}
