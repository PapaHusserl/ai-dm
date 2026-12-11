# К-мульти, КМ8 (docs/plan-k-multi.md): владения при мультиклассе -- полный набор стартового класса
#   и урезанные наборы остальных (SRD 5.2); спасброски -- только стартового класса.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import (
    armor_allowed,
    attack_parts,
    hero_training,
    saving_throw_parts,
)
from ai_dm.rules.progression import mastery_candidates
from ai_dm.state.hero import ClassLevel


def hero_with(registry, *classes):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c, level=1) for c in classes]
    return hero


def has_prof(parts) -> bool:
    return any(name == "мастерство" for name, _ in parts)


def test_wizard_then_fighter_no_heavy_armor(registry):
    hero = hero_with(registry, "wizard", "fighter")
    training = hero_training(hero, registry)
    assert "heavy" not in training.armor_training
    assert {"light", "medium", "shield"} <= set(training.armor_training)
    assert "martial" in training.weapon_training
    assert not armor_allowed(hero, registry, registry.get("armor", "chain_mail"))
    assert armor_allowed(hero, registry, registry.get("armor", "chain_shirt"))


def test_fighter_then_wizard_keeps_heavy(registry):
    hero = hero_with(registry, "fighter", "wizard")
    assert armor_allowed(hero, registry, registry.get("armor", "chain_mail"))


def test_saving_throws_only_first_class(registry):
    hero = hero_with(registry, "wizard", "fighter")
    assert has_prof(saving_throw_parts(hero, registry, "int"))
    assert not has_prof(saving_throw_parts(hero, registry, "str"))


def test_wizard_then_barbarian_martial_weapon(registry):
    alone = hero_with(registry, "wizard")
    assert not has_prof(attack_parts(alone, registry, "greataxe"))
    hero = hero_with(registry, "wizard", "barbarian")
    assert has_prof(attack_parts(hero, registry, "greataxe"))
    assert "greataxe" in mastery_candidates(hero, registry, None)


def test_rogue_second_no_finesse_martial(registry):
    # свойства оружия плута (фехтовальное воинское) -- только стартовому плуту
    hero = hero_with(registry, "wizard", "rogue")
    assert not has_prof(attack_parts(hero, registry, "rapier"))
    assert has_prof(attack_parts(hero_with(registry, "rogue"), registry, "rapier"))


def test_training_table_srd(registry):
    table = {c: registry.get("class", c).multiclass_training for c in (
        "barbarian", "bard", "monk", "ranger", "rogue", "warlock")}
    assert table["barbarian"].weapons == ["martial"]
    assert table["bard"].skills == 1 and table["bard"].instruments == 1
    assert table["monk"].armor == [] and table["monk"].weapons == []
    assert table["ranger"].skills == 1
    assert table["rogue"].tools == ["thieves_tools"]
    assert table["warlock"].armor == ["light"]
