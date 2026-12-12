# К-мульти, КМ15 (docs/plan-k-multi.md): пресет пакета с героем «воин 3 / плут 2» --
#   build_hero поднимает уровень в класс level_choices[i].class_id (нет -- стартовый);
#   закрытый класс (требования SRD) или неизвестный -- StartRefused с причиной;
#   загрузчик ловит неизвестный класс в level_choices.
import pytest
from campaign_kit import SAVED_AT, default_files, load, pack_errors, write_pack

from ai_dm.campaign.build import StartRefused

ROGUE_1 = {"level": 4, "class_id": "rogue", "expertise": ["perception", "survival"],
           "feature_choices": {"multiclass_skill": ["acrobatics"]}}
FIGHTER_ROGUE = [
    {"level": 2, "class_id": "fighter"},
    {"level": 3, "subclass_id": "champion"},
    ROGUE_1,
    {"level": 5, "class_id": "rogue"},
]


def arn_files(level_choices, level=5):
    files = default_files()
    preset = files["heroes/arn.yaml"]
    preset["level"] = level
    preset["xp"] = 6500
    preset["level_choices"] = level_choices
    return files


def build(tmp_path, registry, cfg, files):
    from ai_dm.game.starter import new_world_from_pack

    pack = load(write_pack(tmp_path, files), registry)
    return new_world_from_pack(
        registry, cfg, pack, hero="arn", seed=1, world_id="w1", saved_at=SAVED_AT
    )


def test_fighter_3_rogue_2_preset_starts(tmp_path, registry, cfg):
    hero = build(tmp_path, registry, cfg, arn_files(FIGHTER_ROGUE)).heroes[0]
    sheet = hero.sheet
    assert [(c.class_id, c.level, c.subclass_id) for c in sheet.classes] == [
        ("fighter", 3, "champion"), ("rogue", 2, None),
    ]
    assert sheet.level_history == ["fighter"] * 3 + ["rogue"] * 2
    assert "acrobatics" in sheet.skill_proficiencies
    assert {"perception", "survival"} <= set(sheet.skill_expertise)


def test_level_without_class_id_goes_to_start_class(tmp_path, registry, cfg):
    files = arn_files([{"level": 2}, {"level": 3, "subclass_id": "champion"}], level=3)
    hero = build(tmp_path, registry, cfg, files).heroes[0]
    assert [(c.class_id, c.level) for c in hero.sheet.classes] == [("fighter", 3)]


def test_closed_class_refused_with_reason(tmp_path, registry, cfg):
    files = arn_files([{"level": 2, "class_id": "wizard"}], level=2)
    with pytest.raises(StartRefused) as err:
        build(tmp_path, registry, cfg, files)
    text = "\n".join(err.value.lines)
    assert "уровень 2" in text and "Инт 13" in text


def test_unknown_class_is_pack_error(tmp_path, registry):
    files = arn_files([{"level": 2, "class_id": "no_such"}], level=2)
    errors = pack_errors(write_pack(tmp_path, files), registry)
    assert errors is not None and "неизвестный класс 'no_such'" in str(errors)


def test_unknown_class_in_build_hero_refused_with_reason(tmp_path, registry):
    from ai_dm.campaign.build import build_hero
    from ai_dm.state.hero import LevelChoices

    pack = load(write_pack(tmp_path, arn_files([], level=2)), registry)
    preset = pack.heroes[0].model_copy(
        update={"level_choices": [LevelChoices(level=2, class_id="no_such")]}
    )
    with pytest.raises(StartRefused) as err:
        build_hero(pack, preset, registry)
    assert err.value.lines == ["героя 'arn', уровень 2: неизвестный класс 'no_such'"]


