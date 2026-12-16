from ai_dm.combat import downed
from ai_dm.combat.actions.attack import attack_event, roll_damage, split_dice
from ai_dm.combat.actions.cast_support import hold_concentration, scaled_dice, spell_expiry
from ai_dm.core.dice import parse_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules import evasion
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

# Страж в зоне (К9.4б): ActiveEffect(kind="sentry") на заклинателе с зоной. Когда бьёт — when:
# caster_turn — начало хода заклинателя, один враг в зоне (Верный пёс); start_of_turn — враг
# начинает ход в зоне или входит в неё (Страж веры, Призыв элементаля); end_of_turn — любое
# существо кончает ход в зоне или входит в неё (Чёрные щупальца). Раз в ход существа — метка
# aura_hit (aura.clear_marks). Удержание (condition): элементаль держит одного, щупальца — всех.


def sentries_of(engine, ref) -> list[ActiveEffect]:
    return [e for e in engine.creature(ref).active_effects if e.kind == "sentry"]


def spec_of(engine, effect):
    return effect_of(engine.registry.get("spell", effect.id), "sentry")


def cast_sentry(engine, ref, spell, zone_id, circle) -> list[DomainEvent]:
    spec = effect_of(spell, "sentry")
    expires = Expiry(kind="concentration", owner=ref)
    if spell.concentration:
        hold_concentration(engine, ref, spell, circle)
    else:
        expires = spell_expiry(engine, ref, spell)
    effect = ActiveEffect(
        id=spell.id, source=ref, kind="sentry", expires=expires,
        params={
            "zone": zone_id, "dice": scaled_dice(spell, engine.heroes[ref], spec, circle),
            "damage_type": spec.damage_type, "dealt": 0, "held": "",
        },
    )
    engine.creature(ref).active_effects.append(effect)
    name = [z.name for z in engine.state.zones if z.id == zone_id][0]
    engine.log(f"{engine.name(ref)}: {spell.name} — {name}")
    if spec.when not in ("end_of_turn", "wall"):
        return []
    events = []
    for q in engine.state.participants:
        if q.ref != ref and q.zone_id == zone_id and engine.is_capable(q.ref):
            events += trigger(engine, effect, q.ref, initial=True)
    return events


def watching(engine, ref, whens) -> list[ActiveEffect]:
    # стражи чужих заклинателей в зоне ref с нужным when; start_of_turn — только врагов ref
    here = engine.part(ref)
    result = []
    for owner in engine.state.participants:
        if owner.ref == ref:
            continue
        for effect in sentries_of(engine, owner.ref):
            when = spec_of(engine, effect).when
            foe_only = when == "start_of_turn" and owner.side == here.side
            if effect.params["zone"] == here.zone_id and when in whens and not foe_only:
                result.append(effect)
    return result


def fire(engine, ref, whens) -> list[DomainEvent]:
    events = []
    for effect in watching(engine, ref, whens):
        if engine.is_capable(ref):
            events += trigger(engine, effect, ref)
    return events


def start_turn(engine, ref) -> list[DomainEvent]:
    # пёс заклинателя кусает врага в своей зоне; враг ref, начавший ход у стража
    events = fire(engine, ref, ("start_of_turn",))
    if not engine.is_capable(ref):
        return events
    side = engine.part(ref).side
    for effect in sentries_of(engine, ref):
        if spec_of(engine, effect).when != "caster_turn":
            continue
        foes = [
            q.ref for q in engine.state.participants
            if q.side != side and q.zone_id == effect.params["zone"] and engine.is_capable(q.ref)
        ]
        if foes:
            events += trigger(engine, effect, foes[0])
    return events


def end_turn(engine, ref) -> list[DomainEvent]:
    return fire(engine, ref, ("end_of_turn", "wall"))


def on_enter(engine, ref) -> list[DomainEvent]:
    return fire(engine, ref, ("start_of_turn", "end_of_turn", "wall"))


