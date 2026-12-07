"""Мечта и ближние цели НПС (Р3, BACKLOG 222): ближняя цель -- на дни, не о герое."""

from ai_dm.state.relations import NpcAim

AIMS_MAX = 3


def same_text(a, b) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def find_active(npc, text):
    for aim in npc.aims:
        if aim.status == "active" and same_text(aim.text, text):
            return aim
    return None


def active_count(npc) -> int:
    return sum(1 for aim in npc.aims if aim.status == "active")


def aim_problem(npc, text, status):
    # причина отказа или None; status "none" -- поставить, done|dropped -- закрыть
    if not text.strip():
        return "aim_text пуст"
    if status in ("done", "dropped"):
        return close_problem(npc, text)
    return add_problem(npc, text)


def close_problem(npc, text):
    if find_active(npc, text) is None:
        return f"нет активной ближней цели {text.strip()!r}"
    return None


def add_problem(npc, text):
    if npc.status != "alive":
        return "НПС не жив: ближняя цель не ставится"
    if find_active(npc, text) is not None:
        return f"ближняя цель {text.strip()!r} уже активна"
    if active_count(npc) >= AIMS_MAX:
        return f"активных ближних целей уже {AIMS_MAX}: сначала закрой одну"
    return None


def apply_aim(npc, text, status, now_s) -> None:
    if status in ("done", "dropped"):
        find_active(npc, text).status = status
        return
    npc.aims.append(NpcAim(text=text.strip(), since_s=now_s))


def sweep_aims(npc) -> None:
    for aim in npc.aims:
        if aim.status == "active":
            aim.status = "dropped"


def sweep_world(world) -> None:
    # активные ближние цели мёртвых и ушедших НПС закрываются как dropped
    for npc in world.npcs.values():
        if npc.status != "alive":
            sweep_aims(npc)


def aims_data(npc) -> list[str]:
    return [aim.text for aim in npc.aims if aim.status == "active"]


def npc_wishes(owner_kind, owner) -> dict:
    # мечта и активные ближние цели владельца кандидата world; не НПС -- пусто
    if owner_kind != "npc":
        return {}
    return {"dream": owner.dream, "aims": aims_data(owner)}
