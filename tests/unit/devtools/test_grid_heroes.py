# Партия К7к, п. 4.2: герои сетки sim_grid (docs/plan-k7k.md, В8а, Q5а).
#   CLASSES = ("fighter", "rogue", "cleric", "wizard", "ranger", "barbarian", "monk") (К4 П3);
#   level1_choices(class_id) -> CharacterChoices (hero_id "hero"): воин / волшебник / следопыт --
#     из game.starter; жрец и плут -- свои наборы (человек, стандартный массив, class_kit "a");
#     неизвестный класс -> ValueError; build_character на них проходит без ошибок;
#   auto_level(hero, registry, level): поднимает героя до level (средние HP), в каждом выборе --
#     первый вариант (боевой стиль, экспертиза, подкласс, умения, первое заклинание-кандидат,
#     повышение характеристик "<первая>+2"); ошибка применения -> ValueError; детерминированно;
#   build_hero(class_id, level, registry) -> HeroState; ошибка сборки героя 1 ур. -> ValueError.
#   Заклинаний у жреца и волшебника берётся столько, сколько есть кандидатов в данных SRD (их
#   меньше лимита).
import pytest

from ai_dm.devtools import grid_heroes
from ai_dm.devtools.grid_heroes import CLASSES, auto_level, build_hero, level1_choices
from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import armor_class

# класс: (КД, HP, доспех, щит) героя 1 уровня
LEVEL1 = {
    "fighter": (19, 12, "chain_mail", "shield"),
    "rogue": (14, 10, "leather_armor", None),
    "cleric": (14, 10, "chain_shirt", "shield"),
    "wizard": (11, 8, None, None),
    "ranger": (15, 11, "studded_leather", None),
    # К4 П3: Защита без доспехов -- 10 + Лов + Тел (варвар), 10 + Лов + Мдр (монах)
    "barbarian": (13, 14, None, None),
    "monk": (15, 10, None, None),
    # К5 П4: бард 11 + Лов(3) в кожаном; друид 11 + Лов(2) + щит 2; чародей 10 + Лов(3)
    "bard": (14, 10, "leather_armor", None),
    "druid": (15, 11, "leather_armor", "shield"),
    "sorcerer": (13, 8, None, None),
    # К6 П4: паладин -- кольчуга 16 + щит 2; колдун 11 + Лов(3) в кожаном
    "paladin": (18, 12, "chain_mail", "shield"),
    # Доспехи теней: сетка снимает кожаный доспех (К6 доделки)
    "warlock": (13, 10, None, None),
}


def test_classes_are_the_twelve_srd_classes():
    assert CLASSES == (
        "fighter", "rogue", "cleric", "wizard", "ranger", "barbarian", "monk", "bard", "druid",
        "sorcerer", "paladin", "warlock",
    )


@pytest.mark.parametrize("class_id", CLASSES)
def test_level1_choices_build_a_character(registry, class_id):
    hero = build_character(level1_choices(class_id), registry)
    assert hasattr(hero, "sheet")
    assert hero.sheet.class_id == class_id
    assert hero.sheet.level == 1
    assert hero.id == "hero"


@pytest.mark.parametrize("class_id", CLASSES)
def test_level1_hero_has_expected_ac_hp_and_gear(registry, class_id):
    ac, hit_points, armor, shield = LEVEL1[class_id]
    hero = build_hero(class_id, 1, registry)
    assert armor_class(hero, registry) == ac
    assert hero.creature.hp_max == hit_points
    assert hero.creature.hp_current == hit_points
    assert (hero.equipped.armor, hero.equipped.shield) == (armor, shield)


def test_cleric_wears_chain_shirt_and_a_shield():
    choices = level1_choices("cleric")
    assert choices.class_kit == "a"
    assert len(choices.feature_choices["divine_order"]) == 1
    assert choices.species_id == "human"
    assert choices.ability_method == "standard_array"


def test_cleric_knows_bless_and_cure_wounds(registry):
    hero = build_hero("cleric", 1, registry)
    assert hero.sheet.prepared_of() == ["bless", "cure_wounds"]


