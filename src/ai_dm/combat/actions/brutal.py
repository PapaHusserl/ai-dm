from ai_dm.combat import mastery
from ai_dm.combat.actions import rogue
from ai_dm.core.dice import roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules import rage
from ai_dm.state.creature import ActiveEffect, Expiry

# Жестокий удар (варвар 9, К8.3, решение 8): при Безрассудной атаке -- выбор эффекта до атаки;
# следующая атака Силой без преимущества Безрассудной (если нет помехи), попадание -- +1к10 и
# толчок (с подходом к цели) или подсечка. Раз в ход.
PENDING = "brutal_strike_pending"
USED = "brutal_strike_used"
FOLLOW = "brutal_follow"
HAMSTRING = "hamstring"
EFFECTS = {"forceful": "Жестокий удар — толчок", "hamstring": "Жестокий удар — подсечка"}


def flag(engine, ref, flag_id):
    found = [e for e in engine.creature(ref).active_effects if e.id == flag_id]
    return found[0] if found else None


def can_choose(engine, ref) -> bool:
    if not rogue.has(engine, ref, "brutal_strike"):
        return False
    if not rage.has_flag(engine.heroes[ref], rage.RECKLESS):
        return False
    return flag(engine, ref, PENDING) is None and flag(engine, ref, USED) is None


def choose(engine, ref, option) -> list[DomainEvent]:
    effect = option.params["effect"]
    rogue.turn_flag(engine, ref, PENDING, {"effect": effect})
    engine.log(f"{engine.name(ref)}: {EFFECTS[effect]} — следующая атака Силой")
    return []


def ready(engine, ref, info) -> bool:
    # метка есть, атака Силой, Безрассудная атака в силе
    if not engine.is_hero(ref) or not info.strength or flag(engine, ref, PENDING) is None:
        return False
    return rage.has_flag(engine.heroes[ref], rage.RECKLESS)


def spend(engine, ref) -> str:
    effect = flag(engine, ref, PENDING).params["effect"]
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != PENDING]
    rogue.turn_flag(engine, ref, USED)
    return effect


def extra_damage(engine, crit) -> int:
    rolled = roll_dice("2d10" if crit else "1d10", engine.rng).total
    engine.log(f"  Жестокий удар: +{rolled}")
    return rolled


def on_hit(engine, ref, target_ref, effect) -> list[DomainEvent]:
    if engine.creature(target_ref).hp_current <= 0:
        return []
    if effect == "hamstring":
        hamstring(engine, ref, target_ref)
        return []
    before = engine.part(target_ref).zone_id
    events = mastery.push(engine, ref, target_ref)
    after = engine.part(target_ref).zone_id
    if after != before:
        rogue.turn_flag(engine, ref, FOLLOW, {"zone": after})
    return events


def hamstring(engine, ref, target_ref) -> None:
    # скорость −15 фт до начала хода варвара; новая подсечка заменяет прежнюю
    creature = engine.creature(target_ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != HAMSTRING]
    creature.active_effects.append(
        ActiveEffect(
            id=HAMSTRING, source=ref, kind="speed", params={"amount": -15},
            expires=Expiry(kind="start_of_turn", owner=ref),
        )
    )
    engine.log(f"  {engine.name(target_ref)}: подсечка, скорость −15 фт")


def follow_zone(engine, ref) -> str | None:
    found = flag(engine, ref, FOLLOW)
    return found.params["zone"] if found else None


def follow(engine, ref, option) -> list[DomainEvent]:
    # подход к отброшенной цели без провоцированных атак
    zone_id = option.params["zone"]
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != FOLLOW]
    p = engine.part(ref)
    engine.record_move(ref, p.zone_id, zone_id)
    p.zone_id = zone_id
    zone = [z for z in engine.state.zones if z.id == zone_id][0]
    engine.log(f"{engine.name(ref)}: подходит к цели — {zone.name}")
    return []
