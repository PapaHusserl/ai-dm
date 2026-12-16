from ai_dm.combat import downed
from ai_dm.combat.actions import rogue
from ai_dm.combat.actions.attack import attack_event, roll_damage
from ai_dm.combat.actions.cast_support import TARGETABLE
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.events import DomainEvent
from ai_dm.rules import wild_shape
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.healing import heal
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.rules.slots import free_circles, restore_slot, spend_slot

# Друид в бою (К5, П4): Дикий облик (Д4, решение 1), Помощь земли (Д6), Дикое возрождение (Д7).
# Облик -- rules/wild_shape.py (ActiveEffect "wild_shape"); пул -- resources["wild_shape"].
POOL = "wild_shape"
RESURGENCE = "wild_resurgence"
# флаг хода: ячейка -> заряд облика уже была в этом ходу
RESURGENCE_USED = "wild_resurgence_used"
LANDS_AID_RANGE_FT = 60
# кости Помощи земли по уровню друида
LANDS_AID_DICE = ((14, "4d6"), (10, "3d6"), (1, "2d6"))


def charges(engine, ref) -> int:
    found = engine.creature(ref).resources.get(POOL)
    return 0 if found is None else found.current


def in_form(engine, ref) -> bool:
    return engine.is_hero(ref) and wild_shape.form_id(engine.heroes[ref]) is not None


def beast(engine, ref):
    # статблок зверя облика или None
    if not in_form(engine, ref):
        return None
    return engine.registry.get("monster", wild_shape.form_id(engine.heroes[ref]))


def forms(engine, ref) -> list[str]:
    # известные формы, если облик можно принять сейчас
    if not rogue.has(engine, ref, POOL) or in_form(engine, ref) or charges(engine, ref) <= 0:
        return []
    return list(engine.heroes[ref].sheet.feature_choices.get("wild_shape_forms", []))


def shape(engine, ref, option) -> list[DomainEvent]:
    # бонусным действием: облик зверя, временные хиты = уровень друида (не складываются)
    hero = engine.heroes[ref]
    creature = hero.creature
    engine.part(ref).turn.bonus = False
    creature.resources[POOL].current -= 1
    monster = engine.registry.get("monster", option.params["form"])
    creature.active_effects.append(wild_shape.make_form(hero, monster, engine.world.clock.now_s))
    temp = hero.sheet.class_level("druid")
    if temp > creature.hp_temp:
        creature.hp_temp = temp
        creature.hp_temp_expires = None
    engine.log(
        f"{engine.name(ref)}: Дикий облик — {monster.name} (КД {monster.ac}, "
        f"временные хиты {creature.hp_temp})"
    )
    return []


def revert(engine, ref, option) -> list[DomainEvent]:
    engine.part(ref).turn.bonus = False
    end_form(engine, ref, "бонусным действием")
    return []


def end_form(engine, ref, reason) -> None:
    hero = engine.heroes[ref]
    effect = wild_shape.form_effect(hero)
    wild_shape.drop_form(hero)
    polymorphed = effect.id == wild_shape.POLYMORPH
    title = "Превращение" if polymorphed else "Дикий облик"
    engine.log(f"{engine.name(ref)}: {title} ({effect.params['name']}) кончается — {reason}")
    if polymorphed:
        # временные хиты облика пропадают, концентрация заклинателя кончается
        hero.creature.hp_temp = 0
        polymorph_ended(engine, effect.source)


def polymorph_ended(engine, caster) -> None:
    from ai_dm.rules.creatures import end_concentration

    creature = engine.creature(caster)
    if creature.concentration is not None \
            and creature.concentration.spell_id == wild_shape.POLYMORPH:
        end_concentration(creature)
        engine.drop_concentration_effects(caster)


def check(engine, ref) -> None:
    # 0 хитов, недееспособность или срок обрывают облик; Превращение -- и 0 временных хитов
    if not in_form(engine, ref):
        return
    creature = engine.creature(ref)
    effect = wild_shape.form_effect(engine.heroes[ref])
    if effect.id == wild_shape.POLYMORPH and creature.hp_temp <= 0:
        end_form(engine, ref, "временные хиты кончились")
    elif creature.hp_current <= 0:
        end_form(engine, ref, "0 хитов")
    elif "incapacitated" in {c.id for c in with_implied(creature)}:
        end_form(engine, ref, "недееспособен")
    elif effect.expires.kind == "seconds" and effect.expires.value <= engine.world.clock.now_s:
        end_form(engine, ref, "срок вышел")


def after_combat(engine) -> None:
    # вне боя Дикого облика нет (разведка и путь -- рассказом): облик кончается с боем;
    # Превращение держится концентрацией и вне боя (решение 10 К9)
    for ref in engine.heroes:
        effect = wild_shape.form_effect(engine.heroes[ref])
        if effect is not None and effect.id == wild_shape.FORM:
            end_form(engine, ref, "бой окончен")
        flags = engine.heroes[ref].creature.active_effects
        flags[:] = [e for e in flags if e.id != RESURGENCE_USED]


