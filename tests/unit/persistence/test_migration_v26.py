# Шаг 150.1 (docs/plan-150.md): миграция v25 -> v26 -- пустая,
# поля HeroState.growth / appearance с умолчаниями.
import copy

from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, migrate
from ai_dm.state.creature import CreatureState
from ai_dm.state.hero import BackgroundSpec, CharacterSheet, ClassLevel, HeroState


def make_hero(**fields):
    sheet = CharacterSheet(
        species_id="human", classes=[ClassLevel(class_id="fighter")], level_history=["fighter"],
        background=BackgroundSpec(
            name="Солдат", abilities=["str", "dex", "con"], skills=["athletics"],
            tool="dice_set", feat="savage_attacker",
        ),
        abilities={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 10, "cha": 12},
    )
    return HeroState(
        id="h1", ordinal=1, name="Грей", sheet=sheet,
        creature=CreatureState(hp_current=10, hp_max=10), **fields,
    )


def raw_v25(*heroes):
    return {"manifest": {"schema_version": 25, "world_id": "w"}, "heroes": list(heroes)}


def hero():
    return {
        "id": "h1",
        "sheet": {"classes": [{"class_id": "fighter", "level": 3}]},
        "creature": {"resources": {}},
    }


def test_current_version_is_at_least_26():
    assert CURRENT_SCHEMA_VERSION >= 26


def test_registry_has_step_from_v25():
    from ai_dm.persistence.migrations.m0026_v25_to_v26 import migrate_v25_to_v26

    assert MIGRATIONS[25] is migrate_v25_to_v26


def test_migration_keeps_data_unchanged():
    from ai_dm.persistence.migrations.m0026_v25_to_v26 import migrate_v25_to_v26

    data = raw_v25(hero())
    assert migrate_v25_to_v26(data) == data


def test_input_is_not_mutated():
    from ai_dm.persistence.migrations.m0026_v25_to_v26 import migrate_v25_to_v26

    data = raw_v25(hero())
    before = copy.deepcopy(data)
    migrate_v25_to_v26(data)
    assert data == before


def test_migrate_raises_version_to_26():
    out = migrate(raw_v25(hero()), current_version=26)
    assert out["manifest"]["schema_version"] == 26
    assert out["heroes"] == [hero()]


def test_old_hero_without_new_fields_loads_with_defaults():
    from ai_dm.state.hero import GrowthState

    raw = make_hero().model_dump(mode="json")
    raw.pop("growth", None)
    raw.pop("appearance", None)
    loaded = HeroState.model_validate(raw)
    assert loaded.growth == GrowthState()
    assert loaded.appearance == ""


def test_growth_score_survives_save_and_load():
    from ai_dm.state.hero import GrowthState

    hero_state = make_hero(growth=GrowthState(rolls={"check:cha:persuasion": 3, "save:con": 1}))
    loaded = HeroState.model_validate_json(hero_state.model_dump_json())
    assert loaded.growth.rolls == {"check:cha:persuasion": 3, "save:con": 1}


def test_v26_fingerprint_equals_current_model():
    import json
    from pathlib import Path

    from ai_dm.state.save import SaveBundle

    path = Path(__file__).resolve().parents[2] / "schema" / "save_v26.schema.json"
    current = json.loads(json.dumps(SaveBundle.model_json_schema()))
    assert json.loads(path.read_text(encoding="utf-8")) == current
