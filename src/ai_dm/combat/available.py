from pydantic import BaseModel, Field

from ai_dm.combat import (
    ammo,
    barriers,
    caster_options,
    disarm,
    flight,
    minions,
    offhand,
    shove,
    sneak,
    summons,
    tempo,
)
from ai_dm.combat.actions import (
    area_pick,
    barbarian,
    blessed,
    breath,
    brutal,
    cast,
    cleric,
    conjured,
    control,
    dispel_evil,
    druid,
    fighter,
    metamagic,
    monk,
    monk_focus,
    paladin,
    paladin_channel,
    parley,
    polymorph,
    rebuke,
    rogue,
    warlock,
)
from ai_dm.combat.actions.attack import (
    action_id,
    attack_targets,
    attacks_of,
    base_advantage,
    stat_block,
)
from ai_dm.combat.stealth import HIDE_DC, can_hide
from ai_dm.combat.zone_effects import barred, silenced
from ai_dm.content.models.common import DAMAGE_TYPE_WORDS, SKILLS
from ai_dm.rules import intervention, natural_recovery
from ai_dm.rules.death_saves import is_dying
from ai_dm.rules.derived import clock_text, free_cast_pool
from ai_dm.rules.hidden import trap_condition
from ai_dm.rules.inventory import (
    InventoryError,
    active_item_until,
    count_item,
    equip,
    find_item,
    item_totals,
)
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.rules.names import ABILITY_NAMES, SKILL_NAMES

# значения variants по-русски: тип урона (Цветной шар, Защита от энергии) и характеристика
VARIANT_WORDS = {
    "acid": "кислота", "cold": "холод", "fire": "огонь", "lightning": "молния", "poison": "яд",
    "thunder": "гром", "enlarge": "увеличить", "reduce": "уменьшить",
    **{key: name.lower() for key, name in ABILITY_NAMES.items()},
}


class ActionOption(BaseModel):
    id: str
    kind: str
    label: str
    params: dict = Field(default_factory=dict)
    # чем платит: action | bonus | move | free | reaction
    cost: str = "action"


COST_ORDER = ["action", "bonus", "move", "reaction", "free"]
# варианты смены экипировки: идут по номеру из окна inv, в меню и в списке рассказчика их нет
HIDDEN_KINDS = ("equip", "unequip")


def target_text(engine, target) -> str:
    # цель заклинания: участник, зона (область) или несколько союзников через запятую
    names = []
    for one in target.split(","):
        if "@" in one:
            # Телекинез: «цель@зона»
            who, where = one.split("@")
            names.append(f"{engine.name(who)} в {target_text(engine, where)}")
            continue
        zones = [z.name for z in engine.state.zones if z.id == one]
        names.append(zones[0] if zones else engine.name(one))
    return ", ".join(names)


def menu_targets(engine, ref) -> list[str]:
    # цели вариантов меню: у героя лежащих (status down, без сознания) нет, их добивает рассказчик
    targets = attack_targets(engine, ref)
    if not engine.is_hero(ref):
        return targets
    return [t for t in targets if engine.part(t).status != "down"]


def attack_options(engine, ref) -> list[ActionOption]:
    # Газообразная форма не атакует
    if flight.has(engine, ref, "gaseous"):
        return []
    # фамильяр не атакует (решение 9)
    if minions.is_familiar(engine, ref):
        return []
    result = []
    for info in [i for i in attacks_of(engine, ref) if ammo.can_shoot(engine, ref, i)]:
        stock = ammo.stock_text(engine, ref, info)
        verb = "Бросок" if info.grip == "thrown" else "Атака"
        for target_ref in menu_targets(engine, ref):
            if base_advantage(engine, ref, target_ref, info) is None:
                continue
            params = {
                "weapon": info.id, "target": target_ref, "mode": info.kind, "nonlethal": False,
            }
            result.append(
                ActionOption(
                    id=f"attack:{info.id}:{target_ref}", kind="attack",
                    label=f"{verb}: {info.name or info.id}{stock} → {engine.name(target_ref)}",
                    params=params,
                )
            )
            result += primal_options(engine, ref, info, params, result[-1])
            if info.kind == "melee" and engine.is_hero(ref):
                params = {**params, "nonlethal": True}
                result.append(
                    ActionOption(
                        id=f"attack:{info.id}:{target_ref}:nonlethal", kind="attack",
                        label="Оглушающая атака: "
                        f"{info.name or info.id} → {engine.name(target_ref)}",
                        params=params,
                    )
                )
    return result + ammo_options(engine, ref)


def primal_options(engine, ref, info, params, base) -> list[ActionOption]:
    # Первобытный удар (К9.10, решение 26): пункт атаки на каждый тип урона
    if not blessed.primal_ready(engine, ref, info):
        return []
    return [
        ActionOption(
            id=f"{base.id}:primal:{kind}", kind="attack",
            label=f"{base.label} (Первобытный удар: {DAMAGE_TYPE_WORDS[kind]})",
            params={**params, "primal": kind},
        )
        for kind in blessed.PRIMAL_TYPES
    ]


def special_ammo(engine, ref, weapon_id) -> list:
    # особые стрелы в инвентаре героя, которыми стреляется это оружие: [(предмет, сколько)]
    result = []
    for item_id, qty in item_totals(engine.heroes[ref]).items():
        found = find_item(engine.registry, item_id)
        if found is None or found[0] != "item" or weapon_id not in found[1].ammo_for:
            continue
        if qty > 0:
            result.append((found[1], qty))
    return result


