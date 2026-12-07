# Р3.1 (docs/plan-r3.md, «Схема (сейв v24…)», сценарий 4):
# недопустимые значения перечней отвергаются.
# API: ai_dm.state.relations.NpcAim(text, since_s, status: active|done|dropped = "active");
#   ai_dm.state.season.Gun(id, text, state: loaded|fired|dropped);
#   Season(number, lead_npc_id, desire, obstacles, endings, guns, progress, episodes, started_at_s,
#          outcome: achieved|abandoned|changed|None);
#   EpisodeBrief(kind: story|respite, hook, goal, done_when, tone, npc_ids, a_thread, b_thread,
#                gun_ids).
import pytest
from pydantic import ValidationError

from ai_dm.state.relations import NpcAim
from ai_dm.state.season import EpisodeBrief, Gun, Season


def make_season(**kwargs):
    return Season(number=1, lead_npc_id="grakh", desire="отомстить", **kwargs)


def make_brief(**kwargs):
    return EpisodeBrief(kind="story", hook="h", goal="g", done_when="d", tone="t", **kwargs)


def test_npc_aim_status_defaults_to_active():
    assert NpcAim(text="t", since_s=0).status == "active"


def test_npc_aim_rejects_unknown_status():
    with pytest.raises(ValidationError):
        NpcAim(text="t", since_s=0, status="paused")


def test_gun_rejects_unknown_state():
    with pytest.raises(ValidationError):
        Gun(id="g", text="t", state="rusty")


def test_gun_accepts_each_state():
    assert [Gun(id="g", text="t", state=s).state for s in ("loaded", "fired", "dropped")] == [
        "loaded", "fired", "dropped",
    ]


def test_season_rejects_unknown_outcome():
    with pytest.raises(ValidationError):
        make_season(outcome="won")


def test_season_outcome_defaults_to_none():
    assert make_season().outcome is None


def test_season_accepts_each_outcome():
    assert [make_season(outcome=o).outcome for o in ("achieved", "abandoned", "changed")] == [
        "achieved", "abandoned", "changed",
    ]


def test_episode_brief_rejects_unknown_kind():
    with pytest.raises(ValidationError):
        EpisodeBrief(kind="filler", hook="h", goal="g", done_when="d", tone="t")


def test_episode_brief_accepts_each_kind():
    assert [make_brief().kind, EpisodeBrief(kind="respite", hook="h", goal="g", done_when="d",
                                            tone="t").kind] == ["story", "respite"]
