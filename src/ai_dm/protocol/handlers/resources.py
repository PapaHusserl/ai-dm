from fractions import Fraction

from ai_dm.combat import minions
from ai_dm.combat.actions.cast import UNARMORED_ONLY
from ai_dm.combat.actions.cast_conditions import EXHAUSTION_WORD, cure_one
from ai_dm.combat.actions.cast_support import with_variant
from ai_dm.combat.actions.polymorph import beasts
from ai_dm.combat.available import variants_of
from ai_dm.combat.zone_effects import place_circle
from ai_dm.core.duration import Duration
from ai_dm.core.events import DomainEvent
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.handlers import trade_pick
from ai_dm.protocol.handlers.hazard import spring
from ai_dm.protocol.handlers.loot_gear import gold_loot
from ai_dm.protocol.handlers.tension import settle
from ai_dm.protocol.handlers.utility_spells import (
    apply_condition,
    apply_defense,
    apply_max_hp,
    cast_utility,
    dispel_npc,
    steed_seconds,
    utility_target,
)
from ai_dm.protocol.handlers.world import rejected
from ai_dm.protocol.hints import allowed, hero_reachable, item_ids
from ai_dm.rules import (
    arcane_recovery,
    contact_patron,
    custom_items,
    intervention,
    loot,
    money,
    natural_recovery,
    reprisal,
    rests,
    time_ops,
    wild_shape,
    work_hours,
    xp,
)
from ai_dm.rules import hidden as hidden_rules
from ai_dm.rules import revive as revive_rules
from ai_dm.rules import services as service_rules
from ai_dm.rules import trade as trade_rules
from ai_dm.rules.auto_flags import apply_events
from ai_dm.rules.cast_checks import default_cast_check_registry
from ai_dm.rules.creatures import purge_expired
from ai_dm.rules.damage import roll_hazard
from ai_dm.rules.derived import clock_text, hero_feature_ids
from ai_dm.rules.healing import expire_max_hp, heal
from ai_dm.rules.inventory import (
    add_catalog_item,
    add_item,
    count_item,
    drink_item,
    find_item,
    remove_item,
)
from ai_dm.rules.inventory import use_item as use_inventory_item
from ai_dm.rules.journey import (
    end_journey,
    hero_route,
    journey_left_s,
    leg_stop,
    open_road,
    road_path,
)
from ai_dm.rules.modifiers import default_modifier_registry
from ai_dm.rules.progression import feature_swap_problem, swap_feature_choice
from ai_dm.rules.slots import slot_pool
from ai_dm.rules.spellcasting import (
    add_spell_duration,
    blessed_healer,
    cast_problem,
    effect_of,
    expire_concentration,
    has_effect,
    modifier_params,
    roll_cast_checks,
    roll_heal,
    spell_kind,
    spell_seconds,
    spend_cast,
    start_concentration,
    swap_prepared,
    swap_problem,
)
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry
from ai_dm.state.hero import InventoryEntry, Journey
from ai_dm.state.world import CustomItem

PREY_FEATURE = "hunters_prey"
# поле запроса rest -> умение с вариантами, сменяемое после отдыха (К8.10)
def swaps(request) -> tuple:
    # (выбранный вариант, умение, ключ результата) — смены вариантов умений на отдыхе
    return (
        (request.prey_swap, PREY_FEATURE, "prey"),
        (request.tactics_swap, "defensive_tactics", "tactics"),
        (request.resilience_swap, "fiendish_resilience", "resilience"),
    )
# ритуал занимает на 10 минут больше обычного
RITUAL_SECONDS = 600
CURSED = "cursed"
USE_EFFECTS = ("heal", "ac_bonus", "resist")
# виды защиты на одну цель; вне боя Узы и Видение невидимого действуют на час
DEFENSE_KINDS = ("defense", "bond", "see_invisible")
# строки лога, по которым защиты от повтора находят прошлые начисления в outcomes
XP_LOG = "Опыт: +"
TIME_LOG = "Время идёт: {} с"
TAKE_WORDS = {"given": "Отдано", "lost": "Потеряно", "stolen": "Украдено", "spent": "Израсходовано"}


def clamped(reason, signal, result, log):
    return Decision(
        status="clamped", reason=reason, signal_to_master=signal, report_tag="limit-exceeded",
        result=result, log=log,
    )


def spent_fail_ref(ctx, roll_ref):
    # True и тратит бросок, если roll_ref -- ещё не использованный провал этого хода
    ref = ctx.rolls.get(roll_ref)
    if (
        ref is None or ref.outcome != "fail" or roll_ref in ctx.used_rolls
        or roll_ref in ctx.engine_rolls
    ):
        return False
    ctx.used_rolls.add(roll_ref)
    return True


PRICE_BANDS = {"risky": ("nuisance", "dangerous"), "desperate": ("dangerous", "deadly")}
SEVERITY_ORDER = ("nuisance", "dangerous", "deadly")


def price_severity(ctx, request):
    # (тяжесть, по_полосе_ли): бросок тратится при любой тяжести, тяжесть -- в полосе позиции
    # проваленного броска; без полосы (нет оплаченного броска, controlled) deadly -> dangerous
    severity = request.severity
    spent = spent_fail_ref(ctx, request.failed_roll_ref)
    band = spent and PRICE_BANDS.get(ctx.rolls[request.failed_roll_ref].tags.get("position"))
    if not band:
        return ("dangerous" if severity == "deadly" else severity), False
    low, high = (SEVERITY_ORDER.index(s) for s in band)
    return SEVERITY_ORDER[min(max(SEVERITY_ORDER.index(severity), low), high)], True


def curse(ctx, request):
    hero = ctx.hero
    if hero.status == "dead":
        return Invalid(code="hero_dead", message="герой мёртв, проклятие на него не накладывается")
    conditions = hero.creature.conditions
    if any(c.id == CURSED for c in conditions):
        return rejected(
            "герой уже проклят",
            "Герой уже проклят: второе проклятие не накладывается. Опиши по факту.",
            report_tag="already_cursed",
        )
    if not spent_fail_ref(ctx, request.failed_roll_ref):
        return rejected(
            "проклятие без проваленного броска этого хода",
            "Проклятие возможно только после ещё не использованного проваленного броска этого "
            "хода: проклятие не наложено. Опиши последствия по факту.",
            report_tag="curse_needs_fail",
        )
    conditions.append(AppliedCondition(id=CURSED, source=f"master:t{ctx.turn_seq}"))
    cause = request.cause.strip()[:80]
    event = DomainEvent(type="cursed", data={"id": hero.id, "cause": cause})
    apply_events(ctx.bundle.world, [event])
    ctx.events.append(event)
    return Decision(
        status="accepted", result={"cursed": True, "cause": cause}, log=[f"Проклятие: {cause}"],
    )


def damage(ctx, request):
    hero = ctx.hero
    if hero.status == "dead":
        return Invalid(code="hero_dead", message="герой уже мёртв, урон по нему не применяется")
    severity, paid = price_severity(ctx, request)
    cut = severity != request.severity
    now_s = ctx.bundle.world.clock.now_s
    hazard = roll_hazard(
        hero, severity, request.damage_type, ctx.registry, ctx.rng,
        failed_save=(severity == "deadly"), now_s=now_s,
    )
    tail, hero_status, after = settle(ctx, hazard)
    log = [hazard.log.text] + hazard.damage.notes + tail
    result = {
        "damage": hazard.damage.final, "hp": hero.creature.hp_current, "severity": severity,
        "hero_status": hero_status, "death_saves": after,
    }
    if cut and paid:
        return clamped(
            f"тяжесть урона вне полосы позиции броска: применён {severity}",
            "Тяжесть вреда после провала задаёт позиция броска (risky: nuisance или dangerous, "
            f"desperate: dangerous или deadly): применён {severity}. Опиши последствия по факту.",
            result, log,
        )
    if cut:
        return clamped(
            "смертельный урон без проваленного броска этого хода",
            "Смертельный урон возможен только после ещё не использованного проваленного "
            "броска этого хода: применён опасный урон. Опиши последствия по факту.",
            result, log,
        )
    return Decision(status="accepted", result=result, log=log)


def give_item_problem(ctx, request, found):
    # Invalid для неизвестного предмета или неверного количества, иначе None
    if found is None:
        return Invalid(
            code="unknown_item",
            message=f"нет предмета {request.item_id!r} в реестре" + allowed(item_ids(ctx.registry)),
        )
    if request.qty < 1:
        return Invalid(code="bad_amount", message="количество должно быть не меньше 1")
    custom = ctx.bundle.world.custom_items.get(request.item_id)
    seller = None if custom is None else stock_seller(ctx.bundle.world, custom.id)
    return None if seller is None else stocked_rejected(custom.name, seller)


