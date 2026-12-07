# ПК П4 (docs/plan-pk.md, «Тесты» -> «П4:», «Умолчания»): миграция v22 -> v23 --
# SceneState.full_text: bool = False; данные не меняются, поле с умолчанием.
# API: ai_dm.persistence.migrations.m0023_v22_to_v23.migrate_v22_to_v23(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[22] is migrate_v22_to_v23.
#   Отпечаток: tests/schema/save_v23.schema.json (порождается из SaveBundle.model_json_schema()).
import copy
import json
from pathlib import Path

import pytest

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0023_v22_to_v23 import migrate_v22_to_v23
from ai_dm.state.save import SaveBundle
from ai_dm.state.scene import SceneState

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def raw_v22():
    return {
        "manifest": {"schema_version": 22, "world_id": "w"},
        "world": {"world_id": "w", "locations": {}},
        "heroes": [{"id": "h1", "inventory": []}],
        "session": {
            "turn_seq": 6,
            "current_scene": {"id": "scene_1", "started_at_s": 0, "location_id": "vale"},
        },
    }


def load_schema(version):
    return json.loads((SCHEMA_DIR / f"save_v{version}.schema.json").read_text(encoding="utf-8"))


def test_registry_has_step_from_v22():
    assert MIGRATIONS[22] is migrate_v22_to_v23
    assert CURRENT_SCHEMA_VERSION >= 23


def test_framework_sets_schema_version_twenty_three():
    assert migrate(raw_v22(), current_version=23)["manifest"]["schema_version"] == 23


def test_engine_v22_refuses_a_v23_dict():
    data = raw_v22()
    data["manifest"]["schema_version"] = 23
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=22)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v22(), current_version=23)
    out["manifest"]["schema_version"] = 22
    assert out == raw_v22()


def test_migration_does_not_mutate_input():
    data = raw_v22()
    before = copy.deepcopy(data)
    migrate_v22_to_v23(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v22()
    out = migrate_v22_to_v23(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v22_to_v23(raw_v22(), None) == migrate_v22_to_v23(raw_v22())


def test_v22_scene_loads_with_full_text_false():
    scene = SceneState.model_validate(raw_v22()["session"]["current_scene"])
    assert scene.full_text is False


def test_full_text_survives_a_save_round_trip():
    scene = SceneState(id="s", started_at_s=0, location_id="vale", full_text=True)
    assert SceneState.model_validate_json(scene.model_dump_json()).full_text is True


# отпечаток v23

def test_v23_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v23.schema.json").is_file()


def test_v23_fingerprint_is_history_without_delay_days():
    # с v24 (Р3.1) отпечаток v23 -- история: текущая модель его уже не равна
    assert "delay_days" not in load_schema(23)["$defs"]["Trigger"]["properties"]
    assert load_schema(23) != json.loads(json.dumps(SaveBundle.model_json_schema()))


def test_v23_scene_has_full_text_and_v22_has_not():
    assert "full_text" in load_schema(23)["$defs"]["SceneState"]["properties"]
    assert "full_text" not in load_schema(22)["$defs"]["SceneState"]["properties"]
