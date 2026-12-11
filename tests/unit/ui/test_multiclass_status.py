# К-мульти, КМ13, решение 6 (docs/plan-k-multi.md): строка статуса показывает классы с уровнями
#   только герою с двумя и более классами; одноклассовому строка прежняя.
#   Грей из campaigns/drunk_dragon.
from pathlib import Path

import pytest

from ui_kit import ReactiveAdapter, make_app  # isort: skip

from ai_dm.campaign.loader import load_pack, pack_content_dir
from ai_dm.content.loader import load_registry
from ai_dm.game.scene import hero_of
from ai_dm.game.starter import new_world_from_pack
from ai_dm.state.hero import ClassLevel
from ai_dm.ui.simple import status_line

DRAGON = Path(__file__).resolve().parents[3] / "campaigns" / "drunk_dragon"


@pytest.fixture
def world(cfg, tmp_path):
    registry = load_registry([pack_content_dir(DRAGON)])
    bundle = new_world_from_pack(
        registry, cfg, load_pack(DRAGON, registry), hero="grey", seed=1, world_id="w1",
        saved_at="2026-01-01T00:00:00",
    )
    return bundle, make_app(registry, tmp_path, ReactiveAdapter(), bundle=bundle)


def test_single_class_status_starts_with_hp(world):
    assert status_line(world[1]).startswith("HP ")


def test_two_classes_status_starts_with_classes(world):
    bundle, app = world
    sheet = hero_of(bundle).sheet
    first = sheet.primary
    sheet.classes.append(ClassLevel(class_id="rogue", level=2))
    sheet.level_history += ["rogue", "rogue"]
    name = app.registry.get("class", first.class_id).name.lower()
    line = status_line(app)
    assert line.startswith(f"{name} {first.level} / плут 2 · HP ")
    assert "(" not in line.split(" · ")[0]