def give_item(ctx, request):
    found = find_item(ctx.registry, request.item_id)
    problem = give_item_problem(ctx, request, found)
    if problem is not None:
        return problem
    qty = min(request.qty, ctx.cfg.limits.give_item_max_qty)
    scene = ctx.scene
    consumable = found[0] == "item" and any(e.type == "heal" for e in found[1].effects)
    if found[0] == "item" and loot.rarity_exceeds_cap(found[1], ctx.hero.sheet.level, ctx.cfg):
        return clamped(
            f"редкость {found[1].rarity} выше предела для уровня {ctx.hero.sheet.level}",
            "Такой магический предмет герою этого уровня не выдать: предмет не выдан, "
            "опиши находку иначе (обычная вещь или предмет попроще).",
            {"item_id": request.item_id, "qty": 0}, [],
        )
    if consumable and scene is not None:
        left = ctx.cfg.limits.consumables_per_scene - scene.consumables_given
        qty = max(0, min(qty, left))
        if qty == 0:
            return clamped(
                f"лимит расходников за сцену: {ctx.cfg.limits.consumables_per_scene}",
                "В этой сцене больше нельзя выдавать расходники: предмет не выдан, "
                "опиши по факту.",
                {"item_id": request.item_id, "qty": 0}, [],
            )
        scene.consumables_given += qty
    world = ctx.bundle.world
    holder = None
    if request.item_id in world.custom_items:
        holder = custom_items.recover(world, request.item_id)
    if holder is not None and holder.qty < qty:
        # вернуть можно не больше, чем отобрали
        qty = holder.qty
    if holder is None:
        add_catalog_item(ctx.hero, ctx.registry, request.item_id, qty)
        log = [f"Получено: {found[1].name} x{qty}"]
    else:
        add_item(ctx.hero, request.item_id, qty, cost_cp=holder.cost_cp)
        log = [f"Возвращён предмет: {found[1].name} x{qty}"]
    event = DomainEvent(type="item_gained", data={"item": request.item_id, "qty": qty})
    apply_events(world, [event])
    ctx.events.append(event)
    result = {"item_id": request.item_id, "qty": qty}
    if qty < request.qty:
        return clamped(
            f"запрошено {request.qty}, выдано {qty}",
            f"Выдано только {qty} шт. вместо {request.qty}: опиши находку по факту.",
            result, log,
        )
    return Decision(status="accepted", result=result, log=log)


def srd_item_id(registry, name):
    # id предмета реестра (не сюжетного) с таким названием или None
    for kind in ("weapon", "armor", "item"):
        for model in registry.all(kind):
            if model.source != "world" and model.name.casefold() == name.casefold():
                return model.id
    return None


def custom_item_problem(cfg, request, name):
    # Invalid для неверных полей запроса или None
    checks = [
        (
            not name or len(name) > cfg.name_max, "bad_name",
            f"название: от 1 до {cfg.name_max} символов",
        ),
        (
            len(request.description) > cfg.description_max, "bad_description",
            f"описание: не больше {cfg.description_max} символов",
        ),
        (request.qty < 1, "bad_amount", "количество должно быть не меньше 1"),
        (request.cost_cp < 0, "bad_cost", "цена не может быть отрицательной"),
        (
            bool(request.npc_id) and request.cost_cp < 1, "bad_cost",
            "цена товара на прилавке: не меньше 1 медной монеты",
        ),
        (
            request.weight_lb is not None and request.weight_lb < 0, "bad_weight",
            "вес не может быть отрицательным",
        ),
    ]
    for wrong, code, message in checks:
        if wrong:
            return Invalid(code=code, message=message)
    return None


def create_custom_item(ctx, request, name, reasons):
    # новый сюжетный предмет в каталоге мира; возвращает (id, цена одной вещи)
    cfg = ctx.cfg.custom_items
    world = ctx.bundle.world
    weight = None
    if request.weight_lb is not None:
        weight = round(request.weight_lb * 100)
    cost_cp = request.cost_cp
    cap = cfg.cost_cap_cp
    if ctx.hero.sheet.level >= cfg.high_from_level:
        cap = cfg.cost_cap_high_cp
    if cost_cp > cap:
        reasons.append(f"цена {cost_cp} выше предела {cap}, взято {cap}")
        cost_cp = cap
    world.custom_item_seq += 1
    item_id = f"custom_{world.custom_item_seq}"
    world.custom_items[item_id] = CustomItem(
        id=item_id, name=name, description=request.description, weight_centilb=weight,
        cost_cp=cost_cp, quest=request.quest, created_s=world.clock.now_s,
    )
    # следующие запросы этого хода видят предмет
    ctx.registry = custom_items.world_registry(ctx.base_registry, world)
    if ctx.scene is not None:
        ctx.scene.custom_created += 1
    return item_id, cost_cp


def custom_item_refusal(ctx, request, name, existing):
    # отказ до выдачи: плохие поля, предмет из реестра, квестовый предмет уже у героя
    problem = custom_item_problem(ctx.cfg.custom_items, request, name)
    if problem is not None:
        return problem
    srd_id = srd_item_id(ctx.registry, name)
    if srd_id is not None:
        return rejected(
            f"{name!r} есть в реестре: {srd_id}",
            f"Предмет {name!r} уже есть в реестре: выдай give_item {srd_id}.",
        )
    if (
        existing is not None and existing.holder is None and existing.quest
        and count_item(ctx.hero, existing.id) > 0
    ):
        return rejected(
            f"{name!r} уже у героя",
            f"Предмет {name!r} уже у героя: повторно не выдаётся, опиши по факту.",
        )
    return stocked_refusal(ctx, request, name, existing)


def stock_seller(world, item_id):
    # торговец, у которого вещь стоит на прилавке, или None
    return next((
        n for n in world.npcs.values()
        if n.trade is not None and any(e.item_id == item_id for e in n.trade.stock)
    ), None)


def stocked_rejected(name, seller):
    return rejected(
        f"{name!r} в продаже у {seller.name}",
        f"Предмет {name!r} — товар у {seller.name}: герою он достаётся только покупкой "
        "(trade buy), не выдачей.",
    )


def stocked_refusal(ctx, request, name, existing):
    # товар прилавка герою по имени не выдаётся: покупка только через trade buy
    if existing is None or request.npc_id:
        return None
    seller = stock_seller(ctx.bundle.world, existing.id)
    return None if seller is None else stocked_rejected(name, seller)


def scene_limit_reached(ctx):
    return ctx.scene is not None and ctx.scene.custom_created >= ctx.cfg.custom_items.per_scene


def scene_limit_clamped(ctx):
    return clamped(
        f"лимит новых предметов вне каталога за сцену: {ctx.cfg.custom_items.per_scene}",
        "В этой сцене больше нельзя создавать новые предметы вне каталога: предмет не выдан, "
        "опиши по факту.",
        {"item_id": None, "qty": 0, "created": False}, [],
    )


def custom_item_decision(request, qty, reasons, result, log):
    if qty < request.qty:
        reasons.append(f"запрошено {request.qty}, выдано {qty}")
    if reasons:
        text = "; ".join(reasons)
        return clamped(
            text, f"Предмет выдан с поправками ({text}): опиши по факту.", result, log,
        )
    return Decision(status="accepted", result=result, log=log)


def stock_custom_item(ctx, request, name, existing):
    # прилавок на лету: вещь вне каталога появляется в продаже у торговца, герою не выдаётся
    npc = ctx.bundle.world.npcs.get(request.npc_id)
    problem = trade_pick.npc_problem(ctx, request, npc)
    if problem is None:
        problem = custom_item_refusal(ctx, request, name, existing)
    if problem is not None:
        return problem
    qty = min(request.qty, ctx.cfg.limits.give_item_max_qty)
    reasons = []
    if existing is not None:
        item_id, cost_cp = existing.id, existing.cost_cp or request.cost_cp
    elif scene_limit_reached(ctx):
        return scene_limit_clamped(ctx)
    else:
        item_id, cost_cp = create_custom_item(ctx, request, name, reasons)
    trade_rules.put_in_stock(npc.trade, InventoryEntry(item_id=item_id, qty=qty, cost_cp=cost_cp))
    result = {"item_id": item_id, "qty": qty, "created": existing is None, "npc_id": npc.id}
    log = [f"Товар у {npc.name}: {name} x{qty}"]
    return custom_item_decision(request, qty, reasons, result, log)


