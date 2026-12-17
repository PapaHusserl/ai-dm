from ai_dm.combat.actions.control import DOMINATED, effects_of, next_step
from ai_dm.core.events import DomainEvent

# Приказы героя (решения 11 и 17 К9): подчинённым (Подчинение, К9.6а) и призванным со статблоком
# (conjured.py, К9.6б) -- пункт меню героя; в свой ход слуга бьёт цель приказа или идёт к ней,
# без приказа -- тактика движка за героев.

# призванный со статблоком; приказ ему -- как подчинённому
CONJURED = "conjured"
OBJECTS = "animate_objects"
SERVANT_KINDS = (DOMINATED, CONJURED)


def servants(engine, ref) -> list[tuple]:
    # кому герой отдаёт приказ: подчинённые и призванные (К9.6б) в строю
    return [
        (one, effect) for kind in SERVANT_KINDS for one, effect in effects_of(engine, kind, ref)
        if engine.part(one).status == "active"
    ]


def order_cost(engine, effect) -> str:
    # приказ оживлённым предметам -- бонусным действием (SRD), остальным -- даром
    return "bonus" if effect.kind == CONJURED and effect.id == OBJECTS else "free"


def order_options(engine, ref) -> list:
    # предметам -- одна строка на врага: бонусное действие командует всеми (SRD)
    from ai_dm.combat.available import ActionOption

    result = []
    listed_objects = False
    for one, effect in servants(engine, ref):
        cost = order_cost(engine, effect)
        if cost == "bonus" and (listed_objects or not engine.part(ref).turn.bonus):
            continue
        listed_objects = listed_objects or cost == "bonus"
        who = "оживлённым предметам" if cost == "bonus" else engine.name(one)
        side = engine.part(one).side
        result += [
            ActionOption(
                id=f"order:{one}:{q.ref}", kind="order",
                label=f"Приказ {who}: атаковать → {engine.name(q.ref)}",
                params={"servant": one, "target": q.ref}, cost=cost,
            )
            for q in engine.state.participants
            if q.side != side and engine.is_capable(q.ref) and q.ref != effect.params.get("order")
        ]
    return result


def perform_order(engine, ref, option) -> list[DomainEvent]:
    # приказ предмету -- всем предметам героя разом
    servant = option.params["servant"]
    mine = servants(engine, ref)
    group = [e for one, e in mine if one == servant]
    whole = group and order_cost(engine, group[0]) == "bonus"
    for one, effect in mine:
        if one == servant or (whole and order_cost(engine, effect) == "bonus"):
            effect.params["order"] = option.params["target"]
    if whole:
        engine.part(ref).turn.bonus = False
    who = "оживлённым предметам" if whole else engine.name(servant)
    engine.log(f"{engine.name(ref)} приказывает {who}: "
               f"атаковать {engine.name(option.params['target'])}")
    return []


def ordered(engine, ref) -> str | None:
    # цель приказа подчинённого, пока она в строю
    for effect in engine.creature(ref).active_effects:
        target = effect.params.get("order") if effect.kind in SERVANT_KINDS else None
        if target is not None and engine.is_capable(target):
            return target
    return None


def pick_order(engine, options, ref) -> str | None:
    # тактика подчинённого: атака по цели приказа, иначе шаг к ней
    target = ordered(engine, ref)
    if target is None:
        return None
    # мультиатака (с дыханием) бьёт цель приказа первой -- полнее одиночной атаки
    near = engine.part(target).zone_id == engine.part(ref).zone_id
    if near and "multiattack" in [o.id for o in options]:
        return "multiattack"
    for option in options:
        if option.kind in ("attack", "multiattack") and option.params.get("target") == target:
            return option.id
    step = next_step(engine, ref, engine.part(target).zone_id)
    if step is not None and f"move:{step}" in [o.id for o in options]:
        return f"move:{step}"
    return None
