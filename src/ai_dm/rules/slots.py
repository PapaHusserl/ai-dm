"""Пулы ячеек заклинаний: имена, поиск, трата и возврат — в одном месте (шаг К-мульти, КМ1).

Ячейки договора колдуна — свой пул `pact_slot:N` (КМ2): тратятся первыми, восстанавливаются и
коротким отдыхом. Обычные ячейки — `spell_slot:N`.
"""

from ai_dm.state.creature import ResourcePool

SLOT_PREFIX = "spell_slot:"
PACT_PREFIX = "pact_slot:"


def slot_id(circle: int) -> str:
    return f"{SLOT_PREFIX}{circle}"


def pact_id(circle: int) -> str:
    return f"{PACT_PREFIX}{circle}"


def is_slot(pool_id: str) -> bool:
    # обычная ячейка или ячейка договора
    return pool_id.startswith((SLOT_PREFIX, PACT_PREFIX))


def slot_circle(pool_id: str) -> int:
    return int(pool_id.split(":", 1)[1])


def slot_pools(resources) -> dict[int, ResourcePool]:
    """Обычные пулы ячеек героя по кругу (без договора)."""
    return {
        slot_circle(name): pool for name, pool in resources.items() if name.startswith(SLOT_PREFIX)
    }


def pact_pools(resources) -> dict[int, ResourcePool]:
    """Пулы ячеек договора по кругу."""
    return {
        slot_circle(name): pool for name, pool in resources.items() if name.startswith(PACT_PREFIX)
    }


def slot_pool(resources, circle: int) -> ResourcePool | None:
    """Пул, из которого потратится ячейка круга: договор с остатком, иначе обычный."""
    pact = resources.get(pact_id(circle))
    if pact is not None and pact.current > 0:
        return pact
    return resources.get(slot_id(circle), pact)


def has_slot(resources, circle: int) -> bool:
    pool = slot_pool(resources, circle)
    return pool is not None and pool.current > 0


def free_circles(resources) -> list[int]:
    """Круги, в которых осталась хотя бы одна ячейка (обычная или договора), по возрастанию."""
    pools = list(slot_pools(resources).items()) + list(pact_pools(resources).items())
    return sorted({circle for circle, pool in pools if pool.current > 0})


def spend_slot(resources, circle: int) -> None:
    # сначала ячейка договора (вернётся коротким отдыхом), потом обычная
    pact = resources.get(pact_id(circle))
    if pact is not None and pact.current > 0:
        pact.current -= 1
        return
    resources[slot_id(circle)].current -= 1


def restore_slot(resources, circle: int) -> None:
    resources.setdefault(slot_id(circle), ResourcePool(current=0, max=0)).current += 1