def test_missing_and_refused_choices_reported_together(tmp_path, registry, cfg):
    # rogue 4 ур.: нет экспертизы (missing) и неверный навык мультикласса (refused)
    bad = {"level": 4, "class_id": "rogue", "feature_choices": {"multiclass_skill": ["no_such"]}}
    files = arn_files([{"level": 2, "class_id": "fighter"}, {"level": 3, "subclass_id": "champion"},
                       bad], level=4)
    with pytest.raises(StartRefused) as err:
        build(tmp_path, registry, cfg, files)
    assert err.value.lines == [
        "героя 'arn', уровень 4: не выбрана экспертиза",
        "героя 'arn', уровень 4: навык нового класса недоступен: no_such",
    ]


@pytest.mark.parametrize("level", [1, 4])
def test_level_choices_outside_range_refused(tmp_path, registry, cfg, level):
    files = arn_files([{"level": 2}, {"level": 3, "subclass_id": "champion"}, {"level": level}],
                      level=3)
    with pytest.raises(StartRefused) as err:
        build(tmp_path, registry, cfg, files)
    assert err.value.lines == [f"героя 'arn': выборы уровня {level} вне 2..3"]


def hero_pack_errors(tmp_path, registry, **fields):
    files = default_files()
    files["heroes/arn.yaml"].update(fields)
    return pack_errors(write_pack(tmp_path, files), registry)


def test_pack_error_names_hero_file_and_choices_field(tmp_path, registry):
    files = default_files()
    files["heroes/arn.yaml"]["choices"]["class_id"] = "no_such"
    errors = pack_errors(write_pack(tmp_path, files), registry)
    assert errors is not None
    assert any("heroes/arn.yaml: поле choices: " in e for e in errors)


def test_unknown_inventory_extra_item_is_pack_error(tmp_path, registry):
    errors = hero_pack_errors(tmp_path, registry, inventory_extra=[{"item_id": "no_such"}])
    assert any(
        e.endswith("heroes/arn.yaml: поле inventory_extra: неизвестный предмет 'no_such'")
        for e in errors
    )


def test_unknown_deity_is_pack_error(tmp_path, registry):
    errors = hero_pack_errors(tmp_path, registry, deity_id="nobody")
    assert any(e.endswith("heroes/arn.yaml: поле deity_id: неизвестный бог 'nobody'")
               for e in errors)


def test_unknown_favor_god_is_pack_error(tmp_path, registry):
    errors = hero_pack_errors(tmp_path, registry, favor={"nobody": 1})
    assert any(e.endswith("heroes/arn.yaml: поле favor: неизвестный бог 'nobody'")
               for e in errors)


def test_birth_date_checked_against_pack_calendar(tmp_path, registry):
    files = default_files()
    files["campaign.yaml"]["calendar"] = {
        "months": [{"name": f"М{i}", "days": 50} for i in range(1, 5)],
        "seasons": [{"name": "холод", "months": [1, 2]}, {"name": "тепло", "months": [3, 4]}],
    }
    files["campaign.yaml"]["start"]["date"] = "0002-01-01"
    files["heroes/arn.yaml"]["birth_date"] = "0002-04-50"
    assert pack_errors(write_pack(tmp_path, files), registry) is None


def test_bad_birth_date_is_pack_error(tmp_path, registry):
    errors = hero_pack_errors(tmp_path, registry, birth_date="0080-13-45")
    assert any("heroes/arn.yaml: поле birth_date: " in e for e in errors)


def test_birth_date_uses_pack_calendar(tmp_path, registry, cfg):
    files = default_files()
    files["campaign.yaml"]["calendar"] = {
        "months": [{"name": f"М{i}", "days": 50} for i in range(1, 5)],
        "seasons": [{"name": "холод", "months": [1, 2]}, {"name": "тепло", "months": [3, 4]}],
    }
    files["campaign.yaml"]["start"]["date"] = "0002-01-01"
    files["heroes/arn.yaml"]["birth_date"] = "0002-04-50"
    hero = build(tmp_path, registry, cfg, files).heroes[0]
    assert hero.birth_s == (200 + 3 * 50 + 49) * 86400
