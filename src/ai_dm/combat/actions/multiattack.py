from ai_dm.combat import available, sanctuary
from ai_dm.combat.actions import attack
from ai_dm.combat.controllers import EngineTactics
from ai_dm.core.events import DomainEvent


def perform(engine, ref, option) -> list[DomainEvent]:
    # одно действие: шаги multiattack монстра, цель каждой атаки -- по тактике
    engine.part(ref).turn.action = False
    engine.log(f"{engine.name(ref)}: мультиатака")
    tactics = EngineTactics(engine)
    events = []
    for step in attack.stat_block(engine, ref).multiattack:
        weapon = attack.action_id(step.action)
        infos = [i for i in attack.attacks_of(engine, ref) if i.id == weapon]
        if not infos:
            # действие отключено (оружие отобрано): шаг пропускается
            continue
        info = infos[0]
        for _ in range(step.count):
            options = [
                o for o in available.attack_options(engine, ref) if o.params["weapon"] == weapon
            ]
            chosen = ordered_attack(engine, options, ref) or tactics.pick_attack(options, ref)
            if chosen is None:
                break
            target = [o for o in options if o.id == chosen][0].params["target"]
            if sanctuary.blocks(engine, ref, target):
                continue
            events += attack.attack(engine, ref, target, info)
    return events + breathe(engine, ref)


def ordered_attack(engine, options, ref) -> str | None:
    # слуга с приказом (К9.6б) бьёт цель приказа, пока она достижима
    from ai_dm.combat.actions.orders import ordered

    target = ordered(engine, ref)
    hits = [o.id for o in options if target is not None and o.params["target"] == target]
    return hits[0] if hits else None


def breathe(engine, ref) -> list[DomainEvent]:
    # дыхание блока (Драконий дух, К9.6б): конус 30 фт -- враги в зоне дышащего; один бросок,
    # спасбросок каждого, успех -- половина
    from ai_dm.combat import downed
    from ai_dm.combat.barriers import sealed
    from ai_dm.rules import evasion

    block = attack.stat_block(engine, ref)
    if block is None or block.breath is None or not engine.is_capable(ref) or sealed(engine, ref):
        return []
    me = engine.part(ref)
    victims = [
        q.ref for q in engine.state.participants
        if q.side != me.side and q.zone_id == me.zone_id and q.status == "active"
        and not sealed(engine, q.ref)
    ]
    if not victims:
        return []
    shape = block.breath
    engine.log(f"  {engine.name(ref)}: дыхание")
    dice, bonus = attack.split_dice(shape.dice)
    rolled = attack.roll_damage(
        engine, ref, dice, bonus, False, label="Дыхание", damage_type=shape.damage_type
    )
    events = []
    for victim in victims:
        saved = engine.save(victim, shape.save, shape.dc).outcome == "success"
        amount = evasion.in_combat(engine, victim, shape.save, rolled.total, saved)
        dealt = engine.damage(victim, amount, shape.damage_type)
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(victim)}: {engine.hp_text(victim)}")
        events += downed.after_damage(engine, victim, dealt, ref)
    return events
