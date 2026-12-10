from ai_dm.combat.actions import rogue
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import table_value
from ai_dm.state.creature import ActiveEffect, Expiry, ResourcePool

# Чародей в бою (К5, П3): Врождённое чародейство (Ч3), Источник магии (Ч4).
INNATE = "innate_sorcery"
POINTS = "sorcery_points"
# Врождённое чародейство -- 1 минута
INNATE_ROUNDS = 10
# круги ячеек, которые создаёт Источник магии
CREATED_CIRCLES = (1, 2, 3, 4, 5)


def points(engine, ref) -> int:
    found = engine.creature(ref).resources.get(POINTS)
    return 0 if found is None else found.current


def innate_active(creature) -> bool:
    return any(e.id == INNATE for e in creature.active_effects)


def can_innate(engine, ref) -> bool:
    if not rogue.has(engine, ref, INNATE) or innate_active(engine.creature(ref)):
        return False
    found = engine.creature(ref).resources.get(INNATE)
    return found is not None and found.current > 0


def innate(engine, ref, option) -> list[DomainEvent]:
    # бонусным действием на минуту: Сл заклинаний +1, атаки заклинаниями с преимуществом
    creature = engine.creature(ref)
    engine.part(ref).turn.bonus = False
    creature.resources[INNATE].current -= 1
    creature.active_effects.append(
        ActiveEffect(
            id=INNATE, source=ref, kind="flag",
            expires=Expiry(kind="rounds", value=INNATE_ROUNDS),
        )
    )
    engine.log(
        f"{engine.name(ref)}: Врождённое чародейство (Сл +1, атаки заклинаниями с преимуществом)"
    )
    return []


def to_points_circles(engine, ref) -> list[int]:
    # ячейки, которые можно превратить в очки, не превысив максимум
    found = engine.creature(ref).resources.get(POINTS)
    if not rogue.has(engine, ref, "font_of_magic") or found is None:
        return []
    return sorted(
        int(name.split(":")[1]) for name, slot in engine.creature(ref).resources.items()
        if name.startswith("spell_slot:") and slot.current > 0
        and found.current + int(name.split(":")[1]) <= found.max
    )


def to_slot_circles(engine, ref) -> list[int]:
    # круги, ячейку которых можно создать: по уровню чародея и хватает очков
    if not rogue.has(engine, ref, "font_of_magic"):
        return []
    level = engine.heroes[ref].sheet.class_level("sorcerer")
    left = points(engine, ref)
    return [
        circle for circle in CREATED_CIRCLES
        if table_value(engine.registry, "sorcery_slot_level", circle) <= level
        and table_value(engine.registry, "sorcery_slots", circle) <= left
    ]


def font(engine, ref, option) -> list[DomainEvent]:
    # ячейка -> очки (без действия); очки -> ячейка (бонусным, сверх максимума до долгого отдыха)
    circle = option.params["circle"]
    resources = engine.creature(ref).resources
    name = f"spell_slot:{circle}"
    if option.params["mode"] == "to_points":
        resources[name].current -= 1
        resources[POINTS].current += circle
        engine.log(f"{engine.name(ref)}: Источник магии — ячейка {circle} круга → {circle} очк.")
        return []
    engine.part(ref).turn.bonus = False
    cost = table_value(engine.registry, "sorcery_slots", circle)
    resources[POINTS].current -= cost
    resources.setdefault(name, ResourcePool(current=0, max=0)).current += 1
    engine.log(f"{engine.name(ref)}: Источник магии — {cost} очк. → ячейка {circle} круга")
    return []


def after_combat(engine) -> None:
    # Врождённое чародейство и метамагия хода не переживают бой
    for hero in engine.heroes.values():
        effects = hero.creature.active_effects
        effects[:] = [e for e in effects if e.id not in (INNATE, "metamagic")]
