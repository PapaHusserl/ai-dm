# Р3.3 (docs/plan-r3.md, п. 3): раздел [season] конфига правил, SeasonConfig (extra=forbid).
import pytest
from pydantic import ValidationError

from ai_dm.config.settings import RulesConfig, SeasonConfig, load_rules_config

FIELDS = {
    "episodes_min": 6, "episodes_max": 10, "respite_every": 4, "guns_max": 5, "wrap_up_scenes": 2,
}


def test_default_season_section():
    season = load_rules_config().season
    assert season.model_dump() == FIELDS


def test_override_one_key_keeps_others():
    season = load_rules_config("[season]\nguns_max = 3\n").season
    assert season.guns_max == 3
    assert season.episodes_max == 10


def test_unknown_key_is_rejected():
    with pytest.raises(ValidationError):
        load_rules_config("[season]\nbogus = 1\n")


def test_config_without_season_section_is_rejected():
    data = load_rules_config().model_dump()
    del data["season"]
    with pytest.raises(ValidationError, match="season"):
        RulesConfig.model_validate(data)


def test_missing_key_in_section_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{k: v for k, v in FIELDS.items() if k != "guns_max"})


def test_min_equal_to_max_is_accepted():
    season = SeasonConfig(**{**FIELDS, "episodes_min": 8, "episodes_max": 8})
    assert season.episodes_min == season.episodes_max == 8


def test_min_above_max_is_rejected():
    with pytest.raises(ValidationError, match="episodes_min"):
        SeasonConfig(**{**FIELDS, "episodes_min": 11, "episodes_max": 10})


def test_min_above_max_by_one_is_rejected_from_toml():
    with pytest.raises(ValidationError, match="episodes_min"):
        load_rules_config("[season]\nepisodes_min = 11\n")


def test_episodes_min_zero_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{**FIELDS, "episodes_min": 0})


def test_episodes_min_one_is_accepted():
    assert SeasonConfig(**{**FIELDS, "episodes_min": 1}).episodes_min == 1


def test_episodes_max_zero_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{**FIELDS, "episodes_min": 1, "episodes_max": 0})


def test_respite_every_one_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{**FIELDS, "respite_every": 1})


def test_respite_every_two_is_accepted():
    assert SeasonConfig(**{**FIELDS, "respite_every": 2}).respite_every == 2


def test_guns_max_negative_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{**FIELDS, "guns_max": -1})


def test_guns_max_zero_is_accepted():
    assert SeasonConfig(**{**FIELDS, "guns_max": 0}).guns_max == 0


def test_wrap_up_scenes_negative_is_rejected():
    with pytest.raises(ValidationError):
        SeasonConfig(**{**FIELDS, "wrap_up_scenes": -1})


def test_wrap_up_scenes_zero_is_accepted():
    assert SeasonConfig(**{**FIELDS, "wrap_up_scenes": 0}).wrap_up_scenes == 0