def give_custom_item(ctx, request):
    world = ctx.bundle.world
    name = request.name.strip()
    existing = next(
        (c for c in world.custom_items.values() if c.name.casefold() == name.casefold()), None
    )
    if request.npc_id:
        return stock_custom_item(ctx, request, name, existing)
    refusal = custom_item_refusal(ctx, request, name, existing)
    if refusal is not None:
        return refusal
    qty = min(request.qty, ctx.cfg.limits.give_item_max_qty)
    reasons = []
    holder = None
    if existing is not None:
        item_id = existing.id
        cost_cp = existing.cost_cp
        holder = custom_items.recover(world, item_id)
        if holder is not None:
            cost_cp = holder.cost_cp
    elif scene_limit_reached(ctx):
        return scene_limit_clamped(ctx)
    else:
        item_id, cost_cp = create_custom_item(ctx, request, name, reasons)
    add_item(ctx.hero, item_id, qty, cost_cp=cost_cp)
    event = DomainEvent(type="item_gained", data={"item": item_id, "qty": qty})
    apply_events(world, [event])
    ctx.events.append(event)
    word = "Получен предмет" if holder is None else "Возвращён предмет"
    log = [f"{word}: {name} x{qty}"]
    result = {"item_id": item_id, "qty": qty, "created": existing is None}
    return custom_item_decision(request, qty, reasons, result, log)


def use_item(ctx, request):
    hero = ctx.hero
    found = find_item(ctx.registry, request.item_id)
    if found is None:
        return Invalid(
            code="unknown_item",
            message=f"нет предмета {request.item_id!r} в реестре" + allowed(item_ids(ctx.registry)),
        )
    if request.qty < 1:
        return Invalid(code="bad_amount", message="количество должно быть не меньше 1")
    have = count_item(hero, request.item_id)
    if have < 1:
        return Invalid(code="no_item", message=f"у героя нет предмета {request.item_id!r}")
    item = found[1] if found[0] == "item" else None
    if item is None or not item.effects or item.effects[0].type not in USE_EFFECTS:
        return rejected(
            "нечего применить",
            f"У предмета {found[1].name} нет эффекта применения: опиши по факту.",
        )
    now_s = ctx.bundle.world.clock.now_s
    if item.effects[0].type == "heal":
        scene = ctx.scene
        qty = min(request.qty, have)
        left = consumables_left(scene, ctx.cfg.limits)
        if left is not None:
            qty = max(0, min(qty, left))
            if qty == 0:
                return rejected(
                    f"лимит расходников за сцену: {ctx.cfg.limits.consumables_per_scene}",
                    "В этой сцене больше нельзя применять лечебные расходники: "
                    "предмет не применён, опиши по факту.",
                )
            scene.consumables_used += qty
        log = [heal_once(hero, item, ctx.registry, ctx.rng) for _ in range(qty)]
        return Decision(status="accepted", result={"item_id": request.item_id, "qty": qty}, log=log)
    line, until, was_active = drink_once(hero, item, ctx.registry, now_s)
    result = {"item_id": request.item_id, "qty": 1, "until": until}
    if was_active:
        result["extended"] = True
    return Decision(status="accepted", result=result, log=[line])


def consumables_left(scene, limits):
    # сколько лечебных расходников ещё можно применить за сцену; None -- сцены нет, лимита нет
    if scene is None:
        return None
    return limits.consumables_per_scene - scene.consumables_used


def heal_once(hero, item, registry, rng) -> str:
    # одно лечебное зелье: применяет и возвращает строку лога
    healed = use_inventory_item(hero, item.id, registry, rng)
    hp = f"{hero.creature.hp_current}/{hero.creature.hp_max}"
    return f"{hero.name}: {item.name} +{healed} HP, {hp}"


def drink_once(hero, item, registry, now_s):
    # эликсир с эффектом на время: (строка лога, «до hh:mm», действовал ли уже)
    was_active = drink_item(hero, item.id, registry, now_s)
    until = clock_text(now_s + (item.effects[0].duration_s or 0))
    if was_active:
        name = item.short_name or item.name
        return f"{hero.name}: {name} уже действовала — продлена до {until}", until, True
    parts = []
    for effect in item.effects:
        if effect.type == "ac_bonus":
            parts.append(f"+{effect.value} КД")
        elif effect.type == "resist":
            parts.append(f"сопротивление {effect.damage_type}")
    return f"{hero.name}: {item.name} — {', '.join(parts)} до {until}", until, False


def single_npc(spell, kind) -> bool:
    # цель -- один NPC: одиночное состояние и Рассеивание магии
    return kind == "dispel" or (kind == "condition" and not has_effect(spell, "area"))


def spell_target(ctx, spell, kind, target):
    # цель заклинания: (герой или NPC или None, Invalid или None); None без Invalid -- предмет
    # инвентаря (Опознание)
    hero = ctx.hero
    if kind == "utility":
        special = utility_target(ctx, spell, target)
        if special is not None:
            return special
    single = single_npc(spell, kind)
    npc = None
    if target is not None and target != "hero":
        npc = ctx.bundle.world.npcs.get(target)
        if npc is None:
            return None, Invalid(
                code="unknown_npc",
                message=f"нет NPC {target!r}" + allowed(ctx.bundle.world.npcs),
            )
        if npc.status != "alive" or npc.location_id != hero.location_id:
            return None, Invalid(
                code="bad_target", message=f"{npc.name} сейчас не рядом с героем или не жив"
            )
    if (kind == "mark" or single) and npc is None:
        return None, Invalid(code="bad_target", message=f"{spell.name} нужна цель: NPC в локации")
    needs_creature = kind in ("heal", "buff", "max_hp", "cure", *DEFENSE_KINDS) or single
    if needs_creature and npc is not None and npc.creature is None:
        return None, Invalid(
            code="bad_target", message=f"у {npc.name} нет состояния здоровья: цель не подходит"
        )
    if npc is not None:
        return npc, None
    if spell.id in UNARMORED_ONLY and hero.equipped.armor is not None:
        return None, Invalid(
            code="bad_target", message=f"{spell.name}: действует только на существо без доспеха"
        )
    return hero, None


def revive_target(ctx, spell, target):
    # цель Оживления: тело мёртвого NPC рядом с героем, не позже окна от смерти (Покой удлиняет)
    npc = ctx.bundle.world.npcs.get(target)
    if npc is None:
        return None, Invalid(
            code="unknown_npc",
            message=f"нет NPC {target!r}" + allowed(ctx.bundle.world.npcs),
        )
    now_s = ctx.bundle.world.clock.now_s
    window_s = revive_rules.window_of(spell)
    if npc.location_id != ctx.hero.location_id or not revive_rules.revivable(
        npc, now_s, window_s
    ):
        limit = "минуты" if window_s == revive_rules.WINDOW_S else "10 дней"
        return None, Invalid(
            code="bad_target",
            message=(
                f"{npc.name}: нужно тело NPC рядом с героем, умершего не более {limit} назад "
                "(под Покоем — до 10 дней)"
            ),
        )
    return npc, None


def revive_npc(ctx, spell, npc) -> list[str]:
    revive_rules.raise_npc(npc, spell, ctx.bundle.world.clock.now_s)
    event = DomainEvent(type="creature_revived", data={"id": npc.id})
    apply_events(ctx.bundle.world, [event])
    ctx.events.append(event)
    return [f"  {spell.name}: {npc.name} жив, 1 HP"]


def cure_out(ctx, spell, who) -> str:
    # вне боя: снимает первое по порядку данных состояние или степень истощения
    removed = cure_one(who.creature, effect_of(spell, "remove_condition").conditions)
    if removed is None:
        return f"  {spell.name}: на {who.name} снимать нечего"
    if removed == "exhaustion":
        return f"  {spell.name}: с {who.name} снята {EXHAUSTION_WORD}"
    word = ctx.registry.get("condition", removed).name
    return f"  {spell.name}: с {who.name} снято — {word}"


def polymorph_beast(ctx, spell, request):
    # Превращение вне боя (решение 10 К9): только на себя, зверь -- variant с ПО не выше уровня
    if request.target not in (None, "hero"):
        return None, Invalid(code="bad_target", message=f"вне боя {spell.name} — только на себя")
    choices = [m.id for m in beasts(ctx.registry, Fraction(ctx.hero.sheet.level))]
    if request.variant not in choices:
        return None, Invalid(
            code="bad_variant", message=f"{spell.name}: нужен variant — зверь" + allowed(choices),
        )
    return ctx.registry.get("monster", request.variant), None


def combat_ready(spell, kind) -> bool:
    # Святилище и зоны (кроме Магического круга) читаются только в бою
    if kind == "zone":
        return effect_of(spell, "zone").mode == "circle"
    return kind != "sanctuary"


