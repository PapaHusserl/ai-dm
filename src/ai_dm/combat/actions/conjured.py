from ai_dm.combat import minions
from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.combat.actions.orders import CONJURED, OBJECTS
from ai_dm.content.summon_scale import scaled_id
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, spell_attack_bonus, spell_save_dc, spellcasting_ability
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.combat import Participant
from ai_dm.state.creature import ActiveEffect, CreatureState, Expiry
from ai_dm.state.hero import Minion

# Призывы со статблоком (К9.6б): Гигантское насекомое, Оживление предметов, Призыв дракона.
# Призванный -- союзник под управлением движка, ходит сразу после заклинателя; без приказа бьёт
# сам, приказ -- пункт меню героя (решение 17, как Подчинение); блок растёт от круга (решение 14).

# сколько «мест» занимает предмет: средний -- 1, большой -- 2, огромный -- 3 (решение 16)
OBJECT_WEIGHT = {
    "animated_object_medium": 1, "animated_object_large": 2, "animated_object_huge": 3,
}


def in_combat(spell) -> bool:
    # в бою творятся только действием; Оживление мёртвых (1 мин) и фамильяр (1 ч) -- вне боя
    return spell.casting_time in ("action", "bonus")


def object_count(hero, registry, monster_id) -> int:
    # число предметов: модификатор заклинательной характеристики / вес размера (не меньше 1 места)
    ability = spellcasting_ability(hero, registry, OBJECTS)
    places = max(1, ability_mod(hero, ability))
    count = places // OBJECT_WEIGHT[monster_id]
    # огромный -- один (решение 16)
    return min(count, 1) if monster_id == "animated_object_huge" else count


def count_of(hero, registry, spell, monster_id) -> int:
    if spell.id == OBJECTS:
        return object_count(hero, registry, monster_id)
    return 1


def targets(engine, ref, spell) -> list[str]:
    return [ref] if in_combat(spell) else []


def variants(engine, ref, spell) -> list[str]:
    # пункт на форму; у Оживления предметов -- только размеры, на которые хватает мест
    hero = engine.heroes[ref]
    return [
        v for v in effect_of(spell, "conjure").variants
        if count_of(hero, engine.registry, spell, v) > 0
    ]


def monster_for(hero, registry, spell, circle, base_id) -> str:
    # id блока под круг и заклинателя
    attack = spell_attack_bonus(hero, registry, spell.id)
    dc = spell_save_dc(hero, registry, spell.id)
    if not registry.get("monster", base_id).summon.caster_mod_damage:
        return scaled_id(base_id, circle, attack, dc)
    # удар большого и огромного предмета: + модификатор заклинательной характеристики (К9.15)
    mod = ability_mod(hero, spellcasting_ability(hero, registry, spell.id))
    return scaled_id(base_id, circle, attack, dc, mod)


def cast(engine, ref, spell, target, circle) -> list[DomainEvent]:
    # призванные встают в зоне заклинателя и ходят сразу после него; срок -- концентрация
    from ai_dm.combat.controllers import EngineTactics

    hold_concentration(engine, ref, spell, circle)
    hero = engine.heroes[ref]
    base_id = effect_of(spell, "conjure").resource
    monster_id = monster_for(hero, engine.registry, spell, circle, base_id)
    monster = engine.registry.get("monster", monster_id)
    me = engine.part(ref)
    order = engine.state.initiative_order
    place = order.index(ref) + 1
    until_s = engine.creature(ref).concentration.until_s
    count = count_of(hero, engine.registry, spell, base_id)
    for _ in range(count):
        hero.minions.append(
            Minion(monster_id=monster_id, spell_id=spell.id, hp_current=monster.hp, until_s=until_s)
        )
        one = minions.minion_ref(len(hero.minions) - 1, monster_id)
        creature = CreatureState(hp_current=monster.hp, hp_max=monster.hp)
        creature.active_effects.append(mark(ref, spell))
        engine.state.participants.append(
            Participant(
                ref=one, side=me.side, group_id=me.group_id, zone_id=me.zone_id,
                initiative=me.initiative, controller="engine", monster_id=monster_id,
                name=monster.name, creature=creature,
            )
        )
        order.insert(place, one)
        place += 1
        engine.controllers[one] = EngineTactics(engine)
    share(engine, ref, spell, monster)
    times = f" ×{count}" if count > 1 else ""
    engine.log(f"{engine.name(ref)}: {spell.name} — {monster.name}{times} рядом")
    return []


def share(engine, ref, spell, monster) -> None:
    # «Общие сопротивления» Драконьего духа: заклинателю -- сопротивление семейства на концентрацию
    damage_type = monster.summon.shared_resist
    if damage_type is None:
        return
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind="resist", params={"damage_type": damage_type},
            expires=Expiry(kind="concentration", owner=ref),
        )
    )


def mark(ref, spell) -> ActiveEffect:
    return ActiveEffect(
        id=spell.id, source=ref, kind=CONJURED, expires=Expiry(kind="concentration", owner=ref)
    )


def release(engine, owner_ref) -> None:
    # концентрация кончилась: призванные заклинателя исчезают
    for p in engine.state.participants:
        if p.status != "active" or p.creature is None:
            continue
        if any(e.kind == CONJURED and e.source == owner_ref for e in p.creature.active_effects):
            p.status = "fled"
            p.creature.hp_current = 0
            engine.log(f"  {p.name} исчезает")
