from ai_dm.core.events import DomainEvent
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of

# Развеивание добра и зла (SRD 5.2): пока держится концентрация, действием Магия можно досрочно
# завершить заклинание одним из двух способов — снять очарование или испуг от существ нужных типов
# с того, кого коснулся (та же зона), или изгнать такое существо в 5 футах (та же зона), если оно
# провалит спасбросок Харизмы. Изгнанный выбывает из боя.

CHARMS = ("charmed", "frightened")


def option(**fields):
    from ai_dm.combat.available import ActionOption

    return ActionOption(**fields)


def active_ward(engine, ref):
    # эффект Развеивания на заклинателе (ward с dismiss у заклинания) или None
    for effect in engine.creature(ref).active_effects:
        if effect.kind != "ward" or effect.source != ref:
            continue
        spell = engine.registry.get("spell", effect.id)
        if effect_of(spell, "dismiss") is not None:
            return effect
    return None


def ward_tags(effect) -> set:
    return set(effect.params["tags"].split(","))


def dismiss_targets(engine, ref, effect) -> list[str]:
    here = engine.part(ref)
    return [
        q.ref for q in engine.state.participants
        if q.side != here.side and q.zone_id == here.zone_id and q.status == "active"
        and engine.tags(q.ref) & ward_tags(effect)
    ]


def charms_on(engine, ref, effect) -> list:
    # очарование и испуг от участников нужных типов
    sources = {q.ref for q in engine.state.participants if engine.tags(q.ref) & ward_tags(effect)}
    return [
        c for c in engine.creature(ref).conditions if c.id in CHARMS and c.source in sources
    ]


def break_targets(engine, ref, effect) -> list[str]:
    here = engine.part(ref)
    return [
        q.ref for q in engine.state.participants
        if q.side == here.side and q.zone_id == here.zone_id and q.status in ("active", "down")
        and charms_on(engine, q.ref, effect)
    ]


def options(engine, ref) -> list:
    if not engine.is_hero(ref):
        return []
    effect = active_ward(engine, ref)
    if effect is None:
        return []
    name = engine.registry.get("spell", effect.id).name
    result = [
        option(
            id=f"dismissal:{target}", kind="dismissal",
            label=f"{name}: изгнать → {engine.name(target)} (спасбросок Хар)",
            params={"target": target},
        )
        for target in dismiss_targets(engine, ref, effect)
    ]
    result += [
        option(
            id=f"break_enchantment:{target}", kind="break_enchantment",
            label=f"{name}: снять чары → {engine.name(target)}",
            params={"target": target},
        )
        for target in break_targets(engine, ref, effect)
    ]
    return result


def finish(engine, ref, effect) -> None:
    # способ применён — заклинание кончается
    end_concentration(engine.creature(ref))
    engine.drop_concentration_effects(ref)
    engine.creature(ref).active_effects = [
        e for e in engine.creature(ref).active_effects if e.id != effect.id
    ]
    engine.log(f"  {engine.registry.get('spell', effect.id).name} кончается")


def dismissal(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.action = False
    effect = active_ward(engine, ref)
    target = option.params["target"]
    dc = spell_save_dc(engine.heroes[ref], engine.registry, effect.id)
    engine.log(f"{engine.name(ref)} изгоняет {engine.name(target)}")
    if engine.save(target, "cha", dc).outcome == "success":
        engine.log(f"  {engine.name(target)} удерживается на этом плане")
    else:
        engine.part(target).status = "fled"
        engine.log(f"  {engine.name(target)} изгнан на родной план")
    finish(engine, ref, effect)
    return []


def break_enchantment(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.action = False
    effect = active_ward(engine, ref)
    target = option.params["target"]
    dropped = charms_on(engine, target, effect)
    creature = engine.creature(target)
    creature.conditions = [c for c in creature.conditions if c not in dropped]
    words = ", ".join(engine.registry.get("condition", c.id).name for c in dropped)
    engine.log(f"{engine.name(ref)} снимает чары с {engine.name(target)}: {words}")
    finish(engine, ref, effect)
    return []