def test_rogue_holds_a_weapon_in_hand(registry):
    hero = build_hero("rogue", 1, registry)
    assert hero.equipped.main_hand is not None
    assert hero.equipped.armor == "leather_armor"


def test_fighter_wizard_ranger_use_the_starter_choices():
    from ai_dm.game import starter

    assert level1_choices("fighter") == starter.fighter_choices("hero")
    assert level1_choices("wizard") == starter.wizard_choices("hero")
    assert level1_choices("ranger") == starter.ranger_choices("hero")


def test_unknown_class_raises():
    with pytest.raises(ValueError):
        level1_choices("artificer")


def test_build_hero_with_unknown_class_raises(registry):
    with pytest.raises(ValueError):
        build_hero("artificer", 1, registry)


# К5 П1: бард, друид, чародей собираются для сетки (в CLASSES сетки -- с П4)
@pytest.mark.parametrize("class_id", ["bard", "druid", "sorcerer"])
def test_k5_classes_build_at_5(class_id, registry):
    hero = build_hero(class_id, 5, registry)
    assert (hero.sheet.class_id, hero.sheet.level) == (class_id, 5)


def test_build_hero_reports_build_errors(registry, monkeypatch):
    class Failed:
        messages = ["плохой лист"]

    monkeypatch.setattr(grid_heroes, "build_character", lambda choices, reg: Failed())
    with pytest.raises(ValueError) as exc:
        build_hero("fighter", 1, registry)
    assert "fighter" in str(exc.value)
    assert "плохой лист" in str(exc.value)


# подъём

@pytest.mark.parametrize("class_id", CLASSES)
@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
def test_build_hero_reaches_the_level(registry, class_id, level):
    hero = build_hero(class_id, level, registry)
    assert hero.sheet.level == level
    assert hero.sheet.level_history == [class_id] * level


ALL_CLASSES = [
    "barbarian", "bard", "cleric", "druid", "fighter", "monk",
    "paladin", "ranger", "rogue", "sorcerer", "warlock", "wizard",
]


# К10.1: сетка до 10 ур. -- герой каждого из 12 классов собирается на 6-10 ур.
@pytest.mark.parametrize("class_id", CLASSES)
@pytest.mark.parametrize("level", [6, 7, 8, 9, 10])
def test_k10_build_hero_reaches_levels_6_to_10(registry, class_id, level):
    hero = build_hero(class_id, level, registry)
    assert hero.sheet.level == level
    assert hero.sheet.level_history == [class_id] * level
    assert max(hero.sheet.abilities.values()) <= 20


# К8.1: третье ASI воина (6 ур.) не уводит характеристику выше 20 -- герои 10 ур. собираются
@pytest.mark.parametrize("class_id", ALL_CLASSES)
def test_k8_every_class_builds_at_10(registry, class_id):
    hero = build_hero(class_id, 10, registry)
    assert hero.sheet.level == 10
    assert max(hero.sheet.abilities.values()) <= 20


def test_pick_pair_gives_one_and_one():
    choices = grid_heroes.LevelChoices(level=4)
    grid_heroes.pick(choices, "asi_or_feat", ["str+dex"])
    assert choices.asi == {"str": 1, "dex": 1}
    grid_heroes.pick(choices, "asi_or_feat", ["dex+2"])
    assert choices.asi == {"dex": 2}


def test_fitting_drops_asi_over_20():
    class Sheet:
        abilities = {"str": 19, "dex": 14}

    class Hero:
        sheet = Sheet()

    options = ["str+2", "dex+2", "str+dex", "alert"]
    assert grid_heroes.fitting(Hero(), "asi_or_feat", options) == ["dex+2", "str+dex", "alert"]
    Sheet.abilities = {"str": 20, "dex": 14}
    assert grid_heroes.fitting(Hero(), "asi_or_feat", options) == ["dex+2", "alert"]
    assert grid_heroes.fitting(Hero(), "subclass", options) == options