# Помощь земли (Д6)


def lands_aid_dice(engine, ref) -> str:
    level = engine.heroes[ref].sheet.class_level("druid")
    return next(dice for floor, dice in LANDS_AID_DICE if level >= floor)


def lands_aid_zones(engine, ref) -> list[str]:
    # зоны в 60 фт. с врагом, если есть заряд облика и действие
    if not rogue.has(engine, ref, "lands_aid") or charges(engine, ref) <= 0:
        return []
    p = engine.part(ref)
    result = []
    for zone in engine.state.zones:
        if range_band_ft(distance(engine.state.zones, p.zone_id, zone.id)) > LANDS_AID_RANGE_FT:
            continue
        if any(
            q.side != p.side and q.zone_id == zone.id and engine.is_capable(q.ref)
            for q in engine.state.participants
        ):
            result.append(zone.id)
    return result


def heal_target(engine, ref, zone_id) -> str | None:
    # раненый союзник (или сам) в зоне с наименьшей долей хитов
    side = engine.part(ref).side
    hurt = [
        q.ref for q in engine.state.participants
        if q.side == side and q.zone_id == zone_id and q.status in ("active", "down")
        and engine.creature(q.ref).hp_current < engine.creature(q.ref).hp_max
    ]
    if not hurt:
        return None
    return min(hurt, key=lambda r: engine.creature(r).hp_current / engine.creature(r).hp_max)


def lands_aid(engine, ref, option) -> list[DomainEvent]:
    # действием Магия: заряд облика; враги в зоне -- спас Тел, 2к6 некротического (успех --
    # половина); один союзник в зоне лечится на 2к6
    hero = engine.heroes[ref]
    zone_id = option.params["zone"]
    engine.part(ref).turn.action = False
    hero.creature.resources[POOL].current -= 1
    engine.log(f"{engine.name(ref)}: Помощь земли")
    dice = lands_aid_dice(engine, ref)
    total = roll_damage(
        engine, ref, dice, 0, False, label="Урон (Помощь земли)", damage_type="necrotic"
    ).total
    dc = spell_save_dc(hero, engine.registry, class_id="druid")
    side = engine.part(ref).side
    events = []
    caught = [
        q.ref for q in engine.state.participants
        if q.side != side and q.zone_id == zone_id and q.status in TARGETABLE
    ]
    for target in caught:
        saved = engine.save(target, "con", dc).outcome == "success"
        dealt = engine.damage(target, total // 2 if saved else total, "necrotic")
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(target)}: {engine.hp_text(target)}")
        events.append(attack_event(ref, target, "lands_aid", "spell", "auto", dealt.final))
        events += downed.after_damage(engine, target, dealt, ref)
    events += lands_aid_heal(engine, ref, zone_id, dice)
    return events


def lands_aid_heal(engine, ref, zone_id, dice) -> list[DomainEvent]:
    target = heal_target(engine, ref, zone_id)
    if target is None:
        return []
    amount = roll_damage(engine, ref, dice, 0, False, label="Лечение (Помощь земли)").total
    healed = heal(engine.actor(target), amount)
    p = engine.part(target)
    if p.status == "down" and engine.creature(target).hp_current > 0:
        p.status = "active"
    engine.log(f"  {engine.name(target)} восстанавливает {healed}: {engine.hp_text(target)}")
    return []


# Дикое возрождение (Д7)


def slot_circles(engine, ref) -> list[int]:
    # ячейка -> заряд облика: раз в ход, когда зарядов нет
    if not rogue.has(engine, ref, RESURGENCE) or charges(engine, ref) > 0:
        return []
    if any(e.id == RESURGENCE_USED for e in engine.creature(ref).active_effects):
        return []
    return free_circles(engine.creature(ref).resources)


def can_make_slot(engine, ref) -> bool:
    # заряд облика -> ячейка 1 круга: раз за долгий отдых
    pool = engine.creature(ref).resources.get(RESURGENCE)
    return pool is not None and pool.current > 0 and charges(engine, ref) > 0


def resurgence(engine, ref, option) -> list[DomainEvent]:
    resources = engine.creature(ref).resources
    name = engine.name(ref)
    if option.params["mode"] == "to_charge":
        circle = option.params["circle"]
        spend_slot(resources, circle)
        resources[POOL].current += 1
        rogue.turn_flag(engine, ref, RESURGENCE_USED)
        engine.log(f"{name}: Дикое возрождение — ячейка {circle} круга → заряд облика")
        return []
    resources[POOL].current -= 1
    resources[RESURGENCE].current -= 1
    restore_slot(resources, 1)
    engine.log(f"{name}: Дикое возрождение — заряд облика → ячейка 1 круга")
    return []
