from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.combat.actions.control import walk
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import reach_ft
from ai_dm.state.creature import AppliedCondition, Expiry

# Телекинез (К9.6а): провал спасброска Сил -- цель в соседнюю с ней зону в дальности и опутана до
# конца следующего хода заклинателя; позже -- действием, пока держится концентрация.
# Предметы -- текстом.




def kinesis_zones(engine, ref, spell, target) -> list[str]:
    # куда переносится цель: соседние с ней зоны в дальности заклинания
    zones = engine.state.zones
    here = engine.part(target).zone_id
    me = engine.part(ref).zone_id
    own = [z for z in zones if z.id == here][0]
    return [
        z for z in own.adjacent
        if range_band_ft(distance(zones, me, z)) <= reach_ft(spell)
    ]


def kinesis_targets(engine, ref, spell) -> list[str]:
    from ai_dm.combat.actions.cast import enemy_refs

    return [
        t for t in enemy_refs(engine, ref, spell)
        if engine.part(t).status == "active" and kinesis_zones(engine, ref, spell, t)
    ]


def hurl(engine, ref, spell, target, zone_id) -> None:
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    if engine.save(target, "str", dc).outcome == "success":
        engine.log(f"  {engine.name(target)} не поддаётся")
        return
    walk(engine, target, zone_id)
    # пропускает конец текущего хода заклинателя, снимается в конце следующего
    expires = Expiry(kind="end_of_turn", owner=ref, value=1)
    engine.impose(target, AppliedCondition(id="restrained", source=spell.id, expires=expires))
    engine.log(f"  {engine.name(target)}: опутан")


def cast_kinesis(engine, ref, spell, target, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    engine.log(f"{engine.name(ref)}: {spell.name}")
    # цель и зона -- «ref@zone» (вариант пункта меню)
    one, zone_id = target.split("@")
    hurl(engine, ref, spell, one, zone_id)
    return []


def kinesis_held(engine, ref):
    held_spell = engine.creature(ref).concentration
    if held_spell is None or held_spell.spell_id != "telekinesis":
        return None
    return engine.registry.get("spell", "telekinesis")


def options(engine, ref) -> list:
    # действием в последующие ходы, пока держится концентрация
    from ai_dm.combat.available import ActionOption

    spell = kinesis_held(engine, ref) if engine.part(ref).turn.action else None
    if spell is None:
        return []
    return [
        ActionOption(
            id=f"kinesis:{t}:{z.id}", kind="kinesis",
            label=f"Телекинез: {engine.name(t)} → {z.name}",
            params={"target": t, "zone": z.id}, cost="action",
        )
        for t in kinesis_targets(engine, ref, spell)
        for z in engine.state.zones if z.id in kinesis_zones(engine, ref, spell, t)
    ]


def perform_kinesis(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.action = False
    spell = kinesis_held(engine, ref)
    engine.log(f"{engine.name(ref)}: {spell.name}")
    hurl(engine, ref, spell, option.params["target"], option.params["zone"])
    return []


def kinesis_menu(engine, ref, spell) -> list[str]:
    # цели каста: «враг@зона»
    return [
        f"{t}@{z}" for t in kinesis_targets(engine, ref, spell)
        for z in kinesis_zones(engine, ref, spell, t)
    ]
