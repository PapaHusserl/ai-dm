# Р3.3 (docs/plan-r3.md, п. 3): правила сезона и серии, rules/season.py.
#   ENDINGS 2..4, BRIEF_NPCS_MAX = 3, PROGRESS_STEP_MAX = 2; чистые функции, состояние меняет
#   только apply_review. cfg.season: episodes_min=6, episodes_max=10, respite_every=4, guns_max=5.
from types import SimpleNamespace

import pytest

from ai_dm.core.rng import Rng
from ai_dm.state.season import EpisodeBrief, Gun, Season
from ai_dm.state.world import NPC, WorldState


def make_world(season=None, seq=0, **statuses):
    world = WorldState(world_id="w1", rng=Rng(7).state, season=season, season_seq=seq)
    for npc_id in ("lord", "aldric", "grakh", "mira", "tom"):
        world.npcs[npc_id] = NPC(
            id=npc_id, name=npc_id, means=["m"], status=statuses.get(npc_id, "alive")
        )
    return world


def make_season(episodes=0, outcome=None, guns=None, **fields):
    if guns is None:
        guns = [Gun(id="g1", text="нож"), Gun(id="g2", text="письмо")]
    fields = {"number": 1, "lead_npc_id": "lord", "desire": "власть", **fields}
    return Season(guns=guns, episodes=episodes, outcome=outcome, **fields)


def plan(**fields):
    base = {
        "lead_npc_id": "lord", "desire": "власть", "obstacles": ["брат"],
        "endings": ["достиг", "отказался"], "guns": [SimpleNamespace(id="g1", text="нож")],
    }
    return SimpleNamespace(**{**base, **fields})


def review(**fields):
    base = {"progress_delta": 1, "fired_gun_ids": [], "dropped_gun_ids": [], "outcome": None}
    return SimpleNamespace(**{**base, **fields})


def brief(**fields):
    base = {
        "kind": "story", "hook": " зацепка ", "goal": " цель ", "done_when": " конец ",
        "tone": " мрачный ", "npc_ids": ["aldric"], "a_thread": " А ", "b_thread": " Б ",
        "gun_ids": [],
    }
    return SimpleNamespace(**{**base, **fields})


def test_constants():
    from ai_dm.rules import season

    assert (season.ENDINGS_MIN, season.ENDINGS_MAX) == (2, 4)
    assert season.BRIEF_NPCS_MAX == 3
    assert season.PROGRESS_STEP_MAX == 2


# is_open / lead_alive

def test_is_open_without_season_is_false():
    from ai_dm.rules.season import is_open

    assert is_open(None) is False


def test_is_open_for_unresolved_season():
    from ai_dm.rules.season import is_open

    assert is_open(make_season()) is True


@pytest.mark.parametrize("outcome", ["achieved", "abandoned", "changed"])
def test_is_open_false_for_resolved_season(outcome):
    from ai_dm.rules.season import is_open

    assert is_open(make_season(outcome=outcome)) is False


def test_lead_alive_for_alive_npc():
    from ai_dm.rules.season import lead_alive

    assert lead_alive(make_world(), make_season()) is True


@pytest.mark.parametrize("status", ["dead", "gone", "changed"])
def test_lead_alive_false_for_not_alive_npc(status):
    from ai_dm.rules.season import lead_alive

    assert lead_alive(make_world(lord=status), make_season()) is False


def test_lead_alive_false_for_missing_npc():
    from ai_dm.rules.season import lead_alive

    assert lead_alive(make_world(), make_season(lead_npc_id="nobody")) is False


# plan_problem

def test_plan_problem_none_for_valid_plan_without_season(cfg):
    from ai_dm.rules.season import plan_problem

    assert plan_problem(make_world(), plan(), cfg.season) is None


def test_plan_problem_refuses_while_season_is_open(cfg):
    from ai_dm.rules.season import plan_problem

    problem = plan_problem(make_world(make_season()), plan(), cfg.season)
    assert "не разрешён" in problem


def test_plan_problem_allows_open_season_when_resolving(cfg):
    from ai_dm.rules.season import plan_problem

    assert plan_problem(make_world(make_season()), plan(), cfg.season, resolving=True) is None