def cast_spell(ctx, request):
    hero = ctx.hero
    if hero.status == "dead":
        return Invalid(code="hero_dead", message="герой мёртв и не творит заклинаний")
    if ctx.bundle.session.active_combat is not None:
        return Invalid(
            code="in_combat", message="в бою заклинания творятся пунктами cast:… из списка боя"
        )
    if not ctx.registry.has("spell", request.spell_id):
        return Invalid(
            code="unknown_spell",
            message=f"нет заклинания {request.spell_id!r}" + allowed(ctx.registry.ids("spell")),
        )
    spell = ctx.registry.get("spell", request.spell_id)
    if request.divine_intervention:
        problem = intervention.problem(hero, spell, request.circle, ctx.registry)
    elif request.natural_recovery:
        problem = natural_recovery.problem(hero, spell, request.circle, ctx.registry)
    elif request.contact_patron:
        problem = contact_patron.problem(hero, spell, request.circle, ctx.registry)
    else:
        problem = cast_problem(
            hero, spell, request.circle, request.free, ctx.registry,
            default_cast_check_registry(), ritual=request.ritual,
        )
    if problem is not None:
        return Invalid(code=problem[0], message=problem[1])
    kind = spell_kind(spell)
    if kind == "rider":
        return Invalid(code="combat_only", message=f"{spell.name} заряжается только в бою")
    if not combat_ready(spell, kind):
        return Invalid(code="combat_only", message=f"{spell.name} читается только в бою")
    one_target = kind in ("buff", "max_hp", *DEFENSE_KINDS)
    one_target = one_target or (kind == "condition" and not has_effect(spell, "area"))
    if one_target and request.circle > spell.level:
        return Invalid(
            code="bad_circle",
            message=f"вне боя {spell.name} — базовым кругом: цель одна",
        )
    variants = variants_of(spell)
    if variants:
        if request.variant not in variants:
            return Invalid(
                code="bad_variant",
                message=f"{spell.name}: нужен variant" + allowed(variants),
            )
        spell = with_variant(spell, request.variant)
        if kind == "conjure" and not minions.enough(hero, spell, ctx.registry):
            return Invalid(
                code="bad_variant", message=f"{spell.name}: на такой размер не хватает мест"
            )
    beast = None
    if kind == "polymorph":
        beast, invalid = polymorph_beast(ctx, spell, request)
        if invalid is not None:
            return invalid
    if kind == "revive":
        who, invalid = revive_target(ctx, spell, request.target)
    else:
        who, invalid = spell_target(ctx, spell, kind, request.target)
    if invalid is not None:
        return invalid
    world = ctx.bundle.world
    if request.ritual:
        world.clock.advance(RITUAL_SECONDS)
    now_s = world.clock.now_s
    if request.divine_intervention:
        intervention.spend(hero)
    elif request.natural_recovery:
        natural_recovery.spend(hero)
    elif request.contact_patron:
        contact_patron.spend(hero)
    elif not request.ritual:
        spend_cast(hero, ctx.registry, spell, request.free, request.circle)
    if request.divine_intervention:
        head = f"{hero.name}: Божественное вмешательство — {spell.name} ({spell.level} круг)"
    elif request.natural_recovery:
        head = f"{hero.name}: Естественное восстановление — {spell.name} ({spell.level} круг)"
    elif request.contact_patron:
        head = (
            f"{hero.name}: Связь с покровителем — {spell.name} без ячейки, "
            "спасбросок Инт успешен сам"
        )
    elif request.ritual:
        head = f"{hero.name} читает {spell.name} (ритуал, 10 минут, ячейка не тратится)"
    elif spell.level == 0:
        head = f"{hero.name} читает {spell.name} (заговор)"
    elif request.free:
        head = f"{hero.name} читает {spell.name} ({spell.level} круг, бесплатное применение)"
    else:
        pool = slot_pool(hero.creature.resources, request.circle)
        head = (
            f"{hero.name} читает {spell.name} "
            f"({request.circle} круг, ячейки {pool.current}/{pool.max})"
        )
    log = [head]
    result = {"spell_id": spell.id, "circle": request.circle}
    if request.ritual:
        concentration_note(ctx, log, result)
    wasted, lines = roll_cast_checks(
        hero, spell, default_cast_check_registry(), ctx.registry, ctx.rng,
        default_modifier_registry(), now_s,
    )
    log += lines
    if wasted:
        if request.ritual:
            log.append("  ритуал не удался, десять минут потрачены впустую")
        else:
            log.append("  заклинание не удалось, ячейка потрачена впустую")
        result["wasted"] = True
        return Decision(status="accepted", result=result, log=log)
    if kind == "heal":
        amount, text = roll_heal(spell, hero, ctx.registry, ctx.rng, request.circle)
        healed = heal(who, amount)
        creature = who.creature
        log.append(
            f"{spell.name}: {text} → {who.name} HP {creature.hp_current}/{creature.hp_max}"
        )
        result["healed"] = healed
        result["target"] = who.name
        result["hp"] = creature.hp_current
        line = blessed_healer(hero, ctx.registry, spell, request.circle, who is not hero)
        if line is not None:
            log.append(line)
    elif kind == "mark":
        effect = effect_of(spell, "extra_damage")
        start_concentration(hero, world, spell, request.circle, now_s)
        hero.creature.active_effects.append(
            ActiveEffect(
                id=spell.id, source=hero.id, kind="mark_pending",
                params={"target": who.id, "dice": effect.dice, "damage_type": effect.damage_type},
                expires=Expiry(kind="concentration", owner=hero.id),
            )
        )
        log.append(f"  {spell.name}: цель {who.name}, держится концентрация")
        result["target"] = who.name
        result["concentration"] = spell.id
    elif kind == "max_hp":
        log.append(apply_max_hp(ctx, spell, who, now_s))
        result["target"] = who.name
    elif kind == "utility":
        log += cast_utility(ctx, spell, who, request, result)
    elif kind == "zone":
        place_circle(hero, spell, now_s)
        log.append(f"  {spell.name}: вокруг {hero.name}")
    elif kind == "dispel":
        log += dispel_npc(ctx, spell, who, request.circle, now_s)
        result["target"] = who.name
    elif kind == "revive":
        log += revive_npc(ctx, spell, who)
        result["target"] = who.name
    elif kind == "cure":
        log.append(cure_out(ctx, spell, who))
        result["target"] = who.name
    elif kind == "polymorph":
        start_concentration(hero, world, spell, request.circle, now_s)
        hero.creature.active_effects = [
            e for e in hero.creature.active_effects if e.kind != "form"
        ]
        hero.creature.active_effects.append(wild_shape.make_polymorph(beast, hero.id))
        hero.creature.hp_temp = beast.hp
        hero.creature.hp_temp_expires = None
        log.append(f"  {spell.name}: {hero.name} — {beast.name} (временные хиты {beast.hp})")
        result["concentration"] = spell.id
        result["target"] = hero.name
    elif kind == "conjure":
        verb = "" if spell.id == minions.FAMILIAR else " поднимается"
        if spell.concentration:
            # призыв со статблоком (К9.6б): держится концентрацией; сначала снять старую --
            # она уносит прежних призванных, не новых
            start_concentration(hero, world, spell, request.circle, now_s)
            result["concentration"] = spell.id
            verb = " рядом"
        count = minions.add(hero, spell, ctx.registry, now_s, request.circle)
        monster = ctx.registry.get("monster", hero.minions[-1].monster_id)
        times = f" ×{count}" if count > 1 else ""
        log.append(f"  {spell.name}: {monster.name}{times}{verb}")
    elif kind in DEFENSE_KINDS:
        if spell.concentration:
            start_concentration(hero, world, spell, request.circle, now_s)
            result["concentration"] = spell.id
        apply_defense(ctx, spell, who, now_s)
        result["target"] = who.name
        log.append(f"  {spell.name}: на {who.name}")
    elif kind == "condition" and not has_effect(spell, "area"):
        if spell.concentration:
            start_concentration(hero, world, spell, request.circle, now_s)
            result["concentration"] = spell.id
        log += apply_condition(ctx, spell, who, now_s)
        result["target"] = who.name
    else:
        if spell.concentration or kind == "buff":
            start_concentration(hero, world, spell, request.circle, now_s)
            result["concentration"] = spell.id
        if kind == "buff":
            for effect in spell.effects:
                if effect.type == "modifier":
                    creature = who.creature
                    creature.active_effects.append(
                        ActiveEffect(
                            id=spell.id, source=hero.id, kind="modifier",
                            params=modifier_params(effect),
                            expires=Expiry(kind="concentration", owner=hero.id),
                        )
                    )
            result["target"] = who.name
            log.append(f"  {spell.name}: на {who.name}")
    if kind not in ("max_hp", "zone", "conjure"):
        # у Помощи, Магического круга и призванных срок виден по самому эффекту или существу
        add_spell_duration(hero, spell, now_s, request.circle)
    seconds = spell_seconds(spell, request.circle)
    if seconds is not None:
        result["until"] = clock_text(now_s + seconds)
    return Decision(status="accepted", result=result, log=log)


