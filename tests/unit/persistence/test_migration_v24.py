# Р3.1 (docs/plan-r3.md, «Схема (сейв v24…)», «Критерии и тестовые сценарии Р3.1»):
# миграция v23 -> v24 -- пустая; новые поля с умолчаниями: NPC.dream/aims,
# WorldState.season/season_seq, ChapterState.brief, Trigger.delay_days,
# ChronicleEntry.kind "season".
# API: ai_dm.persistence.migrations.m0024_v23_to_v24.migrate_v23_to_v24(data, context=None) -> dict
#   -- чистое dict -> dict, вход не мутирует; MIGRATIONS[23] is migrate_v23_to_v24.
#   Модели: ai_dm.state.relations.NpcAim; ai_dm.state.season.{Gun, Season, EpisodeBrief}.
#   Отпечаток: tests/schema/save_v24.schema.json (порождается из SaveBundle.model_json_schema()).
import copy
import json
from pathlib import Path

import pytest

from ai_dm.core.rng import Rng
from ai_dm.persistence.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, SaveTooNew, migrate
from ai_dm.persistence.migrations.m0024_v23_to_v24 import migrate_v23_to_v24
from ai_dm.state.memory import ChronicleEntry
from ai_dm.state.session import ChapterState
from ai_dm.state.triggers import Trigger
from ai_dm.state.world import NPC, WorldState

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def raw_v23():
    return {
        "manifest": {"schema_version": 23, "world_id": "w"},
        "world": {"world_id": "w", "locations": {}},
        "heroes": [{"id": "h1", "inventory": []}],
        "session": {
            "turn_seq": 6,
            "current_scene": {"id": "scene_1", "started_at_s": 0, "location_id": "vale"},
        },
    }


def load_schema(version):
    return json.loads((SCHEMA_DIR / f"save_v{version}.schema.json").read_text(encoding="utf-8"))


def test_current_schema_version_is_twenty_four():
    assert CURRENT_SCHEMA_VERSION >= 24


def test_registry_has_step_from_v23():
    assert MIGRATIONS[23] is migrate_v23_to_v24


def test_chain_reaches_m0024():
    assert all(step in MIGRATIONS for step in range(1, 24))


def test_framework_sets_schema_version_twenty_four():
    assert migrate(raw_v23(), current_version=24)["manifest"]["schema_version"] == 24


def test_engine_v23_refuses_a_v24_dict():
    data = raw_v23()
    data["manifest"]["schema_version"] = 24
    with pytest.raises(SaveTooNew):
        migrate(data, current_version=23)


def test_migration_keeps_other_data_equal():
    out = migrate(raw_v23(), current_version=24)
    out["manifest"]["schema_version"] = 23
    assert out == raw_v23()


def test_migration_does_not_mutate_input():
    data = raw_v23()
    before = copy.deepcopy(data)
    migrate_v23_to_v24(data)
    assert data == before


def test_migration_returns_a_copy_sharing_no_nested_objects():
    data = raw_v23()
    out = migrate_v23_to_v24(data)
    out["heroes"][0]["inventory"].append("x")
    assert data["heroes"][0]["inventory"] == []


def test_migration_works_without_context_argument():
    assert migrate_v23_to_v24(raw_v23(), None) == migrate_v23_to_v24(raw_v23())


# сейв v23 грузится с умолчаниями

def test_v23_npc_loads_with_empty_dream():
    npc = NPC.model_validate({"id": "a", "name": "А", "means": ["x"]})
    assert npc.dream == ""


def test_v23_npc_loads_with_no_aims():
    npc = NPC.model_validate({"id": "a", "name": "А", "means": ["x"]})
    assert npc.aims == []


def test_v23_world_loads_without_season():
    world = WorldState.model_validate({"world_id": "w", "rng": Rng(1).state.model_dump()})
    assert world.season is None


