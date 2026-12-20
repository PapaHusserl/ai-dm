from ai_dm.combat import (
    downed,
    flight,
    mastery,
    mirror,
    monster_traits,
    sanctuary,
    size,
    sneak,
    thrown,
)
from ai_dm.combat.actions import (
    barbarian,
    bard,
    brutal,
    features,
    hunter_tactics,
    monk,
    monk_auto,
    rebuke,
    rogue,
    shield,
    shillelagh,
)
from ai_dm.combat.ammo import spend as spend_ammo
from ai_dm.combat.controllers import is_quarreling, quarrel_targets
from ai_dm.combat.zone_effects import zone_notes
from ai_dm.combat.zones import cover_dc_bonus, distance, range_band_ft
from ai_dm.core.dice import parse_dice, roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules import wild_shape
from ai_dm.rules.creatures import end_concentration, live_effects
from ai_dm.rules.damage import DamageResult
from ai_dm.rules.derived import (
    ability_modifier,
    attack_bonus,
    attack_parts,
    damage_bonus,
    damage_parts,
    hero_effects,
    hero_feature_ids,
    improvised_attack,
    pact_blade,
    unarmed_attack,
    weapon_ability,
)
from ai_dm.rules.inventory import equip
from ai_dm.rules.rage import damage_bonus as rage_damage_bonus
from ai_dm.rules.roll_pipeline import DAMAGE_TYPE_WORDS, RollRequest, roll
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry


class AttackInfo:
    # одна атака участника: оружие героя или действие монстра
    def __init__(
        self, id, kind, bonus, dice, damage_bonus, damage_type, weapon_id=None,
        advantage_dice=None, range_normal_ft=None, range_long_ft=None, name="",
        bonus_parts=None, damage_parts=None, action=None, grip=None,
    ):
        self.id = id
        self.kind = kind
        self.bonus = bonus
        self.dice = dice
        self.damage_bonus = damage_bonus
        self.damage_type = damage_type
        # только у героя: id оружия (для мастерства)
        self.weapon_id = weapon_id
        # только у монстра: добавка к урону при броске атаки с преимуществом
        self.advantage_dice = advantage_dice
        self.range_normal_ft = range_normal_ft
        self.range_long_ft = range_long_ft
        # название оружия/действия и слагаемые бонусов (для строк броска)
        self.name = name
        self.bonus_parts = bonus_parts or []
        self.damage_parts = damage_parts or []
        # только у монстра: действие из статблока (доп. урон, эффект при попадании)
        self.action = action
        # только у героя: хват оружия -- two_handed (двумя руками), off_hand (вторая рука),
        # thrown (бросок); None -- обычная атака одной рукой
        self.grip = grip
        # доп. урон этой атаки от заклинания (Верный удар): [(название, эффект extra_damage)]
        self.extra = []
        # только у героя: тип урона Первобытного удара, выбранный в пункте атаки (К9.10)
        self.primal = None
        # только у героя: атака Силой (ярость, Безрассудная атака, Неистовство)
        self.strength = False
        # только у героя: характеристика, выбранная Боевыми искусствами монаха (str | dex)
        self.ability = None


def split_dice(expr: str) -> tuple[str, int]:
    # "1d6+2" -> ("1d6", 2)
    parsed = parse_dice(expr)
    return f"{parsed.count}d{parsed.sides}", parsed.modifier


def action_id(name: str) -> str:
    return name.lower().replace(" ", "_")


def weapon_info(engine, hero, weapon_id, grip=None) -> AttackInfo:
    # атака оружием героя: grip thrown -- бросок, off_hand -- вторая рука; универсальное оружие
    # бьёт большей костью, когда левая рука свободна (нет щита и оружия), и держится двумя руками
    weapon = engine.registry.get("weapon", weapon_id)
    free_hand = hero.equipped.shield is None and hero.equipped.off_hand is None
    dice = weapon.damage_dice
    if grip is None and "versatile" in weapon.properties and free_hand:
        dice, grip = weapon.versatile_dice or dice, "two_handed"
    if grip is None and "two_handed" in weapon.properties and weapon.kind == "melee":
        grip = "two_handed"
    thrown = grip == "thrown"
    return AttackInfo(
        f"{weapon_id}_thrown" if thrown else weapon_id,
        "ranged" if thrown else weapon.kind, attack_bonus(hero, engine.registry, weapon_id),
        dice, damage_bonus(hero, engine.registry, weapon_id, grip == "off_hand"),
        weapon.damage_type, weapon_id=weapon_id,
        range_normal_ft=weapon.range_normal_ft, range_long_ft=weapon.range_long_ft,
        name=weapon.name.lower(), bonus_parts=attack_parts(hero, engine.registry, weapon_id),
        damage_parts=damage_parts(hero, engine.registry, weapon_id, grip == "off_hand"),
        grip=grip,
    )


