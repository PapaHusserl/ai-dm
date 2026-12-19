# Благословенные удары жреца 7 (К9.9): Божественный удар -- раз в свой ход +1d8 к попаданию
# оружием, излучение или некротический (решение 22); Мощное заклинательство -- + мод. Мдр к урону
# заговора жреца. Общий код с Первобытным ударом друида (К9.10).
from ai_dm.combat import downed
from ai_dm.combat.actions.attack import attack_event, roll_damage
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, hero_feature_ids, spell_class
from ai_dm.state.creature import ActiveEffect, Expiry

DIVINE_STRIKE = "divine_strike"
STRIKE_USED = "divine_strike_used"
STRIKE_DICE = "1d8"
# излучение, а если цель к нему устойчива -- некротический (решение 22)
STRIKE_TYPES = ("radiant", "necrotic")
POTENT = "potent_spellcasting"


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
    if not engine.is_hero(ref) or info.weapon_id is None or info.action is not None:
        return []
    if DIVINE_STRIKE not in hero_feature_ids(engine.heroes[ref], engine.registry):
        return []
    creature = engine.creature(ref)
    if not own_turn(engine, ref) or any(e.id == STRIKE_USED for e in creature.active_effects):
        return []
    if engine.part(target_ref).status != "active":
        return []
    creature.active_effects.append(
        ActiveEffect(
            id=STRIKE_USED, source=ref, kind="flag", expires=Expiry(kind="end_of_turn", owner=ref),
        )
    )
    damage_type = strike_type(engine, target_ref)
    rolled = roll_damage(
        engine, ref, STRIKE_DICE, 0, crit, label="Урон (Божественный удар)",
        damage_type=damage_type,
    )
    dealt = engine.damage(target_ref, rolled.total, damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    events = [attack_event(ref, target_ref, DIVINE_STRIKE, "spell", "auto", dealt.final)]
    return events + downed.after_damage(engine, target_ref, dealt, ref, crit=crit)


def potent_bonus(engine, ref, spell) -> list[tuple[str, int]]:
    # Мощное заклинательство: + мод. Мдр к урону заговора жреца
    if spell.level != 0 or not engine.is_hero(ref):
        return []
    hero = engine.heroes[ref]
    if POTENT not in hero_feature_ids(hero, engine.registry):
        return []
    if spell_class(hero, engine.registry, spell.id) != "cleric":
        return []
    return [("Мощное заклинательство", ability_mod(hero, "wis"))]
