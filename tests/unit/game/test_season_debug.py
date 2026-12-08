"""Р3.7: блок «Серия» в /debug без сезона."""

from types import SimpleNamespace

from ai_dm.game.season_debug import episode_lines
from ai_dm.state.season import EpisodeBrief


def test_brief_guns_without_season_are_unknown():
    world = SimpleNamespace(npcs={}, season=None)
    brief = EpisodeBrief(kind="story", goal="цель", gun_ids=["g1"])
    lines = episode_lines(world, SimpleNamespace(brief=brief))
    assert lines == ["Серия (сюжетная)", "— цель: цель", "— ружьё g1: ?"]
