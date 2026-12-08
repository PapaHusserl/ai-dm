# Р3.5 (docs/plan-r3.md, п. 5, критерии 8-9): cli включает режиссёра: живая игра -- да, --mock --
# нет, --replay -- только если роль director есть в журнале; --replay-report повторяет её.
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from ui_kit import SEED, cli

from ai_dm.llm.replay import ReplayAdapter
from ai_dm.ui import cli as cli_module

BASE = ["--new", "--hero", "arn", "--seed", str(SEED)]


def record(role):
    return {"role": role, "run_id": "bnd-1"}


def args(replay=None, mock=None):
    return SimpleNamespace(replay=replay, mock=mock)


# replay_director

def test_replay_director_without_role_in_journal_is_off():
    assert cli_module.replay_director([record("narrator"), record("world")]) == {
        "director": False, "director_adapter": None,
    }


def test_replay_director_with_empty_journal_is_off():
    options = cli_module.replay_director([])
    assert options["director"] is False
    assert options["director_adapter"] is None


def test_replay_director_with_role_in_journal_is_on():
    options = cli_module.replay_director([record("narrator"), record("director")])
    assert options["director"] is True


def test_replay_director_adapter_replays_only_director_records():
    options = cli_module.replay_director([record("narrator"), record("director"), record("world")])
    adapter = options["director_adapter"]
    assert isinstance(adapter, ReplayAdapter)
    assert [r["role"] for r in adapter.records] == ["director"]


# director_options

def test_director_options_live_game_is_on_on_narrator_adapter():
    assert cli_module.director_options(args(), []) == {"director": True}


def test_director_options_mock_is_off():
    assert cli_module.director_options(args(mock="script.yaml"), []) == {"director": False}


def test_director_options_replay_without_director_in_journal_is_off():
    options = cli_module.director_options(args(replay="journal"), [record("narrator")])
    assert options["director"] is False
    assert options["director_adapter"] is None


def test_director_options_replay_with_director_in_journal_is_on():
    options = cli_module.director_options(
        args(replay="journal"), [record("narrator"), record("director")]
    )
    assert options["director"] is True
    assert isinstance(options["director_adapter"], ReplayAdapter)


# проводка в GameApp

def test_mock_run_passes_director_off_to_game_app(tmp_path, monkeypatch):
    from ai_dm.game.app import GameApp

    seen = []
    original = GameApp.__init__

    def spy(self, *call_args, **kwargs):
        seen.append(kwargs.get("director"))
        original(self, *call_args, **kwargs)

    monkeypatch.setattr(GameApp, "__init__", spy)
    script = Path(tmp_path) / "s.yaml"
    script.write_text("steps:\n  - text: Привет.\n", encoding="utf-8")
    run_args = BASE + ["--simple", "--mock", str(script), "--saves", str(tmp_path / "saves")]
    code, _ = cli(run_args, ["/quit"])
    assert code == 0
    assert seen == [False]


class Stop(Exception):
    pass


def report_with(records):
    return SimpleNamespace(
        records=records, now_iso=datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
        before=SimpleNamespace(world=SimpleNamespace(lore=SimpleNamespace(world_text=""))),
        meta={"model": "m"}, player_input="ход",
    )


def play_report_kwargs(monkeypatch, records):
    seen = {}

    def fake_game_app(*call_args, **kwargs):
        seen.update(kwargs)
        raise Stop

    monkeypatch.setattr(cli_module, "GameApp", fake_game_app)
    monkeypatch.setattr(
        cli_module, "settings_of", lambda setup: SimpleNamespace(app=None)
    )
    setup = SimpleNamespace(
        secrets=(), campaigns_dir=None, env={}, dotenv_path=None,
    )
    with pytest.raises(Stop):
        cli_module.play_report(report_with(records), None, None, None, setup)
    return seen


# критерий 9: --replay-report

def test_play_report_replays_director_role_from_journal(monkeypatch):
    seen = play_report_kwargs(monkeypatch, [record("narrator"), record("director")])
    assert seen["director"] is True
    assert isinstance(seen["director_adapter"], ReplayAdapter)
    assert [r["role"] for r in seen["director_adapter"].records] == ["director"]


def test_play_report_without_director_in_journal_leaves_director_off(monkeypatch):
    seen = play_report_kwargs(monkeypatch, [record("narrator")])
    assert seen["director"] is False
    assert seen["director_adapter"] is None
