from ai_dm.combat.actions import rogue
from ai_dm.core.events import DomainEvent
from ai_dm.rules import rage
from ai_dm.rules.creatures import end_concentration
from ai_dm.state.creature import ActiveEffect, Expiry

# Варвар в бою (К4, П2): Ярость (решение 2), Безрассудная атака, Неистовство, Быстрое движение.
# Флаги -- ActiveEffect(kind="flag"): ярость без срока (params["kept"] -- продлена в этом ходу),
# Безрассудная атака -- до начала следующего хода, Неистовство -- раз в ход.
FRENZY_USED = "frenzy_used"
BPS = ["bludgeoning", "piercing", "slashing"]


def raging(engine, ref) -> bool:
    return engine.is_hero(ref) and rage.raging(engine.heroes[ref], engine.registry)


def rage_flag(engine, ref):
    found = [e for e in engine.creature(ref).active_effects if e.id == rage.RAGE]
    return found[0] if found else None


def own_turn(engine, ref) -> bool:
    # идёт ход ref (до начала боя -- считаем, что да)
    order = engine.state.initiative_order
    return not order or order[engine.state.turn_index % len(order)] == ref


def can_rage(engine, ref) -> bool:
    if not rogue.has(engine, ref, rage.RAGE) or rage_flag(engine, ref) is not None:
        return False
    pool = engine.creature(ref).resources.get(rage.RAGE)
    if pool is None or pool.current <= 0:
        return False
    return not rage.heavy_armor(engine.heroes[ref], engine.registry)


def start_rage(engine, ref, option) -> list[DomainEvent]:
    # бонусным действием: заряд пула, концентрация обрывается
    creature = engine.creature(ref)
    engine.part(ref).turn.bonus = False
    creature.resources[rage.RAGE].current -= 1
    if creature.concentration is not None:
        end_concentration(creature)
        engine.drop_concentration_effects(ref)
    creature.active_effects.append(
        ActiveEffect(id=rage.RAGE, source=ref, kind="flag", params={"kept": True})
    )
    bonus = rage.damage_bonus(engine.heroes[ref])
    name = engine.name(ref)
    engine.log(f"{name}: Ярость (+{bonus} к урону Силой, сопротивление дроб./кол./руб.)")
    shed_mindless(engine, ref)
    return []


def extend_rage(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.bonus = False
    rage_flag(engine, ref).params["kept"] = True
    engine.log(f"{engine.name(ref)}: Ярость продлена")
    return []


def can_extend(engine, ref) -> bool:
    flag = rage_flag(engine, ref)
    return flag is not None and raging(engine, ref) and not flag.params.get("kept")


def keep(engine, ref) -> None:
    # бросок атаки в свой ход продлевает ярость
    flag = rage_flag(engine, ref)
    if flag is not None and own_turn(engine, ref):
        flag.params["kept"] = True


def end_rage(engine, ref, reason) -> None:
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != rage.RAGE]
    engine.log(f"{engine.name(ref)}: Ярость кончается ({reason})")


def check(engine, ref) -> None:
    # недееспособность и тяжёлый доспех обрывают ярость сразу (начало и конец хода)
    if rage_flag(engine, ref) is None or raging(engine, ref):
        return
    end_rage(engine, ref, "недееспособен" if rage.incapacitated(engine.creature(ref)) else "доспех")


def end_turn(engine, ref) -> None:
    # конец хода варвара: не продлил -- ярость кончается
    check(engine, ref)
    flag = rage_flag(engine, ref)
    if flag is None:
        return
    if flag.params.get("kept"):
        flag.params["kept"] = False
        return
    end_rage(engine, ref, "не атаковал")


def after_combat(engine) -> None:
    # ярость и флаги варвара не переживают бой
    gone = (rage.RAGE, rage.RECKLESS, FRENZY_USED)
    for hero in engine.heroes.values():
        effects = hero.creature.active_effects
        effects[:] = [e for e in effects if e.id not in gone]


def resistances(engine, ref) -> list[str]:
    return list(BPS) if raging(engine, ref) else []


def can_reckless(engine, ref) -> bool:
    # в начале хода -- до первой атаки (действие ещё не потрачено)
    if not rogue.has(engine, ref, rage.RECKLESS):
        return False
    if rage.has_flag(engine.heroes[ref], rage.RECKLESS):
        return False
    turn = engine.part(ref).turn
    return turn.action and turn.attacks_left == 0