def ammo_options(engine, ref) -> list[ActionOption]:
    # «Длинный лук -- зажигательная стрела (осталось 10)»: после обычных атак, чтобы
    # тактика авто-героя по умолчанию не тратила особые стрелы
    if not engine.is_hero(ref):
        return []
    result = []
    for info in attacks_of(engine, ref):
        if info.kind != "ranged" or info.weapon_id is None or info.grip == "thrown":
            continue
        weapon = engine.registry.get("weapon", info.id)
        for item, qty in special_ammo(engine, ref, info.id):
            for target_ref in menu_targets(engine, ref):
                if base_advantage(engine, ref, target_ref, info) is None:
                    continue
                params = {
                    "weapon": info.id, "target": target_ref, "mode": info.kind,
                    "nonlethal": False, "ammo": item.id,
                }
                label = (
                    f"Атака: {weapon.name.lower()} — {item.name.lower()} (осталось {qty}) "
                    f"→ {engine.name(target_ref)}"
                )
                result.append(
                    ActionOption(
                        id=f"attack:{info.id}:{target_ref}:ammo:{item.id}", kind="attack",
                        label=label, params=params,
                    )
                )
    return result


def multiattack_options(engine, ref) -> list[ActionOption]:
    # Мультиатака монстра: одно действие, предлагается, если хоть у одного шага есть цель;
    # замедленный её не делает
    block = stat_block(engine, ref)
    if block is None or tempo.active(engine, ref, "slow"):
        return []
    steps = block.multiattack
    weapons = [o.params["weapon"] for o in attack_options(engine, ref)]
    if any(action_id(step.action) in weapons for step in steps):
        return [ActionOption(id="multiattack", kind="multiattack", label="Мультиатака")]
    return []


def cast_options(engine, ref) -> list[ActionOption]:
    # в зоне Тишины и в Газообразной форме заклинаний нет
    # Неощутимое заклинание (метамагия) творится и в Тишине
    hushed = silenced(engine, ref) and not metamagic.subtle(engine, ref)
    if not engine.is_hero(ref) or hushed or flight.has(engine, ref, "gaseous"):
        return []
    # в ярости и в Диком облике колдовать нельзя
    if barbarian.raging(engine, ref) or druid.in_form(engine, ref):
        return []
    result = []
    turn = engine.part(ref).turn
    for spell in cast.castable_spells(engine, ref):
        # реакция и долгое сотворение (минуты, часы) в бою не предлагаются
        if spell.casting_time not in ("action", "bonus_action"):
            continue
        cost = spell_cost(engine, ref, spell, turn)
        if cost is not None:
            entries = spell_entries(engine, ref, spell, "bonus" if cost == "quick" else cost)
            result += metamagic.mark(entries, "quickened", cost == "quick")
    return result + intervention_options(engine, ref)


# Божественное вмешательство (К9.9): подменю из подготовленных жреца 1–5 круга, своим кругом
INTERVENTION = "divine_intervention"
# Естественное восстановление (К9.10): подменю заклинаний местности, своим кругом, без ячейки
NATURAL = "natural_recovery"


def intervention_options(engine, ref) -> list[ActionOption]:
    hero, registry = engine.heroes[ref], engine.registry
    if not engine.part(ref).turn.action:
        return []
    result = []
    if intervention.has(hero, registry) and intervention.left(hero):
        spells = [
            s for s in intervention.prepared(hero, registry)
            if intervention.fits(registry.get("spell", s))
        ]
        result += free_circle_options(engine, ref, spells, INTERVENTION, "divine")
    if natural_recovery.has(hero, registry) and natural_recovery.left(hero):
        spells = natural_recovery.offered(hero, registry)
        result += free_circle_options(engine, ref, spells, NATURAL, "natural")
    return result


def free_circle_options(engine, ref, spells, kind, flag) -> list[ActionOption]:
    # пункты каста без ячейки своим кругом: id kind:<spell>:<circle>:<target>, params[flag]
    result = []
    for spell_id in spells:
        spell = engine.registry.get("spell", spell_id)
        hits = cast.spell_kind(spell) in cast.HOSTILE_KINDS
        for target in cast.cast_targets(engine, ref, spell, spell.level):
            if hits and lying(engine, target):
                continue
            entries = circle_options(
                engine, spell, (spell.level, target), ([spell.level], None), "action"
            )
            result += [
                o.model_copy(update={
                    "id": kind + o.id.removeprefix("cast"), "kind": kind,
                    "params": {**o.params, flag: True},
                })
                for o in entries
            ]
    return result


def spell_cost(engine, ref, spell, turn) -> str | None:
    # бонусное действие -- бонусные заклинания, действие -- остальные; Ускоренное (метамагия) --
    # "quick": бонусным; None -- нечем платить
    if metamagic.quick(engine, ref, spell):
        return "quick" if turn.bonus else None
    if cast.uses_bonus_action(spell):
        return "bonus" if turn.bonus else None
    return "action" if turn.action else None


def lying(engine, target) -> bool:
    # среди целей (через запятую) есть лежачий участник; зона в цели -- нет
    refs = {p.ref: p for p in engine.state.participants}
    return any(refs[one].status == "down" for one in target.split(",") if one in refs)


# пул бесплатных применений «сколько угодно» (spell_access с at_will)
AT_WILL = "at_will"


