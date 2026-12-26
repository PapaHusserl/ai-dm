from ai_dm.combat import downed, sanctuary
from ai_dm.combat.actions.attack import action_id, attack_event, reveal, stat_block
from ai_dm.combat.actions.cast_support import TARGETABLE
from ai_dm.combat.barriers import sealed
from ai_dm.core.dice import roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules import evasion
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

# действия спасброском статблока с перезарядкой (К10.7): дыхания, паутина


def area_actions(engine, ref) -> list:
    block = stat_block(engine, ref)
    return [] if block is None else [a for a in block.actions if a.area is not None]


def ready(engine, ref) -> list:
    # заряженные действия: не в spent
    spent = engine.part(ref).spent
    return [a for a in area_actions(engine, ref) if action_id(a.name) not in spent]


def start_turn(engine, ref) -> None:
    # к6 на каждое разряженное действие; выпало >= recharge -- снова заряжено
    p = engine.part(ref)
    for action in area_actions(engine, ref):
        key = action_id(action.name)
        if key not in p.spent or action.recharge is None:
            continue
        rolled = roll_dice("1d6", engine.rng).total
        if rolled >= action.recharge:
            p.spent.remove(key)
            engine.log(f"{engine.name(ref)}: {action.name} — к6 = {rolled}, заряжено")


def cone_targets(engine, ref, zone_id) -> list[str]:
    # все в зоне конуса, кроме себя (союзников тоже задевает)
    return [
        q.ref for q in engine.state.participants
        if q.ref != ref and q.zone_id == zone_id and q.status in TARGETABLE
        and not sealed(engine, q.ref)
    ]


def action_of(engine, ref, key):
    return [a for a in area_actions(engine, ref) if action_id(a.name) == key][0]


def perform(engine, ref, option) -> list[DomainEvent]:
    # один бросок урона на всех; у каждого свой спасбросок, успех -- половина и без состояния
    reveal(engine, ref)
    sanctuary.drop(engine, ref)
    p = engine.part(ref)
    p.turn.action = False
    key = option.params["action"]
    action = action_of(engine, ref, key)
    if action.recharge is not None:
        p.spent.append(key)
    shape = action.area
    if "zone" in option.params:
        victims = cone_targets(engine, ref, option.params["zone"])
    else:
        victims = [option.params["target"]]
    total = roll_dice(shape.dice, engine.rng).total if shape.dice else 0
    note = f": {shape.dice} = {total}" if shape.dice else ""
    engine.log(f"{engine.name(ref)}: {action.name}{note}")
    events = []
    for victim in victims:
        saved = engine.save(victim, shape.save, shape.dc).outcome == "success"
        dealt_final = 0
        if shape.dice:
            amount = evasion.in_combat(engine, victim, shape.save, total, saved)
            dealt = engine.damage(victim, amount, shape.damage_type)
            engine.log_notes(dealt)
            engine.log(f"  {engine.name(victim)}: {engine.hp_text(victim)}")
            dealt_final = dealt.final
            events += downed.after_damage(engine, victim, dealt, ref)
        if not saved and shape.condition is not None:
            hold(engine, ref, victim, action)
        events.append(attack_event(ref, victim, key, "area", "auto", dealt_final))
    return events


def hold(engine, ref, victim, action) -> None:
    # состояние при провале; паутина -- ещё эффект web для освобождения
    shape = action.area
    if engine.creature(victim).hp_current <= 0:
        return
    expires = None
    if shape.duration == "source_turn":
        expires = Expiry(kind="end_of_turn", owner=ref, value=1)
    condition = AppliedCondition(id=shape.condition, source=ref, expires=expires)
    if not engine.impose(victim, condition):
        return
    word = engine.registry.get("condition", shape.condition).name
    engine.log(f"  {engine.name(victim)}: {word.lower()}")
    if shape.web:
        engine.creature(victim).active_effects.append(ActiveEffect(
            id=action_id(action.name), source=ref, kind="web",
            params={"dc": shape.dc, "condition": shape.condition, "name": action.name},
        ))


def web_effect(engine, ref, key):
    found = [
        e for e in engine.creature(ref).active_effects if e.kind == "web" and e.id == key
    ]
    return found[0] if found else None


def free(engine, ref, effect) -> None:
    # паутина порвана: эффект и состояние от этого источника сняты
    creature = engine.creature(ref)
    creature.active_effects.remove(effect)
    creature.conditions[:] = [
        c for c in creature.conditions
        if not (c.id == effect.params["condition"] and c.source == effect.source)
    ]
