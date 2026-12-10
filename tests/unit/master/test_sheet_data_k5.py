# К5 П1 (О1): лист у рассказчика -- пулы вдохновения, облика, очков чародейства; кость вдохновения;
# порядок, местность, метамагия названиями; формы облика -- id зверей.
from master_kit import app_cfg

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.master.prompt import PromptBuilder, caster_extras


def sheet_data(hero, registry):
    return PromptBuilder(app_cfg()).sheet_data(hero, registry)


def test_bard_5_has_inspiration_and_die(registry):
    data = sheet_data(build_hero("bard", 5, registry), registry)
    assert data["bardic_inspiration"] == {"current": 2, "max": 2}
    assert data["bardic_die"] == "d8"


def test_druid_3_has_wild_shape_order_land_and_forms(registry):
    hero = build_hero("druid", 3, registry)
    data = sheet_data(hero, registry)
    assert data["wild_shape"] == {"current": 2, "max": 2}
    assert data["primal_order"] == ["Страж"]
    assert data["circle_of_the_land_spells"] == ["Пустыня"]
    assert data["wild_shape_forms"] == hero.sheet.feature_choices["wild_shape_forms"]


def test_sorcerer_2_has_points_innate_and_metamagic(registry):
    data = sheet_data(build_hero("sorcerer", 2, registry), registry)
    assert data["sorcery_points"] == {"current": 2, "max": 2}
    assert data["innate_sorcery"] == {"current": 2, "max": 2}
    assert data["metamagic"] == ["Осторожное заклинание", "Далёкое заклинание"]


def test_pool_reflects_current_value(registry):
    hero = build_hero("sorcerer", 3, registry)
    hero.creature.resources["sorcery_points"].current = 1
    assert caster_extras(hero, registry)["sorcery_points"] == {"current": 1, "max": 3}


def test_fighter_has_no_k5_fields(registry):
    data = caster_extras(build_hero("fighter", 3, registry), registry)
    assert data == {}
