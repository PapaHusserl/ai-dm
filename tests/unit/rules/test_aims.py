# Р3.2 (docs/plan-r3.md, п. 2): мечта и ближние цели НПС, rules/aims.py.
#   AIMS_MAX = 3 -- активных ближних целей у НПС не больше;
#   aim_problem(npc, text, status) -> str | None -- причина отказа (4-я активная; закрыть нечего);
#   apply_aim(npc, text, status, now_s) -- "none" ставит active (since_s = now_s), done|dropped
#     закрывает активную с тем же текстом (без учёта регистра и пробелов по краям);
#   sweep_aims(npc) -- активные -> dropped; sweep_world(world) -- у всех НПС не alive;
#   aims_data(npc) -- тексты активных целей.
from types import SimpleNamespace

import pytest

from ai_dm.state.relations import NpcAim
from ai_dm.state.world import NPC


def make_npc(npc_id="a", **fields):
    return NPC(**{"id": npc_id, "name": npc_id, "means": ["m"], **fields})


def aim(text, status="active", since_s=0):
    return NpcAim(text=text, since_s=since_s, status=status)


def statuses(npc):
    return [a.status for a in npc.aims]


def test_aims_max_is_three():
    from ai_dm.rules.aims import AIMS_MAX

    assert AIMS_MAX == 3


# aim_problem

def test_problem_none_for_first_aim():
    from ai_dm.rules.aims import aim_problem

    assert aim_problem(make_npc(), "купить мула", "none") is None


def test_problem_none_for_third_active_aim():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a"), aim("b")])
    assert aim_problem(npc, "c", "none") is None


def test_problem_for_fourth_active_aim_is_a_reason_text():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a"), aim("b"), aim("c")])
    reason = aim_problem(npc, "d", "none")
    assert isinstance(reason, str)
    assert reason


def test_closed_aims_do_not_count_toward_the_limit():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a"), aim("b"), aim("c", "done"), aim("d", "dropped")])
    assert aim_problem(npc, "e", "none") is None


@pytest.mark.parametrize("status", ["done", "dropped"])
def test_problem_for_closing_missing_aim(status):
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a")])
    reason = aim_problem(npc, "нет такой", status)
    assert isinstance(reason, str)
    assert reason


@pytest.mark.parametrize("status", ["done", "dropped"])
def test_no_problem_for_closing_existing_aim(status):
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("Купить мула")])
    assert aim_problem(npc, "Купить мула", status) is None


def test_closing_is_allowed_when_three_are_active():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a"), aim("b"), aim("c")])
    assert aim_problem(npc, "b", "done") is None


def test_problem_for_closing_already_closed_aim():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("a", "done")])
    assert aim_problem(npc, "a", "dropped") is not None


def test_problem_matches_text_ignoring_case_and_edge_spaces():
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(aims=[aim("Купить Мула")])
    assert aim_problem(npc, "  купить мула ", "done") is None


@pytest.mark.parametrize("status", ["none", "done", "dropped"])
def test_problem_for_blank_text(status):
    from ai_dm.rules.aims import aim_problem

    assert aim_problem(make_npc(aims=[aim("a")]), "   ", status) == "aim_text пуст"


@pytest.mark.parametrize("status", ["dead", "gone"])
def test_problem_for_aim_of_departed_npc(status):
    from ai_dm.rules.aims import aim_problem

    npc = make_npc(status=status)
    assert aim_problem(npc, "x", "none") == "НПС не жив: ближняя цель не ставится"


# apply_aim

def test_apply_none_adds_active_aim_with_now():
    from ai_dm.rules.aims import apply_aim

    npc = make_npc()
    apply_aim(npc, "купить мула", "none", 777)
    assert npc.aims == [NpcAim(text="купить мула", since_s=777, status="active")]


def test_apply_none_keeps_older_aims():
    from ai_dm.rules.aims import apply_aim

    npc = make_npc(aims=[aim("старая", since_s=5)])
    apply_aim(npc, "новая", "none", 9)
    assert [(a.text, a.since_s) for a in npc.aims] == [("старая", 5), ("новая", 9)]


@pytest.mark.parametrize("status", ["done", "dropped"])
def test_apply_closes_the_active_aim(status):
    from ai_dm.rules.aims import apply_aim

    npc = make_npc(aims=[aim("a"), aim("b")])
    apply_aim(npc, "a", status, 50)
    assert statuses(npc) == [status, "active"]


def test_apply_close_matches_ignoring_case_and_edge_spaces():
    from ai_dm.rules.aims import apply_aim

    npc = make_npc(aims=[aim("Купить Мула")])
    apply_aim(npc, "  купить мула  ", "done", 50)
    assert statuses(npc) == ["done"]


def test_apply_close_adds_no_new_aim():
    from ai_dm.rules.aims import apply_aim

    npc = make_npc(aims=[aim("a")])
    apply_aim(npc, "a", "dropped", 50)
    assert len(npc.aims) == 1


def test_apply_close_leaves_the_text_and_since_s():
    from ai_dm.rules.aims import apply_aim

    npc = make_npc(aims=[aim("a", since_s=3)])
    apply_aim(npc, "A", "done", 50)
    assert (npc.aims[0].text, npc.aims[0].since_s) == ("a", 3)


# sweep_aims и sweep_world

def test_sweep_aims_drops_active_ones():
    from ai_dm.rules.aims import sweep_aims

    npc = make_npc(aims=[aim("a"), aim("b")])
    sweep_aims(npc)
    assert statuses(npc) == ["dropped", "dropped"]


def test_sweep_aims_keeps_done_ones():
    from ai_dm.rules.aims import sweep_aims

    npc = make_npc(aims=[aim("a", "done"), aim("b")])
    sweep_aims(npc)
    assert statuses(npc) == ["done", "dropped"]


def test_sweep_aims_keeps_dream():
    from ai_dm.rules.aims import sweep_aims

    npc = make_npc(dream="стать капитаном", aims=[aim("a")])
    sweep_aims(npc)
    assert npc.dream == "стать капитаном"


@pytest.mark.parametrize("status", ["dead", "gone"])
def test_sweep_world_drops_aims_of_departed(status):
    from ai_dm.rules.aims import sweep_world

    npc = make_npc(status=status, dream="мечта", aims=[aim("a")])
    sweep_world(SimpleNamespace(npcs={"a": npc}))
    assert statuses(npc) == ["dropped"]
    assert npc.dream == "мечта"


def test_sweep_world_keeps_aims_of_alive():
    from ai_dm.rules.aims import sweep_world

    alive = make_npc("a", aims=[aim("x")])
    dead = make_npc("b", status="dead", aims=[aim("y")])
    sweep_world(SimpleNamespace(npcs={"a": alive, "b": dead}))
    assert statuses(alive) == ["active"]
    assert statuses(dead) == ["dropped"]


# aims_data

def test_aims_data_is_texts_of_active_only():
    from ai_dm.rules.aims import aims_data

    npc = make_npc(aims=[aim("a"), aim("b", "done"), aim("c", "dropped"), aim("d")])
    assert aims_data(npc) == ["a", "d"]


def test_aims_data_is_empty_without_aims():
    from ai_dm.rules.aims import aims_data

    assert aims_data(make_npc()) == []