def reckless(engine, ref, option) -> list[DomainEvent]:
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=rage.RECKLESS, source=ref, kind="flag",
            expires=Expiry(kind="start_of_turn", value=0, owner=ref),
        )
    )
    engine.log(f"{engine.name(ref)}: Безрассудная атака (атаки по нему тоже с преимуществом)")
    return []


def frenzy_dice(engine, ref, info) -> str | None:
    # Неистовство: в ярости с Безрассудной атакой, первое попадание атакой Силой в свой ход
    if not info.strength or not rogue.has(engine, ref, "frenzy") or not raging(engine, ref):
        return None
    if not rage.has_flag(engine.heroes[ref], rage.RECKLESS) or not own_turn(engine, ref):
        return None
    if rage.has_flag(engine.heroes[ref], FRENZY_USED):
        return None
    rogue.turn_flag(engine, ref, FRENZY_USED)
    return f"{rage.damage_bonus(engine.heroes[ref])}d6"


def swift(engine, ref) -> bool:
    # Быстрое движение (решение 1): выход из зоны врага не провоцирует, не в тяжёлом доспехе
    if not rogue.has(engine, ref, "fast_movement"):
        return False
    return not rage.heavy_armor(engine.heroes[ref], engine.registry)


def slips(engine, ref, from_zone_id) -> bool:
    # уход из зоны без провокации по Быстрому движению; строка лога -- если там был враг
    if not swift(engine, ref):
        return False
    side = engine.part(ref).side
    if any(
        p.side != side and p.zone_id == from_zone_id and engine.is_capable(p.ref)
        for p in engine.state.participants
    ):
        engine.log(f"  {engine.name(ref)}: Быстрое движение — уход без провокации")
    return True


# Варвар 6-10 (К8.3): Безумная ярость, Инстинктивный бросок, Ответный удар.
MINDLESS = ("charmed", "frightened")


def mindless(engine, ref) -> bool:
    # Безумная ярость (Берсерк 6): в ярости иммунитет к очарованию и испугу
    return raging(engine, ref) and rogue.has(engine, ref, "mindless_rage")


def shed_mindless(engine, ref) -> None:
    # вход в ярость снимает очарование и испуг
    if not mindless(engine, ref):
        return
    creature = engine.creature(ref)
    gone = [c for c in creature.conditions if c.id in MINDLESS]
    if not gone:
        return
    creature.conditions = [c for c in creature.conditions if c.id not in MINDLESS]
    engine.log(f"  {engine.name(ref)}: Безумная ярость снимает очарование и испуг")


def can_pounce(engine, ref) -> bool:
    return can_rage(engine, ref) and rogue.has(engine, ref, "instinctive_pounce")


def pounce(engine, ref, option) -> list[DomainEvent]:
    # Инстинктивный бросок: ярость и переход в соседнюю зону без траты движения;
    # уход из зоны врага -- по общим правилам провокации
    from ai_dm.combat import opportunity

    events = start_rage(engine, ref, option)
    p = engine.part(ref)
    events += opportunity.provoke(engine, ref, p.zone_id)
    if not engine.is_capable(ref):
        return events
    zone_id = option.params["zone"]
    engine.record_move(ref, p.zone_id, zone_id)
    p.zone_id = zone_id
    zone = [z for z in engine.state.zones if z.id == zone_id][0]
    engine.log(f"  {engine.name(ref)}: Инстинктивный бросок — {zone.name}")
    return events


def can_retaliate(engine, attacker_ref, ref) -> bool:
    # Ответный удар (Берсерк 10): реакция есть, дееспособен, атакующий в той же зоне
    if not rogue.has(engine, ref, "retaliation") or not engine.part(ref).turn.reaction:
        return False
    if not engine.is_capable(ref) or rage.incapacitated(engine.creature(ref)):
        return False
    if engine.creature(attacker_ref).hp_current <= 0:
        return False
    return engine.part(attacker_ref).zone_id == engine.part(ref).zone_id


def retaliate(engine, attacker_ref, ref) -> list[DomainEvent]:
    # реакцией одна атака ближнего боя: оружие в руке или безоружный удар
    from ai_dm.combat.actions import attack

    if not can_retaliate(engine, attacker_ref, ref):
        return []
    hero = engine.heroes[ref]
    melee = [i for i in attack.attacks_of(engine, ref) if i.kind == "melee"]
    wanted = hero.equipped.main_hand or "unarmed"
    chosen = [i for i in melee if i.weapon_id == wanted or i.id == wanted] or melee
    if not chosen:
        return []
    engine.part(ref).turn.reaction = False
    engine.log(f"  {engine.name(ref)}: Ответный удар")
    return attack.attack(engine, ref, attacker_ref, chosen[0])