def free_pool_of(engine, hero, spell):
    # пул бесплатных применений, AT_WILL без пула (Доспехи теней); None -- бесплатных нет
    if spell.level == 0 or not cast.free_cast_left(engine, hero, spell):
        return None
    pool_id = free_cast_pool(hero, engine.registry, spell.id)
    return AT_WILL if pool_id is None else hero.creature.resources[pool_id]


def spell_entries(engine, ref, spell, cost) -> list[ActionOption]:
    # пункты заклинания: по кругу с ячейкой (базовый первым), бесплатное применение -- базовый круг
    hero = engine.heroes[ref]
    usable = cast.usable_circles(hero, spell)
    circles = usable
    free_pool = free_pool_of(engine, hero, spell)
    if free_pool is not None and spell.level not in usable:
        circles = [spell.level] + usable
    result = []
    # вредящие заклинания лежащих не берут (как атаки): их добивает рассказчик
    hits = cast.spell_kind(spell) in cast.HOSTILE_KINDS
    for circle in circles:
        # Сдвоенное заклинание: цели -- как на круг выше
        power = metamagic.twin_circle(engine, ref, spell, circle)
        for target in cast.cast_targets(engine, ref, spell, power):
            if hits and lying(engine, target):
                continue
            # без ячейки по желанию (Доспехи теней) -- только на себя
            free = None if free_pool is AT_WILL and target != ref else free_pool
            entries = circle_options(engine, spell, (circle, target), (usable, free), cost)
            result += metamagic.mark(entries, "power", power if power != circle else None)
    return result


def variants_of(spell) -> list[str]:
    # значения на выбор (тип урона, характеристика): первый эффект с variants
    return next((e.variants for e in spell.effects if e.variants), [])


def target_variants(engine, spell, target) -> list[str]:
    # Превращение героя -- меню зверей по его уровню (решение 7 К9); врагу зверь выбирается сам
    if cast.spell_kind(spell) == "polymorph":
        return polymorph.beast_choices(engine, target)
    if cast.spell_kind(spell) == "conjure":
        # цель призыва -- сам заклинатель: формы и размеры по нему (К9.6б)
        return conjured.variants(engine, target, spell)
    return variants_of(spell)


def variant_word(engine, variant) -> str:
    if engine.registry.has("monster", variant):
        return engine.registry.get("monster", variant).name
    return VARIANT_WORDS.get(variant, variant)


def circle_options(engine, spell, circle_target, slots, cost) -> list[ActionOption]:
    # пункты заклинания на один круг и цель; slots = (usable, free_pool); с variants -- по
    # пункту на значение (решение 19)
    circle, target = circle_target
    usable, free_pool = slots
    result = []
    # заряд ложится на самого заклинателя: цель в подписи не нужна
    where = ""
    if cast.spell_kind(spell) == "rider":
        where = "(заряд)"
    elif cast.spell_kind(spell) == "conjure":
        where = ""
    elif target != "":
        where = f"→ {target_text(engine, target)}"
    name = spell.name
    if circle > spell.level:
        name = f"{spell.name} ({circle} круг)"
    for variant in target_variants(engine, spell, target) or [None]:
        params = {"spell": spell.id, "circle": circle, "target": target}
        suffix = ""
        title = name
        if variant is not None:
            params["variant"] = variant
            params["title"] = name
            title = f"{name} ({variant_word(engine, variant)})"
            suffix = f":v:{variant}"
        label = f"{title} {where}".strip()
        if circle in usable:
            result.append(
                ActionOption(
                    id=f"cast:{spell.id}:{circle}:{target}{suffix}", kind="cast",
                    label=label, params=params, cost=cost,
                )
            )
        if circle == spell.level and free_pool is not None:
            note = "(без ячейки)"
            if free_pool is not AT_WILL:
                note = f"(без ячейки, {free_pool.current}/{free_pool.max})"
            result.append(
                ActionOption(
                    id=f"cast:{spell.id}:{circle}:{target}:free{suffix}", kind="cast",
                    label=f"{label} {note}", params={**params, "free": True}, cost=cost,
                )
            )
    return result


def move_options(engine, ref) -> list[ActionOption]:
    p = engine.part(ref)
    if p.turn.move <= 0:
        return []
    # опутанный и поднятый Левитацией стоят на месте: скорость 0
    if any(c.id == "restrained" for c in engine.creature(ref).conditions):
        return []
    if flight.levitating(engine, ref):
        return []
    own = [z for z in engine.state.zones if z.id == p.zone_id][0]
    return [
        ActionOption(
            id=f"move:{z.id}", kind="move", label=f"Идти: {z.name}", params={"zone": z.id},
            cost="move",
        )
        for z in engine.state.zones if z.id in own.adjacent and not barred(engine, ref, z.id)
        and not barriers.barred(engine, ref, z.id)
    ]


def help_options(engine, ref) -> list[ActionOption]:
    p = engine.part(ref)
    result = []
    for ally in engine.state.participants:
        if ally.ref == ref or ally.side != p.side or not engine.is_capable(ally.ref):
            continue
        for enemy in engine.state.participants:
            if enemy.side == p.side or not engine.is_capable(enemy.ref):
                continue
            if enemy.zone_id != p.zone_id:
                continue
            result.append(
                ActionOption(
                    id=f"help:{ally.ref}:{enemy.ref}", kind="help",
                    label=f"Помочь {engine.name(ally.ref)} против {engine.name(enemy.ref)}",
                    params={"ally": ally.ref, "enemy": enemy.ref},
                )
            )
    return result


