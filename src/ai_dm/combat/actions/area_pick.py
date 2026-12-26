from ai_dm.combat.actions.attack import action_id
from ai_dm.combat.actions.recharge import action_of, cone_targets, ready
from ai_dm.combat.area import affected_zones
from ai_dm.combat.barriers import sealed
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.rules.modifiers.conditions import with_implied

# пункты меню и тактика действий спасброском статблока (К10.7)


def cone_options(engine, ref, action) -> list:
    # конус -- по пункту на свою и соседние зоны
    from ai_dm.combat.available import ActionOption

    zones = engine.state.zones
    own = engine.part(ref).zone_id
    key = action_id(action.name)
    result = []
    for zone in zones:
        try:
            affected_zones(zones, own, "cone", action.area.size_ft, zone.id)
        except ValueError:
            continue
        result.append(ActionOption(
            id=f"area:{key}:{zone.id}", kind="area", label=f"{action.name} → {zone.name}",
            params={"action": key, "zone": zone.id},
        ))
    return result


def one_options(engine, ref, action) -> list:
    # одна цель -- по пункту на боеспособного врага в досягаемости
    from ai_dm.combat.available import ActionOption

    p = engine.part(ref)
    key = action_id(action.name)
    result = []
    for q in engine.state.participants:
        if q.side == p.side or q.status != "active" or sealed(engine, q.ref):
            continue
        steps = distance(engine.state.zones, p.zone_id, q.zone_id)
        if range_band_ft(steps) > action.area.range_ft:
            continue
        result.append(ActionOption(
            id=f"area:{key}:{q.ref}", kind="area", label=f"{action.name} → {engine.name(q.ref)}",
            params={"action": key, "target": q.ref},
        ))
    return result


def area_options(engine, ref) -> list:
    if not engine.part(ref).turn.action or not engine.is_capable(ref) or sealed(engine, ref):
        return []
    result = []
    for action in ready(engine, ref):
        build = cone_options if action.area.target == "cone" else one_options
        result += build(engine, ref, action)
    return result


def score(engine, ref, option) -> float:
    # конус -- враги минус союзники в зоне; одна цель -- ближе лучше, уже скованная -- 0
    if "zone" in option.params:
        side = engine.part(ref).side
        hit = cone_targets(engine, ref, option.params["zone"])
        return sum(
            (1 if engine.part(t).side != side else -1)
            for t in hit if engine.part(t).status == "active"
        )
    target = option.params["target"]
    shape = action_of(engine, ref, option.params["action"]).area
    if shape.condition in {c.id for c in with_implied(engine.creature(target))}:
        return 0
    steps = distance(engine.state.zones, engine.part(ref).zone_id, engine.part(target).zone_id)
    return 1 + 1 / (1 + steps)


def pick(engine, options, ref):
    best, best_score = None, 0
    for option in options:
        if option.kind != "area":
            continue
        value = score(engine, ref, option)
        if value > best_score:
            best, best_score = option.id, value
    return best
