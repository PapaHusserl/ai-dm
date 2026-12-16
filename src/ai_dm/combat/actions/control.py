from ai_dm.combat.actions.cast_conditions import condition_targets, release_held
from ai_dm.combat.actions.cast_support import fits_type, hold_concentration
from ai_dm.combat.zones import distance
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

# Контроль 4-5 круга (К9.6а): Принуждение, Смятение, Подчинение зверя и личности (Телекинез --
# telekinesis.py).
# Повтор спасброска в конце хода -- общий held (cast_conditions.repeat_saves): его успех снимает
# состояния и все эффекты заклинания с цели.

COMPELLED = "compelled"
CONFUSED = "confused"
DOMINATED = "dominated"


def concentration(ref) -> Expiry:
    return Expiry(kind="concentration", owner=ref)


def mark(engine, ref, spell, target, kind) -> ActiveEffect:
    effect = ActiveEffect(id=spell.id, source=ref, kind=kind, expires=concentration(ref))
    engine.creature(target).active_effects.append(effect)
    return effect


def held(engine, ref, spell, target, dc) -> ActiveEffect:
    # повтор спасброска в конце хода цели; condition -- снимаемые состояния (через запятую)
    effect = mark(engine, ref, spell, target, "held")
    ability = effect_of(spell, "save_effect").ability
    effect.params.update(ability=ability, dc=dc, condition="")
    return effect


def charm(engine, ref, spell, target) -> None:
    engine.impose(
        target, AppliedCondition(id="charmed", source=spell.id, expires=concentration(ref))
    )


def effects_of(engine, kind, source=None) -> list[tuple]:
    # (ref, эффект) вида kind; source -- только этого заклинателя
    return [
        (ref, e) for ref, creature in engine.all_creatures() for e in creature.active_effects
        if e.kind == kind and (source is None or e.source == source)
    ]


def failed(engine, ref, spell, targets, circle) -> tuple[int, list[str]]:
    # СЛ и цели, проваливавшие спасбросок
    hold_concentration(engine, ref, spell, circle)
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    ability = effect_of(spell, "save_effect").ability
    engine.log(f"{engine.name(ref)}: {spell.name}")
    lost = [one for one in targets if engine.save(one, ability, dc).outcome != "success"]
    return dc, lost


# Принуждение (решение 13): очарованные в свой ход идут к зоне, указанной бонусным действием


def compel_targets(engine, ref, spell) -> list[str]:
    # все враги в дальности одной строкой меню («каждое существо по вашему выбору»)
    from ai_dm.combat.actions.cast import enemy_refs

    refs = [t for t in enemy_refs(engine, ref, spell) if engine.part(t).status == "active"]
    return [",".join(refs)] if refs else []


def cast_compel(engine, ref, spell, target, circle) -> list[DomainEvent]:
    dc, lost = failed(engine, ref, spell, target.split(","), circle)
    for one in lost:
        charm(engine, ref, spell, one)
        held(engine, ref, spell, one, dc).params["condition"] = "charmed"
        mark(engine, ref, spell, one, COMPELLED)
        engine.log(f"  {engine.name(one)}: очарован")
    return []


def compel_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    if not engine.part(ref).turn.bonus or not effects_of(engine, COMPELLED, ref):
        return []
    return [
        ActionOption(
            id=f"compel:{z.id}", kind="compel", label=f"Принуждение: гнать в → {z.name}",
            params={"zone": z.id}, cost="bonus",
        )
        for z in engine.state.zones
    ]