def stabilize_options(engine, ref) -> list[ActionOption]:
    if not engine.is_hero(ref):
        return []
    p = engine.part(ref)
    result = []
    for q in engine.state.participants:
        hero = engine.heroes.get(q.ref)
        if hero is None or q.ref == ref or q.side != p.side or q.zone_id != p.zone_id:
            continue
        if q.status == "down" and hero.status == "active" and is_dying(hero.creature):
            result.append(
                ActionOption(
                    id=f"stabilize:{q.ref}", kind="stabilize",
                    label=f"Стабилизировать {engine.name(q.ref)}",
                    params={"target": q.ref},
                )
            )
    return result


def item_options(engine, ref) -> list[ActionOption]:
    if not engine.is_hero(ref):
        return []
    result = []
    for item_id, total_qty in item_totals(engine.heroes[ref]).items():
        found = find_item(engine.registry, item_id)
        if found is None or found[0] != "item":
            continue
        effects = found[1].effects
        if effects and effects[0].type == "heal":
            result.append(
                ActionOption(
                    id=f"use_item:{item_id}", kind="use_item",
                    label=f"Использовать {found[1].name}", params={"item": item_id},
                    cost="bonus",
                )
            )
        if effects and effects[0].type == "ac_bonus":
            # эликсир: «Выпить: Каменная Кожа (осталось 2)»
            name = found[1].short_name or found[1].name
            until = active_item_until(
                engine.heroes[ref], item_id, engine.world.clock.now_s
            )
            if until is None:
                note = f"осталось {total_qty}"
            else:
                note = f"уже действует до {clock_text(until)}"
            result.append(
                ActionOption(
                    id=f"use_item:{item_id}", kind="use_item",
                    label=f"Выпить: {name} ({note})",
                    params={"item": item_id}, cost="bonus",
                )
            )
    return result


def transfer_mark_options(engine, ref) -> list[ActionOption]:
    # метка осталась без цели (цель упала), концентрация держится: перенос без ячейки
    if not engine.is_hero(ref):
        return []
    held = engine.creature(ref).concentration
    if held is None or held.spell_id in engine.concentration_targets(ref):
        return []
    spell = engine.registry.get("spell", held.spell_id)
    if cast.spell_kind(spell) != "mark":
        return []
    result = []
    for target in cast.cast_targets(engine, ref, spell):
        if engine.part(target).status != "active":
            continue
        result.append(
            ActionOption(
                id=f"transfer_mark:{target}", kind="transfer_mark",
                label=f"Перенести {spell.name} → {engine.name(target)}", params={"target": target},
                cost="bonus",
            )
        )
    return result


def escape_options(engine, ref) -> list[ActionOption]:
    # опутанный лозами вырывается действием: проверка Силы против СЛ заклинателя
    result = []
    net = trap_condition(engine.registry, engine.creature(ref))
    if net is not None:
        condition, trap = net
        result.append(
            ActionOption(
                id=f"escape:{trap.id}", kind="escape",
                label=(
                    f"Вырваться: {trap.name} ({ABILITY_NAMES[SKILLS[trap.escape.skill]]}, "
                    f"{SKILL_NAMES[trap.escape.skill]}, СЛ {condition.dc})"
                ),
                params={"trap": trap.id},
            )
        )
    for effect in engine.creature(ref).active_effects:
        # ensnared -- лозы (конец заклинания), grip -- щупальца (свобода только себе)
        if effect.kind not in ("ensnared", "grip"):
            continue
        spell = engine.registry.get("spell", effect.id)
        result.append(
            ActionOption(
                id=f"escape:{spell.id}", kind="escape",
                label=f"Вырваться: {spell.name} (Сила, Атлетика, СЛ {effect.params['dc']})",
                params={"spell": spell.id},
            )
        )
    return result + web_escape_options(engine, ref)


def web_escape_options(engine, ref) -> list[ActionOption]:
    # опутанный паутиной монстра (К10.7) рвёт её: Сила (Атлетика) против СЛ паутины
    return [
        ActionOption(
            id=f"escape:web:{e.id}", kind="escape",
            label=f"Вырваться: {e.params['name']} (Сила, Атлетика, СЛ {e.params['dc']})",
            params={"web": e.id},
        )
        for e in engine.creature(ref).active_effects if e.kind == "web"
    ]


def parley_options(engine, ref) -> list[ActionOption]:
    # переговоры: по строке на навык и цель, пока они возможны (СЛ и помеха видны в подписи)
    result = []
    for skill, outcome, target, dc, mode in parley.menu_entries(engine, ref):
        note = f"СЛ {dc}"
        if mode == "disadvantage":
            note += ", помеха"
        label = f"Переговоры: {SKILL_NAMES[skill]}, {parley.OUTCOME_WORDS[outcome]} "
        label += f"→ {engine.name(target)} ({note})"
        result.append(
            ActionOption(
                id=f"parley:{target}:{skill}:{outcome}", kind="parley", label=label,
                params={"skill": skill, "outcome": outcome, "target": target},
            )
        )
    return result


def disarm_options(engine, ref) -> list[ActionOption]:
    # выбить оружие у врага в своей зоне: по строке на оружие цели
    if not disarm.may_disarm(engine, ref) or disarm.strike_info(engine, ref) is None:
        return []
    result = []
    for target in attack_targets(engine, ref):
        if not engine.is_capable(target) or engine.part(target).zone_id != engine.part(ref).zone_id:
            continue
        for weapon_id in disarm.weapon_ids(engine, target):
            name = disarm.weapon_name(engine, weapon_id)
            result.append(
                ActionOption(
                    id=f"disarm:{target}:{weapon_id}", kind="disarm",
                    label=f"Обезоружить: {name} → {engine.name(target)}",
                    params={"target": target, "weapon_id": weapon_id},
                )
            )
    return result


