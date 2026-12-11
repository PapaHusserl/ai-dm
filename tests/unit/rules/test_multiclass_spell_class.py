# К-мульти, КМ11 (docs/plan-k-multi.md): заклинание знает свой класс -- характеристика, Сл и бонус
#   атаки по классу заклинания (подготовленные/известные по классам, дар, умение класса); без
#   заклинания -- первый заклинательский класс героя.
import pytest
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import (
    add_amount,
    first_caster_class,
    proficiency,
    spell_attack_bonus,
    spell_attack_parts,
    spell_class,
    spell_save_dc,
    spellcasting_ability,
)
from ai_dm.rules.progression import sync_resources
from ai_dm.state.hero import ClassLevel, GrantedSpell


def hero_with(registry, *classes, wis=16, intel=12, cha=8):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c, level=lv) for c, lv in classes]
    hero.sheet.level_history = [c for c, lv in classes for _ in range(lv)]
    hero.sheet.abilities.update({"wis": wis, "int": intel, "cha": cha})
    return hero


def cleric_wizard(registry):
    hero = hero_with(registry, ("cleric", 3), ("wizard", 2))
    hero.sheet.spells_prepared = {"cleric": ["bless"], "wizard": ["magic_missile"]}
    hero.sheet.spells_known = {"wizard": ["sleep"]}
    return hero


def test_cleric_wizard_dc_by_spell_class(registry):
    hero = cleric_wizard(registry)
    pb = proficiency(hero, registry)
    assert spell_class(hero, registry, "bless") == "cleric"
    assert spell_class(hero, registry, "magic_missile") == "wizard"
    assert spell_class(hero, registry, "sleep") == "wizard"
    assert spell_save_dc(hero, registry, "bless") == 8 + pb + 3
    assert spell_save_dc(hero, registry, "sleep") == 8 + pb + 1
    assert spell_attack_bonus(hero, registry, "bless") == pb + 3
    assert spell_attack_bonus(hero, registry, "magic_missile") == pb + 1
    assert spell_attack_parts(hero, registry, "sleep")[0] == ("Инт", 1)


def test_without_spell_first_caster_class(registry):
    hero = cleric_wizard(registry)
    assert spellcasting_ability(hero, registry) == "wis"
    # неизвестное заклинание -- тоже первый заклинательский класс
    assert spellcasting_ability(hero, registry, "fireball") == "wis"
    # стартовый воин не заклинатель: берётся бард
    hero = hero_with(registry, ("fighter", 3), ("bard", 1))
    assert first_caster_class(hero, registry) == "bard"
    assert spellcasting_ability(hero, registry) == "cha"


def test_class_id_for_class_features(registry):
    hero = cleric_wizard(registry)
    assert spell_save_dc(hero, registry, class_id="wizard") == 8 + proficiency(hero, registry) + 1
    # класса нет у героя -- первый заклинательский
    assert spellcasting_ability(hero, registry, class_id="druid") == "wis"
    assert add_amount(hero, registry, "spellcasting_modifier", "wizard") == 1
    assert add_amount(hero, registry, "spellcasting_modifier", "cleric") == 3


def test_prepared_of_absent_class_ignored(registry):
    hero = cleric_wizard(registry)
    hero.sheet.spells_prepared["druid"] = ["entangle"]
    assert spell_class(hero, registry, "entangle") is None


def test_granted_spell_class_and_ability(registry):
    hero = cleric_wizard(registry)
    hero.sheet.spells_always_prepared = [
        GrantedSpell(spell_id="shield", source="feat", class_id="wizard"),
        GrantedSpell(spell_id="misty_step", source="feat", ability="cha"),
    ]
    assert spell_class(hero, registry, "shield") == "wizard"
    assert spellcasting_ability(hero, registry, "shield") == "int"
    assert spellcasting_ability(hero, registry, "misty_step") == "cha"


def test_spell_access_by_feature_class(registry):
    # Метка охотника -- умение следопыта: Мдр следопыта, не Хар чародея
    hero = hero_with(registry, ("sorcerer", 3), ("ranger", 2), cha=18)
    assert spell_class(hero, registry, "hunters_mark") == "ranger"
    assert spellcasting_ability(hero, registry, "hunters_mark") == "wis"
    assert spellcasting_ability(hero, registry) == "cha"


def test_tome_spells_warlock(registry):
    hero = hero_with(registry, ("cleric", 1), ("warlock", 3))
    hero.sheet.feature_choices["tome_cantrips"] = ["guidance"]
    assert spell_class(hero, registry, "guidance") == "warlock"
    hero = hero_with(registry, ("cleric", 1), ("wizard", 3))
    hero.sheet.feature_choices["tome_cantrips"] = ["guidance"]
    assert spell_class(hero, registry, "guidance") is None


def test_no_caster_raises(registry):
    hero = hero_with(registry, ("fighter", 3))
    with pytest.raises(ValueError, match="не заклинатель"):
        spellcasting_ability(hero, registry)


def test_fighter_bard_sync_resources(registry):
    # находка КМ9: воин -> бард падал в sync_resources по характеристике первого класса
    hero = hero_with(registry, ("fighter", 3), ("bard", 1), cha=16)
    sync_resources(hero, registry)
    assert hero.creature.resources
