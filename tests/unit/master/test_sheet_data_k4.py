# К4 П1 (О1): лист у рассказчика -- ярость, фокус, кость боевых искусств, скорость с прибавкой.
import sys
from pathlib import Path

from master_kit import app_cfg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rules"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "content"))

from test_classes_1_20 import hero_at  # noqa: E402

from ai_dm.devtools.grid_heroes import build_hero  # noqa: E402
from ai_dm.master.prompt import PromptBuilder  # noqa: E402


def sheet_data(hero, registry):
    return PromptBuilder(app_cfg()).sheet_data(hero, registry)


def test_barbarian_5_has_rage_and_speed(registry):
    data = sheet_data(hero_at(registry, "barbarian", 5), registry)
    assert data["rage"] == {"current": 3, "max": 3}
    assert data["speed_ft"] == 40
    assert "focus" not in data


def test_barbarian_1_has_no_speed_field(registry):
    data = sheet_data(hero_at(registry, "barbarian", 1), registry)
    assert data["rage"] == {"current": 2, "max": 2}
    assert "speed_ft" not in data


def test_monk_3_has_focus_and_martial_arts_die(registry):
    hero = hero_at(registry, "monk", 3)
    hero.equipped.armor = hero.equipped.shield = None
    data = sheet_data(hero, registry)
    assert data["focus"] == {"current": 3, "max": 3}
    assert data["martial_arts_die"] == "d6"
    assert data["speed_ft"] == 40


def test_fighter_has_no_k4_fields(registry):
    data = sheet_data(build_hero("fighter", 1, registry), registry)
    assert not {"rage", "focus", "martial_arts_die", "speed_ft"} & set(data)