def attacks_of(engine, ref) -> list[AttackInfo]:
    form = wild_shape.form_id(engine.heroes[ref]) if engine.is_hero(ref) else None
    if form is not None:
        # Дикий облик: атаки зверя из статблока (К5 Д4)
        return action_infos(engine.registry.get("monster", form).actions, False, [])
    if engine.is_hero(ref):
        hero = engine.heroes[ref]
        # любое своё оружие: оружие в руке первым, остальные из инвентаря
        weapon_ids = []
        if hero.equipped.main_hand is not None:
            weapon_ids.append(hero.equipped.main_hand)
        for entry in hero.inventory:
            if engine.registry.has("weapon", entry.item_id) and entry.item_id not in weapon_ids:
                weapon_ids.append(entry.item_id)
        result = []
        for weapon_id in weapon_ids:
            weapon = engine.registry.get("weapon", weapon_id)
            busy_hand = hero.equipped.shield is not None or hero.equipped.off_hand is not None
            two_handed = "two_handed" in weapon.properties
            if weapon_id != hero.equipped.main_hand and two_handed and busy_hand:
                continue
            result.append(weapon_info(engine, hero, weapon_id))
            if "thrown" in weapon.properties and weapon.kind == "melee":
                result.append(weapon_info(engine, hero, weapon_id, "thrown"))
        # безоружный и импровизированное оружие есть всегда (SRD 5.2)
        unarmed = unarmed_attack(hero, engine.registry)
        result.append(
            AttackInfo(
                "unarmed", "melee", unarmed[0], None, unarmed[2], "bludgeoning",
                name="безоружный удар", bonus_parts=unarmed[1], damage_parts=unarmed[3],
            )
        )
        strength, parts = improvised_attack(hero)
        result.append(
            AttackInfo(
                "improvised", "melee", strength, "1d4", strength, "bludgeoning",
                name="импровизированное оружие", bonus_parts=parts, damage_parts=parts,
            )
        )
        result.append(
            AttackInfo(
                "improvised_thrown", "ranged", strength, "1d4", strength, "bludgeoning",
                range_normal_ft=20, range_long_ft=60, name="бросок подручного предмета",
                bonus_parts=parts, damage_parts=parts,
            )
        )
        for info in result:
            monk.martial(engine, ref, info)
            shillelagh.apply(engine, ref, info)
            strength_mark(engine, ref, info)
        return result
    all_lost, lost = lost_weapons(engine, ref)
    result = action_infos(engine.monster(ref).actions, all_lost, lost)
    # бить нечем (оружие отобрано, естественных атак нет): кулак
    if (all_lost or lost) and not result:
        result += monster_unarmed(engine, ref)
    return result


def stat_block(engine, ref):
    # статблок участника: монстр, зверь Дикого облика героя; герой без облика -- None
    if engine.is_hero(ref):
        form = wild_shape.form_id(engine.heroes[ref])
        return None if form is None else engine.registry.get("monster", form)
    return engine.monster(ref)


def action_infos(actions, all_lost, lost) -> list[AttackInfo]:
    # атаки действий статблока; отобранное оружие (lost, all_lost) -- без них
    result = []
    for action in actions:
        if action.attack_bonus is None or action.damage_dice is None:
            continue
        if action.weapon_id is not None and (all_lost or action.weapon_id in lost):
            continue
        dice, bonus = split_dice(action.damage_dice)
        result.append(
            AttackInfo(
                action_id(action.name), action.kind, action.attack_bonus, dice, bonus,
                action.damage_type or "bludgeoning", advantage_dice=action.advantage_damage_dice,
                range_normal_ft=action.range_normal_ft, range_long_ft=action.range_long_ft,
                name=action.name.lower(), bonus_parts=[("бонус атаки", action.attack_bonus)],
                damage_parts=[("", bonus)], action=action,
            )
        )
    return result


def hero_attack_ability(engine, ref, info) -> str | None:
    # характеристика атаки героя: своя у атаки, иначе по оружию; безоружный и подручное -- Сила
    if ref not in engine.heroes:
        return None
    if info.ability is not None:
        return info.ability
    if info.weapon_id is None:
        return "str"
    return weapon_ability(engine.heroes[ref], engine.registry.get("weapon", info.weapon_id))


