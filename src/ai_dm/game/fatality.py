"""Поворотный момент боя: звать ли рассказчика на ходу (plan-pk.md, решения 3, 14–17)."""

from ai_dm.game.combat_flow import is_finished
from ai_dm.protocol.requests import ImproviseSpec

FALLEN = ("down", "dead")


def statuses(state) -> dict[str, str]:
    return {p.ref: p.status for p in state.participants}


def fatality(state, before, npcs) -> str | None:
    # участники, упавшие за шаг движка (до 0 HP или насмерть); бегство и сдача -- не фаталити
    fallen = [
        p for p in state.participants if p.status in FALLEN and p.status != before.get(p.ref)
    ]
    enemies = [p for p in fallen if p.side == "enemies"]
    if enemies and not any(
        p.side == "enemies" and p.status == "active" for p in state.participants
    ):
        return "last_enemy"
    if any(p.side == "heroes" for p in fallen):
        return "ally_down"
    if any(is_named(state, p, npcs) for p in enemies):
        return "named_down"
    return None


def story_reason(state, before, npcs, words, steps) -> str | None:
    # повод звать рассказчика: фаталити, любой конец боя (решение 14), переговоры или трюк
    # (решение 17); words -- improvise или parley разбора хода, иначе None; переговоры
    # приходят и пунктом меню -- шагом parley:<цель>:...
    reason = fatality(state, before, npcs)
    if reason is None and is_finished(state):
        reason = "combat_end"
    if reason is None and words is not None:
        reason = "improvise" if isinstance(words, ImproviseSpec) else "parley"
    if reason is None and any(step.startswith("parley:") for step in steps):
        reason = "parley"
    return reason


def is_named(state, part, npcs) -> bool:
    # именной NPC мира или лидер своей группы (решение 15)
    npc = npcs.get(part.ref)
    group = state.groups.get(part.group_id)
    return (npc is not None and npc.named) or (group is not None and group.leader_id == part.ref)
