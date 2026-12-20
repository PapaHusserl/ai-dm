from ai_dm.rules.slots import slot_pool

POOL = "arcane_recovery"
MAX_CIRCLE = 5


def recover(hero, registry) -> list[str]:
    # Магическое восстановление на коротком отдыхе: ячейки суммарным кругом до половины уровня
    # волшебника (вверх), не выше 5 круга, старший круг первым; строки лога, пусто -- нечего
    # возвращать или пул потрачен
    pool = hero.creature.resources.get(POOL)
    if pool is None or pool.current <= 0:
        return []
    budget = (hero.sheet.class_level("wizard") + 1) // 2
    return restore_slots(hero, pool, budget, "Магическое восстановление")


def restore_slots(hero, pool, budget, label) -> list[str]:
    # ячейки суммарным кругом до budget, не выше 5 круга, старший первым; пул -1 при возврате
    # (общий код с Естественным восстановлением друида, К9.10)
    restored = []
    for circle in range(MAX_CIRCLE, 0, -1):
        slots = slot_pool(hero.creature.resources, circle)
        if slots is None:
            continue
        while slots.current < slots.max and budget >= circle:
            slots.current += 1
            budget -= circle
            restored.append(circle)
    if not restored:
        return []
    pool.current -= 1
    words = []
    for circle in sorted(set(restored), reverse=True):
        count = restored.count(circle)
        words.append(f"ячейка {circle} круга" if count == 1 else f"ячейки {circle} круга ×{count}")
    return [f"{label}: " + ", ".join(words)]