def test_v23_world_loads_with_season_seq_zero():
    world = WorldState.model_validate({"world_id": "w", "rng": Rng(1).state.model_dump()})
    assert world.season_seq == 0


def test_v23_chapter_loads_without_brief():
    assert ChapterState.model_validate({"id": "c1", "number": 1}).brief is None


def test_v23_trigger_loads_without_delay_days():
    trigger = Trigger.model_validate({"id": "t", "if": {"hero_has": "x"}, "then": "a"})
    assert trigger.delay_days is None


def test_delay_days_survives_a_save_round_trip():
    trigger = Trigger(id="t", if_={"hero_has": "x"}, then="a", delay_days=3)
    assert Trigger.model_validate_json(trigger.model_dump_json(by_alias=True)).delay_days == 3


# круг сохранения v24

def test_season_survives_a_save_round_trip():
    from ai_dm.state.season import Gun, Season

    season = Season(
        number=2, lead_npc_id="grakh", desire="отомстить", obstacles=["долг", "страх"],
        endings=["достиг", "отказался"], guns=[Gun(id="g1", text="кинжал на стене", state="fired")],
        progress=3, episodes=4, started_at_s=100, outcome="changed",
    )
    world = WorldState(world_id="w", rng=Rng(1).state, season=season, season_seq=2)
    again = WorldState.model_validate_json(world.model_dump_json())
    assert again.season == season
    assert again.season_seq == 2


def test_brief_survives_a_save_round_trip():
    from ai_dm.state.season import EpisodeBrief

    brief = EpisodeBrief(
        kind="respite", hook="письмо", goal="помириться", done_when="разговор у костра",
        tone="тёплый", npc_ids=["grakh", "aldric"], a_thread="ссора", b_thread="долг",
        gun_ids=["g1"],
    )
    chapter = ChapterState(id="c1", number=1, brief=brief)
    assert ChapterState.model_validate_json(chapter.model_dump_json()).brief == brief


def test_npc_dream_and_aims_survive_a_save_round_trip():
    from ai_dm.state.relations import NpcAim

    npc = NPC(
        id="a", name="А", means=["x"], dream="своя таверна",
        aims=[NpcAim(text="накопить на дом", since_s=50, status="done")],
    )
    again = NPC.model_validate_json(npc.model_dump_json())
    assert again.dream == "своя таверна"
    assert again.aims == npc.aims


def test_season_chronicle_entry_is_allowed():
    entry = ChronicleEntry(at_s=0, kind="season", text="сезон открыт")
    assert entry.kind == "season"


# отпечаток v24

def test_v24_fingerprint_file_exists():
    assert (SCHEMA_DIR / "save_v24.schema.json").is_file()


def test_v24_fingerprint_differs_from_v25_only_by_level_class_id():
    v24, v25 = load_schema(24), load_schema(25)
    del v25["$defs"]["LevelChoices"]["properties"]["class_id"]
    assert v24 == v25


def test_v24_trigger_has_delay_days_and_v23_has_not():
    assert "delay_days" in load_schema(24)["$defs"]["Trigger"]["properties"]
    assert "delay_days" not in load_schema(23)["$defs"]["Trigger"]["properties"]


def test_v24_npc_has_dream_and_aims_and_v23_has_not():
    assert {"dream", "aims"} <= set(load_schema(24)["$defs"]["NPC"]["properties"])
    assert not {"dream", "aims"} & set(load_schema(23)["$defs"]["NPC"]["properties"])


def test_v24_world_has_season_fields_and_v23_has_not():
    assert {"season", "season_seq"} <= set(load_schema(24)["$defs"]["WorldState"]["properties"])
    assert not {"season", "season_seq"} & set(load_schema(23)["$defs"]["WorldState"]["properties"])


def test_v24_chapter_has_brief_and_v23_has_not():
    assert "brief" in load_schema(24)["$defs"]["ChapterState"]["properties"]
    assert "brief" not in load_schema(23)["$defs"]["ChapterState"]["properties"]
