from ai_dm.combat import aura, downed, flight
from ai_dm.combat.actions import feather_fall, monk_auto
from ai_dm.combat.actions.attack import roll_damage
from ai_dm.combat.zones import drop_steps
from ai_dm.core.events import DomainEvent
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.state.creature import AppliedCondition

# SRD 5.2: 1d6 дробящего за каждые 10 фт (кость FALL_DIE), не больше 20d6
FALL_DIE = "d6"
FALL_MAX_DICE = 20


def fall_dice(steps, cfg) -> str | None:
    count = min(steps * cfg.combat.fall_step_ft // 10, FALL_MAX_DICE)
    if count == 0:
        return None
    return f"{count}{FALL_DIE}"


def hovers(engine, ref) -> bool:
    # Газообразная форма и Левитация парят всегда; летающий монстр или герой под Полётом --
    # пока не лежит и дееспособен; парящий не падает
    if flight.has(engine, ref, "gaseous") or flight.has(engine, ref, "levitating"):
        return True
    flies = engine.monster_of(ref) and engine.monster(ref).fly_ft > 0
    if not flies and not flight.has(engine, ref, "flying"):
        return False
    conditions = {c.id for c in with_implied(engine.creature(ref))}
    return engine.is_capable(ref) and not conditions & {"prone", "incapacitated"}


def fall(engine, target, from_zone_id, by_ref) -> list[DomainEvent]:
    steps = drop_steps(engine.state.zones, from_zone_id, engine.part(target).zone_id)
    dice = fall_dice(steps, engine.cfg)
    if dice is None:
        return []
    if hovers(engine, target):
        engine.log(f"  {engine.name(target)} парит")
        return []
    if feather_fall.react(engine, target, from_zone_id):
        return []
    feet = steps * engine.cfg.combat.fall_step_ft
    engine.log(f"  {engine.name(target)} падает с высоты {feet} фт")
    rolled = roll_damage(engine, target, dice, 0, False, label="Падение", damage_type="bludgeoning")
    total = max(0, rolled.total - monk_auto.slow_fall(engine, target))
    dealt = engine.damage(target, total, "bludgeoning")
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target)}: {engine.hp_text(target)}")
    if dealt.final > 0 and engine.impose(target, AppliedCondition(id="prone", source="fall")):
        engine.log(f"  {engine.name(target)} сбит с ног")
    return downed.after_damage(engine, target, dealt, by_ref)


def push(engine, ref, target, zone) -> list[DomainEvent]:
    from_zone = engine.part(target).zone_id
    engine.record_move(target, from_zone, zone)
    engine.part(target).zone_id = zone
    engine.log(f"  {engine.name(target)} отброшен в зону {zone}")
    # падение раньше входа в зону с аурой: упавший без сознания спасбросок не бросает
    return fall(engine, target, from_zone, ref) + aura.on_enter(engine, target)