@pytest.mark.parametrize("class_id", CLASSES)
def test_hit_points_grow_every_level(registry, class_id):
    maxima = [build_hero(class_id, level, registry).creature.hp_max for level in range(1, 6)]
    assert maxima == sorted(set(maxima))


@pytest.mark.parametrize("class_id", CLASSES)
def test_level_up_fills_hit_points(registry, class_id):
    hero = build_hero(class_id, 5, registry)
    assert hero.creature.hp_current == hero.creature.hp_max


@pytest.mark.parametrize("class_id", CLASSES)
def test_asi_at_level_4_adds_two_to_the_first_ability(registry, class_id):
    before = build_hero(class_id, 3, registry).sheet.abilities
    after = build_hero(class_id, 4, registry).sheet.abilities
    assert after["str"] == before["str"] + 2
    assert {k: v for k, v in after.items() if k != "str"} == {
        k: v for k, v in before.items() if k != "str"
    }


@pytest.mark.parametrize("class_id", CLASSES)
def test_abilities_do_not_change_before_level_4(registry, class_id):
    one = build_hero(class_id, 1, registry).sheet.abilities
    three = build_hero(class_id, 3, registry).sheet.abilities
    assert one == three


def test_ranger_gets_the_first_subclass_at_level_3(registry):
    assert build_hero("ranger", 2, registry).sheet.subclass_id is None
    hero = build_hero("ranger", 3, registry)
    assert hero.sheet.subclass_id == sorted(
        s.id for s in registry.subclasses_of("ranger")
    )[0]


def test_ranger_gets_expertise_and_fighting_style(registry):
    sheet = build_hero("ranger", 2, registry).sheet
    assert len(sheet.skill_expertise) == 1
    assert "archery" in sheet.feats


def test_cleric_and_wizard_take_their_first_srd_subclass(registry):
    assert build_hero("cleric", 5, registry).sheet.subclass_id == "life_domain"
    assert build_hero("wizard", 5, registry).sheet.subclass_id == "evoker"


def test_wizard_grows_to_level_5_with_book_savant_and_cantrip_picks(registry):
    start = build_hero("wizard", 1, registry)
    hero = build_hero("wizard", 5, registry)
    spells = [s for s in hero.sheet.known_of() if registry.get("spell", s).level >= 1]
    first = [s for s in start.sheet.known_of() if registry.get("spell", s).level >= 1]
    # 2 за каждый уровень со 2 по 5 и 2 + 1 Знатока воплощения
    assert len(spells) == len(first) + 8 + 3
    cantrips = [s for s in hero.sheet.known_of() if registry.get("spell", s).level == 0]
    assert len(cantrips) == len(
        [s for s in start.sheet.known_of() if registry.get("spell", s).level == 0]
    ) + 1
    assert len(hero.sheet.skill_expertise) == 1


def test_cleric_grows_to_level_5_with_domain_spells_and_a_cantrip(registry):
    from ai_dm.rules.derived import always_prepared

    hero = build_hero("cleric", 5, registry)
    assert "revivify" in always_prepared(hero, registry)
    assert hero.sheet.feature_choices["divine_order"]


def test_cleric_and_wizard_have_no_subclass_before_level_3(registry):
    for class_id in ("cleric", "wizard"):
        assert build_hero(class_id, 2, registry).sheet.subclass_id is None


def test_fighter_and_rogue_take_their_first_subclass(registry):
    assert build_hero("fighter", 5, registry).sheet.subclass_id == "champion"
    assert build_hero("rogue", 5, registry).sheet.subclass_id == "thief"


def test_wizard_and_cleric_prepare_all_available_spells(registry):
    for class_id in ("wizard", "cleric"):
        hero = build_hero(class_id, 5, registry)
        assert len(hero.sheet.prepared_of()) > len(
            build_hero(class_id, 1, registry).sheet.prepared_of()
        )


