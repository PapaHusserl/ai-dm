# ПК П3а (docs/plan-pk.md, «Тесты» -> «П3а:», «Умолчания»): миграция v21 -> v22 --
# SceneState.mood_from_seq / mood_to_seq / mood_npcs; данные не меняются, поля с умолчаниями.
# API: ai_dm.persistence.migrations.m0022_v21_to_v22.migrate_v21_to_v22(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[21] is migrate_v21_to_v22.
#   Отпечаток: tests/schema/save_v22.schema.json (порождается из SaveBundle.model_json_schema()).
import copy
import json
from pathlib import Path

import pytest

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0022_v21_to_v22 import migrate_v21_to_v22
from ai_dm.state.save import SaveBundle
from ai_dm.state.scene import SceneState

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"
MOOD_FIELDS = {"mood_from_seq", "mood_to_seq", "mood_npcs"}


def raw_v21(mood="romance"):
    return {
        "manifest": {"schema_version": 21, "world_id": "w"},
        "world": {"world_id": "w", "locations": {}},
        "heroes": [{"id": "h1", "inventory": []}],
        "session": {
            "turn_seq": 6,
            "current_scene": {
                "id": "scene_1", "started_at_s": 0, "location_id": "vale", "scene_mood": mood,
            },
        },
    }


def load_schema(version):
    return json.loads((SCHEMA_DIR / f"save_v{version}.schema.json").read_text(encoding="utf-8"))


def test_registry_has_step_from_v21():
    assert MIGRATIONS[21] is migrate_v21_to_v22
    assert CURRENT_SCHEMA_VERSION >= 22


def test_framework_sets_schema_version_twenty_two():
    assert migrate(raw_v21(), current_version=22)["manifest"]["schema_version"] == 22


def test_engine_v21_refuses_a_v22_dict():
    data = raw_v21()
    data["manifest"]["schema_version"] = 22
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=21)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v21(), current_version=22)
    out["manifest"]["schema_version"] = 21
    assert out == raw_v21()


def test_migration_does_not_mutate_input():
    data = raw_v21()
    before = copy.deepcopy(data)
    migrate_v21_to_v22(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v21()
    out = migrate_v21_to_v22(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v21_to_v22(raw_v21(), None) == migrate_v21_to_v22(raw_v21())


def test_v21_scene_loads_with_empty_mood_fields():
    scene = SceneState.model_validate(raw_v21(mood="")["session"]["current_scene"])
    assert scene.mood_from_seq is None
    assert scene.mood_to_seq is None
    assert scene.mood_npcs is None


def test_v21_scene_with_live_mood_keeps_label_and_has_no_snapshot():
    # метка остаётся; состав NPC запомнит первый же ход (mood_watch)
    scene = SceneState.model_validate(raw_v21()["session"]["current_scene"])
    assert scene.scene_mood == "romance"
    assert scene.mood_npcs is None


def test_v21_live_mood_gets_snapshot_on_first_turn_after_load(registry):
    from protocol_kit import make_bundle

    from ai_dm.game.mood_fold import mood_watch

    bundle = make_bundle(registry)
    bundle.session.current_scene = SceneState.model_validate(
        raw_v21()["session"]["current_scene"]
    )
    mood_watch(bundle)
    assert bundle.session.current_scene.mood_npcs == ["grakh"]
    assert bundle.session.current_scene.scene_mood == "romance"


def test_mood_fields_survive_a_save_round_trip():
    scene = SceneState(
        id="s", started_at_s=0, location_id="vale", scene_mood="romance",
        mood_from_seq=3, mood_to_seq=9, mood_npcs=["grakh", "aldric"],
    )
    again = SceneState.model_validate_json(scene.model_dump_json())
    assert (again.mood_from_seq, again.mood_to_seq) == (3, 9)
    assert again.mood_npcs == ["grakh", "aldric"]


# отпечаток v22

def test_v22_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v22.schema.json").is_file()


def test_v22_fingerprint_is_history_without_full_text():
    # с v23 (ПК П4) отпечаток v22 -- история: текущая модель его уже не равна
    assert "full_text" not in load_schema(22)["$defs"]["SceneState"]["properties"]
    assert load_schema(22) != json.loads(json.dumps(SaveBundle.model_json_schema()))


def test_v22_scene_has_mood_fields_and_v21_has_not():
    assert set(load_schema(22)["$defs"]["SceneState"]["properties"]) >= MOOD_FIELDS
    assert not MOOD_FIELDS & set(load_schema(21)["$defs"]["SceneState"]["properties"])