def strength_mark(engine, ref, info) -> None:
    # атака Силой: оружие по своей характеристике, безоружный и подручное -- всегда; в ярости
    # к урону такой атаки -- бонус ярости
    hero = engine.heroes[ref]
    info.strength = hero_attack_ability(engine, ref, info) == "str"
    if info.strength and barbarian.raging(engine, ref):
        bonus = rage_damage_bonus(hero)
        info.damage_bonus += bonus
        info.damage_parts = [*info.damage_parts, ("Ярость", bonus)]


def lost_weapons(engine, ref) -> tuple[bool, list[str]]:
    # (отключены ли все оружейные действия, id отобранного оружия); флаг без weapon_id --
    # старый сейв, тогда отключены все оружейные действия
    flags = [e for e in engine.creature(ref).active_effects if e.id == "disarmed"]
    all_lost = any("weapon_id" not in e.params for e in flags)
    lost = [e.params["weapon_id"] for e in flags if "weapon_id" in e.params]
    # equipment задан -- оружия действий, которого в нём нет, у существа нет
    worn = engine.equipment(ref) if engine.monster_of(ref) else None
    if worn is not None:
        for action in engine.monster(ref).actions:
            weapon_id = action.weapon_id
            if weapon_id is not None and weapon_id not in worn.weapons and weapon_id not in lost:
                lost.append(weapon_id)
    return all_lost, lost


def monster_unarmed(engine, ref) -> list[AttackInfo]:
    # оружие отобрано: гуманоид бьёт кулаком, 1 + Сила, мастерство по конфигу
    monster = engine.monster(ref)
    if monster.creature_type not in engine.cfg.disarm.unarmed_types:
        return []
    strength = ability_modifier(monster.abilities["str"])
    proficiency = engine.cfg.disarm.unarmed_proficiency
    return [
        AttackInfo(
            "unarmed", "melee", strength + proficiency, None, max(0, 1 + strength),
            "bludgeoning", name="безоружный удар",
            bonus_parts=[("Сил", strength), ("мастерство", proficiency)],
            damage_parts=[("", 1), ("Сил", strength)],
        )
    ]


def attack_targets(engine, ref) -> list[str]:
    # враги другой стороны: боеспособные и лежащие; поссорившийся бьёт только своих
    if is_quarreling(engine, ref):
        return quarrel_targets(engine, ref)
    side = engine.part(ref).side
    return [p.ref for p in engine.state.participants if p.side != side and engine.targetable(p.ref)]


def base_advantage(engine, ref, target_ref, info) -> str | None:
    # None -- атаковать нельзя; иначе "normal" или "disadvantage"
    from ai_dm.combat import barriers

    if barriers.blocks_attack(engine, ref, target_ref, info):
        return None
    steps = distance(engine.state.zones, engine.part(ref).zone_id, engine.part(target_ref).zone_id)
    if info.kind == "melee":
        # поднятого Левитацией в ближнем бою не достать (и он не достанет)
        if steps == 0 and not flight.levitating(engine, ref, target_ref):
            return "normal"
        return None
    band = range_band_ft(steps)
    if band <= (info.range_normal_ft or 0):
        advantage = "normal"
    elif info.range_long_ft is not None and band <= info.range_long_ft:
        advantage = "disadvantage"
    else:
        return None
    if engine.enemy_nearby(ref):
        advantage = "disadvantage"
    return advantage


def base_label(engine, ref, target_ref, info) -> str:
    # откуда базовая помеха: «дальность», «враг рядом»
    if info.kind == "melee":
        return ""
    steps = distance(engine.state.zones, engine.part(ref).zone_id, engine.part(target_ref).zone_id)
    labels = []
    if range_band_ft(steps) > (info.range_normal_ft or 0):
        labels.append("дальность")
    if engine.enemy_nearby(ref):
        labels.append("враг рядом")
    return ", ".join(labels)


def reveal(engine, ref) -> None:
    # скрытность кончается с первой атакой или заклинанием
    creature = engine.creature(ref)
    hidden = [
        c for c in creature.conditions
        if c.id == "invisible" and c.source in ("hidden", "invisibility")
    ]
    if not hidden:
        return
    creature.conditions = [c for c in creature.conditions if c not in hidden]
    engine.log(f"  {engine.name(ref)} больше не скрыт")
    # Невидимость кончается целиком, с ней и концентрация заклинателя
    for condition in hidden:
        if condition.expires is not None and condition.expires.kind == "concentration":
            owner = condition.expires.owner
            end_concentration(engine.creature(owner))
            engine.drop_concentration_effects(owner)
            name = engine.registry.get("spell", condition.source).name
            engine.log(f"  {name} кончается")