def shove_options(engine, ref) -> list[ActionOption]:
    # толчок монстра: цель в своей зоне, по строке на каждую соседнюю зону
    if not shove.may_shove(engine, ref):
        return []
    own = [z for z in engine.state.zones if z.id == engine.part(ref).zone_id][0]
    result = []
    for target in attack_targets(engine, ref):
        if not engine.is_capable(target) or engine.part(target).zone_id != own.id:
            continue
        if not shove.size_ok(engine, ref, target):
            continue
        for zone in [z for z in engine.state.zones if z.id in own.adjacent]:
            result.append(
                ActionOption(
                    id=f"shove:{target}:{zone.id}", kind="shove",
                    label=f"Толкнуть: {engine.name(target)} → {zone.name}",
                    params={"target": target, "zone": zone.id},
                )
            )
    return result


def horde_options(engine, ref) -> list[ActionOption]:
    # Истребитель орд: бесплатная атака тем же оружием по другой цели в зоне первой
    return free_attack_options(engine, ref, "horde_breaker", "horde_breaker", "Истребитель орд")


def cleave_options(engine, ref) -> list[ActionOption]:
    # Рассечение: то же, но по мастерству оружия; к урону не прибавляется модификатор
    return free_attack_options(engine, ref, "cleave_ready", "cleave", "Рассечение")


def free_attack_options(engine, ref, flag_id, kind, title) -> list[ActionOption]:
    # бесплатная атака тем же оружием по другой цели в зоне первой (флаг хода открывает её)
    flags = [e for e in engine.creature(ref).active_effects if e.id == flag_id]
    if not flags or flags[0].params["used"]:
        return []
    params = flags[0].params
    infos = [i for i in attacks_of(engine, ref) if i.id == params["weapon"]]
    if not infos or not ammo.can_shoot(engine, ref, infos[0]):
        return []
    info = infos[0]
    targets = [
        t for t in menu_targets(engine, ref)
        if t != params["target"] and engine.part(t).zone_id == params["zone"]
        and base_advantage(engine, ref, t, info) is not None
    ]
    return [
        ActionOption(
            id=f"{kind}:{t}", kind=kind,
            label=f"{title}: {info.name or info.id} → {engine.name(t)}",
            params={"weapon": info.id, "target": t}, cost="free",
        )
        for t in targets
    ]


def pickup_options(engine, ref) -> list[ActionOption]:
    # подобрать оружие с земли в своей зоне: свободное взаимодействие, иначе действие
    turn = engine.part(ref).turn
    if not turn.free_interaction and not turn.action:
        return []
    cost = "free" if turn.free_interaction else "action"
    result = []
    for index, item in enumerate(engine.state.ground_items):
        if item.zone_id != engine.part(ref).zone_id or not disarm.can_pick(engine, ref, item):
            continue
        result.append(
            ActionOption(
                id=f"pickup:{index}", kind="pickup",
                label=f"Подобрать: {disarm.weapon_name(engine, item.item_id)}",
                params={"index": index}, cost=cost,
            )
        )
    return result


def equip_problem(hero, item_id, registry, slot):
    # отказ equip на копии слотов (владение, руки, щит) или None, если прошёл бы
    trial = hero.model_copy(update={"equipped": hero.equipped.model_copy()})
    try:
        equip(trial, item_id, registry, slot)
    except InventoryError as error:
        return error
    return None


def equip_ok(hero, item_id, registry, slot) -> bool:
    return equip_problem(hero, item_id, registry, slot) is None


def equip_options(engine, ref) -> list[ActionOption]:
    # смена оружия и щита из окна inv (в меню не показывается, HIDDEN_KINDS): оружие -- свободное
    # взаимодействие, иначе действие; щит -- всегда действие; доспех в бою не меняется
    if not engine.is_hero(ref):
        return []
    turn = engine.part(ref).turn
    weapon_cost = None
    if turn.free_interaction:
        weapon_cost = "free"
    elif turn.action:
        weapon_cost = "action"
    costs = {
        "main_hand": weapon_cost, "off_hand": weapon_cost,
        "shield": "action" if turn.action else None,
    }
    hero = engine.heroes[ref]
    result = [
        ActionOption(
            id="equip:" + item_id + (":off_hand" if slot == "off_hand" else ""), kind="equip",
            label=label, params={"item": item_id, "slot": slot}, cost=costs[slot],
        )
        for item_id, slot, label in equip_candidates(engine, hero, costs)
    ]
    for slot, cost in costs.items():
        item_id = getattr(hero.equipped, slot)
        if item_id is not None and cost is not None:
            verb = "Снять щит" if slot == "shield" else "Убрать оружие"
            result.append(
                ActionOption(
                    id=f"unequip:{slot}", kind="unequip",
                    label=f"{verb}: {find_item(engine.registry, item_id)[1].name}",
                    params={"slot": slot}, cost=cost,
                )
            )
    return result


