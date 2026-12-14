from fractions import Fraction

from ai_dm.combat import minions
from ai_dm.combat.actions import rogue
from ai_dm.combat.zone_effects import silenced
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, always_prepared, free_cast_pool, spell_save_dc
from ai_dm.rules.slots import spend_slot
from ai_dm.rules.spellcasting import usable_circles
from ai_dm.state.combat import Participant
from ai_dm.state.creature import ActiveEffect, AppliedCondition, CreatureState, Expiry
from ai_dm.state.hero import Minion

# Паладин в бою (К6, П3): Божественный канал (Божественное чувство, Священное оружие) и Призыв
# скакуна -- спутник (решение 2). Кара и Наложение рук -- paladin.py.
CHANNEL = "channel_divinity"
SENSE = "divine_sense"
SACRED = "sacred_weapon"
ABJURE = "abjure_foes"
# испуг Отвержения -- минута
ABJURE_ROUNDS = 10
# Божественное чувство и Священное оружие -- 10 минут
TEN_MINUTES_S = 600
SENSE_FT = 60
SENSED = ("fiend", "celestial", "undead")
STEED_SPELL = "find_steed"
STEED = "otherworldly_steed"


def channel_left(engine, ref) -> int:
    pool = engine.creature(ref).resources.get(CHANNEL)
    return 0 if pool is None else pool.current


def has_effect(engine, ref, effect_id) -> bool:
    return any(e.id == effect_id for e in engine.creature(ref).active_effects)


def channel_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    if not rogue.has(engine, ref, "paladin_channel_divinity") or channel_left(engine, ref) <= 0:
        return []
    left = channel_left(engine, ref)
    result = []
    if engine.part(ref).turn.bonus and not has_effect(engine, ref, SENSE):
        result.append(
            ActionOption(
                id=SENSE, kind=SENSE, label=f"Божественное чувство (канал, осталось {left})",
                cost="bonus",
            )
        )
    if abjure_ready(engine, ref):
        result.append(
            ActionOption(
                id=ABJURE, kind=ABJURE, label=f"Отвержение врагов (канал, осталось {left})",
                cost="action",
            )
        )
    if sacred_ready(engine, ref):
        for kind, word in (("radiant", "излучение"), ("normal", "урон оружия")):
            result.append(
                ActionOption(
                    id=f"{SACRED}:{kind}", kind=SACRED,
                    label=f"Священное оружие: {word} (канал, осталось {left})",
                    params={"damage": kind}, cost="free",
                )
            )
    return result


def sacred_ready(engine, ref) -> bool:
    # умение, действие не потрачено, оружие ближнего боя в руке, оружие ещё не освящено
    if not rogue.has(engine, ref, SACRED) or not engine.part(ref).turn.action:
        return False
    weapon_id = engine.heroes[ref].equipped.main_hand
    if weapon_id is None or engine.registry.get("weapon", weapon_id).kind != "melee":
        return False
    return not has_effect(engine, ref, SACRED)


def divine_sense(engine, ref, option) -> list[DomainEvent]:
    # бонусным: 10 минут знать исчадий, небожителей и нежить в 60 фт.
    engine.part(ref).turn.bonus = False
    engine.creature(ref).resources[CHANNEL].current -= 1
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=SENSE, source=ref, kind="flag",
            expires=Expiry(kind="seconds", value=engine.world.clock.now_s + TEN_MINUTES_S),
        )
    )
    zones = engine.state.zones
    here = engine.part(ref).zone_id
    found = [
        f"{engine.name(q.ref)} ({sorted(engine.tags(q.ref) & set(SENSED))[0]})"
        for q in engine.state.participants
        if q.status in ("active", "down", "surrendered") and engine.tags(q.ref) & set(SENSED)
        and range_band_ft(distance(zones, here, q.zone_id)) <= SENSE_FT
    ]
    engine.log(f"{engine.name(ref)}: Божественное чувство — {', '.join(found) or 'никого'}")
    return []


def sacred_weapon(engine, ref, option) -> list[DomainEvent]:
    # без действия, перед атакой: канал -> 10 минут + мод. Хар (не меньше 1) к атакам оружием
    # ближнего боя в руке, урон излучением по выбору
    engine.creature(ref).resources[CHANNEL].current -= 1
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=SACRED, source=ref, kind="flag",
            params={"weapon": engine.heroes[ref].equipped.main_hand,
                    "damage": option.params["damage"]},
            expires=Expiry(kind="seconds", value=engine.world.clock.now_s + TEN_MINUTES_S),
        )
    )
    engine.log(f"{engine.name(ref)}: Священное оружие — клинок светится")
    return []


def sacred_info(engine, ref, info) -> None:
    # атака освящённым оружием: + мод. Хар к броску, урон излучением (если выбран)
    if not engine.is_hero(ref) or info.weapon_id is None or info.kind != "melee":
        return
    found = [e for e in engine.creature(ref).active_effects if e.id == SACRED]
    if not found or found[0].params["weapon"] != info.weapon_id:
        return
    bonus = max(1, ability_mod(engine.heroes[ref], "cha"))
    info.bonus += bonus
    info.bonus_parts = [*info.bonus_parts, ("Священное оружие", bonus)]
    if found[0].params["damage"] == "radiant":
        info.damage_type = "radiant"


# Отвержение врагов (паладин 9, решения 17–18 К8)

def abjure_ready(engine, ref) -> bool:
    return rogue.has(engine, ref, ABJURE) and engine.part(ref).turn.action