def take_holder(ctx, request):
    # сюжетный предмет уходит к держателю: NPC из локации героя обязателен, кроме spent
    # возвращает (NPC, None) или (None, проблема)
    world = ctx.bundle.world
    if request.item_id not in world.custom_items or request.why == "spent":
        return None, None
    here = [
        n.id for n in world.npcs.values()
        if n.status == "alive" and n.location_id == ctx.hero.location_id
    ]
    if request.holder_npc_id is None:
        return None, Invalid(
            code="holder_required",
            message="сюжетный предмет отдают NPC: укажи holder_npc_id" + allowed(here),
        )
    npc = world.npcs.get(request.holder_npc_id)
    if npc is None:
        return None, Invalid(
            code="unknown_npc", message=f"нет NPC {request.holder_npc_id!r}" + allowed(here)
        )
    if npc.status != "alive" or npc.location_id != ctx.hero.location_id:
        return None, Invalid(
            code="npc_absent", message=f"{npc.name} сейчас не здесь" + allowed(here)
        )
    return npc, None


def take_item(ctx, request):
    found = find_item(ctx.registry, request.item_id)
    if found is None:
        return Invalid(
            code="unknown_item",
            message=f"нет предмета {request.item_id!r} в реестре" + allowed(item_ids(ctx.registry)),
        )
    if request.qty < 1:
        return Invalid(code="bad_amount", message="количество должно быть не меньше 1")
    have = count_item(ctx.hero, request.item_id)
    if have < 1:
        return Invalid(
            code="not_in_inventory",
            message=f"у героя нет предмета {request.item_id!r}",
        )
    item = found[1] if found[0] == "item" else None
    if (
        request.why == "spent" and item is not None and item.effects
        and item.effects[0].type in USE_EFFECTS
    ):
        return rejected(
            "предмет применяется через use_item",
            f"Герой применяет предмет {item.name}: вызови use_item, а не take_item.",
        )
    world = ctx.bundle.world
    npc, problem = take_holder(ctx, request)
    if problem is not None:
        return problem
    qty = min(request.qty, have)
    removed = remove_item(ctx.hero, request.item_id, qty)
    if npc is not None:
        given = InventoryEntry(item_id=request.item_id, qty=qty, cost_cp=removed[0].cost_cp)
        custom_items.hand_to_npc(world, npc, given, world.clock.now_s)
    if request.why != "given":
        # потеря вещи платит цену проваленного броска (given -- не потеря)
        spent_fail_ref(ctx, request.failed_roll_ref)
    log = [f"{TAKE_WORDS[request.why]}: {found[1].name} x{qty}"]
    result = {"item_id": request.item_id, "qty": qty}
    if qty < request.qty:
        return clamped(
            f"запрошено {request.qty}, отдано {qty}",
            f"Отдано только {qty} шт. вместо {request.qty}: опиши по факту.",
            result, log,
        )
    return Decision(status="accepted", result=result, log=log)


def gold_repeated(ctx, amount_cp):
    # turn_seq хода из последних gold_repeat_turns с той же суммой начисления или None
    window = ctx.cfg.limits.gold_repeat_turns
    if window == 0:
        return None
    for turn in ctx.bundle.memory.recent_turns[-window:]:
        if turn.money_delta_cp == amount_cp:
            return turn.turn_seq
    return None


def gold_explicit(ctx, request):
    hero = ctx.hero
    if request.amount_cp is None or request.amount_cp < 1:
        return Invalid(code="bad_amount", message="для explicit нужна amount_cp не меньше 1")
    amount = request.amount_cp
    if request.direction == "gain":
        cap = ctx.cfg.limits.gold_explicit_max_cp_by_level[hero.sheet.level]
        amount = min(amount, cap)
        seq = gold_repeated(ctx, amount)
        if seq is not None:
            return rejected(
                "повтор начисления",
                f"Сумма {money.format_cp(amount)} уже начислена на ходу {seq}; кошель героя "
                f"{money.format_cp(hero.money_cp)}. Повторно не начисляй и не описывай эту "
                "находку снова.",
                report_tag="gold_repeat",
            )
        money.add_money(hero, amount)
        log = [f"Золото: +{money.format_cp(amount)}"]
    else:
        amount = min(amount, hero.money_cp)
        money.spend_money(hero, amount)
        log = [f"Золото: -{money.format_cp(amount)}"]
    result = {"amount_cp": amount, "money_cp": hero.money_cp}
    if amount < request.amount_cp:
        return clamped(
            f"запрошено {request.amount_cp} мм, применено {amount}",
            f"Сумма урезана до {money.format_cp(amount)}: опиши по факту.",
            result, log,
        )
    return Decision(status="accepted", result=result, log=log)


def gold(ctx, request):
    if request.kind == "loot_individual":
        return gold_loot(ctx, request)
    if request.kind == "hoard":
        return gold_hoard(ctx, request)
    return gold_explicit(ctx, request)


def lair_here(ctx):
    # логово, где сейчас герой: локация боя (last_combat.lair_location_id) или локация с тегом
    # lair -- сама локация героя или её предок; нет -- None
    world = ctx.bundle.world
    last = ctx.bundle.session.last_combat
    lair = None if last is None else last.lair_location_id
    place_id = ctx.hero.location_id
    seen = set()
    while place_id is not None and place_id in world.locations and place_id not in seen:
        seen.add(place_id)
        place = world.locations[place_id]
        if place_id == lair or "lair" in place.tags:
            return place_id
        place_id = place.parent_id
    return None


def gold_hoard(ctx, request):
    if request.direction != "gain":
        return Invalid(code="bad_amount", message="hoard только для gain")
    world = ctx.bundle.world
    last = ctx.bundle.session.last_combat
    if ctx.bundle.session.active_combat is not None:
        return Invalid(code="no_combat_loot", message="клад берут не во время боя")
    # после боя с группой-логовом клад берут в её логове, иначе -- в сцене в локации-логове
    lair = None if last is None else last.lair_location_id
    if lair is None:
        lair = lair_here(ctx)
    if lair is None:
        return Invalid(
            code="no_lair", message="клад берут после боя в логове или в сцене в самом логове"
        )
    flag = f"hoard:{lair}"
    if flag in world.flags or (last is not None and last.hoard_looted):
        return Decision(
            status="rejected", reason="клад этого логова уже получен",
            signal_to_master="Клад этого логова уже выдан: больше сокровищ там нет.",
        )
    defeated = [] if last is None else last.defeated
    amount = loot.hoard_treasure(defeated, ctx.rng, ctx.registry, ctx.hero.sheet.level)
    world.flags[flag] = True
    if last is not None:
        last.hoard_looted = True
    money.add_money(ctx.hero, amount)
    return Decision(
        status="accepted", result={"amount_cp": amount, "money_cp": ctx.hero.money_cp},
        log=[f"Клад логова: +{money.format_cp(amount)}"],
    )


def xp_awarded_in_scene(ctx) -> list[int]:
    # turn_seq записей recent_turns текущей сцены, где герою уже начислен опыт
    if ctx.scene is None:
        return []
    return [
        turn.turn_seq for turn in ctx.bundle.memory.recent_turns
        if turn.scene_id == ctx.scene.id
        and any(line.startswith(XP_LOG) for line in turn.outcomes)
    ]


def award_xp(ctx, request):
    limit = ctx.cfg.limits.xp_awards_per_scene
    seqs = xp_awarded_in_scene(ctx) if limit > 0 else []
    if seqs and len(seqs) >= limit:
        return rejected(
            "повтор награды",
            f"За эту сцену опыт уже начислен (ход {seqs[-1]}). Повторно не начисляй; "
            "новая награда — за новую цель в следующей сцене.",
            report_tag="xp_repeat",
        )
    amount = xp.quest_xp(ctx.hero, request.scale, ctx.registry, ctx.cfg)
    ctx.hero.sheet.xp += amount
    return Decision(
        status="accepted", result={"xp": amount, "total_xp": ctx.hero.sheet.xp},
        log=[f"{XP_LOG}{amount} ({request.reason})"],
    )


