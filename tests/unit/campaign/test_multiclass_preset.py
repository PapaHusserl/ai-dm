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
