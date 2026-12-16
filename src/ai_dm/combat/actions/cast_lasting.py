from ai_dm.combat import downed
from ai_dm.combat.actions.attack import roll_damage, split_dice
from ai_dm.combat.actions.cast_conditions import condition_names, impose_effects, release_held
from ai_dm.combat.actions.cast_support import (
    condition_expiry,
    damage_on_save,
    hold_concentration,
    scaled_dice,
)
from ai_dm.core.events import DomainEvent
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of, modifier_params
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

# Длящиеся эффекты 4-5 круга (К9.4б): отложенный урон (Едкая сфера), урон с повтором спасброска
# (Смертельный ужас), Заражение (три успеха или провала), Малые элементали (доп. урон в эманации).
# Повтор у этих заклинаний -- в end_turn, не в cast_conditions.repeat_saves (параметр lasting).

CONTAGION_HITS = 3


def delay_damage(engine, ref, spell, target_ref) -> None:
    # провал спасброска: урон в конце следующего хода цели (снимается после удара)
    effect = effect_of(spell, "delayed")
    if effect is None:
        return
    engine.creature(target_ref).active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind="delayed",
            params={"dice": effect.dice, "damage_type": effect.damage_type},
            expires=Expiry(kind="rounds", value=2),
        )
    )


def strike(engine, effect, target_ref) -> list[DomainEvent]:
    # урон эффекта (dice, damage_type) от его заклинателя
    name = engine.registry.get("spell", effect.id).name
    dice, bonus = split_dice(effect.params["dice"])
    rolled = roll_damage(
        engine, effect.source, dice, bonus, False, label=name,
        damage_type=effect.params["damage_type"],
    )
    dealt = engine.damage(target_ref, rolled.total, effect.params["damage_type"])
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    return downed.after_damage(engine, target_ref, dealt, effect.source)


def cast_lingering(engine, ref, spell, target_ref, circle) -> bool:
    # Смертельный ужас: спасбросок; провал -- штрафы и повтор с уроном, успех -- конец заклинания;
    # True -- цель провалила
    hold_concentration(engine, ref, spell, circle)
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    save = effect_of(spell, "save_effect")
    if engine.save(target_ref, save.ability, dc).outcome == "success":
        end_spell(engine, ref, spell)
        return False
    impose_effects(engine, ref, spell, target_ref, dc)
    damage = effect_of(spell, "damage")
    for effect in engine.creature(target_ref).active_effects:
        if effect.kind == "held" and effect.id == spell.id:
            effect.params.update({
                "lasting": True, "damage_type": damage.damage_type,
                "dice": scaled_dice(spell, engine.heroes[ref], damage, circle),
            })
    return True


def end_spell(engine, ref, spell) -> None:
    end_concentration(engine.creature(ref))
    engine.drop_concentration_effects(ref)
    engine.log(f"  {spell.name} кончается")


def cast_contagion(engine, ref, spell, target_ref, circle) -> list[DomainEvent]:
    # Заражение: провал Тел -- урон, отравлен (СЛ на состоянии -- спасбросок при снятии) и помеха
    # спасброскам выбранной характеристикой; дальше спасброски до трёх успехов или провалов
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    save = effect_of(spell, "save_effect")
    if engine.save(target_ref, save.ability, dc).outcome == "success":
        return []
    expires = condition_expiry(engine, ref, spell)
    creature = engine.creature(target_ref)
    for effect in [e for e in spell.effects if e.type == "apply_condition"]:
        condition = AppliedCondition(id=effect.condition, source=spell.id, dc=dc, expires=expires)
        if engine.impose(target_ref, condition):
            engine.log(f"  {engine.name(target_ref)}: {condition_names(engine, [condition.id])}")
    for effect in [e for e in spell.effects if e.type == "modifier"]:
        creature.active_effects.append(
            ActiveEffect(
                id=spell.id, source=ref, kind="modifier", params=modifier_params(effect),
                expires=expires,
            )
        )
    creature.active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind="held", expires=expires,
            params={"lasting": True, "ability": save.ability, "dc": dc, "won": 0, "lost": 0},
        )
    )
    damage = effect_of(spell, "damage")
    dice, bonus = split_dice(scaled_dice(spell, engine.heroes[ref], damage, circle))
    total = roll_damage(
        engine, ref, dice, bonus, False, label=f"Урон ({spell.name})",
        damage_type=damage.damage_type,
    ).total
    return damage_on_save(engine, (ref, target_ref), spell, total, False)


def cast_elemental_strike(engine, ref, spell, target, circle) -> list[DomainEvent]:
    # Малые элементали: на заклинателе, пока держится концентрация; урон -- attack.elemental_damage
    hold_concentration(engine, ref, spell, circle)
    effect = effect_of(spell, "elemental_strike")
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=spell.id, source=ref, kind="elemental_strike",
            params={"dice": scaled_dice(spell, engine.heroes[ref], effect, circle)},
            expires=Expiry(kind="concentration", owner=ref),
        )
    )
    engine.log(f"{engine.name(ref)}: {spell.name}")
    return []


def cure_blocked(engine, ref, wanted) -> list[str]:
    # Заражение: отравление снимается, только если цель прошла спасбросок Тел (СЛ на состоянии)
    blocked = []
    for condition in engine.creature(ref).conditions:
        source = condition.source
        if condition.id not in wanted or not engine.registry.has("spell", source or ""):
            continue
        if effect_of(engine.registry.get("spell", source), "contagion") is None:
            continue
        if engine.save(ref, "con", condition.dc).outcome != "success":
            blocked.append(condition.id)
    return blocked


def end_turn(engine, ref) -> list[DomainEvent]:
    # конец хода ref: отложенный урон, повторы Смертельного ужаса и Заражения
    events = []
    creature = engine.creature(ref)
    for effect in [e for e in creature.active_effects if e.kind == "delayed"]:
        creature.active_effects.remove(effect)
        engine.log(f"{engine.name(ref)}: {engine.registry.get('spell', effect.id).name}")
        events += strike(engine, effect, ref)
    for effect in [e for e in creature.active_effects if e.kind == "held"]:
        if effect.params.get("lasting") and engine.is_capable(ref):
            events += repeat(engine, ref, effect)
    return events


def repeat(engine, ref, effect) -> list[DomainEvent]:
    spell = engine.registry.get("spell", effect.id)
    saved = engine.save(ref, effect.params["ability"], effect.params["dc"]).outcome == "success"
    if "won" in effect.params:
        return tally(engine, ref, effect, saved)
    if saved:
        release_held(engine, ref, effect)
        end_spell(engine, effect.source, spell)
        return []
    return strike(engine, effect, ref)


def tally(engine, ref, effect, saved) -> list[DomainEvent]:
    # Заражение: три успеха -- конец, три провала -- болезнь до срока заклинания (без повторов)
    key = "won" if saved else "lost"
    effect.params[key] += 1
    if effect.params[key] < CONTAGION_HITS:
        return []
    name = engine.registry.get("spell", effect.id).name
    if saved:
        release_held(engine, ref, effect)
        engine.log(f"  {engine.name(ref)}: {name} кончается")
    else:
        engine.creature(ref).active_effects.remove(effect)
        engine.log(f"  {engine.name(ref)}: {name} — болезнь взяла верх")
    return []
