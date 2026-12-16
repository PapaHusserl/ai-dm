from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.core.events import DomainEvent
from ai_dm.rules.healing import heal
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, Expiry

# Аура жизни (SRD 5.2): эманация 30 футов на концентрации — заклинатель и союзники в его зоне
# сопротивляются некротическому урону; союзник с 0 HP, начинающий ход в ауре, получает 1 HP.
# «30 футов» — зона заклинателя (как у Духовных стражей).

KIND = "life_aura"


def cast_life_aura(engine, ref, spell, target_ref, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    effect = effect_of(spell, KIND)
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind=KIND, params={"damage_type": effect.damage_type},
            expires=Expiry(kind="concentration", owner=ref),
        )
    )
    engine.log(f"{engine.name(ref)}: {spell.name}")
    return []


def auras_over(engine, ref) -> list[ActiveEffect]:
    # ауры жизни своей стороны в зоне ref (и своя)
    here = engine.part(ref)
    return [
        e for q in engine.state.participants
        if q.side == here.side and q.zone_id == here.zone_id and q.status in ("active", "down")
        for e in engine.creature(q.ref).active_effects if e.kind == KIND
    ]


def resistances(engine, ref) -> list[str]:
    return [e.params["damage_type"] for e in auras_over(engine, ref)]


def start_turn(engine, ref) -> None:
    # упавший союзник в ауре встаёт с 1 HP до спасброска от смерти
    p = engine.part(ref)
    creature = engine.creature(ref)
    if p.status != "down" or creature.hp_current > 0 or not auras_over(engine, ref):
        return
    heal(engine.actor(ref), 1)
    p.status = "active"
    name = engine.registry.get("spell", auras_over(engine, ref)[0].id).name
    engine.log(f"{engine.name(ref)}: {name} — 1 HP, {engine.hp_text(ref)}")
