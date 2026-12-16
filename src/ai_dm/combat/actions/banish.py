from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.core.events import DomainEvent
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, Expiry

# Изгнание (К9.5, решение 8): провал спасброска Хар -- цель на полуплане, пока держится
# концентрация: участник со статусом fled (вне поля, не ходит, не цель) и метка banished на нём.
# Концентрация кончилась раньше -- цель возвращается в свою зону. После 10 раундов заклинание
# кончается: типы из vs (исчадие, фея, ...) не возвращаются -- побеждены, прочие возвращаются.

KIND = "banished"
FULL_ROUNDS = 10


def banish_targets(engine, ref, spell, circle) -> list[str]:
    from ai_dm.combat.actions.cast import enemy_refs, groups_of, targets_limit

    refs = [t for t in enemy_refs(engine, ref, spell) if engine.part(t).status == "active"]
    return groups_of(refs, targets_limit(spell, circle, "banish"))


def cast_banish(engine, ref, spell, target_ref, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    ability = effect_of(spell, "save_effect").ability
    engine.log(f"{engine.name(ref)}: {spell.name}")
    for one in target_ref.split(","):
        if engine.save(one, ability, dc).outcome == "success":
            engine.log(f"  {engine.name(one)} удерживается на этом плане")
            continue
        banish_one(engine, ref, spell, one)
    return []


def banish_one(engine, ref, spell, target) -> None:
    p = engine.part(target)
    engine.creature(target).active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind=KIND,
            params={"zone": p.zone_id, "round": engine.state.round},
            expires=Expiry(kind="concentration", owner=ref),
        )
    )
    p.status = "fled"
    engine.log(f"  {engine.name(target)} исчезает на полуплане")


def held_by(engine, owner_ref) -> list[tuple]:
    # (ref, метка) изгнанных этим заклинателем
    return [
        (ref, e) for ref, creature in engine.all_creatures()
        for e in creature.active_effects if e.kind == KIND and e.source == owner_ref
    ]


def recall(engine, owner_ref) -> None:
    # концентрация кончилась: изгнанные возвращаются в свою зону (метку снимет drop)
    for ref, effect in held_by(engine, owner_ref):
        p = engine.part(ref)
        p.status = "active"
        p.zone_id = effect.params["zone"]
        engine.log(f"  {engine.name(ref)} возвращается")


def start_turn(engine, ref) -> None:
    # ход заклинателя: минута прошла -- чужие планарные остаются там, заклинание кончается
    held = held_by(engine, ref)
    if not held or engine.state.round - held[0][1].params["round"] < FULL_ROUNDS:
        return
    spell = engine.registry.get("spell", held[0][1].id)
    native = set(effect_of(spell, "banish").vs)
    for target, effect in held:
        if engine.tags(target) & native:
            engine.creature(target).active_effects.remove(effect)
            engine.log(f"{engine.name(target)} уходит на родной план и не вернётся")
    engine.log(f"{spell.name} кончается")
    end_concentration(engine.creature(ref))
    engine.drop_concentration_effects(ref)
