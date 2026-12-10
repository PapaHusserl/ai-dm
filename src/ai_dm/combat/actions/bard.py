from ai_dm.combat.actions import rogue
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.dice import roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import bardic_die
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.rules.roll_pipeline import BARDIC
from ai_dm.state.creature import ActiveEffect, Expiry

# Бард в бою (К5, П3): Вдохновение барда союзнику (Б3, решение 2), Острое слово (Б5, автоматически,
# как Невероятное уклонение), Источник вдохновения -- ячейка в заряд (Б6).
# дальность Вдохновения и Острого слова
RANGE_FT = 60
# кость Вдохновения держится час
INSPIRATION_S = 3600


def pool(engine, ref):
    return engine.creature(ref).resources.get(BARDIC)


def charges(engine, ref) -> int:
    found = pool(engine, ref)
    return 0 if found is None else found.current


def near(engine, ref, other) -> bool:
    zones = engine.state.zones
    steps = distance(zones, engine.part(ref).zone_id, engine.part(other).zone_id)
    return range_band_ft(steps) <= RANGE_FT


def inspired(engine, ref) -> bool:
    return any(e.id == BARDIC for e in engine.creature(ref).active_effects)


def allies(engine, ref) -> list[str]:
    # другие боеспособные участники своей стороны в 60 фт без кости вдохновения
    side = engine.part(ref).side
    others = [p.ref for p in engine.state.participants if p.ref != ref and p.side == side]
    return [
        one for one in others
        if engine.is_capable(one) and near(engine, ref, one) and not inspired(engine, one)
    ]


def inspire_targets(engine, ref) -> list[str]:
    if not rogue.has(engine, ref, BARDIC) or charges(engine, ref) <= 0:
        return []
    return allies(engine, ref)


def inspire(engine, ref, option) -> list[DomainEvent]:
    # бонусным действием: заряд, кость на союзнике на час
    target = option.params["target"]
    engine.part(ref).turn.bonus = False
    pool(engine, ref).current -= 1
    die = bardic_die(engine.heroes[ref], engine.registry)
    engine.creature(target).active_effects.append(
        ActiveEffect(
            id=BARDIC, source=ref, kind="flag", params={"die": die},
            expires=Expiry(kind="seconds", value=engine.world.clock.now_s + INSPIRATION_S),
        )
    )
    engine.log(f"{engine.name(ref)}: Вдохновение барда → {engine.name(target)} (к{die})")
    return []


def slot_circles(engine, ref) -> list[int]:
    # Источник вдохновения: ячейки, которыми можно вернуть заряд (пул не полон)
    found = pool(engine, ref)
    if not rogue.has(engine, ref, "font_of_inspiration") or found is None:
        return []
    if found.current >= found.max:
        return []
    resources = engine.creature(ref).resources
    return sorted(
        int(name.split(":")[1]) for name, slot in resources.items()
        if name.startswith("spell_slot:") and slot.current > 0
    )


def font(engine, ref, option) -> list[DomainEvent]:
    # без действия: ячейка круга -> один заряд вдохновения
    circle = option.params["circle"]
    engine.creature(ref).resources[f"spell_slot:{circle}"].current -= 1
    pool(engine, ref).current += 1
    engine.log(f"{engine.name(ref)}: Источник вдохновения — ячейка {circle} круга → заряд")
    return []


def can_cut(engine, ref, enemy) -> bool:
    # Острое слово: бард с умением и зарядом, реакция цела, дееспособен, видит врага в 60 фт
    if not rogue.has(engine, ref, "cutting_words") or charges(engine, ref) <= 0:
        return False
    if not engine.part(ref).turn.reaction or not engine.is_capable(ref):
        return False
    conditions = {c.id for c in with_implied(engine.creature(ref))}
    if conditions & {"incapacitated", "blinded"}:
        return False
    return near(engine, ref, enemy)


def cutter(engine, enemy) -> str | None:
    # бард-противник атакующего, который может ответить Острым словом
    side = engine.part(enemy).side
    for ref in engine.heroes:
        if engine.part(ref).side != side and can_cut(engine, ref, enemy):
            return ref
    return None


def cut(engine, ref) -> int:
    # реакция и заряд: бросок кости вдохновения
    engine.part(ref).turn.reaction = False
    pool(engine, ref).current -= 1
    die = bardic_die(engine.heroes[ref], engine.registry)
    return roll_dice(f"1d{die}", engine.rng).total


def cut_attack(engine, enemy, result, ac) -> None:
    # успешная атака врага (не крит), которую кость может превратить в промах
    if result.outcome != "hit" or result.natural == 20 or ac is None:
        return
    ref = cutter(engine, enemy)
    if ref is None:
        return
    if result.total - bardic_die(engine.heroes[ref], engine.registry) >= ac:
        return
    minus = cut(engine, ref)
    result.total -= minus
    if result.total < ac:
        result.outcome = "miss"
    word = "промах" if result.outcome == "miss" else "всё равно попадание"
    engine.log(f"  {engine.name(ref)}: Острое слово −{minus} → {result.total}, {word}")


def cut_damage(engine, enemy, target_ref, total) -> int:
    # урон врага, который свалил бы союзника барда: кость вычитается из урона
    target = engine.creature(target_ref)
    if total <= 0 or total < target.hp_current + target.hp_temp:
        return total
    ref = cutter(engine, enemy)
    if ref is None or engine.part(target_ref).side != engine.part(ref).side:
        return total
    left = max(0, total - cut(engine, ref))
    engine.log(f"  {engine.name(ref)}: Острое слово — урон {total} → {left}")
    return left
