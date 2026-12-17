# Воззвания колдуна 9 уровня в бою (К9.7, решение 18): Жизнепийца -- +1d6 по оружию договора
# и кость хитов на лечение; Дар защитников -- вписанный в Книгу теней остаётся с 1 HP вместо 0.
from ai_dm.combat import downed
from ai_dm.combat.actions.attack import attack_event, roll_damage
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, pact_blade
from ai_dm.rules.rests import hit_dice_pools
from ai_dm.state.creature import ActiveEffect, Expiry

INVOCATIONS = "eldritch_invocations"

# Жизнепийца

LIFEDRINKER = "lifedrinker"
LIFEDRINKER_USED = "lifedrinker_used"
# тип урона: первый, которому цель не сопротивляется (решено без вопроса)
LIFEDRINKER_TYPES = ("necrotic", "radiant", "psychic")


def lifedrinker_type(engine, target_ref) -> str:
    monster = engine.monster(target_ref) if engine.monster_of(target_ref) else None
    if monster is None:
        return LIFEDRINKER_TYPES[0]
    blocked = set(monster.damage_resistances) | set(monster.damage_immunities)
    free = [t for t in LIFEDRINKER_TYPES if t not in blocked]
    return free[0] if free else LIFEDRINKER_TYPES[0]


def lifedrinker(engine, ref, target_ref, info, crit) -> list[DomainEvent]:
    # раз в ход, попадание оружием договора: +1d6 урона и кость хитов на лечение, если ранен
    if not engine.is_hero(ref) or info.kind != "melee" or info.weapon_id is None:
        return []
    hero = engine.heroes[ref]
    if LIFEDRINKER not in hero.sheet.feature_choices.get(INVOCATIONS, []):
        return []
    weapon = engine.registry.get("weapon", info.weapon_id)
    creature = engine.creature(ref)
    used = any(e.id == LIFEDRINKER_USED for e in creature.active_effects)
    if not pact_blade(hero, weapon) or used:
        return []
    if engine.part(target_ref).status != "active":
        return []
    creature.active_effects.append(
        ActiveEffect(
            id=LIFEDRINKER_USED, source=ref, kind="flag",
            expires=Expiry(kind="end_of_turn", owner=turn_owner(engine, ref)),
        )
    )
    damage_type = lifedrinker_type(engine, target_ref)
    rolled = roll_damage(
        engine, ref, "1d6", 0, crit, label="Урон (Жизнепийца)", damage_type=damage_type,
    )
    dealt = engine.damage(target_ref, rolled.total, damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    drink(engine, ref)
    events = [attack_event(ref, target_ref, LIFEDRINKER, "spell", "auto", dealt.final)]
    return events + downed.after_damage(engine, target_ref, dealt, ref, crit=crit)


def turn_owner(engine, ref):
    # чей сейчас ход: «раз в ход» считается и в чужой ход (атака по возможности)
    order = engine.state.initiative_order
    return order[engine.state.turn_index] if order else ref


def drink(engine, ref) -> None:
    # кость хитов: выпавшее + мод. Тел (не меньше 1); только раненому
    creature = engine.creature(ref)
    if creature.hp_current >= creature.hp_max:
        return
    pools = [p for p in hit_dice_pools(creature) if p[1].current > 0]
    if not pools:
        return
    _, pool, faces = pools[0]
    pool.current -= 1
    amount = max(1, engine.rng.d(faces) + ability_mod(engine.heroes[ref], "con"))
    before = creature.hp_current
    creature.hp_current = min(creature.hp_max, before + amount)
    healed = creature.hp_current - before
    engine.log(f"  {engine.name(ref)}: Жизнепийца, кость хитов d{faces} → +{healed} HP")


# Дар защитников

GIFT = "gift_of_the_protectors"


def protector(engine, ref):
    # колдун с Даром и неистраченным зарядом, в чьей книге есть имя ref: сам колдун и союзники
    # по порядку отряда -- всего мод. Хар, не меньше одного (решено без вопроса)
    for warlock_ref, hero in engine.heroes.items():
        if GIFT not in hero.sheet.feature_choices.get(INVOCATIONS, []):
            continue
        pool = engine.creature(warlock_ref).resources.get(GIFT)
        if pool is None or pool.current <= 0 or hero.status == "dead":
            continue
        names = [warlock_ref] + [r for r in engine.heroes if r != warlock_ref]
        if ref in names[: max(1, ability_mod(hero, "cha"))]:
            return warlock_ref, pool
    return None


def protect(engine, ref, dealt) -> bool:
    # герой упал до 0, но не убит сразу (избыток урона меньше максимума хитов): 1 HP
    creature = engine.creature(ref)
    if not dealt.dropped or creature.hp_current > 0 or dealt.overkill >= creature.hp_max:
        return False
    found = protector(engine, ref)
    if found is None:
        return False
    warlock_ref, pool = found
    pool.current -= 1
    creature.hp_current = 1
    engine.log(f"  {engine.name(ref)}: Дар защитников ({engine.name(warlock_ref)}) — 1 HP вместо 0")
    return True