def attack_tags(engine, ref, target_ref) -> dict:
    # «вплотную» = та же зона; укрытие цели работает только из другой зоны
    own = engine.part(ref).zone_id
    other = engine.part(target_ref).zone_id
    tags = {"melee": True}
    if own != other:
        zone = [z for z in engine.state.zones if z.id == other][0]
        own_zone = [z for z in engine.state.zones if z.id == own][0]
        tags = {"melee": False, "cover": cover_dc_bonus(zone)}
        height = own_zone.elevation - zone.elevation
        if height != 0:
            tags["height"] = height
    if monster_traits.pack_ally(engine, ref, target_ref) is not None:
        tags["pack"] = True
    return tags


def spell_disadvantage(engine, ref, target_ref) -> list[str]:
    # помеха от заклинаний: туман, Тьма, Ледяной шторм в зоне цели или атакующего (Р18), Магический
    # круг вокруг цели, защита цели от существ с тегами атакующего (Защита от зла и добра)
    notes = zone_notes(engine, ref, target_ref)
    tags = engine.tags(ref)
    for effect in engine.creature(target_ref).active_effects:
        if effect.kind == "ward" and tags & set(effect.params["tags"].split(",")):
            notes.append(engine.registry.get("spell", effect.id).name)
    return notes


def roll_attack(
    engine, ref, target_ref, bonus, base_adv, label="", parts=None, dc=None, dc_note="",
    base_note="", strength=False, ability=None, brutal=False
):
    if dc is None:
        dc = engine.armor_class(target_ref)
    notes = spell_disadvantage(engine, ref, target_ref)
    if notes:
        base_adv = {"normal": "disadvantage", "advantage": "normal"}.get(base_adv, base_adv)
        base_note = ", ".join([n for n in [base_note] + notes if n])
    tags = attack_tags(engine, ref, target_ref)
    if strength:
        tags["strength"] = True
    if brutal:
        tags["brutal"] = True
    request = RollRequest(
        kind="attack", actor=engine.actor(ref), actor_id=ref, target=engine.actor(target_ref),
        target_id=target_ref, tags=tags, base_adv=base_adv,
        bonus=bonus, dc=dc, now_s=engine.world.clock.now_s,
        label=label, bonus_parts=parts or [], dc_note=dc_note, base_adv_label=base_note,
        ability=ability,
    )
    result = roll(request, engine.rng, engine.registry, modifiers=engine.modifiers)
    engine.log(f"{engine.name(ref)} -> {engine.name(target_ref)}: {result.log.text}")
    bard.cut_attack(engine, ref, result, dc)
    shield.react(engine, target_ref, result, dc)
    if not rogue.defer_reveal(engine, ref):
        reveal(engine, ref)
    return result


def roll_damage(
    engine, ref, dice, bonus, crit, weapon=False, label="", parts=None, damage_type="",
    two_handed=False, empowered=False,
):
    tags = {"crit": crit, "weapon": weapon, "two_handed": two_handed}
    if empowered:
        tags["empowered"] = True
    if ref in engine.state.savage_used:
        tags["savage_attacker_used"] = True
    request = RollRequest(
        kind="damage", actor=engine.actor(ref), actor_id=ref, dice=dice, bonus=bonus, tags=tags,
        label=label, bonus_parts=parts or [], damage_type=damage_type,
    )
    result = roll(request, engine.rng, engine.registry, modifiers=engine.modifiers)
    if weapon and result.rerolls:
        engine.state.savage_used.append(ref)
    engine.log(f"  {result.log.text}")
    return result


def attack_event(ref, target_ref, weapon, mode, outcome, damage) -> DomainEvent:
    data = {
        "attacker": ref, "target": target_ref, "weapon": weapon, "mode": mode,
        "outcome": outcome, "damage": damage,
    }
    return DomainEvent(type="attack", data=data)


def fixed_damage(engine, info) -> int:
    # урон без костей (безоружный удар): 1 + Сила, не ниже 0; крит ничего не удваивает
    text = ""
    for label, value in info.damage_parts:
        if text == "":
            text = str(value)
            continue
        sign = "-" if value < 0 else "+"
        text += f" {sign} {abs(value)}"
        if label:
            text += f" {label}"
    word = DAMAGE_TYPE_WORDS[info.damage_type]
    engine.log(f"  Урон ({info.name}): {text} = {info.damage_bonus} {word}")
    return info.damage_bonus


