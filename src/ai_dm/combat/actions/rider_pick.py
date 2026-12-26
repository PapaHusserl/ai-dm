from ai_dm.combat.actions.attack import attacks_of
from ai_dm.combat.monster_traits import rider_blocked
from ai_dm.state.creature import AppliedCondition

# тактика: одиночное действие с эффектом при попадании вместо мультиатаки (К10.8, BACKLOG 58) --
# Коготь упыря, пока цель не парализована, иначе два Укуса (SRD 5.2)


def rider_actions(engine, ref) -> dict:
    # id атаки -> действие статблока с on_hit, не входящее в мультиатаку
    monster = engine.monster(ref)
    in_multi = {m.action for m in monster.multiattack}
    return {
        info.id: info.action for info in attacks_of(engine, ref)
        if info.action is not None and info.action.on_hit is not None
        and info.action.name not in in_multi
    }


def fits(engine, pair, rider) -> bool:
    # pair = (бьющий, цель); эффект ляжет: состояния ещё нет, цель не из exempt и без иммунитета
    ref, target_ref = pair
    held = {c.id for c in engine.creature(target_ref).conditions}
    if rider.condition in held or rider_blocked(engine, target_ref, rider):
        return False
    probe = AppliedCondition(id=rider.condition, source=ref)
    return engine.impose_blocker(target_ref, probe) is None


def pick(engine, options, ref) -> str | None:
    # локальный импорт: цикл импортов с controllers
    from ai_dm.combat.controllers import EngineTactics

    if engine.is_hero(ref):
        return None
    actions = rider_actions(engine, ref)
    if not actions:
        return None
    tactics = EngineTactics(engine)
    zone = engine.part(ref).zone_id
    targets = {t for t in tactics.enemies(ref, "active") if engine.part(t).zone_id == zone}
    chosen = {}
    for option in options:
        params = option.params
        if option.kind != "attack" or params.get("mode") != "melee":
            continue
        action = actions.get(params.get("weapon"))
        target = params.get("target")
        if action is None or target not in targets or target in chosen:
            continue
        if fits(engine, (ref, target), action.on_hit):
            chosen[target] = option.id
    if not chosen:
        return None
    return chosen[tactics.weakest(list(chosen))]
