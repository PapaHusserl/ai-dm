# Шаг 266 П1 (docs/plan-266.md, «Решения» п. 6): миграция v19 -> v20 -- Location.tension /
# Location.complications; данные не меняются, поля с умолчаниями.
# API: ai_dm.persistence.migrations.m0020_v19_to_v20.migrate_v19_to_v20(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[19] is migrate_v19_to_v20.
#   Отпечаток: tests/schema/save_v20.schema.json; save_v19.schema.json не тронут.
import copy
import json
from pathlib import Path

import pytest

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0020_v19_to_v20 import migrate_v19_to_v20
from ai_dm.state.save import SaveBundle
from ai_dm.state.world import Location

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def raw_v19():
    return {
        "manifest": {"schema_version": 19, "world_id": "w"},
        "world": {
            "world_id": "w",
            "locations": {
                "cellar": {
                    "id": "cellar", "name": "Подвал", "visited": True, "hostile": True,
                    "garrison": [{"monster_id": "goblin_warrior", "count": 3}],
                },
            },
        },
        "heroes": [{"id": "h1", "inventory": []}],
        "session": {"turn_seq": 2},
    }


def load_schema(version):
    return json.loads((SCHEMA_DIR / f"save_v{version}.schema.json").read_text(encoding="utf-8"))


def test_registry_has_step_from_v19():
    assert MIGRATIONS[19] is migrate_v19_to_v20
    assert CURRENT_SCHEMA_VERSION >= 20


def test_framework_sets_schema_version_twenty():
    assert migrate(raw_v19(), current_version=20)["manifest"]["schema_version"] == 20


def test_engine_v19_refuses_a_v20_dict():
    data = raw_v19()
    data["manifest"]["schema_version"] = 20
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=19)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v19(), current_version=20)
    out["manifest"]["schema_version"] = 19
    assert out == raw_v19()


def test_migration_does_not_mutate_input():
    data = raw_v19()
    before = copy.deepcopy(data)
    migrate_v19_to_v20(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v19()
    out = migrate_v19_to_v20(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v19_to_v20(raw_v19(), None) == migrate_v19_to_v20(raw_v19())


def test_location_without_new_keys_loads_with_defaults():
    place = Location.model_validate(raw_v19()["world"]["locations"]["cellar"])
    assert place.tension is None
    assert place.complications == []


def test_tension_pool_survives_a_save_round_trip():
    from ai_dm.state.world import Tension

    place = Location(id="c", name="К", tension=Tension(dice=3, since_s=900, ticks=2, alert=True))
    again = Location.model_validate_json(place.model_dump_json())
    assert (again.tension.dice, again.tension.since_s) == (3, 900)
    assert (again.tension.ticks, again.tension.alert) == (2, True)


def test_tension_defaults():
    from ai_dm.state.world import Tension

    pool = Tension()
    assert (pool.dice, pool.since_s, pool.ticks, pool.alert) == (0, None, 0, False)


# отпечаток v20

def test_v20_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v20.schema.json").is_file()


def test_v20_fingerprint_equals_current_model():
    assert load_schema(20) == json.loads(json.dumps(SaveBundle.model_json_schema()))


def test_v20_location_has_new_fields_and_v19_has_not():
    new = {"tension", "complications"}
    assert new <= set(load_schema(20)["$defs"]["Location"]["properties"])
    assert not new & set(load_schema(19)["$defs"]["Location"]["properties"])