def equip_candidates(engine, hero, costs):
    # (предмет, слот, подпись) того, что из инвентаря можно взять или надеть сейчас
    for item_id in item_totals(hero):
        found = find_item(engine.registry, item_id)
        if found is None or found[0] == "item":
            continue
        for slot, label in equip_slots(found):
            free = costs[slot] is not None and getattr(hero.equipped, slot) != item_id
            if free and equip_ok(hero, item_id, engine.registry, slot):
                yield item_id, slot, f"{label}: {found[1].name}"


def equip_slots(found):
    # куда берётся предмет: оружие -- в правую или левую руку, щит -- в слот щита
    if found[0] == "weapon":
        return (("main_hand", "Взять в руку"), ("off_hand", "В левую руку"))
    if found[1].category == "shield":
        return (("shield", "Надеть щит"),)
    return ()


def has_second_wind(engine, ref) -> bool:
    if not engine.is_hero(ref):
        return False
    pool = engine.creature(ref).resources.get("second_wind")
    return pool is not None and pool.current > 0


def has_nimble_escape(engine, ref) -> bool:
    if engine.is_hero(ref):
        return False
    return "nimble_escape" in engine.monster(ref).traits


def surge_options(engine, ref) -> list[ActionOption]:
    # Всплеск действий: когда действие потрачено, а заряд есть; даёт ещё одно действие
    if not engine.is_hero(ref):
        return []
    pool = engine.creature(ref).resources.get("action_surge")
    if pool is None or pool.current <= 0:
        return []
    return [
        ActionOption(id="action_surge", kind="action_surge", label="Всплеск действий", cost="free")
    ]


def offhand_options(engine, ref) -> list[ActionOption]:
    # удар второй рукой: бонусным действием, с Проворством -- свободно (раз в ход)
    one = offhand.info(engine, ref)
    if one is None or not ammo.can_shoot(engine, ref, one):
        return []
    cost = offhand.cost(engine, ref, one.weapon_id)
    if cost is None:
        return []
    note = " (Проворство)" if cost == "free" else ""
    return [
        ActionOption(
            id=f"offhand_attack:{target}", kind="offhand_attack",
            label=f"Удар второй рукой{note}: {one.name} → {engine.name(target)}",
            params={"weapon": one.id, "target": target}, cost=cost,
        )
        for target in menu_targets(engine, ref)
        if base_advantage(engine, ref, target, one) is not None
    ]


def cunning_action_options(engine, ref) -> list[ActionOption]:
    # Хитрое действие: Рывок, Отход, Спрятаться бонусным действием
    if not rogue.has(engine, ref, "cunning_action"):
        return []
    result = [
        ActionOption(
            id="dash_bonus", kind="dash", label="Хитрое действие: Рывок",
            params={"bonus": True}, cost="bonus",
        ),
        ActionOption(
            id="disengage_bonus", kind="disengage", label="Хитрое действие: Отход",
            params={"bonus": True}, cost="bonus",
        ),
    ]
    if can_hide(engine, ref):
        result.append(
            ActionOption(
                id="hide_bonus", kind="hide_bonus", label="Хитрое действие: Спрятаться",
                params={"bonus": True}, cost="bonus",
            )
        )
    return result


def retreat_options(engine, ref, options) -> list[ActionOption]:
    # Стремительное отступление: Рывок бонусным действием, пока держится концентрация
    if not any(e.kind == "dash_bonus" for e in engine.creature(ref).active_effects):
        return []
    if any(o.id == "dash_bonus" for o in options):
        return []
    return [
        ActionOption(
            id="dash_bonus", kind="dash", label="Стремительное отступление: Рывок",
            params={"bonus": True}, cost="bonus",
        )
    ]


def steady_aim_options(engine, ref) -> list[ActionOption]:
    if not rogue.can_aim(engine, ref):
        return []
    return [ActionOption(id="steady_aim", kind="steady_aim", label="Верный прицел", cost="bonus")]


def strike_options(engine, ref) -> list[ActionOption]:
    # Хитрый удар: выбор эффекта следующей Скрытой атаки (бесплатно, до самой атаки);
    # «Отравить» -- только с набором отравителя, «Скрытная атака» -- у Вора 9 (supreme_sneak)
    if not rogue.has(engine, ref, "cunning_strike"):
        return []
    if any(e.id == sneak.USED for e in engine.creature(ref).active_effects):
        return []
    allowed = {
        "poison": count_item(engine.heroes[ref], "poisoners_kit") > 0,
        "stealth": rogue.has(engine, ref, "supreme_sneak"),
    }
    return [
        ActionOption(
            id=f"cunning_strike:{effect}", kind="cunning_strike", label=name,
            params={"effect": effect}, cost="free",
        )
        for effect, name in rogue.EFFECTS.items()
        if allowed.get(effect, True)
    ]


def rage_options(engine, ref) -> list[ActionOption]:
    # Ярость (бонусным, заряд пула) или её продление бонусным действием
    if not engine.is_hero(ref):
        return []
    if barbarian.can_rage(engine, ref):
        pool = engine.creature(ref).resources["rage"]
        label = f"Ярость (осталось {pool.current})"
        return [ActionOption(id="rage", kind="rage", label=label, cost="bonus")] + pounce_options(
            engine, ref
        )
    if barbarian.can_extend(engine, ref):
        label = "Продлить ярость"
        return [ActionOption(id="rage_extend", kind="rage_extend", label=label, cost="bonus")]
    return []