def danger(engine, ref) -> tuple:
    # опасность цели: CR монстра (герой -- 0), затем текущие HP
    cr = Fraction(engine.monster(ref).cr) if engine.monster_of(ref) else Fraction(0)
    return (cr, engine.creature(ref).hp_current)


def abjure_targets(engine, ref) -> list[str]:
    # враги в 60 фт., не больше мод. Хар (не меньше 1), сильнейшие первыми
    zones = engine.state.zones
    me = engine.part(ref)
    found = [
        q.ref for q in engine.state.participants
        if q.side != me.side and q.status == "active"
        and range_band_ft(distance(zones, me.zone_id, q.zone_id)) <= SENSE_FT
    ]
    found.sort(key=lambda one: danger(engine, one), reverse=True)
    return found[: max(1, ability_mod(engine.heroes[ref], "cha"))]


def abjure_foes(engine, ref, option) -> list[DomainEvent]:
    # действием: спасбросок Мдр, провал -- испуг на 10 раундов или до урона (downed.UNTIL_DAMAGE)
    engine.part(ref).turn.action = False
    engine.creature(ref).resources[CHANNEL].current -= 1
    dc = spell_save_dc(engine.heroes[ref], engine.registry, class_id="paladin")
    engine.log(f"{engine.name(ref)}: Отвержение врагов")
    for target_ref in abjure_targets(engine, ref):
        name = engine.name(target_ref)
        if engine.save(target_ref, "wis", dc).outcome == "success":
            engine.log(f"Отвержение врагов: {name} устоял")
            continue
        fear = AppliedCondition(
            id="frightened", source=ABJURE, expires=Expiry(kind="rounds", value=ABJURE_ROUNDS),
        )
        if engine.impose(target_ref, fear):
            engine.log(f"Отвержение врагов: {name} в ужасе")
    return []


def abjure_turn(engine, ref) -> None:
    # испуганный Отвержением: без бонусного; в зоне паладина -- только движение, иначе -- действие
    creature = engine.creature(ref)
    if not any(c.id == "frightened" and c.source == ABJURE for c in creature.conditions):
        return
    turn = engine.part(ref).turn
    turn.bonus = False
    here = engine.part(ref).zone_id
    near = any(
        q.zone_id == here and q.status == "active" and rogue.has(engine, q.ref, ABJURE)
        for q in engine.state.participants if engine.is_hero(q.ref)
    )
    if near:
        turn.action = False
        engine.log(f"Отвержение врагов: {engine.name(ref)} только бежит")
    else:
        turn.move = 0
        engine.log(f"Отвержение врагов: {engine.name(ref)} не двигается с места")


# Верный скакун

def steed_choices(engine, ref) -> list[tuple[int, bool]]:
    # (круг, даром): действием, Призыв скакуна подготовлен
    if not engine.is_hero(ref) or not engine.part(ref).turn.action or silenced(engine, ref):
        return []
    hero = engine.heroes[ref]
    if STEED_SPELL not in always_prepared(hero, engine.registry) + hero.sheet.all_prepared():
        return []
    spell = engine.registry.get("spell", STEED_SPELL)
    result = []
    pool = free_cast_pool(hero, engine.registry, STEED_SPELL)
    if pool is not None and hero.creature.resources[pool].current > 0:
        result.append((spell.level, True))
    return result + [(circle, False) for circle in usable_circles(hero, spell)]


def steed_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    return [
        ActionOption(
            id=f"find_steed:{'free' if free else circle}", kind="find_steed",
            label=f"Призыв скакуна ({'даром' if free else f'ячейка {circle} круга'})",
            params={"circle": circle, "free": free},
        )
        for circle, free in steed_choices(engine, ref)[:2]
    ]


def find_steed(engine, ref, option) -> list[DomainEvent]:
    # действием: скакун встаёт рядом и ходит сразу после героя; прежний исчезает
    from ai_dm.combat.controllers import EngineTactics

    hero = engine.heroes[ref]
    engine.part(ref).turn.action = False
    if option.params["free"]:
        hero.creature.resources[free_cast_pool(hero, engine.registry, STEED_SPELL)].current -= 1
    else:
        spend_slot(hero.creature.resources, option.params["circle"])
    dismiss(engine, hero)
    monster = engine.registry.get("monster", STEED)
    hero.minions.append(
        Minion(monster_id=STEED, spell_id=STEED_SPELL, hp_current=monster.hp, until_s=None)
    )
    steed_ref = minions.minion_ref(len(hero.minions) - 1, STEED)
    me = engine.part(ref)
    engine.state.participants.append(
        Participant(
            ref=steed_ref, side=me.side, group_id=me.group_id, zone_id=me.zone_id,
            initiative=me.initiative, controller="engine", monster_id=STEED, name=monster.name,
            creature=CreatureState(hp_current=monster.hp, hp_max=monster.hp),
        )
    )
    order = engine.state.initiative_order
    order.insert(order.index(ref) + 1, steed_ref)
    engine.controllers[steed_ref] = EngineTactics(engine)
    engine.log(f"{engine.name(ref)}: Призыв скакуна — {monster.name} рядом")
    return []


def dismiss(engine, hero) -> None:
    # повторный призыв: прежний скакун исчезает (участник -- выбывает)
    for index, minion in enumerate(hero.minions):
        if minion.spell_id != STEED_SPELL:
            continue
        old = minions.minion_ref(index, minion.monster_id)
        for p in engine.state.participants:
            if p.ref == old and p.status == "active":
                p.status = "fled"
                engine.log(f"  {p.name} исчезает")
        minion.hp_current = 0
