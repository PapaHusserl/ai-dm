# Шаг 267 П1 (docs/plan-267.md, «Тесты» п. 1): миграция v20 -> v21 -- Location.owner /
# Location.beaten_s / WorldState.reprisals; данные не меняются, поля с умолчаниями.
# API: ai_dm.persistence.migrations.m0021_v20_to_v21.migrate_v20_to_v21(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[20] is migrate_v20_to_v21.
#   Отпечаток: tests/schema/save_v21.schema.json (порождается из SaveBundle.model_json_schema()).
import copy
import json
from pathlib import Path

import pytest

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0021_v20_to_v21 import migrate_v20_to_v21
from ai_dm.state.save import SaveBundle
from ai_dm.state.world import Location, WorldState

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def raw_v20():
    return {
        "manifest": {"schema_version": 20, "world_id": "w"},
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


def test_registry_has_step_from_v20():
    assert MIGRATIONS[20] is migrate_v20_to_v21
    assert CURRENT_SCHEMA_VERSION >= 21


def test_framework_sets_schema_version_twenty_one():
    assert migrate(raw_v20(), current_version=21)["manifest"]["schema_version"] == 21


def test_engine_v20_refuses_a_v21_dict():
    data = raw_v20()
    data["manifest"]["schema_version"] = 21
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=20)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v20(), current_version=21)
    out["manifest"]["schema_version"] = 20
    assert out == raw_v20()


def test_migration_does_not_mutate_input():
    data = raw_v20()
    before = copy.deepcopy(data)
    migrate_v20_to_v21(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v20()
    out = migrate_v20_to_v21(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v20_to_v21(raw_v20(), None) == migrate_v20_to_v21(raw_v20())


def test_location_without_new_keys_loads_with_defaults():
    place = Location.model_validate(raw_v20()["world"]["locations"]["cellar"])
    assert place.owner is None
    assert place.beaten_s is None


def test_world_without_reprisals_loads_empty():
    from ai_dm.core.rng import Rng

    data = {**raw_v20()["world"], "rng": Rng(7).state.model_dump()}
    assert WorldState.model_validate(data).reprisals == []


def test_reprisal_survives_a_save_round_trip():
    from ai_dm.state.world import GarrisonEntry, Reprisal

    record = Reprisal(
        owner="pact", cause="garrison", source_id="cellar",
        troop=[GarrisonEntry(monster_id="goblin_warrior", count=3)], ripe_s=86400,
    )
    from ai_dm.core.rng import Rng

    world = WorldState(world_id="w", rng=Rng(7).state, reprisals=[record])
    again = WorldState.model_validate_json(world.model_dump_json())
    assert again.reprisals[0].owner == "pact"
    assert again.reprisals[0].troop[0].count == 3
    assert again.reprisals[0].ripe_s == 86400


def test_location_owner_survives_a_save_round_trip():
    place = Location(id="c", name="К", owner="grok", beaten_s=900)
    again = Location.model_validate_json(place.model_dump_json())
    assert (again.owner, again.beaten_s) == ("grok", 900)


# отпечаток v21

def test_v21_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v21.schema.json").is_file()


def test_v21_fingerprint_is_history_without_mood_fields():
    # с v22 (ПК П3а) отпечаток v21 -- история: текущая модель его уже не равна
    mood = {"mood_from_seq", "mood_to_seq", "mood_npcs"}
    assert not mood & set(load_schema(21)["$defs"]["SceneState"]["properties"])
    assert load_schema(21) != json.loads(json.dumps(SaveBundle.model_json_schema()))


def test_v21_location_has_new_fields_and_v20_has_not():
    new = {"owner", "beaten_s"}
    assert new <= set(load_schema(21)["$defs"]["Location"]["properties"])
    assert not new & set(load_schema(20)["$defs"]["Location"]["properties"])


def test_v21_world_state_has_reprisals_and_v20_has_not():
    assert "reprisals" in load_schema(21)["$defs"]["WorldState"]["properties"]
    assert "reprisals" not in load_schema(20)["$defs"]["WorldState"]["properties"]