def test_cleric_prepares_up_to_the_limit_from_cleric_spells(registry):
    # К3 П1: заклинаний жреца 1–3 круга больше лимита — готовится ровно лимит, все из списка класса
    from ai_dm.rules.derived import prepared_limit

    hero = build_hero("cleric", 5, registry)
    prepared = hero.sheet.prepared_of()
    assert len(prepared) == prepared_limit(hero, registry)
    assert all("cleric" in registry.get("spell", sid).classes for sid in prepared)


def test_auto_level_keeps_the_hero_when_the_level_is_reached(registry):
    hero = build_hero("fighter", 3, registry)
    before = hero.model_dump()
    auto_level(hero, registry, 3)
    assert hero.model_dump() == before


def test_auto_level_continues_from_the_current_level(registry):
    hero = build_hero("fighter", 2, registry)
    auto_level(hero, registry, 5)
    assert hero.model_dump() == build_hero("fighter", 5, registry).model_dump()


@pytest.mark.parametrize("class_id", CLASSES)
def test_build_hero_is_deterministic(registry, class_id):
    one = build_hero(class_id, 5, registry)
    two = build_hero(class_id, 5, registry)
    assert one.model_dump() == two.model_dump()


def test_auto_level_reports_apply_errors(registry, monkeypatch):
    class Failed:
        messages = ["нельзя"]

    hero = build_hero("fighter", 1, registry)
    monkeypatch.setattr(grid_heroes, "apply_level_choices", lambda *args: Failed())
    with pytest.raises(ValueError) as exc:
        auto_level(hero, registry, 2)
    assert "fighter" in str(exc.value)
    assert "нельзя" in str(exc.value)


def test_fighter_gets_the_first_fighting_style_option_at_level_1(registry):
    hero = build_hero("fighter", 1, registry)
    assert "defense" in hero.sheet.feats


@pytest.mark.parametrize("class_id", ["fighter", "rogue"])
def test_k2_heroes_build_at_level_5(registry, class_id):
    hero = build_hero(class_id, 5, registry)
    assert hero.sheet.level == 5


def test_fighter_level_5_has_four_masteries(registry):
    hero = build_hero("fighter", 5, registry)
    assert len(hero.sheet.weapon_masteries) == 4


def test_rogue_level_1_has_two_expertise_skills(registry):
    assert len(build_hero("rogue", 1, registry).sheet.skill_expertise) == 2


def test_rogue_level_5_keeps_two_expertise_skills(registry):
    assert len(build_hero("rogue", 5, registry).sheet.skill_expertise) == 2


# К9.7: заклинание нового круга 4+ идёт первым

class FakeSpells:
    def __init__(self, levels):
        self.levels = levels

    def get(self, kind, spell_id):
        assert kind == "spell"
        return type("Spell", (), {"level": self.levels[spell_id]})()


def spell_hero(prepared):
    sheet = type("Sheet", (), {"spells_prepared": prepared})()
    return type("Hero", (), {"sheet": sheet})()


LEVELS = {"low": 1, "mid": 3, "four": 4, "five": 5, "five_b": 5, "six": 6}


@pytest.mark.parametrize("key", ["spells", "spellbook"])
def test_fitting_puts_a_new_circle_spell_first(key):
    hero = spell_hero({})
    got = grid_heroes.fitting(hero, key, ["low", "four", "five"], FakeSpells(LEVELS))
    assert got == ["five", "low", "four"]


def test_new_circle_first_without_a_new_circle_keeps_order():
    hero = spell_hero({})
    options = ["low", "mid"]
    assert grid_heroes.new_circle_first(hero, options, FakeSpells(LEVELS)) == options
    options = ["low", "mid", "five"]
    hero = spell_hero({"x": ["five_b"]})
    assert grid_heroes.new_circle_first(hero, options, FakeSpells(LEVELS)) == options


def test_new_circle_first_skips_known_circles_and_takes_the_top_one():
    hero = spell_hero({"x": ["five_b"]})
    got = grid_heroes.new_circle_first(hero, ["low", "five", "four", "six"], FakeSpells(LEVELS))
    assert got == ["six", "low", "five", "four"]
