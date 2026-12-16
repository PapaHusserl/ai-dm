from ai_dm.combat import aura, downed, opportunity
from ai_dm.combat.actions import monk_focus, rogue
from ai_dm.combat.actions.attack import roll_damage, split_dice
from ai_dm.combat.zone_effects import zone_effects
from ai_dm.combat.zones import hazards, is_difficult
from ai_dm.core.events import DomainEvent
from ai_dm.rules.creatures import is_free_moving


def zone_of(engine, zone_id):
    return [z for z in engine.state.zones if z.id == zone_id][0]


def hazard_check(engine, ref) -> list[DomainEvent]:
    # при входе в зону и в начале хода: спасбросок, при провале урон целиком
    events = []
    p = engine.part(ref)
    for feature in hazards(zone_of(engine, p.zone_id)):
        if not engine.is_capable(ref):
            break
        saved = engine.save(ref, feature.save, feature.dc)
        if saved.outcome == "success":
            continue
        dice, bonus = split_dice(feature.damage)
        rolled = roll_damage(engine, ref, dice, bonus, False)
        dealt = engine.damage(ref, rolled.total, feature.damage_type)
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(ref)}: опасная зона, {engine.hp_text(ref)}")
        events += downed.after_damage(engine, ref, dealt, None)
    return events


def thorns(engine, ref, zone_id) -> list[DomainEvent]:
    # Шипастая поросль: колющий урон за вход в зону и за выход из неё
    events = []
    for effect in zone_effects(engine, zone_id, "hazard"):
        if not engine.is_capable(ref):
            break
        dice, bonus = split_dice(effect.params["dice"])
        damage_type = effect.params["damage_type"]
        rolled = roll_damage(
            engine, effect.source, dice, bonus, False, label=engine.registry.get(
                "spell", effect.id).name, damage_type=damage_type,
        )
        dealt = engine.damage(ref, rolled.total, damage_type)
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(ref)}: {engine.hp_text(ref)}")
        events += downed.after_damage(engine, ref, dealt, effect.source)
    return events


def perform(engine, ref, option) -> list[DomainEvent]:
    p = engine.part(ref)
    new_zone = option.params["zone"]
    events = opportunity.provoke(engine, ref, p.zone_id)
    if not engine.is_capable(ref):
        # атака уронила уходящего: он остаётся на месте
        return events
    events += thorns(engine, ref, p.zone_id)
    if not engine.is_capable(ref):
        return events
    p.turn.move -= 1
    rogue.mark_moved(engine, ref)
    engine.record_move(ref, p.zone_id, new_zone)
    monk_focus.wind_follow(engine, ref, p.zone_id, new_zone)
    p.zone_id = new_zone
    engine.log(f"{engine.name(ref)} идёт: {zone_of(engine, new_zone).name}")
    if is_difficult(zone_of(engine, new_zone)) and not is_free_moving(engine.creature(ref)):
        p.turn.move = 0
    events += hazard_check(engine, ref) + thorns(engine, ref, new_zone)
    return events + aura.on_enter(engine, ref)