def concentration_note(ctx, log, result) -> None:
    # после сдвига часов: концентрация героя кончилась по сроку
    ended = expire_concentration(ctx.hero, ctx.bundle.world)
    if ended is not None:
        name = ctx.registry.get("spell", ended).name
        log.append(f"Концентрация: {name} кончилась")
        result["concentration_ended"] = ended
    log += expire_max_hp(ctx.hero, ctx.bundle.world)
    log += purge_expired(ctx.bundle)


def apply_swap(ctx, request, log, result) -> None:
    # смена подготовленных после длинного отдыха (проверена в rest до отдыха)
    spec = request.prepared_swap
    if spec is None:
        return
    swap_prepared(ctx.hero, ctx.registry, spec.drop, spec.take)
    taken = ", ".join(spec.take) or "ничего"
    dropped = ", ".join(spec.drop) or "ничего"
    log.append(f"Подготовлено: {taken}; снято: {dropped}")
    result["prepared"] = list(ctx.hero.sheet.prepared_of())


def swap_invalid(ctx, request):
    # смена подготовленных не годится: Invalid до отдыха (отдых не применяется)
    spec = request.prepared_swap
    if spec is None:
        return None
    cap = None
    if request.kind != "long":
        if "memorize_spell" not in hero_feature_ids(ctx.hero, ctx.registry):
            return Invalid(
                code="swap_long_only", message="подготовленные меняют после длинного отдыха"
            )
        # Запоминание заклинания: после короткого отдыха одна замена
        cap = 1
    problem = swap_problem(ctx.hero, ctx.registry, spec.drop, spec.take, cap)
    if problem is None:
        return None
    return Invalid(code=problem[0], message=problem[1])


def next_long_rest_s(hero, cfg):
    # момент, с которого снова можно длинный отдых; None, если длинного отдыха ещё не было
    end_s = hero.long_rest_end_s
    if end_s is None:
        return None
    return end_s + Duration.parse(cfg.limits.long_rest_cooldown).seconds


def rest_wait_s(ctx, request):
    # сколько секунд до конца кулдауна длинного отдыха; None, если ждать нечего
    # (не длинный отдых, отдыха ещё не было, 0 HP -- его отклоняет long_rest, кулдаун прошёл)
    hero = ctx.hero
    next_s = next_long_rest_s(hero, ctx.cfg)
    if request.kind != "long" or next_s is None or hero.creature.hp_current == 0:
        return None
    wait_s = next_s - ctx.bundle.world.clock.now_s
    return wait_s if wait_s > 0 else None


def long_rest_available(ctx):
    # rest long сейчас пройдёт или подождёт кулдаун сам; оплата ночлега не учитывается
    hero = ctx.hero
    if hero.status == "dead" or hero.creature.hp_current == 0:
        return False
    next_s = next_long_rest_s(hero, ctx.cfg)
    if next_s is None:
        return True
    wait_max = Duration.parse(ctx.cfg.limits.long_rest_wait_max).seconds
    return next_s - ctx.bundle.world.clock.now_s <= wait_max


def sleep_without_rest(ctx, seconds):
    # сдвиг не меньше длинного отдыха при доступном отдыхе без rest в ходе -- сон, время не двигаем
    if seconds < ctx.cfg.time.long_rest_s or ctx.rested or not long_rest_available(ctx):
        return None
    return rejected(
        "сон без отдыха",
        "Это сон: время не двигай, вызови rest long в этом же ходу — отдых сам сдвинет "
        "часы и восстановит HP и ресурсы.",
        report_tag="sleep_not_rest",
    )


def rest_redundant(ctx, request):
    # длинный отдых раньше кулдауна, и ждать дольше long_rest_wait_max: rejected до отдыха;
    # при меньшем ожидании отдых ждёт сам (wait_for_long_rest)
    wait_s = rest_wait_s(ctx, request)
    if wait_s is None or wait_s <= Duration.parse(ctx.cfg.limits.long_rest_wait_max).seconds:
        return None
    next_s = ctx.bundle.world.clock.now_s + wait_s
    return rejected(
        "отдых уже был",
        f"Скажи игроку: длинный отдых снова возможен с {clock_text(next_s)}; сейчас можно "
        "короткий отдых (rest short) или просто подремать/подождать — время двигай "
        "advance_time (until: long_rest — до момента, когда отдых снова можно, затем "
        "rest long в том же ходу), HP и ресурсы при этом не восстанавливаются.",
    )


def wait_for_long_rest(ctx, request):
    # длинный отдых в кулдауне, ждать не дольше long_rest_wait_max: часы идут до конца
    # кулдауна; возвращает момент, до которого герой ждал, или None
    wait_s = rest_wait_s(ctx, request)
    if wait_s is None:
        return None
    clock = ctx.bundle.world.clock
    clock.advance(wait_s)
    return clock.now_s


def closed_lodging(host):
    # все хозяева ночлега закрыты по часам: отказ называет час открытия первого из них
    text = work_hours.closed_text(host.hours)
    return rejected(
        f"ночлег: {text}",
        f"Комнату не сдадут: {text}. Предложи игроку лагерь вне трактира или ждать утра.",
        report_tag="rest_unpaid",
    )


def lodging_unpaid(ctx, request):
    # длинный отдых там, где NPC сдаёт комнаты, только после оплаты ночлега; нет денег даже на
    # самую дешёвую комнату -- отдых свободен (мастер решает сюжетно)
    hero = ctx.hero
    world = ctx.bundle.world
    if request.kind != "long" or not ctx.cfg.services.paid_rest:
        return None
    options = service_rules.lodging_here(world, hero.location_id, ctx.cfg)
    if not options or service_rules.lodging_paid(world, hero.id, ctx.cfg):
        return None
    # часы -- раньше денег: ночью у закрытого хозяина не отдыхает никто (решение 73)
    now_s = world.clock.now_s
    opened = [item for item in options if work_hours.is_open(item[0].hours, now_s)]
    if not opened:
        return closed_lodging(options[0][0])
    options = [
        item for item in opened
        if hero.money_cp >= service_rules.quote(item[2], item[0], world, ctx.cfg, item[1])
    ]
    if not options:
        return None
    return unpaid_refusal(ctx, options)


def unpaid_refusal(ctx, options):
    # отказ в длинном отдыхе без оплаты: хозяева комнат, которым героя хватает на комнату
    willing = [item for item in options if not trade_rules.refuses(item[0].attitude, ctx.cfg)]
    if not willing:
        return rejected(
            "комнату не сдадут",
            "Здесь герою комнату не сдадут (хозяин отказывает): скажи игроку, что отдыхать "
            "нужно в другом месте.",
            report_tag="rest_unpaid",
        )
    npc, kind_id, kind = willing[0]
    if service_rules.is_free(kind_id, kind, npc, ctx.bundle.world, ctx.cfg):
        reason, lead = "комната не взята", f"Комнату у {npc.name} дают даром"
    else:
        reason, lead = "ночлег платный", "Ночлег платный"
    return rejected(
        reason,
        f"{lead}: сначала service buy {kind_id} у {npc.id} (или другая комната из "
        "service list), затем rest long в этом же ходу.",
        report_tag="rest_unpaid",
    )


def cunning(ctx):
    # rest cunning -- Магическая хитрость колдуна (К6 решение 10): минута обряда, не отдых
    lines = rests.magical_cunning(ctx.hero, ctx.registry)
    if not lines:
        return rejected(
            "магическая хитрость недоступна",
            "Скажи игроку: обряд ничего не дал — Магической хитрости нет, она уже "
            "использована до длинного отдыха или ячейки договора полны.",
        )
    clock = ctx.bundle.world.clock
    clock.advance(rests.CUNNING_S)
    return Decision(status="accepted", result={"now_s": clock.now_s}, log=lines)


def rest(ctx, request):
    if request.kind == "cunning":
        return cunning(ctx)
    outcome = rest_apply(ctx, request)
    if isinstance(outcome, Decision) and outcome.status in ("accepted", "clamped"):
        ctx.rested = True
        if ctx.until_done and outcome.report_tag is None:
            # until уже сдвинул время в раньшем раунде хода: двойной сдвиг остаётся, тег репорта
            outcome.report_tag = "until_then_rest"
    return outcome