def test_plan_problem_allows_resolved_season(cfg):
    from ai_dm.rules.season import plan_problem

    world = make_world(make_season(outcome="achieved"))
    assert plan_problem(world, plan(), cfg.season) is None


def test_plan_problem_missing_lead(cfg):
    from ai_dm.rules.season import plan_problem

    problem = plan_problem(make_world(), plan(lead_npc_id="nobody"), cfg.season)
    assert "нет НПС" in problem and "nobody" in problem


@pytest.mark.parametrize("status", ["dead", "gone", "changed"])
def test_plan_problem_lead_not_alive(cfg, status):
    from ai_dm.rules.season import plan_problem

    problem = plan_problem(make_world(lord=status), plan(), cfg.season)
    assert "не жив" in problem


@pytest.mark.parametrize("desire", ["", "   ", "\n"])
def test_plan_problem_blank_desire(cfg, desire):
    from ai_dm.rules.season import plan_problem

    assert "желание" in plan_problem(make_world(), plan(desire=desire), cfg.season)


@pytest.mark.parametrize("count", [0, 1, 5, 6])
def test_plan_problem_endings_out_of_range(cfg, count):
    from ai_dm.rules.season import plan_problem

    problem = plan_problem(make_world(), plan(endings=["e"] * count), cfg.season)
    assert f"финалов {count}" in problem


@pytest.mark.parametrize("count", [2, 3, 4])
def test_plan_problem_endings_in_range(cfg, count):
    from ai_dm.rules.season import plan_problem

    assert plan_problem(make_world(), plan(endings=["e"] * count), cfg.season) is None


def guns(count):
    return [SimpleNamespace(id=f"g{i}", text="t") for i in range(count)]


def test_plan_problem_guns_at_max_is_fine(cfg):
    from ai_dm.rules.season import plan_problem

    assert plan_problem(make_world(), plan(guns=guns(cfg.season.guns_max)), cfg.season) is None


def test_plan_problem_guns_over_max(cfg):
    from ai_dm.rules.season import plan_problem

    count = cfg.season.guns_max + 1
    problem = plan_problem(make_world(), plan(guns=guns(count)), cfg.season)
    assert f"ружей {count}" in problem


def test_plan_problem_no_guns_is_fine(cfg):
    from ai_dm.rules.season import plan_problem

    assert plan_problem(make_world(), plan(guns=[]), cfg.season) is None


def test_plan_problem_duplicate_gun_id(cfg):
    from ai_dm.rules.season import plan_problem

    dup = [SimpleNamespace(id="g1", text="a"), SimpleNamespace(id="g1", text="b")]
    assert "повторяются" in plan_problem(make_world(), plan(guns=dup), cfg.season)


def test_plan_problem_open_season_checked_before_lead(cfg):
    from ai_dm.rules.season import plan_problem

    problem = plan_problem(make_world(make_season()), plan(lead_npc_id="nobody"), cfg.season)
    assert "не разрешён" in problem


# open_season

def test_open_season_fields():
    from ai_dm.rules.season import open_season

    plan_ = plan(desire="  власть  ", obstacles=["брат", "долг"], endings=["a", "b", "c"])
    season = open_season(make_world(seq=2), plan_, 777)
    assert (season.number, season.lead_npc_id, season.desire) == (3, "lord", "власть")
    assert (season.obstacles, season.endings) == (["брат", "долг"], ["a", "b", "c"])
    assert (season.started_at_s, season.progress, season.episodes) == (777, 0, 0)
    assert season.outcome is None


def test_open_season_first_number_is_one():
    from ai_dm.rules.season import open_season

    assert open_season(make_world(), plan(), 0).number == 1


def test_open_season_guns_are_loaded_copies():
    from ai_dm.rules.season import open_season

    season = open_season(make_world(), plan(guns=guns(2)), 0)
    assert [(g.id, g.text, g.state) for g in season.guns] == [
        ("g0", "t", "loaded"), ("g1", "t", "loaded"),
    ]


def test_open_season_does_not_touch_world():
    from ai_dm.rules.season import open_season

    world = make_world(seq=2)
    open_season(world, plan(), 5)
    assert (world.season, world.season_seq) == (None, 2)