def perform_compel(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.bonus = False
    for _, effect in effects_of(engine, COMPELLED, ref):
        effect.params["zone"] = option.params["zone"]
    engine.log(f"{engine.name(ref)}: Принуждение — гонит к зоне {zone_name(engine, option)}")
    return []


def zone_name(engine, option) -> str:
    return [z.name for z in engine.state.zones if z.id == option.params["zone"]][0]


def next_step(engine, ref, goal) -> str | None:
    # соседняя зона, на шаг ближе к цели (не закрытая); None -- уже там или некуда
    from ai_dm.combat.barriers import barred as walled_off
    from ai_dm.combat.zone_effects import barred

    zones = engine.state.zones
    here = engine.part(ref).zone_id
    own = [z for z in zones if z.id == here][0]
    near = [
        z for z in own.adjacent
        if distance(zones, z, goal) < distance(zones, here, goal) and not barred(engine, ref, z)
        and not walled_off(engine, ref, z)
    ]
    return near[0] if near else None


def walk(engine, ref, zone_id) -> None:
    p = engine.part(ref)
    engine.record_move(ref, p.zone_id, zone_id)
    p.zone_id = zone_id
    name = [z.name for z in engine.state.zones if z.id == zone_id][0]
    engine.log(f"  {engine.name(ref)} бредёт: {name}")


def compel_turn(engine, ref) -> None:
    # начало хода очарованного: всё перемещение -- к указанной зоне
    for effect in [e for e in engine.creature(ref).active_effects if e.kind == COMPELLED]:
        goal = effect.params.get("zone")
        if goal is None:
            continue
        p = engine.part(ref)
        while p.turn.move > 0:
            step = next_step(engine, ref, goal)
            if step is None:
                break
            walk(engine, ref, step)
            p.turn.move -= 1
        p.turn.move = 0


# Смятение: к10 в начале хода; без бонусных действий и реакций


def cast_confuse(engine, ref, spell, zone_id, circle) -> list[DomainEvent]:
    targets = condition_targets(engine, ref, spell, zone_id)
    dc, lost = failed(engine, ref, spell, targets, circle)
    for one in lost:
        held(engine, ref, spell, one, dc)
        mark(engine, ref, spell, one, CONFUSED)
        engine.log(f"  {engine.name(one)}: в смятении")
    return []


def confused(engine, ref) -> bool:
    return any(e.kind == CONFUSED for e in engine.creature(ref).active_effects)


def confuse_turn(engine, ref) -> list[DomainEvent]:
    if not confused(engine, ref) or engine.part(ref).status != "active":
        return []
    p = engine.part(ref)
    p.turn.bonus = False
    p.turn.reaction = False
    roll = engine.rng.randint(1, 10)
    engine.log(f"  {engine.name(ref)}: Смятение, к10 = {roll}")
    if roll >= 9:
        return []
    events = []
    if roll == 1:
        own = [z for z in engine.state.zones if z.id == p.zone_id][0]
        if own.adjacent:
            ways = sorted(own.adjacent)
            walk(engine, ref, ways[engine.rng.randbelow(len(ways))])
    elif roll >= 7:
        events = random_melee(engine, ref)
    p.turn.action = False
    p.turn.attacks_left = 0
    p.turn.move = 0
    return events


def random_melee(engine, ref) -> list[DomainEvent]:
    # одна рукопашная атака по случайной цели в зоне; некого -- ничего
    melee = [
        o for o in engine.available_actions(ref)
        if o.kind == "attack" and o.params.get("mode", "melee") == "melee"
    ]
    if not melee:
        engine.log(f"  {engine.name(ref)}: бить некого")
        return []
    return engine.perform(ref, melee[engine.rng.randbelow(len(melee))].id)


# Подчинение (решение 11): сражается за героев, приказ -- пунктом меню героя без траты действия


def dominate_targets(engine, ref, spell) -> list[str]:
    from ai_dm.combat.actions.cast import enemy_refs

    return [
        t for t in enemy_refs(engine, ref, spell)
        if engine.part(t).status == "active" and fits_type(engine, t, spell)
    ]


def cast_dominate(engine, ref, spell, target, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    engine.log(f"{engine.name(ref)}: {spell.name}")
    # в бою с целью идёт сражение -- преимущество
    if engine.save(target, "wis", dc, base_adv="advantage").outcome == "success":
        return []
    charm(engine, ref, spell, target)
    p = engine.part(target)
    mark(engine, ref, spell, target, DOMINATED).params.update(dc=dc, side=p.side)
    p.side = engine.part(ref).side
    engine.log(f"  {engine.name(target)} подчинён и сражается за {engine.name(ref)}")
    return []


def free(engine, ref, effect) -> None:
    # подчинение кончилось: сторона прежняя, состояния и эффекты заклинания сняты
    engine.part(ref).side = effect.params["side"]
    release_held(engine, ref, effect)
    engine.log(f"  {engine.name(ref)} освобождается от подчинения")


def release(engine, owner_ref) -> None:
    # концентрация заклинателя кончилась
    for ref, effect in effects_of(engine, DOMINATED, owner_ref):
        free(engine, ref, effect)


def on_damage(engine, ref) -> None:
    # урон -- повтор спасброска Мдр
    for _, effect in [x for x in effects_of(engine, DOMINATED) if x[0] == ref]:
        if engine.save(ref, "wis", effect.params["dc"]).outcome == "success":
            free(engine, ref, effect)


def order_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    result = []
    for one, effect in effects_of(engine, DOMINATED, ref):
        side = engine.part(one).side
        result += [
            ActionOption(
                id=f"order:{one}:{q.ref}", kind="order",
                label=f"Приказ {engine.name(one)}: атаковать → {engine.name(q.ref)}",
                params={"servant": one, "target": q.ref}, cost="free",
            )
            for q in engine.state.participants
            if q.side != side and engine.is_capable(q.ref) and q.ref != effect.params.get("order")
        ]
    return result


def perform_order(engine, ref, option) -> list[DomainEvent]:
    servant = option.params["servant"]
    for one, effect in effects_of(engine, DOMINATED, ref):
        if one == servant:
            effect.params["order"] = option.params["target"]
    engine.log(f"{engine.name(ref)} приказывает {engine.name(servant)}: "
               f"атаковать {engine.name(option.params['target'])}")
    return []


def ordered(engine, ref) -> str | None:
    # цель приказа подчинённого, пока она в строю
    for effect in engine.creature(ref).active_effects:
        target = effect.params.get("order") if effect.kind == DOMINATED else None
        if target is not None and engine.is_capable(target):
            return target
    return None


def pick_order(engine, options, ref) -> str | None:
    # тактика подчинённого: атака по цели приказа, иначе шаг к ней
    target = ordered(engine, ref)
    if target is None:
        return None
    for option in options:
        if option.kind in ("attack", "multiattack") and option.params.get("target") == target:
            return option.id
    near = engine.part(target).zone_id == engine.part(ref).zone_id
    if near and "multiattack" in [o.id for o in options]:
        return "multiattack"
    step = next_step(engine, ref, engine.part(target).zone_id)
    if step is not None and f"move:{step}" in [o.id for o in options]:
        return f"move:{step}"
    return None


def options(engine, ref) -> list:
    from ai_dm.combat.actions import telekinesis

    result = compel_options(engine, ref) + order_options(engine, ref)
    return result + telekinesis.options(engine, ref)


def start_turn(engine, ref) -> list[DomainEvent]:
    compel_turn(engine, ref)
    return confuse_turn(engine, ref)