def rest_apply(ctx, request):
    hero = ctx.hero
    world = ctx.bundle.world
    for check in (rest_redundant, lodging_unpaid, swap_invalid, prey_invalid):
        invalid = check(ctx, request)
        if invalid is not None:
            return invalid
    waited_s = wait_for_long_rest(ctx, request)
    hit_dice = request.hit_dice or 0
    cut = False
    if request.kind == "short" and hit_dice > 0:
        have = sum(pool.current for _, pool, _ in rests.hit_dice_pools(hero.creature))
        if hit_dice > have:
            hit_dice = have
            cut = True
    try:
        if request.kind == "short":
            tired = hero.creature.exhaustion
            healed = rests.short_rest(
                hero, ctx.registry, ctx.rng, world.clock, ctx.cfg, hit_dice=hit_dice
            )
            log = [f"Короткий отдых: восстановлено {healed} HP"]
            if hero.creature.exhaustion < tired:
                log.append(f"Неутомимость: истощение снижено до {hero.creature.exhaustion}")
            log += arcane_recovery.recover(hero, ctx.registry)
            log += natural_recovery.recover(hero, ctx.registry)
        else:
            rests.long_rest(hero, ctx.registry, world.clock, ctx.cfg)
            world.flags.pop(f"{service_rules.LODGING_FLAG}:{hero.id}", None)
            log = ["Длинный отдых: HP и ресурсы восстановлены"]
            if waited_s is not None:
                log.insert(0, f"Герой ждал до {clock_text(waited_s)}")
    except ValueError as error:
        return Invalid(code="rest_impossible", message=str(error))
    result = {"hp": hero.creature.hp_current, "now_s": world.clock.now_s}
    apply_swap(ctx, request, log, result)
    apply_prey(ctx, request, log, result)
    concentration_note(ctx, log, result)
    if cut:
        return clamped(
            f"запрошено костей хитов {request.hit_dice}, потрачено {hit_dice}",
            f"Потрачено только {hit_dice} костей хитов вместо {request.hit_dice}: "
            "опиши отдых по факту.",
            result, log,
        )
    if waited_s is not None:
        return Decision(
            status="clamped", reason="отдых в кулдауне",
            signal_to_master=(
                f"Отдых начался в {clock_text(waited_s)} (герой ждал конца кулдауна): "
                "опиши по факту."
            ),
            result=result, log=log,
        )
    return Decision(status="accepted", result=result, log=log)


def time_log_seconds(text):
    # N из строки «Время идёт: N с»; None, если строка другая
    head, tail = TIME_LOG.split("{}")
    if text.startswith(head) and text.endswith(tail) and text[len(head):-len(tail)].isdigit():
        return int(text[len(head):-len(tail)])
    return None


def time_repeated(ctx, seconds):
    # turn_seq ходов, если все последние time_repeat_turns ходов — праздные часы (сдвиг времени,
    # кратный seconds, без пути и дела: в requests только advance_time и offer_choices); иначе []
    window = ctx.cfg.limits.time_repeat_turns
    if window == 0:
        return []
    idle = {"advance_time", "offer_choices"}
    turns = ctx.bundle.memory.recent_turns[-window:]
    if len(turns) < window:
        return []
    for turn in turns:
        shifts = [time_log_seconds(text) for text in turn.outcomes]
        if not (any(n and n % seconds == 0 for n in shifts) and set(turn.requests) <= idle):
            return []
    return [turn.turn_seq for turn in turns]


def time_by_category(ctx, request):
    world = ctx.bundle.world
    count = request.count or 1
    if request.category == "hour":
        asleep = sleep_without_rest(ctx, count * ctx.cfg.time.advance_categories["hour"])
        if asleep is not None:
            return asleep
        seqs = time_repeated(ctx, ctx.cfg.time.advance_categories["hour"])
        if seqs:
            lead = {1: "Час уже прошёл на ходу", 2: "Два часа подряд уже прошли на ходах"}.get(
                len(seqs), "Часы уже прошли на ходах"
            )
            return rejected(
                "повтор часа",
                f"{lead} {', '.join(map(str, seqs))} без пути и дела. Время не двигай: "
                "опиши сцену по факту, а ожидание продолжай только по просьбе героя.",
                report_tag="time_repeat",
            )
    seconds = 0
    probe = world.clock.model_copy(deep=True)
    for _ in range(count):
        step = time_ops.category_seconds(request.category, probe, ctx.cfg)
        probe.advance(step)
        seconds += step
        if seconds > probe.calendar.seconds_in_year:
            return Invalid(
                code="count_over_year",
                message="за раз можно сдвинуть время не больше чем на год: уменьши count",
            )
    world.clock.advance(seconds)
    result = {"seconds": seconds, "now_s": world.clock.now_s}
    log = [TIME_LOG.format(seconds)]
    if count >= 2:
        log.insert(0, passed_text(request.category, count))
    concentration_note(ctx, log, result)
    return Decision(status="accepted", result=result, log=log)


TIME_UNITS = {
    "hour": ("час", "часа", "часов"),
    "day": ("день", "дня", "дней"),
    "week": ("неделя", "недели", "недель"),
    "month": ("месяц", "месяца", "месяцев"),
}


def plural_form(n, forms):
    # русское склонение: 1 день, 2 дня, 5 дней; 11-14 -- «дней»
    if 11 <= n % 100 <= 14 or n % 10 in (0, 5, 6, 7, 8, 9):
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1]


def passed_text(category, count):
    # «Прошло 8 дней»
    return f"Прошло {count} {plural_form(count, TIME_UNITS[category])}"


def time_until(ctx, request):
    # сдвиг до цели: утро, час суток или момент, когда снова можно длинный отдых
    hero = ctx.hero
    world = ctx.bundle.world
    now_s = world.clock.now_s
    if request.until == "long_rest":
        next_s = next_long_rest_s(hero, ctx.cfg)
        if next_s is None or now_s >= next_s:
            return rejected(
                "отдых уже можно",
                "Длинный отдых уже возможен: вызови rest long, время не двигай.",
            )
        target = next_s
    else:
        hour = ctx.cfg.time.morning_hour if request.until == "morning" else request.until_hour
        target = work_hours.next_hour_s(now_s, hour)
    seconds = target - now_s
    if request.until != "long_rest":
        asleep = sleep_without_rest(ctx, seconds)
        if asleep is not None:
            return asleep
    world.clock.advance(seconds)
    ctx.until_done = True
    result = {"seconds": seconds, "now_s": world.clock.now_s}
    log = [TIME_LOG.format(seconds)]
    concentration_note(ctx, log, result)
    return Decision(status="accepted", result=result, log=log)


def until_invalid(request):
    # until=hour требует час, час без until=hour лишний
    if request.until == "hour" and request.until_hour is None:
        return Invalid(code="until_hour_required", message="для until=hour нужен until_hour 0-23")
    if request.until != "hour" and request.until_hour is not None:
        return Invalid(
            code="until_hour_only_with_hour", message="until_hour задают только с until=hour"
        )
    return None


def until_with_rest_invalid():
    return Invalid(
        code="until_with_rest",
        message="отдых сам двигает время: until вместе с rest не ставь, для сна хватит rest long",
    )


def gold_without_item_rejected():
    return rejected(
        "вещь в этом ответе не выдана",
        "Деньги не списаны: вещь за них в этом ответе не выдана. Опиши по факту; покупку у "
        "торговца оформи через trade buy.",
    )


def advance_time(ctx, request):
    chosen = [x for x in (request.category, request.travel_to, request.until) if x is not None]
    if len(chosen) != 1:
        return Invalid(
            code="category_travel_to_or_until",
            message="нужно ровно одно из category, travel_to и until",
        )
    if request.count not in (None, 1) and request.category is None:
        return Invalid(code="count_only_with_category", message="count задают только с category")
    if request.until is not None:
        if ctx.rested:
            return until_with_rest_invalid()
        return until_invalid(request) or time_until(ctx, request)
    if request.category is not None:
        if request.purpose is None:
            return Invalid(
                code="purpose_required",
                message="с category нужна цель purpose: wait (ждём) или work (герой занят делом)",
            )
        if request.purpose == "travel":
            return rejected(
                "путь категорией времени",
                "Время не сдвинуто: путь не идёт категорией. Для пути между местами ставь "
                "travel_to; места нет на карте — сначала location_create.",
            )
        return time_by_category(ctx, request)
    return travel(ctx, request)


def no_route_message(ctx, target, pace):
    # пути нет: причина, если его закрывает род транспорта (с именами перевозчиков локации героя),
    # иначе допустимые id достижимых мест
    world = ctx.bundle.world
    here = ctx.hero.location_id
    journey = ctx.hero.journey
    if journey is not None and here == journey.road_id:
        closing = next(
            (t for t in ctx.cfg.time.transports
             if road_path(world, journey, target, ctx.cfg, t) is not None),
            None,
        )
    else:
        closing = time_ops.closing_transport(world, here, target, ctx.cfg, pace)
    if closing is None:
        return f"отсюда нет пути в {target!r}" + hero_reachable(world, ctx.hero)
    name = world.locations[target].name
    kind = ctx.cfg.time.transports[closing]
    message = f"до «{name}» {kind.only} — нужен {kind.name} транспорт"
    ferrymen = service_rules.passage_providers(world, here, closing, ctx.cfg)
    if ferrymen:
        message += "; перевозят: " + ", ".join(npc.name for npc in ferrymen)
    return message


