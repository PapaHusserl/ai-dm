from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.core.events import DomainEvent
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, Expiry

# Преграды 4-5 круга (К9.6а). Упругая сфера -- метка sphere на цели: урон её не берёт, наружу
# она не бьёт. Отталкивающая жизнь оболочка -- метка shell на заклинателе: враги, кроме vs, не
# входят в его зону и не бьют его вблизи. Стена силы и Каменная стена -- метка wall на
# заклинателе: зона закрыта для входа и выхода, атаки и урон сквозь стену не проходят
# (решение 12); у каменной -- КД и хиты, её можно разбить.

SPHERE = "sphere"
SHELL = "shell"
WALL = "wall"


def marks(engine, kind) -> list[tuple]:
    return [
        (ref, e) for ref, creature in engine.all_creatures() for e in creature.active_effects
        if e.kind == kind
    ]


def put(engine, ref, spell, holder, kind) -> ActiveEffect:
    effect = ActiveEffect(
        id=spell.id, source=ref, kind=kind, expires=Expiry(kind="concentration", owner=ref),
    )
    engine.creature(holder).active_effects.append(effect)
    return effect


# Упругая сфера


def sphere_targets(engine, ref, spell) -> list[str]:
    from ai_dm.combat.actions.cast import in_reach

    p = engine.part(ref)
    return [
        q.ref for q in engine.state.participants
        if q.status == "active" and in_reach(engine, p, q, spell) and not sealed(engine, q.ref)
    ]


def cast_sphere(engine, ref, spell, target, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    engine.log(f"{engine.name(ref)}: {spell.name} → {engine.name(target)}")
    # союзник соглашается сам; враг -- спасбросок Лов
    if engine.part(target).side != engine.part(ref).side:
        dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
        ability = effect_of(spell, "save_effect").ability
        if engine.save(target, ability, dc).outcome == "success":
            return []
    put(engine, ref, spell, target, SPHERE)
    engine.log(f"  {engine.name(target)} заключён в сферу")
    return []


def sealed(engine, ref) -> bool:
    return any(e.kind == SPHERE for e in engine.creature(ref).active_effects)


# Оболочка


def cast_barrier(engine, ref, spell, target, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    barrier = effect_of(spell, "barrier")
    if barrier.mode == "shell":
        zone_id = engine.part(ref).zone_id
        put(engine, ref, spell, ref, SHELL).params.update(zone=zone_id, vs=",".join(barrier.vs))
    else:
        zone_id = target
        wall = put(engine, ref, spell, ref, WALL)
        wall.params["zone"] = zone_id
        if barrier.value is not None:
            wall.params.update(hp=barrier.value, ac=barrier.amount)
    name = [z.name for z in engine.state.zones if z.id == zone_id][0]
    engine.log(f"{engine.name(ref)}: {spell.name} — {name}")
    return []


def repelled(engine, ref, owner, effect) -> bool:
    # существо не проходит сквозь оболочку: враг заклинателя, не из vs
    if engine.part(ref).side == engine.part(owner).side:
        return False
    return not engine.tags(ref) & set(effect.params["vs"].split(","))


def walled(engine, zone_id) -> bool:
    return any(e.params["zone"] == zone_id for _, e in marks(engine, WALL))


def split(engine, a_zone, b_zone) -> bool:
    # стена между зонами: ровно одна из них закрыта
    return a_zone != b_zone and (walled(engine, a_zone) or walled(engine, b_zone))


def barred(engine, ref, zone_id) -> bool:
    # переход в зону закрыт: стена в ней или в своей зоне, оболочка чужого заклинателя
    if split(engine, engine.part(ref).zone_id, zone_id):
        return True
    return any(
        e.params["zone"] == zone_id and repelled(engine, ref, owner, e)
        for owner, e in marks(engine, SHELL)
    )


def blocks_attack(engine, ref, target_ref, info) -> bool:
    # атака невозможна: сфера у любой стороны, стена между, оболочка цели для ближнего боя
    if sealed(engine, ref) or sealed(engine, target_ref):
        return True
    if split(engine, engine.part(ref).zone_id, engine.part(target_ref).zone_id):
        return True
    return info.kind == "melee" and any(
        owner == target_ref and repelled(engine, ref, owner, e)
        for owner, e in marks(engine, SHELL)
    )


def shielded(engine, ref) -> bool:
    # урон по участнику не проходит: он в сфере или за стеной от того, чей сейчас ход
    if sealed(engine, ref):
        return True
    actor = engine.state.initiative_order[engine.state.turn_index]
    if actor == ref or actor not in {p.ref for p in engine.state.participants}:
        return False
    return split(engine, engine.part(actor).zone_id, engine.part(ref).zone_id)


def moved(engine, ref, to_zone) -> None:
    # заклинатель покинул зону оболочки -- заклинание кончается
    for owner, effect in marks(engine, SHELL):
        if owner == ref and effect.params["zone"] != to_zone:
            engine.log(f"  {engine.registry.get('spell', effect.id).name} кончается")
            end_concentration(engine.creature(ref))
            engine.drop_concentration_effects(ref)


def options(engine, ref) -> list:
    # разбить каменную стену: действием, из закрытой зоны или соседней
    from ai_dm.combat.available import ActionOption

    if not engine.part(ref).turn.action or not engine.is_hero(ref):
        return []
    here = [z for z in engine.state.zones if z.id == engine.part(ref).zone_id][0]
    near = {here.id, *here.adjacent}
    return [
        ActionOption(
            id=f"break_wall:{e.params['zone']}", kind="break_wall",
            label=f"Ломать стену: {zone_name(engine, e.params['zone'])}",
            params={"zone": e.params["zone"]}, cost="action",
        )
        for _, e in marks(engine, WALL) if "hp" in e.params and e.params["zone"] in near
    ]


def zone_name(engine, zone_id) -> str:
    return [z.name for z in engine.state.zones if z.id == zone_id][0]


def perform_break(engine, ref, option) -> list[DomainEvent]:
    from ai_dm.combat.actions.attack import attacks_of, roll_damage

    engine.part(ref).turn.action = False
    zone_id = option.params["zone"]
    owner, wall = [x for x in marks(engine, WALL) if x[1].params["zone"] == zone_id][0]
    melee = [i for i in attacks_of(engine, ref) if i.kind == "melee"]
    if not melee:
        engine.log(f"{engine.name(ref)}: нечем ломать стену")
        return []
    info = melee[0]
    d20 = engine.rng.d(20)
    total = d20 + info.bonus
    engine.log(f"{engine.name(ref)} бьёт стену: {d20} + {info.bonus} = {total} против КД "
               f"{wall.params['ac']}")
    if total < wall.params["ac"]:
        engine.log("  мимо")
        return []
    rolled = roll_damage(
        engine, ref, info.dice, info.damage_bonus, False, weapon=True,
        damage_type=info.damage_type,
    )
    wall.params["hp"] = max(0, wall.params["hp"] - rolled.total)
    if wall.params["hp"] > 0:
        engine.log(f"  стена: {wall.params['hp']} HP")
        return []
    engine.log("  стена рушится")
    engine.creature(owner).active_effects.remove(wall)
    return []
