"""Пулы ячеек заклинаний: имена, поиск, трата и возврат — в одном месте (шаг К-мульти, КМ1)."""

from ai_dm.state.creature import ResourcePool

SLOT_PREFIX = "spell_slot:"


def slot_id(circle: int) -> str:
    return f"{SLOT_PREFIX}{circle}"


def is_slot(pool_id: str) -> bool:
    return pool_id.startswith(SLOT_PREFIX)


def slot_circle(pool_id: str) -> int:
    return int(pool_id.removeprefix(SLOT_PREFIX))


def slot_pools(resources) -> dict[int, ResourcePool]:
    """Все пулы ячеек героя по кругу."""
    return {slot_circle(name): pool for name, pool in resources.items() if is_slot(name)}


def slot_pool(resources, circle: int) -> ResourcePool | None:
    return resources.get(slot_id(circle))


def has_slot(resources, circle: int) -> bool:
    pool = slot_pool(resources, circle)
    return pool is not None and pool.current > 0


def free_circles(resources) -> list[int]:
    """Круги, в которых осталась хотя бы одна ячейка, по возрастанию."""
    return sorted(circle for circle, pool in slot_pools(resources).items() if pool.current > 0)


def spend_slot(resources, circle: int) -> None:
    resources[slot_id(circle)].current -= 1


def restore_slot(resources, circle: int) -> None:
    resources.setdefault(slot_id(circle), ResourcePool(current=0, max=0)).current += 1