def colossus_damage(engine, ref, target_ref, crit, damage_type) -> int:
    # Убийца колоссов: тип урона оружия; раз в ход (флаг сбрасывается в начале любого хода)
    if not engine.is_hero(ref):
        return 0
    target = engine.creature(target_ref)
    turn = engine.part(ref).turn
    wounded = target.hp_current < target.hp_max
    for effect in hero_effects(engine.heroes[ref], engine.registry):
        if effect.type != "extra_damage" or effect.when != "target_wounded":
            continue
        if wounded and not turn.colossus_used:
            turn.colossus_used = True
            label = engine.registry.get("feature", "colossus_slayer").name
            return roll_damage(
                engine, ref, effect.dice, 0, crit, label=label, damage_type=damage_type
            ).total
    return 0


def frenzy_damage(engine, ref, info, crit) -> int:
    # Неистовство берсерка: к6 по бонусу ярости, тип урона оружия
    dice = barbarian.frenzy_dice(engine, ref, info)
    if dice is None:
        return 0
    label = engine.registry.get("feature", "frenzy").name
    return roll_damage(engine, ref, dice, 0, crit, label=label, damage_type=info.damage_type).total


def mark_damage(engine, ref, target_ref, crit, dealt):
    # Метка охотника: при любом попадании броском атаки отдельный урон силовым полем;
    # возвращает общий DamageResult (основной урон + Метка)
    if not engine.is_hero(ref):
        return dealt
    for effect in engine.creature(target_ref).active_effects:
        if effect.kind != "mark" or effect.source != ref:
            continue
        name = engine.registry.get("spell", effect.id).name
        rolled = roll_damage(
            engine, ref, effect.params["dice"], 0, crit, label=name,
            damage_type=effect.params["damage_type"],
        )
        extra = engine.damage(target_ref, rolled.total, effect.params["damage_type"])
        dealt = merge_damage(dealt, extra)
    return elemental_damage(engine, (ref, target_ref), crit, dealt)


# Малые элементали: тип доп. урона -- первый, к которому у цели нет сопротивления и иммунитета
ELEMENTAL_TYPES = ("acid", "cold", "fire", "lightning")


def elemental_type(engine, target_ref) -> str:
    if not engine.monster_of(target_ref):
        return ELEMENTAL_TYPES[0]
    monster = engine.monster(target_ref)
    guarded = set(monster.damage_resistances) | set(monster.damage_immunities)
    return next((t for t in ELEMENTAL_TYPES if t not in guarded), ELEMENTAL_TYPES[0])


def elemental_damage(engine, pair, crit, dealt):
    # Малые элементали: попадание по существу в зоне заклинателя (эманация 15 фт.)
    ref, target_ref = pair
    if engine.part(ref).zone_id != engine.part(target_ref).zone_id:
        return dealt
    for effect in engine.creature(ref).active_effects:
        if effect.kind != "elemental_strike":
            continue
        damage_type = elemental_type(engine, target_ref)
        name = engine.registry.get("spell", effect.id).name
        rolled = roll_damage(
            engine, ref, effect.params["dice"], 0, crit, label=name, damage_type=damage_type,
        )
        dealt = merge_damage(dealt, engine.damage(target_ref, rolled.total, damage_type))
    return dealt


def merge_damage(dealt, extra) -> DamageResult:
    return DamageResult(
        final=dealt.final + extra.final,
        temp_absorbed=dealt.temp_absorbed + extra.temp_absorbed,
        hp_lost=dealt.hp_lost + extra.hp_lost,
        was_down=dealt.was_down,
        dropped=dealt.dropped or extra.dropped,
        overkill=dealt.overkill + extra.overkill,
        raw=dealt.raw + extra.raw,
        notes=dealt.notes + extra.notes,
        damage_types=dealt.damage_types + extra.damage_types,
    )


def special_effects(engine, info, ammo) -> list[tuple[str, object]]:
    # эффекты оружия героя и выбранной стрелы: (название источника, эффект)
    result = list(info.extra)
    if info.weapon_id is not None and engine.registry.has("weapon", info.weapon_id):
        weapon = engine.registry.get("weapon", info.weapon_id)
        result += [(weapon.name, e) for e in weapon.effects]
    if ammo is not None:
        item = engine.registry.get("item", ammo)
        result += [(item.name, e) for e in item.effects]
    return result


def special_damage(engine, ref, target_ref, crit, dealt, effects):
    # доп. урон оружия и стрелы отдельными строками; vs -- только по целям с тегом
    for name, effect in effects:
        if effect.type != "extra_damage":
            continue
        if effect.vs and not set(effect.vs) & engine.tags(target_ref):
            continue
        rolled = roll_damage(
            engine, ref, effect.dice, 0, crit, label=name, damage_type=effect.damage_type
        )
        extra = engine.damage(target_ref, rolled.total, effect.damage_type)
        dealt = merge_damage(dealt, extra)
    return dealt