def pounce_options(engine, ref) -> list[ActionOption]:
    # Инстинктивный бросок (варвар 7): ярость с переходом в соседнюю зону
    if not barbarian.can_pounce(engine, ref):
        return []
    here = [z for z in engine.state.zones if z.id == engine.part(ref).zone_id][0]
    return [
        ActionOption(
            id=f"rage_pounce:{z.id}", kind="rage_pounce", label=f"Ярость с броском: {z.name}",
            params={"zone": z.id}, cost="bonus",
        )
        for z in engine.state.zones
        if z.id in here.adjacent
    ]


def tactic_options(engine, ref) -> list[ActionOption]:
    # Мастер тактики (воин 9): свойство следующей атаки оружием с мастерством
    p = engine.part(ref)
    if not (p.turn.action or p.turn.attacks_left > 0) or not fighter.can_tactic(engine, ref):
        return []
    return [
        ActionOption(
            id=f"tactical_master:{key}", kind="tactical_master", label=name,
            params={"mastery": key}, cost="free",
        )
        for key, name in fighter.TACTICS.items()
    ]


def brutal_options(engine, ref) -> list[ActionOption]:
    # Жестокий удар (варвар 9): эффект следующей атаки Силой; подход после толчка
    if not engine.is_hero(ref):
        return []
    options = []
    if brutal.can_choose(engine, ref):
        options += [
            ActionOption(
                id=f"brutal_strike:{effect}", kind="brutal_strike", label=name,
                params={"effect": effect}, cost="free",
            )
            for effect, name in brutal.EFFECTS.items()
        ]
    zone_id = brutal.follow_zone(engine, ref)
    if zone_id is not None:
        options.append(
            ActionOption(
                id="brutal_follow", kind="brutal_follow", label="Подойти к отброшенной цели",
                params={"zone": zone_id}, cost="free",
            )
        )
    return options


def reckless_options(engine, ref) -> list[ActionOption]:
    # Безрассудная атака: до первой атаки хода, бесплатно
    if not engine.is_hero(ref) or not barbarian.can_reckless(engine, ref):
        return []
    return [
        ActionOption(
            id="reckless_attack", kind="reckless_attack", label="Безрассудная атака", cost="free"
        )
    ]


def monk_strike_options(engine, ref) -> list[ActionOption]:
    # бонусный безоружный удар Боевых искусств (после Атаки) и Шквал ударов (1 очко) по цели
    if not engine.is_hero(ref):
        return []
    martial, flurry = monk.can_martial_strike(engine, ref), monk.can_flurry(engine, ref)
    if not martial and not flurry:
        return []
    targets = [t for t in monk.reachable(engine, ref, monk.unarmed_info(engine, ref))
               if t in menu_targets(engine, ref)]
    result = []
    for target in targets if martial else []:
        result.append(
            ActionOption(
                id=f"martial_strike:{target}", kind="martial_strike",
                label=f"Боевые искусства: безоружный удар → {engine.name(target)}",
                params={"target": target}, cost="bonus",
            )
        )
    for target in targets if flurry else []:
        result.append(
            ActionOption(
                id=f"flurry:{target}", kind="flurry",
                label=f"Шквал ударов (1 фокус) → {engine.name(target)}",
                params={"target": target}, cost="bonus",
            )
        )
    return result


def focus_options(engine, ref) -> list[ActionOption]:
    # Терпеливая защита и Поступь ветра: даром или за 1 очко фокуса
    if not rogue.has(engine, ref, "monks_focus"):
        return []
    result = [
        ActionOption(
            id="patient_defense", kind="patient_defense", label="Терпеливая защита: Отход",
            params={"focus": False}, cost="bonus",
        ),
        ActionOption(
            id="step_of_wind", kind="step_of_wind", label="Поступь ветра: Рывок",
            params={"focus": False}, cost="bonus",
        ),
    ]
    if monk.focus_left(engine, ref) > 0:
        result += [
            ActionOption(
                id="patient_defense_focus", kind="patient_defense",
                label="Терпеливая защита: Отход и Уклонение (1 фокус)",
                params={"focus": True}, cost="bonus",
            ),
            ActionOption(
                id="step_of_wind_focus", kind="step_of_wind",
                label="Поступь ветра: Отход и Рывок (1 фокус)",
                params={"focus": True}, cost="bonus",
            ),
        ]
        result += wind_ally_options(engine, ref)
    return result + wholeness_options(engine, ref)


def wind_ally_options(engine, ref) -> list[ActionOption]:
    # Обострённый фокус: Поступь ветра за очко с союзником из своей зоны
    if not monk_focus.heightened(engine, ref):
        return []
    return [
        ActionOption(
            id=f"step_of_wind_focus:{ally}", kind="step_of_wind",
            label=f"Поступь ветра: Отход и Рывок с {engine.name(ally)} (1 фокус)",
            params={"focus": True, "ally": ally}, cost="bonus",
        )
        for ally in monk_focus.wind_allies(engine, ref)
    ]


def wholeness_options(engine, ref) -> list[ActionOption]:
    pool = engine.creature(ref).resources.get("wholeness_of_body")
    if not rogue.has(engine, ref, "wholeness_of_body") or pool is None or pool.current < 1:
        return []
    return [
        ActionOption(
            id="wholeness_of_body", kind="wholeness_of_body", label="Целостность тела",
            cost="bonus",
        )
    ]


