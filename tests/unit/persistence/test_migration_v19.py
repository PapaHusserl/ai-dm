# Шаг 262 П4 (docs/plan-262.md, «Решения» п. 57): миграция v18 -> v19 -- Ambush.played; данные не
# меняются, поле с умолчанием False.
# API: ai_dm.persistence.migrations.m0019_v18_to_v19.migrate_v18_to_v19(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[18] is migrate_v18_to_v19.
#   Отпечаток: tests/schema/save_v19.schema.json; save_v18.schema.json не тронут.
import copy
import json
from pathlib import Path

import pytest

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0019_v18_to_v19 import migrate_v18_to_v19
from ai_dm.state.save import SaveBundle
from ai_dm.state.world import Ambush

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def raw_v18():
    return {
        "manifest": {"schema_version": 18, "world_id": "w"},
        "world": {
            "world_id": "w",
            "locations": {
                "cellar": {
                    "id": "cellar", "name": "Подвал", "visited": True, "hostile": True,
                    "garrison": [{"monster_id": "goblin_warrior", "count": 3}],
                    "hidden": {"level": 1, "ambush": {"stealth": 17, "noticed": False}},
                },
            },
        },
        "heroes": [{"id": "h1", "inventory": []}],
        "session": {"turn_seq": 2},
    }


def load_schema(version):
    return json.loads((SCHEMA_DIR / f"save_v{version}.schema.json").read_text(encoding="utf-8"))


def test_registry_has_step_from_v18():
    assert MIGRATIONS[18] is migrate_v18_to_v19
    assert CURRENT_SCHEMA_VERSION >= 19


def test_framework_sets_schema_version_nineteen():
    assert migrate(raw_v18(), current_version=19)["manifest"]["schema_version"] == 19


def test_engine_v18_refuses_a_v19_dict():
    data = raw_v18()
    data["manifest"]["schema_version"] = 19
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=18)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v18(), current_version=19)
    out["manifest"]["schema_version"] = 18
    assert out == raw_v18()


def test_migration_does_not_mutate_input():
    data = raw_v18()
    before = copy.deepcopy(data)
    migrate_v18_to_v19(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v18()
    out = migrate_v18_to_v19(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v18_to_v19(raw_v18(), None) == migrate_v18_to_v19(raw_v18())


def test_ambush_without_played_key_loads_with_played_false():
    ambush = raw_v18()["world"]["locations"]["cellar"]["hidden"]["ambush"]
    assert Ambush.model_validate(ambush).played is False


def test_ambush_played_defaults_to_false():
    assert Ambush(stealth=17).played is False


# отпечаток v19

def test_v19_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v19.schema.json").is_file()


def test_v19_fingerprint_equals_current_model():
    assert load_schema(19) == json.loads(json.dumps(SaveBundle.model_json_schema()))


def test_v19_ambush_has_played_and_v18_has_not():
    assert "played" in load_schema(19)["$defs"]["Ambush"]["properties"]
    assert "played" not in load_schema(18)["$defs"]["Ambush"]["properties"]