def test_open_season_lists_are_copies():
    from ai_dm.rules.season import open_season

    plan_ = plan(obstacles=["x"], endings=["a", "b"])
    season = open_season(make_world(), plan_, 0)
    season.obstacles.append("y")
    season.endings.append("c")
    assert plan_.obstacles == ["x"] and plan_.endings == ["a", "b"]


# loaded_ids

def test_loaded_ids_only_loaded():
    from ai_dm.rules.season import loaded_ids

    season = make_season(guns=[
        Gun(id="a", text="t"), Gun(id="b", text="t", state="fired"),
        Gun(id="c", text="t", state="dropped"),
    ])
    assert loaded_ids(season) == {"a"}


# review_problem

def test_review_problem_none_for_plain_review(cfg):
    from ai_dm.rules.season import review_problem

    assert review_problem(make_world(), make_season(), review(), cfg.season) is None


def test_review_problem_no_season(cfg):
    from ai_dm.rules.season import review_problem

    assert "нет открытого" in review_problem(make_world(), None, review(), cfg.season)


def test_review_problem_resolved_season(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(outcome="achieved")
    assert "нет открытого" in review_problem(make_world(), season, review(), cfg.season)


@pytest.mark.parametrize("delta", [0, 1, 2])
def test_review_problem_delta_in_range(cfg, delta):
    from ai_dm.rules.season import review_problem

    problem = review_problem(make_world(), make_season(), review(progress_delta=delta), cfg.season)
    assert problem is None


@pytest.mark.parametrize("delta", [-1, 3])
def test_review_problem_delta_out_of_range(cfg, delta):
    from ai_dm.rules.season import review_problem

    problem = review_problem(make_world(), make_season(), review(progress_delta=delta), cfg.season)
    assert f"progress_delta {delta}" in problem


def test_review_problem_fired_loaded_gun_is_fine(cfg):
    from ai_dm.rules.season import review_problem

    rev = review(fired_gun_ids=["g1"], dropped_gun_ids=["g2"])
    assert review_problem(make_world(), make_season(), rev, cfg.season) is None


def test_review_problem_unknown_fired_gun(cfg):
    from ai_dm.rules.season import review_problem

    rev = review(fired_gun_ids=["zzz"])
    assert "zzz" in review_problem(make_world(), make_season(), rev, cfg.season)


def test_review_problem_unknown_dropped_gun(cfg):
    from ai_dm.rules.season import review_problem

    rev = review(dropped_gun_ids=["zzz"])
    assert "zzz" in review_problem(make_world(), make_season(), rev, cfg.season)


@pytest.mark.parametrize("state", ["fired", "dropped"])
def test_review_problem_gun_not_loaded(cfg, state):
    from ai_dm.rules.season import review_problem

    season = make_season(guns=[Gun(id="g1", text="t", state=state)])
    rev = review(fired_gun_ids=["g1"])
    assert "g1" in review_problem(make_world(), season, rev, cfg.season)


def test_review_problem_gun_fired_and_dropped_at_once(cfg):
    from ai_dm.rules.season import review_problem

    rev = review(fired_gun_ids=["g1"], dropped_gun_ids=["g1"])
    assert "дважды" in review_problem(make_world(), make_season(), rev, cfg.season)


def test_review_problem_gun_fired_twice(cfg):
    from ai_dm.rules.season import review_problem

    rev = review(fired_gun_ids=["g1", "g1"])
    assert "дважды" in review_problem(make_world(), make_season(), rev, cfg.season)


def test_review_problem_outcome_before_min_is_refused(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_min - 2)  # серия min - 1
    problem = review_problem(make_world(), season, review(outcome="achieved"), cfg.season)
    assert "рано" in problem


def test_review_problem_outcome_at_min_is_fine(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_min - 1)  # серия ровно min
    assert review_problem(make_world(), season, review(outcome="achieved"), cfg.season) is None


def test_review_problem_outcome_after_min_is_fine(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_min)
    assert review_problem(make_world(), season, review(outcome="changed"), cfg.season) is None


@pytest.mark.parametrize("status", ["dead", "gone"])
def test_review_problem_early_outcome_allowed_when_lead_not_alive(cfg, status):
    from ai_dm.rules.season import review_problem

    problem = review_problem(
        make_world(lord=status), make_season(), review(outcome="abandoned"), cfg.season
    )
    assert problem is None


def test_review_problem_early_outcome_allowed_when_lead_missing(cfg):
    # главного НПС в мире нет -- не жив, как и мёртвый
    from ai_dm.rules.season import review_problem

    season = make_season(lead_npc_id="nobody")
    assert review_problem(make_world(), season, review(outcome="abandoned"), cfg.season) is None


def test_review_problem_continuing_before_max_is_fine(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_max - 2)  # серия max - 1
    assert review_problem(make_world(), season, review(), cfg.season) is None


def test_review_problem_continuing_at_max_is_refused(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_max - 1)  # серия ровно max
    problem = review_problem(make_world(), season, review(), cfg.season)
    assert "outcome" in problem and "последняя" in problem


def test_review_problem_outcome_at_max_is_fine(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_max - 1)
    assert review_problem(make_world(), season, review(outcome="achieved"), cfg.season) is None


def test_review_problem_late_continuing_is_refused(cfg):
    from ai_dm.rules.season import review_problem

    season = make_season(episodes=cfg.season.episodes_max + 3)
    assert review_problem(make_world(), season, review(), cfg.season) is not None


# apply_review

def test_apply_review_counts_episode_and_progress():
    from ai_dm.rules.season import apply_review

    season = make_season(episodes=3, progress=4)
    apply_review(season, review(progress_delta=2))
    assert (season.episodes, season.progress) == (4, 6)


def test_apply_review_zero_delta_still_counts_episode():
    from ai_dm.rules.season import apply_review

    season = make_season(episodes=3, progress=4)
    apply_review(season, review(progress_delta=0))
    assert (season.episodes, season.progress) == (4, 4)


def test_apply_review_gun_states():
    from ai_dm.rules.season import apply_review

    season = make_season(guns=[
        Gun(id="a", text="t"), Gun(id="b", text="t"), Gun(id="c", text="t"),
    ])
    apply_review(season, review(fired_gun_ids=["a"], dropped_gun_ids=["b"]))
    assert [g.state for g in season.guns] == ["fired", "dropped", "loaded"]


def test_apply_review_without_outcome_keeps_season_open():
    from ai_dm.rules.season import apply_review

    season = make_season()
    apply_review(season, review())
    assert season.outcome is None


@pytest.mark.parametrize("outcome", ["achieved", "abandoned", "changed"])
def test_apply_review_outcome_resolves_season(outcome):
    from ai_dm.rules.season import apply_review

    season = make_season()
    apply_review(season, review(outcome=outcome))
    assert season.outcome == outcome


# brief_problem

def test_brief_problem_none_for_valid_story(cfg):
    from ai_dm.rules.season import brief_problem

    assert brief_problem(make_world(), make_season(), brief()) is None


def test_brief_problem_no_season():
    from ai_dm.rules.season import brief_problem

    assert "нет открытого" in brief_problem(make_world(), None, brief())


def test_brief_problem_resolved_season():
    from ai_dm.rules.season import brief_problem

    season = make_season(outcome="achieved")
    assert "нет открытого" in brief_problem(make_world(), season, brief())


@pytest.mark.parametrize("goal", ["", "  "])
def test_brief_problem_blank_goal(goal):
    from ai_dm.rules.season import brief_problem

    assert "цель" in brief_problem(make_world(), make_season(), brief(goal=goal))


@pytest.mark.parametrize("done_when", ["", "  "])
def test_brief_problem_blank_done_when(done_when):
    from ai_dm.rules.season import brief_problem

    assert "завершения" in brief_problem(make_world(), make_season(), brief(done_when=done_when))


@pytest.mark.parametrize("b_thread", ["", "  "])
def test_brief_problem_story_needs_b_thread(b_thread):
    from ai_dm.rules.season import brief_problem

    assert "нить B" in brief_problem(make_world(), make_season(), brief(b_thread=b_thread))


@pytest.mark.parametrize("b_thread", ["", "  "])
def test_brief_problem_respite_without_b_thread_is_fine(b_thread):
    from ai_dm.rules.season import brief_problem

    result = brief_problem(make_world(), make_season(), brief(kind="respite", b_thread=b_thread))
    assert result is None


def test_brief_problem_three_npcs_is_fine():
    from ai_dm.rules.season import brief_problem

    result = brief_problem(make_world(), make_season(), brief(npc_ids=["aldric", "grakh", "mira"]))
    assert result is None


def test_brief_problem_four_npcs_refused():
    from ai_dm.rules.season import brief_problem

    npcs = ["aldric", "grakh", "mira", "tom"]
    assert "НПС брифа 4" in brief_problem(make_world(), make_season(), brief(npc_ids=npcs))


def test_brief_problem_no_npcs_is_fine():
    from ai_dm.rules.season import brief_problem

    assert brief_problem(make_world(), make_season(), brief(npc_ids=[])) is None


def test_brief_problem_unknown_npc():
    from ai_dm.rules.season import brief_problem

    problem = brief_problem(make_world(), make_season(), brief(npc_ids=["aldric", "nobody"]))
    assert "нет НПС" in problem and "nobody" in problem


def test_brief_problem_dead_npc_is_allowed():
    from ai_dm.rules.season import brief_problem

    assert brief_problem(make_world(aldric="dead"), make_season(), brief()) is None


def test_brief_problem_loaded_gun_is_fine():
    from ai_dm.rules.season import brief_problem

    assert brief_problem(make_world(), make_season(), brief(gun_ids=["g1", "g2"])) is None


def test_brief_problem_unknown_gun():
    from ai_dm.rules.season import brief_problem

    problem = brief_problem(make_world(), make_season(), brief(gun_ids=["zzz"]))
    assert "zzz" in problem


@pytest.mark.parametrize("state", ["fired", "dropped"])
def test_brief_problem_gun_not_loaded(state):
    from ai_dm.rules.season import brief_problem

    season = make_season(guns=[Gun(id="g1", text="t", state=state)])
    assert "g1" in brief_problem(make_world(), season, brief(gun_ids=["g1"]))


# make_brief

def test_make_brief_strips_text_and_copies_lists():
    from ai_dm.rules.season import make_brief

    src = brief(npc_ids=["aldric"], gun_ids=["g1"])
    result = make_brief(src)
    assert isinstance(result, EpisodeBrief)
    assert (result.kind, result.hook, result.goal, result.done_when) == (
        "story", "зацепка", "цель", "конец",
    )
    assert (result.tone, result.a_thread, result.b_thread) == ("мрачный", "А", "Б")
    assert (result.npc_ids, result.gun_ids) == (["aldric"], ["g1"])
    result.npc_ids.append("x")
    result.gun_ids.append("x")
    assert src.npc_ids == ["aldric"] and src.gun_ids == ["g1"]


def test_make_brief_keeps_respite_kind():
    from ai_dm.rules.season import make_brief

    assert make_brief(brief(kind="respite", b_thread="")).kind == "respite"


# respite_due

@pytest.mark.parametrize("episodes, due", [
    (0, False), (1, False), (2, False), (3, True), (4, False), (5, False), (6, False), (7, True),
])
def test_respite_due_every_fourth_episode(cfg, episodes, due):
    from ai_dm.rules.season import respite_due

    assert respite_due(make_season(episodes=episodes), cfg.season) is due


def test_respite_due_without_season_is_false(cfg):
    from ai_dm.rules.season import respite_due

    assert respite_due(None, cfg.season) is False


def test_respite_due_resolved_season_is_false(cfg):
    from ai_dm.rules.season import respite_due

    season = make_season(episodes=3, outcome="achieved")
    assert respite_due(season, cfg.season) is False


def test_respite_due_uses_respite_every_from_config():
    from ai_dm.rules.season import respite_due

    cfg_season = SimpleNamespace(respite_every=3)
    assert respite_due(make_season(episodes=2), cfg_season) is True
    assert respite_due(make_season(episodes=3), cfg_season) is False