SIZES = ["tiny", "small", "medium", "large", "huge", "gargantuan"]


def target_size(engine, target_ref) -> str:
    # размер из вида героя или статблока монстра, сдвинутый Увеличением и Уменьшением
    if engine.is_hero(target_ref):
        species_id = engine.heroes[target_ref].sheet.species_id
        base = engine.registry.get("species", species_id).size
    else:
        base = engine.monster(target_ref).size
    shifted = SIZES.index(base) + size.step(engine, target_ref)
    return SIZES[max(0, min(shifted, len(SIZES) - 1))]


def weapon_rider(engine, ref, target_ref, info) -> None:
    # Опутывающий удар: заряд срабатывает на попадание оружием; безоружный удар -- не оружие
    if not engine.is_hero(ref) or info.id == "unarmed":
        return
    caster = engine.creature(ref)
    charges = [e for e in caster.active_effects if e.kind == "weapon_rider"]
    target = engine.creature(target_ref)
    if not charges or target.hp_current <= 0:
        return
    charge = charges[0]
    caster.active_effects.remove(charge)
    name = engine.registry.get("spell", charge.id).name
    params = charge.params
    engine.log(f"  {name}: лозы оплетают {engine.name(target_ref)}")
    # Большие и крупнее проходят спасбросок с преимуществом (SRD 5.2)
    base_adv = "normal"
    if SIZES.index(target_size(engine, target_ref)) >= SIZES.index("large"):
        base_adv = "advantage"
    saved = engine.save(target_ref, params["ability"], params["dc"], base_adv=base_adv)
    if saved.outcome == "success":
        engine.log(f"  {engine.name(target_ref)} стряхивает лозы, {name} кончается")
        end_concentration(caster)
        engine.drop_concentration_effects(ref)
        return
    expires = Expiry(kind="concentration", owner=ref)
    condition = AppliedCondition(id=params["condition"], source=ref, expires=expires)
    if not engine.impose(target_ref, condition):
        engine.log(f"  {name} кончается")
        end_concentration(caster)
        engine.drop_concentration_effects(ref)
        return
    target.active_effects.append(
        ActiveEffect(
            id=charge.id, source=ref, kind="ensnared",
            params={"dice": params["dice"], "damage_type": params["damage_type"],
                    "dc": params["dc"]},
            expires=expires,
        )
    )
    engine.log(f"  {engine.name(target_ref)} опутан")


def poison_immune(engine, target_ref) -> bool:
    # монстр или NPC со статблоком: иммунитет к состоянию «отравлен» или к урону ядом
    if not engine.monster_of(target_ref):
        return False
    monster = engine.monster(target_ref)
    return "poisoned" in monster.condition_immunities or "poison" in monster.damage_immunities


def sleep_arrow(engine, ref, target_ref, effect) -> None:
    # сонный яд: спасбросок Тел, провал -- отравлен и без сознания на срок в раундах
    name = engine.name(target_ref)
    if poison_immune(engine, target_ref):
        engine.log(f"  {name}: иммунитет к яду")
        return
    if engine.save(target_ref, "con", effect.dc).outcome == "success":
        engine.log(f"  {name} стряхивает сонный яд")
        return
    rounds = effect.duration_s // engine.cfg.time.round_s
    expires = Expiry(kind="rounds", value=rounds)
    engine.impose(target_ref, AppliedCondition(id="poisoned", source=ref, expires=expires))
    # отдельный срок: tick_rounds уменьшает value у каждого состояния
    engine.impose(
        target_ref,
        AppliedCondition(id="unconscious", source=ref, expires=expires.model_copy()),
    )
    engine.log(f"  {name}: отравлен, засыпает (без сознания до урона или {rounds} раундов)")


def arrow_conditions(engine, ref, target_ref, ammo, effects) -> None:
    # горение, замедление и сон от стрелы; на упавшую цель не накладываются
    if engine.creature(target_ref).hp_current <= 0:
        return
    target = engine.creature(target_ref)
    for _, effect in effects:
        if effect.type == "burn":
            target.active_effects.append(
                ActiveEffect(
                    id=ammo, source=ref, kind="burning",
                    params={"dice": effect.dice, "damage_type": effect.damage_type},
                    expires=Expiry(kind="start_of_turn", owner=target_ref),
                )
            )
            engine.log(f"  {engine.name(target_ref)} горит: ещё {effect.dice} огнём в начале хода")
        if effect.type == "slow":
            target.active_effects.append(
                ActiveEffect(
                    id=ammo, source=ref, kind="speed", params={"amount": -effect.value},
                    expires=Expiry(kind="end_of_turn", owner=target_ref),
                )
            )
            engine.log(
                f"  {engine.name(target_ref)}: скорость -{effect.value} фт "
                "до конца своего следующего хода"
            )
        if effect.type == "sleep":
            sleep_arrow(engine, ref, target_ref, effect)


