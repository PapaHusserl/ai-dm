# К-мульти, КМ5 (docs/plan-k-multi.md): требования 13+ (SRD 5.2) и настройка мира «мультикласс».
#   closed_reason -- причина, почему класс закрыт для нового уровня;
#   class_options -- все классы с причинами; enabled -- settings["multiclass"] (нет -- вкл.);
#   begin_level_up отказывает закрытому классу.
import pytest
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.level_up import begin_level_up
from ai_dm.rules.multiclass import OFF_REASON, class_options, closed_reason, enabled
from ai_dm.state.world import WorldState

# воин: Сил 17, Лов 13, Тел 15, Инт 8, Мдр 10, Хар 12


@pytest.fixture
def hero(registry):
    return build_character(fighter_choices("hero"), registry)


def test_new_class_open_when_both_requirements_met(hero, registry):
    assert closed_reason(hero, registry, "rogue") is None


def test_new_class_closed_by_its_requirement(hero, registry):
    assert closed_reason(hero, registry, "wizard") == "нужно Инт 13: у героя 8"


def test_class_with_two_groups_needs_each(hero, registry):
    # монах: Лов и Мдр; Лов 13 есть, Мдр 10 нет
    assert closed_reason(hero, registry, "monk") == "нужно Мдр 13: у героя 10"
    hero.sheet.abilities["wis"] = 13
    assert closed_reason(hero, registry, "monk") is None


def test_leaving_own_class_needs_its_requirement(hero, registry):
    hero.sheet.abilities.update(str=12, dex=12, wis=14)
    assert closed_reason(hero, registry, "cleric") == (
        "не выполнено требование своего класса Воин: нужно Сил или Лов 13: у героя Сил 12, Лов 12"
    )


def test_any_of_group_satisfied_by_second_ability(hero, registry):
    hero.sheet.abilities.update(str=8, dex=13, wis=13)
    assert closed_reason(hero, registry, "cleric") is None


def test_held_class_always_open(hero, registry):
    hero.sheet.abilities.update(str=8, dex=8)
    assert closed_reason(hero, registry, "fighter") is None
    assert closed_reason(hero, registry, "fighter", allowed=False) is None


def test_setting_off_closes_new_class(hero, registry):
    assert closed_reason(hero, registry, "rogue", allowed=False) == OFF_REASON


def test_class_options_held_first_with_reasons(hero, registry):
    options = dict(class_options(hero, registry))
    ids = [class_id for class_id, _ in class_options(hero, registry)]
    assert ids[0] == "fighter"
    assert sorted(ids) == registry.ids("class")
    assert options["fighter"] is None
    assert options["rogue"] is None
    assert options["wizard"] == "нужно Инт 13: у героя 8"


def test_class_options_setting_off(hero, registry):
    options = dict(class_options(hero, registry, allowed=False))
    assert options["fighter"] is None
    assert options["rogue"] == OFF_REASON


@pytest.mark.parametrize(("settings", "expected"), [
    ({}, True), ({"multiclass": True}, True), ({"multiclass": False}, False),
])
def test_world_setting(settings, expected):
    world = WorldState.model_construct(settings=settings)
    assert enabled(world) is expected


def test_begin_level_up_refuses_closed_class(hero, registry):
    with pytest.raises(ValueError, match="класс wizard закрыт: нужно Инт 13: у героя 8"):
        begin_level_up(hero, registry, class_id="wizard")
    assert hero.pending_level is None


def test_begin_level_up_refuses_new_class_when_off(hero, registry):
    with pytest.raises(ValueError, match=OFF_REASON):
        begin_level_up(hero, registry, class_id="rogue", multiclass=False)
    assert begin_level_up(hero, registry, multiclass=False).class_id == "fighter"


def test_begin_level_up_opens_new_class(hero, registry):
    assert begin_level_up(hero, registry, class_id="rogue").class_id == "rogue"


def test_srd_requirements_in_class_content(registry):
    expected = {
        "barbarian": [["str"]], "bard": [["cha"]], "cleric": [["wis"]], "druid": [["wis"]],
        "fighter": [["str", "dex"]], "monk": [["dex"], ["wis"]], "paladin": [["str"], ["cha"]],
        "ranger": [["dex"], ["wis"]], "rogue": [["dex"]], "sorcerer": [["cha"]],
        "warlock": [["cha"]], "wizard": [["int"]],
    }
    assert {c.id: c.multiclass_requires for c in registry.all("class")} == expected
