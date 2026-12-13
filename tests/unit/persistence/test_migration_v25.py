# К-мульти КМ2 (docs/plan-k-multi.md): миграция v24 -> v25 -- ячейки договора колдуна
# spell_slot:N -> pact_slot:N; не-колдун без изменений; LevelChoices.class_id с default.
import copy

from ai_dm.persistence.migrations import (
    CURRENT_SCHEMA_VERSION,
    MIGRATIONS,
    MigrationContext,
    migrate,
)
from ai_dm.persistence.migrations.m0025_v24_to_v25 import migrate_v24_to_v25
from ai_dm.state.hero import LevelChoices


def hero(class_id, resources):
    return {
        "id": class_id,
        "sheet": {"classes": [{"class_id": class_id, "level": 3}]},
        "creature": {"resources": resources},
    }


def raw_v24(*heroes):
    return {"manifest": {"schema_version": 24, "world_id": "w"}, "heroes": list(heroes)}


def pools(*names):
    return {name: {"current": 1, "max": 2} for name in names}


def test_current_version_is_at_least_25():
    assert CURRENT_SCHEMA_VERSION >= 25


def test_registry_has_step_from_v24():
    assert MIGRATIONS[24] is migrate_v24_to_v25


def test_warlock_slots_move_to_pact_pool_with_same_numbers():
    data = raw_v24(hero("warlock", pools("spell_slot:2", "hit_dice:d8")))
    out = migrate(data, current_version=25)
    assert out["heroes"][0]["creature"]["resources"] == pools("pact_slot:2", "hit_dice:d8")
    assert out["manifest"]["schema_version"] == 25


def test_non_warlock_is_unchanged():
    data = raw_v24(hero("cleric", pools("spell_slot:1", "spell_slot:2")))
    out = migrate_v24_to_v25(data)
    assert out["heroes"] == data["heroes"]


def test_pact_classes_come_from_context():
    data = raw_v24(hero("hexer", pools("spell_slot:1")))
    out = migrate_v24_to_v25(data, MigrationContext(pact_classes=frozenset({"hexer"})))
    assert list(out["heroes"][0]["creature"]["resources"]) == ["pact_slot:1"]


def test_context_from_registry_knows_warlock(registry):
    assert MigrationContext.from_registry(registry).pact_classes == {"warlock"}


def test_hero_without_classes_or_resources_survives():
    bare = {"id": "x", "sheet": {}, "creature": {}}
    empty = hero("warlock", {})
    out = migrate_v24_to_v25(raw_v24(bare, empty))
    assert out["heroes"] == [bare, empty]


def test_input_is_not_mutated():
    data = raw_v24(hero("warlock", pools("spell_slot:1")))
    before = copy.deepcopy(data)
    migrate_v24_to_v25(data)
    assert data == before


def test_v25_fingerprint_differs_from_v26_only_by_growth():
    import json
    from pathlib import Path

    schema_dir = Path(__file__).resolve().parents[2] / "schema"
    v25, v26 = (
        json.loads((schema_dir / f"save_v{n}.schema.json").read_text(encoding="utf-8"))
        for n in (25, 26)
    )
    for name in ("GrowthMark", "LearnedSpell", "GrowthState"):
        del v26["$defs"][name]
    for name in ("growth", "appearance"):
        del v26["$defs"]["HeroState"]["properties"][name]
    assert v25 == v26


def test_level_choices_class_id_defaults_to_none():
    assert LevelChoices(level=2).class_id is None
    assert LevelChoices(level=2, class_id="rogue").class_id == "rogue"