def trigger(engine, effect, ref, initial=False) -> list[DomainEvent]:
    # спасбросок существа ref от стража; у удержанного элементалем — повтор
    creature = engine.creature(ref)
    flag_id = f"aura_hit:{effect.id}"
    if any(e.id == flag_id for e in creature.active_effects):
        return []
    held = effect.params["held"]
    if held and not any(c.source == effect.id for c in engine.creature(held).conditions):
        effect.params["held"] = held = ""
    if held and held != ref:
        return []
    creature.active_effects.append(ActiveEffect(id=flag_id, source=effect.source, kind="flag"))
    spell = engine.registry.get("spell", effect.id)
    spec = effect_of(spell, "sentry")
    engine.log(f"{engine.name(ref)}: {spell.name}")
    if spec.when == "wall" and not initial:
        # стена огня: после появления -- урон без спасброска
        return hit(engine, effect, ref, (None, effect.params["dice"]))
    dc = spell_save_dc(engine.heroes[effect.source], engine.registry, spell.id)
    saved = engine.save(ref, spec.ability, dc).outcome == "success"
    if held == ref:
        return hold_repeat(engine, effect, ref, saved)
    events = hit(engine, effect, ref, (saved, effect.params["dice"]))
    if not saved and spec.condition and engine.part(ref).status == "active":
        grab(engine, effect, ref, dc)
    return events


def hold_repeat(engine, effect, ref, saved) -> list[DomainEvent]:
    # удержанный элементалем: успех — свободен, провал — половина костей урона
    if saved:
        free(engine, effect, ref)
        return []
    dice = parse_dice(effect.params["dice"])
    return hit(engine, effect, ref, (False, f"{max(1, dice.count // 2)}d{dice.sides}"))


def free(engine, effect, ref) -> None:
    creature = engine.creature(ref)
    creature.conditions = [c for c in creature.conditions if c.source != effect.id]
    creature.active_effects = [
        e for e in creature.active_effects if not (e.kind == "grip" and e.id == effect.id)
    ]
    if effect.params.get("held") == ref:
        effect.params["held"] = ""
    engine.log(f"  {engine.name(ref)} свободен")


def grab(engine, effect, ref, dc) -> None:
    # провал: удержан до конца заклинания; щупальца — вырваться действием (escape, kind grip)
    spec = spec_of(engine, effect)
    if any(c.source == effect.id for c in engine.creature(ref).conditions):
        return
    condition = AppliedCondition(
        id=spec.condition, source=effect.id, expires=effect.expires.model_copy(),
    )
    if not engine.impose(ref, condition):
        return
    engine.log(f"  {engine.name(ref)}: {engine.registry.get('condition', spec.condition).name}")
    if spec.when == "start_of_turn":
        effect.params["held"] = ref
        return
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=effect.id, source=effect.source, kind="grip", params={"dc": dc},
            expires=effect.expires.model_copy(),
        )
    )


def hit(engine, effect, ref, roll) -> list[DomainEvent]:
    # урон стража: провал — полный, успех — половина у mode half (Страж веры), иначе ничего;
    # saved None — без спасброска (стена огня после появления);
    # предел урона (max) — страж исчезает
    saved, expr = roll
    spec = spec_of(engine, effect)
    owner = effect.source
    name = engine.registry.get("spell", effect.id).name
    dice, bonus = split_dice(expr)
    total = roll_damage(
        engine, owner, dice, bonus, False, label=f"Урон ({name})",
        damage_type=effect.params["damage_type"],
    ).total
    amount = total
    if saved is not None:
        amount = evasion.in_combat(engine, ref, spec.ability, total, saved, spec.mode == "half")
    dealt = engine.damage(ref, amount, effect.params["damage_type"])
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(ref)}: {engine.hp_text(ref)}")
    effect.params["dealt"] += dealt.final
    if spec.max is not None and effect.params["dealt"] >= spec.max:
        engine.creature(owner).active_effects.remove(effect)
        engine.log(f"  {name} исчезает")
    events = [attack_event(owner, ref, effect.id, "spell", "auto", dealt.final)]
    return events + downed.after_damage(engine, ref, dealt, owner)