def settle_leg(ctx, request, route, pace, stop):
    # отрезок кончился на пути route (stop -- переход и пройдено по нему секунд): journey героя и
    # место остановки -- узел (0 секунд) или «дорога»; возвращает id места
    index, offset = stop
    hero = ctx.hero
    world = ctx.bundle.world
    old = hero.journey
    journey = old or Journey(to=request.travel_to, pace=pace, start_id=hero.location_id)
    journey.to = request.travel_to
    if offset == 0:
        journey.from_id, journey.edge_to, journey.edge_done_s = "", "", 0
        hero.journey = journey
        return route[index - 1][0]
    end_id = route[index][0]
    if old is not None and index == 0 and hero.location_id == old.road_id:
        # на том же ребре: вперёд к дальнему концу или назад к узлу выхода
        done = old.edge_done_s + (offset if end_id == old.edge_to else -offset)
        ends = (old.from_id, old.edge_to)
    else:
        done = offset
        ends = (route[index - 1][0] if index else hero.location_id, end_id)
    journey.from_id, journey.edge_to = ends
    journey.edge_done_s = done
    hero.journey = journey
    open_road(world, journey, world.clock.now_s)
    return journey.road_id


def target_problem(ctx, request):
    # Invalid: цели нет или это «дорога» пути; иначе None
    world = ctx.bundle.world
    target = world.locations.get(request.travel_to)
    if target is None:
        return Invalid(
            code="unknown_location",
            message=f"нет локации {request.travel_to!r}" + hero_reachable(world, ctx.hero),
        )
    if target.temporary:
        return Invalid(
            code="temporary_location",
            message=f"{request.travel_to!r} — «дорога» пути: travel_to ведёт в узлы маршрута"
            + hero_reachable(world, ctx.hero),
        )
    return None


def stay_decision(ctx, request):
    # герой уже в цели: без пути -- отказ; с незаконченным путём (решение 114) -- «остаюсь»:
    # путь снят, часы на месте
    hero = ctx.hero
    world = ctx.bundle.world
    name = world.locations[request.travel_to].name
    if hero.journey is None:
        return rejected(
            f"герой уже в «{name}»",
            f"Герой уже в «{name}»: опиши сцену на месте, travel_to не повторяй",
        )
    goal = world.locations[hero.journey.to].name
    end_journey(world, hero)
    result = {
        "seconds": 0, "now_s": world.clock.now_s, "location_id": hero.location_id, "path": [],
        "stayed": True,
    }
    line = f"Путь к «{goal}» прерван: остаёшься в «{name}»"
    return Decision(status="accepted", result=result, log=[line])


def travel_line(ctx, target, seconds, path, leg, goal=None):
    # строка ленты и остаток пути: отрезок (прошло, осталось) или прибытие (через узлы пути);
    # goal -- цель, до которой герой не дошёл: путь оборван в target
    world = ctx.bundle.world
    hero = ctx.hero
    if leg:
        left_s = journey_left_s(world, hero, ctx.cfg)
        walked = time_ops.minutes_text(hero.journey.walked_s)
        left = time_ops.minutes_text(left_s)
        return f"В пути к «{target.name}»: прошло {walked}, осталось {left}", left_s
    if goal is None:
        line = f"Путь в «{target.name}»: {seconds} с"
    else:
        line = f"Путь к «{goal.name}» прерван в «{target.name}»: {seconds} с"
    if len(path) > 1:
        line += " (через " + ", ".join(world.locations[i].name for i in path[:-1]) + ")"
    return line, None


def net_refusal(ctx):
    # герой опутан ловушкой, и освободиться можно: путь закрыт, «остаться» (stay_decision) раньше
    net = hidden_rules.trap_condition(ctx.registry, ctx.hero.creature)
    if net is None:
        return None
    return rejected(
        "герой опутан: сначала освободись",
        f"Герой опутан ловушкой «{net[1].name}» и не может уйти: освобождение — trap_escape. "
        "Опиши по факту.",
    )


def exit_spring(ctx, request, route):
    # страховка на выходе: срабатывает скрытая ловушка «на пути», путь прерван, часы стоят
    placed = hidden_rules.spring_on_exit(ctx, route)
    if placed is None:
        return None
    hero = ctx.hero
    world = ctx.bundle.world
    here = world.locations[hero.location_id]
    log, data = spring(ctx, here, placed)
    goal = world.locations[request.travel_to].name
    end_journey(world, hero)
    log.append(f"Путь к «{goal}» прерван: остаёшься в «{here.name}»")
    result = {
        "seconds": 0, "now_s": world.clock.now_s, "location_id": here.id, "path": [],
        "stayed": True, **data,
    }
    name = ctx.registry.get("trap", placed.trap_id).name
    signal = (
        f"При уходе героя сработала скрытая ловушка «{name}»: опиши её по факту. "
        f"Путь к «{goal}» прерван, герой остался в «{here.name}»."
    )
    return Decision(status="accepted", result=result, log=log, signal_to_master=signal)


def travel(ctx, request):
    hero = ctx.hero
    world = ctx.bundle.world
    problem = target_problem(ctx, request)
    if problem is not None:
        return problem
    pace = hero.journey.pace if hero.journey else request.pace or "normal"
    route = hero_route(world, hero, request.travel_to, ctx.cfg, pace)
    if route == []:
        return stay_decision(ctx, request)
    if not route:
        return Invalid(code="no_route", message=no_route_message(ctx, request.travel_to, pace))
    held = net_refusal(ctx) or exit_spring(ctx, request, route)
    if held is not None:
        return held
    origin = hidden_rules.origin_of(world, hero)
    route = hidden_rules.cut_route(world, route)
    total = sum(s for _, s in route)
    limit = ctx.cfg.time.journey_from_s
    seconds = steed_seconds(hero, world.clock.now_s, min(total, limit))
    world.clock.advance(seconds)
    if total > limit:
        stop = leg_stop(route, limit)
        here = settle_leg(ctx, request, route, pace, stop)
        hero.journey.walked_s += seconds
        route = route[:stop[0]]
    else:
        here = route[-1][0]
    hero.location_id = here
    companions = []
    for npc in world.npcs.values():
        if npc.follows == hero.id and npc.status == "alive":
            npc.location_id = here
            companions.append(npc.name)
    returned = service_rules.return_ferrymen(world, here)
    path = [location_id for location_id, _ in route]
    for location_id in path:
        event = DomainEvent(type="location_visited", data={"id": location_id})
        apply_events(world, [event])
        ctx.events.append(event)
    result = {"seconds": seconds, "now_s": world.clock.now_s, "location_id": here, "path": path}
    target = world.locations[request.travel_to if total > limit else here]
    cut = total <= limit and here != request.travel_to
    goal = world.locations[request.travel_to] if cut else None
    line, left_s = travel_line(ctx, target, seconds, path, total > limit, goal)
    if left_s is None:
        end_journey(world, hero)
    else:
        result["left_s"] = left_s
    log = [line]
    if companions:
        log.append("С тобой: " + ", ".join(companions))
    concentration_note(ctx, log, result)
    came_from = path[-2] if len(path) > 1 else origin
    reprisal.waylay(ctx, here, log)
    notes = [
        service_rules.returned_signal(world, returned),
        hidden_rules.enter(ctx, here, came_from, log),
    ]
    if cut:
        notes.append(
            f"Герой встал в «{target.name}», не дойдя до «{goal.name}»: дальше — новым travel_to."
        )
    signal = " ".join(note for note in notes if note) or None
    return Decision(status="accepted", result=result, log=log, signal_to_master=signal)


def prey_invalid(ctx, request):
    # смена варианта умения (Добыча охотника, Тактика защиты) не годится: Invalid до отдыха
    for option, feature_id, _ in swaps(request):
        if option is None:
            continue
        problem = feature_swap_problem(ctx.hero, ctx.registry, feature_id, option)
        if problem is not None:
            return Invalid(code=problem[0], message=problem[1])
    return None


def apply_prey(ctx, request, log, result) -> None:
    # смена вариантов умений после отдыха (проверена в rest до отдыха)
    for option, feature_id, key in swaps(request):
        if option is None:
            continue
        old = ctx.hero.sheet.feature_choices[feature_id][0]
        swap_feature_choice(ctx.hero, ctx.registry, feature_id, option)
        names = [ctx.registry.get("feature", i).name for i in (feature_id, option, old)]
        log.append(f"{names[0]}: {names[1]} (было: {names[2]})")
        result[key] = option
