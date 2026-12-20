# Благословенные удары жреца 7 (К9.9): Божественный удар -- раз в свой ход +1d8 к попаданию
# оружием, излучение или некротический (решение 22); Мощное заклинательство -- + мод. Мдр к урону
# заговора жреца. Общий код с Первобытным ударом друида (К9.10).
from ai_dm.combat import downed
from ai_dm.combat.actions import druid
from ai_dm.combat.actions.attack import attack_event, roll_damage
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, hero_feature_ids, spell_class
from ai_dm.state.creature import ActiveEffect, Expiry

DIVINE_STRIKE = "divine_strike"
STRIKE_USED = "divine_strike_used"
STRIKE_DICE = "1d8"
# Первобытный удар друида (К9.10): тип выбирает игрок на каждом ударе (решение 26)
PRIMAL_STRIKE = "primal_strike"
PRIMAL_TYPES = ("cold", "fire", "lightning", "thunder")
# излучение, а если цель к нему устойчива -- некротический (решение 22)
STRIKE_TYPES = ("radiant", "necrotic")
POTENT = "potent_spellcasting"
# Мощное заклинательство -- выбор жреца (Благословенные удары) или друида (Ярость стихий, К9.10)
POTENT_CLASSES = {"blessed_strikes": "cleric", "elemental_fury": "druid"}


def strike_type(engine, target_ref) -> str:
    monster = engine.monster(target_ref) if engine.monster_of(target_ref) else None
    if monster is None:
        return STRIKE_TYPES[0]
    blocked = set(monster.damage_resistances) | set(monster.damage_immunities)
    free = [t for t in STRIKE_TYPES if t not in blocked]
    return free[0] if free else STRIKE_TYPES[0]


def own_turn(engine, ref) -> bool:
    order = engine.state.initiative_order
    return bool(order) and order[engine.state.turn_index] == ref


def divine_strike(engine, ref, target_ref, info, crit) -> list[DomainEvent]:
    # попадание оружием в свой ход, ещё не было в этот ход: +1d8
    if info.weapon_id is None or info.action is not None:
        return []
    if not strike_open(engine, ref, target_ref, DIVINE_STRIKE):
        return []
    strike = (strike_type(engine, target_ref), "Божественный удар", DIVINE_STRIKE)
    return bonus_strike(engine, ref, (target_ref, crit), strike)


def primal_ready(engine, ref, info) -> bool:
    # Первобытный удар можно заявить: выбран, свой ход, ещё не было; оружие или облик зверя
    weapon = info.weapon_id is not None and info.action is None
    if not (weapon or druid.in_form(engine, ref)):
        return False
    return strike_open(engine, ref, None, PRIMAL_STRIKE)


def primal_strike(engine, ref, target_ref, info, crit) -> list[DomainEvent]:
    # Первобытный удар друида 7 (К9.10): тип выбрал игрок в пункте атаки (решение 26)
    damage_type = info.primal
    if damage_type is None or not primal_ready(engine, ref, info):
        return []
    if engine.part(target_ref).status != "active":
        return []
    strike = (damage_type, "Первобытный удар", PRIMAL_STRIKE)
    return bonus_strike(engine, ref, (target_ref, crit), strike)


def strike_open(engine, ref, target_ref, feature) -> bool:
    # удар умения ещё доступен в этот свой ход; target_ref -- цель должна стоять
    if not engine.is_hero(ref):
        return False
    if feature not in hero_feature_ids(engine.heroes[ref], engine.registry):
        return False
    creature = engine.creature(ref)
    if not own_turn(engine, ref) or any(e.id == STRIKE_USED for e in creature.active_effects):
        return False
    return target_ref is None or engine.part(target_ref).status == "active"


def bonus_strike(engine, ref, hit, strike) -> list[DomainEvent]:
    # +1d8 удара умения; флаг «был в этот ход» до конца хода; hit = (цель, крит),
    # strike = (тип урона, подпись, id умения)
    target_ref, crit = hit
    damage_type, label, source = strike
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=STRIKE_USED, source=ref, kind="flag", expires=Expiry(kind="end_of_turn", owner=ref),
        )
    )
    rolled = roll_damage(
        engine, ref, STRIKE_DICE, 0, crit, label=f"Урон ({label})", damage_type=damage_type,
    )
    dealt = engine.damage(target_ref, rolled.total, damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    events = [attack_event(ref, target_ref, source, "spell", "auto", dealt.final)]
    return events + downed.after_damage(engine, target_ref, dealt, ref, crit=crit)


def potent_bonus(engine, ref, spell) -> list[tuple[str, int]]:
    # Мощное заклинательство: + мод. Мдр к урону заговора класса, в чьём меню оно выбрано
    if spell.level != 0 or not engine.is_hero(ref):
        return []
    hero = engine.heroes[ref]
    choices = hero.sheet.feature_choices
    classes = {cls for key, cls in POTENT_CLASSES.items() if POTENT in choices.get(key, [])}
    if spell_class(hero, engine.registry, spell.id) not in classes:
        return []
    return [("Мощное заклинательство", ability_mod(hero, "wis"))]
