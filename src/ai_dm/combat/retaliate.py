from ai_dm.combat import downed
from ai_dm.combat.actions.attack import attack_event, roll_damage, split_dice
from ai_dm.core.events import DomainEvent

# Огненный щит (SRD 5.2): существо в 5 футах, попавшее по владельцу щита рукопашной атакой,
# получает ответный урон — 2d8 огнём (тёплый щит) или холодом (холодный). «В 5 футах» — та же зона.


def react(engine, target_ref, attacker_ref, info) -> list[DomainEvent]:
    if info.kind != "melee" or engine.part(attacker_ref).status != "active":
        return []
    if engine.part(attacker_ref).zone_id != engine.part(target_ref).zone_id:
        return []
    events = []
    for effect in engine.creature(target_ref).active_effects:
        if effect.kind != "retaliate" or not engine.is_capable(attacker_ref):
            continue
        name = engine.registry.get("spell", effect.id).name
        dice, bonus = split_dice(effect.params["dice"])
        rolled = roll_damage(
            engine, target_ref, dice, bonus, False, label=f"Урон ({name})",
            parts=[(name, bonus)], damage_type=effect.params["damage_type"],
        )
        dealt = engine.damage(attacker_ref, rolled.total, effect.params["damage_type"])
        engine.log(f"  {name} обжигает {engine.name(attacker_ref)}")
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(attacker_ref)}: {engine.hp_text(attacker_ref)}")
        events.append(
            attack_event(target_ref, attacker_ref, effect.id, "spell", "auto", dealt.final)
        )
        events += downed.after_damage(engine, attacker_ref, dealt, target_ref)
    return events