def weapon_damage_mods(engine, ref) -> int:
    # заклинания на бьющем: +1 к урону оружием (Магическое оружие), −1d8 (Луч ослабления)
    total = 0
    now_s = engine.world.clock.now_s
    for effect in live_effects(engine.creature(ref), now_s):
        if effect.kind != "modifier" or effect.params.get("target") != "weapon_damage":
            continue
        change = effect.params.get("amount", 0)
        if "dice" in effect.params:
            rolled = roll_dice(effect.params["dice"], engine.rng).total
            change += -rolled if effect.params.get("mode") == "penalty" else rolled
        total += change
        name = engine.registry.get("spell", effect.id).name
        engine.log(f"  {engine.name(ref)}: {change:+d} к урону ({name})")
    return total


def brutal_effect(engine, ref, target_ref, info, base_adv) -> str | None:
    # Жестокий удар: метка тратится на атаку Силой без помехи (помеха гасит преимущество
    # Безрассудной -- отказываться не от чего, метка ждёт следующей атаки)
    if not brutal.ready(engine, ref, info):
        return None
    request = RollRequest(
        kind="attack", actor=engine.actor(ref), actor_id=ref, target=engine.actor(target_ref),
        target_id=target_ref, tags={**attack_tags(engine, ref, target_ref), "brutal": True},
        base_adv=base_adv, now_s=engine.world.clock.now_s,
    )
    mods = engine.modifiers.collect(request, engine.registry)
    hindered = base_adv == "disadvantage" or spell_disadvantage(engine, ref, target_ref)
    if hindered or any(m.disadvantage for m in mods):
        return None
    return brutal.spend(engine, ref)


def attack(
    engine, ref, target_ref, info, nonlethal=False, provoked=False, ammo=None
) -> list[DomainEvent]:
    # локальный импорт: paladin и retaliate импортируют этот модуль
    from ai_dm.combat import retaliate
    from ai_dm.combat.actions import blessed, pact_gifts, paladin, paladin_channel, warlock

    paladin_channel.sacred_info(engine, ref, info)
    base_adv = base_advantage(engine, ref, target_ref, info)
    effects = special_effects(engine, info, ammo)
    kinds = [e.type for _, e in effects]
    pierce = "pierce_armor" in kinds
    ac = engine.armor_class(target_ref, pierce, "ignore_magic_ac" in kinds)
    notes = []
    if pierce:
        notes.append("бронебойная")
    if ac != engine.armor_class(target_ref, pierce):
        notes.append("рассекает магические щиты")
    spend_ammo(engine, ref, info, ammo)
    base_adv, base_note = hunter_tactics.hinder(
        base_adv, base_label(engine, ref, target_ref, info),
        hunter_tactics.hindrance(engine, ref, target_ref, provoked),
    )
    strike = brutal_effect(engine, ref, target_ref, info, base_adv)
    result = roll_attack(
        engine, ref, target_ref, info.bonus, base_adv, info.name, info.bonus_parts, ac,
        ", ".join(notes), base_note, strength=info.strength,
        ability=hero_attack_ability(engine, ref, info),
        brutal=strike is not None,
    )
    barbarian.keep(engine, ref)
    if mirror.deflect(engine, target_ref, result):
        result.outcome = "miss"
    events = []
    if result.outcome in ("hit", "crit"):
        crit = result.outcome == "crit"
        features.athlete_crit(engine, ref, crit)
        info = monk_auto.empowered(engine, ref, target_ref, info)
        if info.dice is None:
            total = fixed_damage(engine, info)
        else:
            rolled = roll_damage(
                # атака зверя Дикого облика (action статблока) -- не оружие героя
                engine, ref, info.dice, info.damage_bonus, crit,
                engine.is_hero(ref) and info.action is None,
                label=f"Урон ({info.name})", parts=info.damage_parts,
                damage_type=info.damage_type, two_handed=info.grip == "two_handed",
            )
            total = rolled.total
        total += colossus_damage(engine, ref, target_ref, crit, info.damage_type)
        total += sneak.damage(engine, ref, target_ref, info, result)
        total += frenzy_damage(engine, ref, info, crit)
        if strike is not None:
            total += brutal.extra_damage(engine, crit)
        if result.advantage == "advantage" and info.advantage_dice is not None:
            total += roll_damage(
                engine, ref, info.advantage_dice, 0, crit, label=f"Урон ({info.name}, доп.)",
                damage_type=info.damage_type,
            ).total
        total = max(0, total + weapon_damage_mods(engine, ref))
        total = rogue.uncanny_dodge(engine, target_ref, total)
        total = bard.cut_damage(engine, ref, target_ref, total)
        total, deflected = monk_auto.deflect(engine, ref, target_ref, total, info)
        events += deflected
        dealt = engine.damage(target_ref, total, info.damage_type)
        dealt = mark_damage(engine, ref, target_ref, crit, dealt)
        dealt = special_damage(engine, ref, target_ref, crit, dealt, effects)
        rogue.resolve_pending(engine, ref, target_ref, dealt)
        dealt = monster_traits.extra_damage(engine, (ref, target_ref), crit, dealt, info)
        dealt = monster_traits.on_hit(engine, (ref, target_ref), info, dealt, provoked)
        engine.log_notes(dealt)
        engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
        events.append(
            attack_event(ref, target_ref, info.id, info.kind, result.outcome, dealt.final)
        )
        weapon_rider(engine, ref, target_ref, info)
        hunter_tactics.mark(engine, ref, target_ref)
        events += monk.after_hit(engine, ref, target_ref, info)
        events += downed.after_damage(
            engine, target_ref, dealt, ref, crit=crit, nonlethal=nonlethal
        )
        # после урона: сон от стрелы не снимается её же попаданием
        arrow_conditions(engine, ref, target_ref, ammo, effects)
        events += mastery.on_hit(engine, ref, target_ref, info, dealt.final, provoked)
        mastery.drop_tactic(engine, ref, info)
        events += rebuke.react(engine, target_ref, ref, dealt)
        events += retaliate.react(engine, target_ref, ref, info)
        if strike is not None:
            events += brutal.on_hit(engine, ref, target_ref, strike)
        if dealt.final > 0 and engine.is_hero(target_ref):
            events += barbarian.retaliate(engine, ref, target_ref)
        paladin.open_window(engine, ref, target_ref, info, crit)
        events += pact_gifts.lifedrinker(engine, ref, target_ref, info, crit)
        events += blessed.divine_strike(engine, ref, target_ref, info, crit)
        events += blessed.primal_strike(engine, ref, target_ref, info, crit)
        warlock.open_window(engine, ref, target_ref, info, crit)
        return events
    graze, graze_events = mastery.on_miss(engine, ref, target_ref, info)
    mastery.drop_tactic(engine, ref, info)
    events.append(attack_event(ref, target_ref, info.id, info.kind, "miss", graze))
    return events + graze_events