def monk_choice_options(engine, ref) -> list[ActionOption]:
    # выборы на ход (бесплатно): эффект Открытой ладони, Ошеломляющий удар
    result = []
    if monk.can_open_hand(engine, ref):
        result += [
            ActionOption(
                id=f"open_hand:{effect}", kind="open_hand", label=name,
                params={"effect": effect}, cost="free",
            )
            for effect, name in monk.EFFECTS.items()
        ]
    if monk.can_stun(engine, ref):
        result.append(
            ActionOption(
                id="stunning_strike", kind="stunning_strike",
                label="Ошеломляющий удар (1 фокус при попадании)", cost="free",
            )
        )
    return result


def tireless_options(engine, ref) -> list[ActionOption]:
    # Неутомимость (следопыт 10): временные HP действием, пока есть заряд пула
    if not engine.is_hero(ref):
        return []
    pool = engine.creature(ref).resources.get("tireless")
    if pool is None or pool.current <= 0:
        return []
    return [ActionOption(id="tireless", kind="tireless", label="Неутомимость", cost="action")]


def standard_actions(engine, ref, conditions) -> list[ActionOption]:
    # пункты, которые стоят действие: рывок, отход, уклонение, помощь, стабилизация, бегство
    p = engine.part(ref)
    if not p.turn.action:
        return surge_options(engine, ref)
    options = []
    options.append(ActionOption(id="dash", kind="dash", label="Рывок"))
    options.append(ActionOption(id="disengage", kind="disengage", label="Отход"))
    options.append(ActionOption(id="dodge", kind="dodge", label="Уклонение"))
    if can_hide(engine, ref):
        label = f"Спрятаться (Скрытность СЛ {HIDE_DC})"
        options.append(ActionOption(id="hide", kind="hide", label=label))
    options += help_options(engine, ref)
    options += parley_options(engine, ref)
    options += stabilize_options(engine, ref)
    options += escape_options(engine, ref)
    options += cleric.channel_options(engine, ref)
    options += caster_options.action_options(engine, ref)
    options += tireless_options(engine, ref)
    options += dispel_evil.options(engine, ref)
    zone = [z for z in engine.state.zones if z.id == p.zone_id][0]
    if zone.exit and "restrained" not in conditions:
        options.append(ActionOption(id="flee", kind="flee", label="Бежать"))
    return options


def bonus_actions(engine, ref) -> list[ActionOption]:
    if not engine.part(ref).turn.bonus:
        # Проворство не тратит бонусное действие
        return offhand_options(engine, ref)
    options = []
    if has_second_wind(engine, ref):
        options.append(
            ActionOption(
                id="second_wind", kind="second_wind", label="Второе дыхание", cost="bonus"
            )
        )
    options += rage_options(engine, ref) + caster_options.bonus_options(engine, ref)
    options += monk_strike_options(engine, ref) + focus_options(engine, ref)
    options += offhand_options(engine, ref)
    options += cunning_action_options(engine, ref) + steady_aim_options(engine, ref)
    options += retreat_options(engine, ref, options)
    options += item_options(engine, ref)
    options += transfer_mark_options(engine, ref)
    if has_nimble_escape(engine, ref):
        options.append(
            ActionOption(
                id="disengage_bonus", kind="disengage", label="Проворное бегство",
                params={"bonus": True}, cost="bonus",
            )
        )
    return options


def paladin_options(engine, ref) -> list[ActionOption]:
    # кара после попадания, Наложение рук, канал паладина, Призыв скакуна, ответ Адским возмездием
    if not engine.is_hero(ref):
        return []
    options = paladin.smite_options(engine, ref) + paladin_channel.channel_options(engine, ref)
    if engine.part(ref).turn.bonus:
        options += paladin.lay_options(engine, ref)
    options += paladin_channel.steed_options(engine, ref)
    options += warlock.smite_options(engine, ref)
    return options + rebuke.toggle_options(engine, ref)


def list_options(engine, ref) -> list[ActionOption]:
    p = engine.part(ref)
    if p.status != "active":
        return []
    end_turn = ActionOption(id="end_turn", kind="end_turn", label="Закончить ход", cost="free")
    conditions = [c.id for c in with_implied(engine.creature(ref))]
    if "incapacitated" in conditions:
        return [end_turn]
    options = []
    if p.turn.action or p.turn.attacks_left > 0:
        options += attack_options(engine, ref)
        options += disarm_options(engine, ref) + shove_options(engine, ref)
    if p.turn.action:
        options += multiattack_options(engine, ref)
    options += cast_options(engine, ref) + breath.breath_options(engine, ref)
    options += area_pick.area_options(engine, ref)
    options += move_options(engine, ref)
    options += bonus_actions(engine, ref) + strike_options(engine, ref)
    options += reckless_options(engine, ref) + monk_choice_options(engine, ref)
    options += brutal_options(engine, ref) + tactic_options(engine, ref)
    options += caster_options.free_options(engine, ref)
    options += paladin_options(engine, ref)
    options += summons.summon_options(engine, ref)
    options += control.options(engine, ref) + barriers.options(engine, ref)
    options += standard_actions(engine, ref, conditions)
    options += pickup_options(engine, ref) + horde_options(engine, ref)
    options += cleave_options(engine, ref)
    options.append(end_turn)
    if p.turn.attacks_left > 0 and not p.turn.action:
        for option in options:
            if option.kind in ("attack", "disarm"):
                option.label += f" (ещё {p.turn.attacks_left} из 2)"
    # смена экипировки в конце: скрытые из меню варианты не сдвигают номера видимых
    return sorted(options, key=lambda o: COST_ORDER.index(o.cost)) + equip_options(engine, ref)
