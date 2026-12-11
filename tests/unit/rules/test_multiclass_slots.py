# К-мульти, КМ10 (docs/plan-k-multi.md): общая таблица ячеек мультиклассового заклинателя (SRD) --
#   полные уровни + половина уровней половинного класса с округлением вверх; один заклинательский
#   класс -- его таблица на уровне класса; ячейки договора -- отдельно, по уровню колдуна.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import (
    is_pact_caster,
    pact_slots,
    regular_slots,
    resource_maxes,
    slot_pool_id,
    spell_slots,
)
from ai_dm.state.hero import ClassLevel


def hero_with(registry, *classes):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c, level=lv) for c, lv in classes]
    return hero


def slot_maxes(hero, registry, prefix):
    return {k: v for k, v in resource_maxes(hero, registry).items() if k.startswith(prefix)}


def test_cleric_wizard_full_table_level_5(registry):
    hero = hero_with(registry, ("cleric", 3), ("wizard", 2))
    assert regular_slots(hero, registry) == {1: 4, 2: 3, 3: 2}
    assert pact_slots(hero, registry) == {}


def test_paladin_sorcerer_half_rounds_up(registry):
    # паладин 3 -> 2 уровня заклинателя (вверх), + чародей 1 = 3-й уровень полной таблицы
    hero = hero_with(registry, ("paladin", 3), ("sorcerer", 1))
    assert regular_slots(hero, registry) == {1: 4, 2: 2}


def test_paladin_ranger_round_each_class(registry):
    # паладин 1 + следопыт 1: каждый класс округляется вверх -> 2-й уровень полной таблицы
    hero = hero_with(registry, ("paladin", 1), ("ranger", 1))
    assert regular_slots(hero, registry) == {1: 3}


def test_single_caster_own_table_by_class_level(registry):
    # воин 3 + жрец 2: таблица жреца на 2-м уровне жреца, не на 5-м персонажа
    hero = hero_with(registry, ("fighter", 3), ("cleric", 2))
    assert regular_slots(hero, registry) == {1: 3}
    # половинный один -- своя таблица на уровне класса: паладин 3 у воина 2
    hero = hero_with(registry, ("fighter", 2), ("paladin", 3))
    assert regular_slots(hero, registry) == {1: 3}


def test_warlock_bard_pools_side_by_side(registry):
    hero = hero_with(registry, ("warlock", 3), ("bard", 3))
    assert pact_slots(hero, registry) == {2: 2}
    assert regular_slots(hero, registry) == {1: 4, 2: 2}
    assert slot_maxes(hero, registry, "pact_slot:") == {"pact_slot:2": 2}
    assert slot_maxes(hero, registry, "spell_slot:") == {"spell_slot:1": 4, "spell_slot:2": 2}
    assert not is_pact_caster(hero, registry)
    assert spell_slots(hero, registry) == {1: 4, 2: 2}
    assert slot_pool_id(hero, registry, 2) == "spell_slot:2"


def test_fighter_warlock_pact_by_warlock_level(registry):
    # договор -- по уровню колдуна (2), не персонажа (5)
    hero = hero_with(registry, ("fighter", 3), ("warlock", 2))
    assert pact_slots(hero, registry) == {1: 2}
    assert regular_slots(hero, registry) == {}
    assert is_pact_caster(hero, registry)
    assert spell_slots(hero, registry) == {1: 2}
    assert slot_pool_id(hero, registry, 1) == "pact_slot:1"
    assert slot_maxes(hero, registry, "spell_slot:") == {}


def test_no_caster_no_slots(registry):
    hero = hero_with(registry, ("fighter", 3), ("rogue", 2))
    assert spell_slots(hero, registry) == {}
    assert not is_pact_caster(hero, registry)