def extra_attack(engine, ref) -> bool:
    # Дополнительная атака; Жаждущий клинок колдуна -- с оружием договора в руке (К6 П4)
    hero = engine.heroes[ref]
    ids = hero_feature_ids(hero, engine.registry)
    if "extra_attack" in ids:
        return True
    weapon_id = hero.equipped.main_hand
    if "thirsting_blade" not in ids or weapon_id is None:
        return False
    registry = engine.registry
    return registry.has("weapon", weapon_id) and pact_blade(hero, registry.get("weapon", weapon_id))


def spend_attack(engine, ref) -> None:
    # одна атака из действия Атака: первая тратит действие, вторая (Доп. атака) -- attacks_left
    # остаток прежней Атаки тратится первым: Всплеск действий его не обнуляет
    turn = engine.part(ref).turn
    if turn.attacks_left <= 0 and turn.action:
        turn.action = False
        if engine.is_hero(ref) and extra_attack(engine, ref):
            turn.attacks_left = 1
    else:
        turn.attacks_left -= 1


def perform(engine, ref, option) -> list[DomainEvent]:
    spend_attack(engine, ref)
    if sanctuary.blocks(engine, ref, option.params["target"]):
        return []
    info = [i for i in attacks_of(engine, ref) if i.id == option.params["weapon"]][0]
    holds_other = engine.is_hero(ref) and engine.heroes[ref].equipped.main_hand != info.weapon_id
    if holds_other and info.weapon_id is not None:
        # достать оружие -- часть действия Атака
        equip(engine.heroes[ref], info.weapon_id, engine.registry)
    info.primal = option.params.get("primal")
    events = attack(
        engine, ref, option.params["target"], info, option.params["nonlethal"],
        ammo=option.params.get("ammo"),
    )
    rogue.settle_stealth(engine, ref)
    sanctuary.drop(engine, ref)
    if info.grip == "thrown":
        thrown.drop(engine, ref, info, option.params["target"])
    features.light_mark(engine, ref, info)
    features.horde_mark(engine, ref, info, option.params["target"])
    return events
