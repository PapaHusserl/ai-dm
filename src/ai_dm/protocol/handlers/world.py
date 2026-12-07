from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.hints import CREATE_FIRST, allowed, hero_reachable
from ai_dm.rules import aims, divine, goals, reprisal, uniqueness, work_hours
from ai_dm.rules.attitude import at_least, tier_name, tier_of
from ai_dm.rules.auto_flags import RESERVED_FLAG_PREFIXES, apply_events
from ai_dm.rules.creatures import ensure_creature
from ai_dm.rules.knowledge import note_favor, note_secret, shorten_text
from ai_dm.rules.mortality_guard import remove_creature
from ai_dm.rules.npc_memory import events_full, has_kind, refresh_weight, remember
from ai_dm.rules.npc_names import looks_like_kind, shown_name
from ai_dm.rules.results import Rejected
from ai_dm.rules.secrets import reveal
from ai_dm.rules.services import PAID_COMPANY_FLAG, keeper_hint
from ai_dm.rules.trade import DAY_S
from ai_dm.rules.triggers_eval import event_active
from ai_dm.state.creature import AppliedCondition
from ai_dm.state.gender import GENDER_WORDS
from ai_dm.state.memory import add_entry
from ai_dm.state.relations import (
    MEMORY_KIND_TITLES,
    NPC_EVENT_TEXT_MAX,
    WARM_KINDS,
    NpcEvent,
)
from ai_dm.state.world import (
    NPC,
    Connection,
    DangerMark,
    GarrisonEntry,
    GlobalEvent,
    Location,
    TradeProfile,
)

MASTER_DEATH_CAUSES = ("goal", "hazard")
# события, которые возникают только из сработавшего триггера (ТЗ 4.1.2)
CAUSED_EVENT_TYPES = ("war", "plague")
# поля цели в npc_update: первое -- вид, остальные имеют смысл только с ним
GOAL_FIELDS = ("goal_kind", "goal_target", "goal_text", "goal_status")
AIM_FIELDS = ("dream", "aim_text", "aim_status")


def rejected(reason, signal, report_tag=None):
    return Decision(
        status="rejected", reason=reason, signal_to_master=signal, report_tag=report_tag
    )


def set_flag(ctx, request):
    for prefix in RESERVED_FLAG_PREFIXES:
        if request.name.startswith(prefix + ":"):
            return Invalid(
                code="reserved_flag",
                message=f"префикс {prefix}: занят, этот флаг ставит только движок",
            )
    value = request.value
    if value in ("true", "false"):
        value = value == "true"
    ctx.bundle.world.flags[request.name] = value
    log = [f"Флаг {request.name} = {value}"]
    if request.name.startswith("debt_paid:") and value is True:
        # услуга богу выполнена: долг снят, благосклонность разморожена
        key = request.name[len("debt_paid:"):]
        scene = ctx.scene
        if scene is not None and divine.debt_in_scene(ctx.bundle.heroes, key, scene.id):
            return rejected(
                "долг ещё не исполнен",
                "Долг богу нельзя снять в той же сцене, где бог спас героя: услуга ещё не "
                "исполнена. Флаг не поставлен.",
            )
        if divine.pay_debt(ctx.bundle.world, ctx.bundle.heroes, key):
            log.append(f"Долг богу выплачен: {key}")
    return Decision(status="accepted", log=log)


def npc_create(ctx, request):
    world = ctx.bundle.world
    if not 1 <= len(request.means) <= 3:
        return Invalid(code="means_count", message="у NPC от одного до трёх средств")
    if request.location_id is not None and request.location_id not in world.locations:
        return Invalid(
            code="unknown_location",
            message=f"нет локации {request.location_id!r}" + allowed(world.locations),
        )
    problem = create_problem(ctx, request)
    if problem is not None:
        return problem
    npc = NPC(
        id=request.id, name=request.name, named=bool(request.named), key=bool(request.key),
        motive=request.motive or "", means=request.means,
        location_id=request.location_id or ctx.hero.location_id, origin="ai",
        hours=work_hours.from_pair(request.open_hour, request.close_hour),
    )
    conflicts = uniqueness.check_npc(world, npc, ctx.bundle.heroes)
    if conflicts:
        return rejected("; ".join(conflicts), conflict_signal(ctx, npc, conflicts))
    world.npcs[npc.id] = npc
    decision = Decision(
        status="accepted", result={"npc_id": npc.id}, log=[f"Новый NPC: {npc.name}"]
    )
    change_identity(npc, request, decision)
    if request.trade_kind is not None:
        make_merchant(ctx, npc, request.trade_kind)
        decision.log.append(f"{npc.name} торгует: {request.trade_kind}")
    if request.services is not None:
        add_services(npc, request.services, decision)
    return decision


def create_problem(ctx, request):
    # Invalid/rejected для npc_create: торговец, услуги, хозяин заведения без услуг; иначе None
    problem = new_merchant_problem(ctx, request.trade_kind, request.key) or offer_problem(
        ctx, request, None
    )
    if problem is not None:
        return problem
    location = ctx.bundle.world.locations.get(request.location_id or ctx.hero.location_id)
    if location is None or ctx.mode == "world":
        return None
    return keeper_problem(
        location, request.means, request.services, request.trade_kind,
        ("NPC не создан", request.name),
    )


def conflict_signal(ctx, npc, conflicts):
    # сигнал мастеру при конфликте имени/id нового NPC; при занятом имени — кто его держит
    world, heroes = ctx.bundle.world, ctx.bundle.heroes
    if npc.named and uniqueness.name_conflict(world, heroes, npc.name):
        kind, text = uniqueness.name_holder(world, heroes, npc.name)
        both = len(conflicts) > 1
        id_part = f"; id {npc.id!r} тоже занят" if both else ""
        advice = "Если это тот же NPC — используй его id, иначе придумай" if kind == "npc" \
            else "Придумай"
        return (
            f"NPC не создан: имя «{npc.name}» занято: {text}{id_part}. "
            f"{advice} другое имя{' и id' if both else ''}."
        )
    return "NPC не создан: " + "; ".join(conflicts) + ". Придумай другое имя и id."


def services_problem(ctx, request):
    # Invalid, если среди услуг запроса есть id, которого нет в реестре услуг; иначе None
    kinds = ctx.cfg.services.kinds
    unknown = [kind_id for kind_id in request.services or [] if kind_id not in kinds]
    if unknown:
        return Invalid(
            code="unknown_service",
            message=f"нет услуг {', '.join(unknown)}" + allowed(kinds),
        )
    return None


def hours_problem(request, current):
    # Invalid при неверной паре open_hour/close_hour; rejected, если запрос даёт торговлю или
    # услуги, а часов нет ни в запросе, ни у NPC (current); иначе None
    try:
        hours = work_hours.from_pair(request.open_hour, request.close_hour)
    except ValueError as error:
        return Invalid(code="bad_hours", message=str(error))
    if hours is not None or current is not None:
        return None
    if request.trade_kind is None and not request.services:
        return None
    return rejected(
        "торговцу и NPC с услугами нужны часы работы",
        "Запрос не принят: назови часы работы — open_hour и close_hour в этом же запросе. "
        "Образцы: трактирщик 6–21, цирюльник 6–12, платная компания 21–6; круглосуточно — 0 и 24.",
    )


def offer_problem(ctx, request, current):
    # услуги запроса и часы работы (current — часы NPC сейчас); сначала услуги
    return services_problem(ctx, request) or hours_problem(request, current)


def add_services(npc, ids, decision):
    # объединение без дублей, снятия услуг нет
    npc.services += [kind_id for kind_id in dict.fromkeys(ids) if kind_id not in npc.services]
    decision.log.append(f"{npc_label(npc)} оказывает: {', '.join(npc.services)}")
    decision.result["services"] = list(npc.services)


def new_merchant_problem(ctx, kind, key):
    # Invalid/rejected для назначения торговца мастером или None; kind None -- не назначают
    if kind is None:
        return None
    presets = ctx.cfg.trade.presets
    if kind not in presets:
        return Invalid(
            code="unknown_trade_kind", message=f"нет типа торговца {kind!r}" + allowed(presets)
        )
    if key:
        return rejected(
            "ключевого NPC в торговцы превращает только пак",
            "NPC не стал торговцем: ключевых NPC мастер в торговцы не превращает. Опиши иначе.",
        )
    scene = ctx.scene
    if scene is not None and scene.merchants_created >= ctx.cfg.trade.new_merchants_per_scene:
        return rejected(
            f"лимит новых торговцев за сцену: {ctx.cfg.trade.new_merchants_per_scene}",
            "В этой сцене больше нельзя назначать торговцев: опиши иначе.",
        )
    return None


def make_merchant(ctx, npc, kind):
    now_s = ctx.bundle.world.clock.now_s
    preset = ctx.cfg.trade.presets[kind]
    npc.trade = TradeProfile(
        kind=kind, purse_cp=preset.purse_cp, restock_at_s=now_s + ctx.cfg.trade.restock_days * DAY_S
    )
    if ctx.scene is not None:
        ctx.scene.merchants_created += 1


def edge_problem(ctx, request, spec, connections):
    # Invalid: неизвестный род пути или пара уже связана (ребро в запросе выше либо ребро
    # существующей локации spec.to к новой); иначе None
    kinds = ctx.cfg.time.route_kinds
    if spec.kind not in kinds:
        return Invalid(
            code="unknown_route_kind",
            message=f"нет рода пути {spec.kind!r}" + allowed(kinds),
        )
    if ctx.bundle.world.locations[spec.to].temporary:
        return Invalid(
            code="road_edge",
            message=f"ребро {request.id!r} — {spec.to!r}: {spec.to!r} — «дорога» пути, "
            "свяжи с узлом маршрута",
        )
    back = ctx.bundle.world.locations[spec.to].connections
    if any(c.to == spec.to for c in connections) or any(c.to == request.id for c in back):
        return Invalid(
            code="edge_exists",
            message=f"{request.id!r} и {spec.to!r} уже связаны: одно ребро на пару, "
            "время в обе стороны одно",
        )
    return None


def garrison_problem(ctx, garrison):
    # Invalid: неизвестный монстр или число меньше 1; иначе None
    for entry in garrison:
        if not ctx.registry.has("monster", entry.monster_id):
            return Invalid(
                code="unknown_monster",
                message=f"нет монстра {entry.monster_id!r}"
                + allowed(ctx.registry.narrator_monster_ids()),
            )
        if entry.count < 1:
            return Invalid(code="bad_amount", message="в гарнизоне не меньше одного существа")
    return None


def owner_problem(ctx, owner):
    # Invalid: хозяина логова нет ни среди фракций, ни среди NPC; иначе None
    world = ctx.bundle.world
    if owner is None or owner in world.factions or owner in world.npcs:
        return None
    return Invalid(
        code="unknown_owner",
        message=f"нет хозяина {owner!r}; owner — id фракции или NPC"
        + allowed(world.factions | world.npcs),
    )


def location_create(ctx, request):
    world = ctx.bundle.world
    if request.parent_id is not None and request.parent_id not in world.locations:
        return Invalid(
            code="unknown_location",
            message=f"нет локации {request.parent_id!r}" + allowed(world.locations),
        )
    if request.parent_id is not None and world.locations[request.parent_id].temporary:
        return Invalid(
            code="temporary_location",
            message=f"{request.parent_id!r} — «дорога» пути: parent_id — область или узел маршрута"
            + hero_reachable(world, ctx.hero),
        )
    connections = []
    for spec in request.connections or []:
        if spec.to not in world.locations:
            return Invalid(
                code="unknown_location",
                message=f"нет локации {spec.to!r}" + allowed(world.locations),
            )
        if spec.distance_m < 0:
            return Invalid(code="bad_amount", message="расстояние не может быть отрицательным")
        problem = edge_problem(ctx, request, spec, connections)
        if problem is not None:
            return problem
        route_kind = ctx.cfg.time.route_kinds[spec.kind]
        needs = bool(route_kind.transport) and (
            spec.needs_transport or ctx.cfg.time.transports[route_kind.transport].always
        )
        connections.append(
            Connection(
                to=spec.to, distance_m=spec.distance_m, kind=spec.kind, needs_transport=needs
            )
        )
    problem = garrison_problem(ctx, request.garrison) or owner_problem(ctx, request.owner)
    if problem is not None:
        return problem
    location = Location(
        id=request.id, name=request.name, parent_id=request.parent_id,
        description=request.description or "", connections=connections,
        hostile=request.hostile, origin="ai", owner=request.owner,
        garrison=[GarrisonEntry(monster_id=e.monster_id, count=e.count) for e in request.garrison],
    )
    conflicts = uniqueness.check_location(world, location, ctx.bundle.heroes)
    if conflicts:
        return rejected(
            "; ".join(conflicts),
            "Локация не создана: " + "; ".join(conflicts)
            + ". Место то же — используй существующий id, иначе придумай другое имя и id.",
        )
    problem = connection_problem(ctx, request)
    if problem is not None:
        return problem
    world.locations[location.id] = location
    return Decision(
        status="accepted", result={"location_id": location.id},
        log=[f"Новая локация: {location.name}"],
    )


def connection_problem(ctx, request):
    # rejected: нет родителя или связь внутри родителя длиннее лимита; иначе None
    world = ctx.bundle.world
    if not request.parent_id:
        return rejected(
            "не указан parent_id",
            "Локация не создана: укажи parent_id — здание, двор, город или область из "
            "locations/known_locations. Опиши место иначе или повтори с родителем.",
        )
    limit = ctx.cfg.locations.inside_max_m
    parent = world.locations[request.parent_id]
    for spec in request.connections or []:
        if spec.distance_m > limit and uniqueness.inside_of(world, request.parent_id, spec.to):
            return rejected(
                f"связь {spec.to} длиннее {limit} м внутри {request.parent_id}",
                f"Локация не создана: внутри {parent.name} связи не длиннее {limit} м: "
                f"{spec.to} — {spec.distance_m} м; место дальше — выбери другого родителя.",
            )
    return None


def wanted_attitude(ctx, npc, delta) -> int:
    # отношение после сдвига delta с учётом шага, остатка за сцену и границ ±100
    left = max(0, ctx.cfg.attitude.per_scene - ctx.attitude_spent.get(npc.id, 0))
    amount = min(abs(delta), ctx.cfg.attitude.step, left)
    wanted = amount if delta > 0 else -amount
    return max(-100, min(100, npc.attitude + wanted))


def change_attitude(ctx, npc, delta, decision):
    spent = ctx.attitude_spent
    before = npc.attitude
    npc.attitude = wanted_attitude(ctx, npc, delta)
    # лимит сцены и лог -- по фактическому изменению (у предела ±100 оно меньше)
    applied = npc.attitude - before
    spent[npc.id] = spent.get(npc.id, 0) + abs(applied)
    decision.result["attitude"] = npc.attitude
    tier = tier_of(npc.attitude, ctx.cfg).name
    decision.log.append(
        f"Отношение {npc_label(npc)}: {applied:+d} (теперь {npc.attitude}, {tier})"
    )
    if ctx.scene is not None:
        refresh_weight(npc, ctx.scene)
    if abs(applied) < abs(delta):
        decision.status = "clamped"
        decision.reason = f"запрошено {delta:+d}, применено {applied:+d}"
        decision.signal_to_master = (
            f"Отношение изменено только на {applied:+d}: опиши реакцию по факту."
        )


def romance_gate(ctx, npc, delta=0) -> bool:
    # текущий герой платил этому NPC за близость, а отношение (с поправкой delta, как в
    # change_attitude) ниже порога романа (У1 П2)
    paid = ctx.bundle.world.flags.get(f"{PAID_COMPANY_FLAG}:{ctx.hero.id}:{npc.id}")
    attitude = wanted_attitude(ctx, npc, delta)
    return bool(paid) and not at_least(attitude, ctx.cfg.services.romance_tier, ctx.cfg)


def change_memory(ctx, npc, request, decision):
    # событие в память NPC о герое (сцена обязательна: проверено в memory_problem);
    # вес новой записи -- потраченное за сцену отношение (звать после change_attitude)
    scene = ctx.scene
    text = request.memory_text or ""
    short = shorten_text(text, NPC_EVENT_TEXT_MAX)
    kind = request.memory_kind
    if kind == "romance" and romance_gate(ctx, npc):
        # платная близость до порога -- сделка, не роман; отношение уже применено
        kind = "deal"
        decision.status = "clamped"
        decision.report_tag = "paid_not_romance"
        decision.reason = "платная близость не роман"
        decision.log.append(f"{npc_label(npc)} запомнит это как сделку")
        decision.signal_to_master = (
            f"Для {npc_label(npc)} это сделка, роман — со ступени "
            f"«{tier_name(ctx.cfg.services.romance_tier, ctx.cfg)}»: "
            "записано как сделка, опиши по факту."
        )
        if has_kind(npc, scene, "deal"):
            # deal не тёплый вид: дубль защитой сцены не отсекается
            decision.log[-1] = f"{npc_label(npc)} уже помнит сделку в этой сцене"
            return
    title = MEMORY_KIND_TITLES[kind]
    if kind in WARM_KINDS and has_kind(npc, scene, kind):
        # отношение из этого запроса уже применено, дубль вида в сцене в память не пишется
        decision.status = "clamped"
        decision.reason = f"{kind} уже записан в этой сцене"
        decision.log.append(f"{npc_label(npc)} уже помнит это в этой сцене: {title}")
        decision.signal_to_master = (
            f"{npc_label(npc)} уже помнит {kind} в этой сцене: "
            "повтор не записан, опиши по факту."
        )
        return
    event = NpcEvent(kind=kind, turn_seq=ctx.turn_seq, text=short)
    remember(npc, scene, event, ctx.cfg.npc_memory)
    decision.log.append(f"{npc_label(npc)} запомнит это: {title}")
    if short != text:
        note = f"текст укорочен до {NPC_EVENT_TEXT_MAX}"
        decision.log.append(f"{npc_label(npc)}: {note}")
        decision.reason = f"{decision.reason}; {note}" if decision.reason else note
        decision.signal_to_master = (
            f"{decision.signal_to_master} " if decision.signal_to_master else ""
        ) + f"Память NPC: {note} знаков."
        if decision.status == "accepted":
            decision.status = "clamped"
            decision.report_tag = "text-shortened"


def change_follows(ctx, npc, request, decision):
    # hero -- NPC идёт с героем, none -- отстал; живой NPC обязателен для присоединения
    if request.follows == "hero":
        npc.follows = ctx.hero.id
        decision.log.append(f"{npc_label(npc)} идёт с героем")
    else:
        npc.follows = None
        decision.log.append(f"{npc_label(npc)} остаётся (не идёт с героем)")
    decision.result["follows"] = npc.follows


def npc_label(npc) -> str:
    # имя NPC для логов и сообщений игроку: настоящее имя выжившего боя до знакомства не светится
    return shown_name(npc)


CONDITION_SOURCE = "npc_update"
# значение поля condition -> (id состояния, ставится ли, строка ленты)
CONDITION_CHANGES = {
    "bound": ("bound", True, "связан"),
    "unbound": ("bound", False, "развязан"),
    "unconscious": ("unconscious", True, "без сознания"),
    "conscious": ("unconscious", False, "приходит в себя"),
}


def change_condition(ctx, npc, request, decision):
    # постановка без срока и без броска; снятие -- только записей этого источника
    condition_id, setting, line = CONDITION_CHANGES[request.condition]
    if setting:
        ensure_creature(npc, ctx.registry)
        if any(c.id == condition_id for c in npc.creature.conditions):
            return
        npc.creature.conditions.append(AppliedCondition(id=condition_id, source=CONDITION_SOURCE))
    else:
        if npc.creature is None:
            return
        kept = [
            c for c in npc.creature.conditions
            if (c.id, c.source) != (condition_id, CONDITION_SOURCE)
        ]
        if len(kept) == len(npc.creature.conditions):
            return
        npc.creature.conditions = kept
    decision.log.append(f"{npc_label(npc)}: {line}")


def change_name(npc, request, decision):
    # рассказчик дал безымянному выжившему имя; игроку оно откроется, когда прозвучит в тексте
    npc.name = request.name.strip()
    npc.named = True
    decision.log.append(f"{npc_label(npc)}: получил имя")


def change_identity(npc, request, decision):
    # пол и местоимения: None -- не менять
    # gender "unset" и pronouns "-" (только npc_update) -- сбросить
    if request.gender is not None:
        npc.gender = None if request.gender == "unset" else request.gender
        word = "не задан" if npc.gender is None else GENDER_WORDS[npc.gender]
        decision.log.append(f"{npc_label(npc)}: пол {word}")
    if request.pronouns is not None:
        npc.pronouns = "" if request.pronouns == "-" else request.pronouns
        decision.log.append(f"{npc_label(npc)}: местоимения {npc.pronouns or 'не заданы'}")


def evidence_ok(ctx, request, own_roll=True) -> bool:
    # причина goal/hazard и ещё не потраченный бросок этого хода (own_roll -- за кадром бросок
    # должен быть броском этого же NPC)
    ref = request.evidence_ref
    return (
        own_roll and request.cause in MASTER_DEATH_CAUSES and ctx.rolls.get(ref) is not None
        and ref not in ctx.used_rolls
    )


def death_refused(ctx, request, own_roll=True) -> bool:
    # отказ только для смерти; уход (gone) -- без причины и броска, отказа нет
    return request.status == "dead" and not evidence_ok(ctx, request, own_roll)


def change_status(ctx, npc, request, decision, own_roll=True):
    world = ctx.bundle.world
    # уход без проверенной причины и броска -- причина left, непроверенная причина в сейв не
    # пишется, бросок не тратится
    proven = request.status == "dead" or evidence_ok(ctx, request, own_roll)
    cause = request.cause if proven else "left"
    done = remove_creature(
        world, npc.id, request.status, cause, by=request.by, text=request.text or ""
    )
    if isinstance(done, list):
        if proven:
            ctx.used_rolls.add(request.evidence_ref)
        apply_events(world, done)
        ctx.events.extend(done)
        decision.log.append(f"{npc_label(npc)}: {request.status} ({cause})")
        aims.sweep_aims(npc)
        if request.status == "dead" and request.by == ctx.hero.id:
            goals.on_npc_killed(ctx.bundle, ctx.hero, npc, ctx.cfg)
            decision.log += reprisal.on_chief_killed(world, ctx.cfg, ctx.hero, npc)
    else:
        decision.log.append(f"{npc_label(npc)}: уже мёртв, ничего не изменилось")
    decision.result["status"] = npc.status


def goal_problem(ctx, npc, request):
    # Invalid, если с целью что-то не так: поля без вида, чужая мишень, повтор, нет цели к закрытию
    if request.goal_kind is None:
        return goal_fields_problem(request)
    target = goal_target_of(ctx, request)
    if target not in ctx.bundle.world.npcs and all(h.id != target for h in ctx.bundle.heroes):
        return Invalid(
            code="unknown_goal_target",
            message=f"нет мишени {target!r}; goal_target — id героя или NPC"
            + allowed(ctx.bundle.world.npcs),
        )
    if request.goal_kind == "love" and request.goal_status is None and (
        target not in ctx.bundle.world.npcs
        and romance_gate(ctx, npc, request.attitude_delta or 0)
    ):
        return rejected(
            "платная близость не роман",
            f"Цель love на героя у {npc_label(npc)} не поставлена: для NPC это сделка, "
            f"роман — со ступени «{tier_name(ctx.cfg.services.romance_tier, ctx.cfg)}».",
            report_tag="paid_not_romance",
        )
    return goal_state_problem(npc, request, target)


def goal_target_of(ctx, request) -> str:
    # мишень цели; пусто = текущий герой
    return request.goal_target or ctx.hero.id


def goal_fields_problem(request):
    if nothing_to_change(request, *GOAL_FIELDS[1:]):
        return None
    return Invalid(
        code="goal_fields_without_kind",
        message="goal_target, goal_text и goal_status нужны только с goal_kind",
    )


def goal_state_problem(npc, request, target):
    # постановка цели мёртвому (или уходящему в этом же запросе) NPC, повторной цели
    # или закрытие несуществующей; закрытие мёртвому разрешено
    kind = request.goal_kind
    active = goals.find_active(npc, kind, target) is not None
    adding = request.goal_status is None
    if adding and request.status is not None:
        return Invalid(
            code="goal_kind_with_status", message="постановка цели и status нельзя в одном запросе"
        )
    if adding and npc.status != "alive":
        return Invalid(code="npc_not_alive", message=f"{npc_label(npc)} не жив: цель не ставится")
    if adding and active:
        return Invalid(code="goal_exists", message=f"цель {kind} на {target} у NPC уже активна")
    if not adding and not active:
        return Invalid(code="no_such_goal", message=f"нет активной цели {kind} на {target}")
    return None


def change_goal(ctx, npc, request, decision):
    # поставить цель (мишень NPC -- цель на NPC) или закрыть активную: done | dropped
    world = ctx.bundle.world
    kind = request.goal_kind
    target = goal_target_of(ctx, request)
    if request.goal_status is not None:
        goals.close_goal(npc, kind, target, request.goal_status)
        decision.log.append(f"{npc_label(npc)}: цель {kind} — {request.goal_status}")
        return
    add = goals.add_npc_goal if target in world.npcs else goals.add_goal
    add(npc, kind, target, request.goal_text or goals.NARRATIVE[kind], world.clock.now_s)
    decision.log.append(f"{npc_label(npc)}: новая цель {kind}")


def npc_aims_problem(ctx, npc, request):
    # долгая цель, затем мечта и ближняя цель
    return goal_problem(ctx, npc, request) or aim_request_problem(npc, request)


def aim_request_problem(npc, request):
    # Invalid для aim_status без aim_text и для отказа правил ближних целей, иначе None
    if request.aim_text is None:
        if request.aim_status is not None:
            return Invalid(code="aim_status_without_text", message="aim_status нужен с aim_text")
        return None
    reason = aims.aim_problem(npc, request.aim_text, request.aim_status or "none")
    if reason is None:
        return None
    return Invalid(code="aim_refused", message=f"{npc_label(npc)}: {reason}")


def change_dream_aim(ctx, npc, request, decision):
    # мечта: "-" -- сбросить; ближняя цель: поставить или закрыть по тексту
    if request.dream is not None:
        npc.dream = "" if request.dream.strip() == "-" else request.dream.strip()
        decision.log.append(f"{npc_label(npc)}: мечта {npc.dream or 'сброшена'}")
    if request.aim_text is not None:
        status = request.aim_status or "none"
        aims.apply_aim(npc, request.aim_text, status, ctx.bundle.world.clock.now_s)
        word = "новая ближняя цель" if status == "none" else f"ближняя цель {status}"
        decision.log.append(f"{npc_label(npc)}: {word}")


def nothing_to_change(request, *names) -> bool:
    return all(getattr(request, name) is None for name in names)


def update_problem(ctx, npc, request):
    # Invalid/rejected, если изменение не принимается, иначе None
    if nothing_to_change(
        request, "attitude_delta", "status", "follows", "trade_kind", "gender", "pronouns",
        "memory_kind", "memory_text", "name", "services", "location_id", "open_hour", "close_hour",
        "condition", *GOAL_FIELDS, *AIM_FIELDS,
    ):
        return Invalid(code="empty_update", message="в npc_update нечего менять")
    if request.follows == "hero" and npc.status != "alive":
        return Invalid(code="npc_not_alive", message=f"{npc_label(npc)} не жив: не идёт с героем")
    if request.condition is not None and npc.status != "alive":
        return Invalid(
            code="npc_not_alive", message=f"{npc_label(npc)} не жив: состояние не меняется"
        )
    if request.trade_kind is not None and request.status is not None:
        return Invalid(
            code="trade_kind_with_status", message="trade_kind и status нельзя в одном запросе"
        )
    return (
        name_problem(ctx, npc, request) or memory_problem(ctx, npc, request)
        or death_problem(ctx, npc, request) or merchant_goal_problem(ctx, npc, request)
    )


def merchant_goal_problem(ctx, npc, request):
    # отдельная функция: пятый операнд цепочки в update_problem даёт smell «Complex binary
    # expression»
    return (
        move_problem(ctx, npc, request)
        or merchant_update_problem(ctx, npc, request) or offer_problem(ctx, request, npc.hours)
        or npc_aims_problem(ctx, npc, request)
    )


def location_problem(world, npc, request):
    # Invalid, если перенос NPC не принимается: нет такой локации или NPC не жив; иначе None
    if request.location_id is None:
        return None
    if request.location_id not in world.locations:
        return Invalid(
            code="unknown_location",
            message=f"нет локации {request.location_id!r}" + allowed(world.locations),
        )
    if npc.status != "alive":
        return Invalid(code="npc_not_alive", message=f"{npc_label(npc)} не жив: не перемещается")
    return None


def move_problem(ctx, npc, request):
    # перенос NPC в npc_update: общая проверка локации и хозяин заведения (за кадром — без неё)
    return location_problem(ctx.bundle.world, npc, request) or keeper_update_problem(
        ctx.bundle.world, npc, request
    )


def keeper_update_problem(world, npc, request):
    # хозяин заведения без услуг и торговли не переносится в заведение; иначе None
    if request.location_id is None or npc.services or npc.trade is not None:
        return None
    return keeper_problem(
        world.locations[request.location_id], npc.means, request.services, request.trade_kind,
        (f"{npc_label(npc)} не перемещён", npc_label(npc)),
    )


def keeper_problem(location, means, services, trade_kind, who):
    # rejected, если NPC похож на хозяина заведения, а услуг и торговли у него нет; иначе None;
    # who -- (начало сигнала, имя NPC)
    head, name = who
    hint = None if services or trade_kind is not None else keeper_hint(location.name, means)
    if hint is None:
        return None
    return rejected(
        "хозяин заведения без услуг и торговли",
        f"{head}: {name} похож на хозяина «{location.name}», а услуг и торговли у него нет. "
        f"Укажи services или trade_kind (для «{location.name}» обычно {hint}); "
        "если он не хозяин — назови его занятие в means точнее.",
    )


def change_location(ctx, npc, request, decision):
    world = ctx.bundle.world
    npc.location_id = request.location_id
    decision.log.append(f"{npc_label(npc)}: теперь в {world.locations[npc.location_id].name}")
    decision.result["location_id"] = npc.location_id


def name_problem(ctx, npc, request):
    # имя назначается один раз и только безымянному выжившему боя
    if request.name is None:
        return None
    if npc.origin != "engine" or npc.named:
        return Invalid(code="name_locked", message=f"{npc_label(npc)}: имя не меняется")
    name = request.name.strip()
    if not name:
        return Invalid(code="empty_name", message="имя пустое")
    return rejected_name(ctx, npc, name)


def rejected_name(ctx, npc, name):
    # имя совпадает с видом существа или занято -- отказ; иначе None
    if looks_like_kind(ctx.registry, npc, name):
        return rejected(
            f"имя {name!r} совпадает с видом существа",
            f"Имя не назначено: {name!r} — название вида, а не имя. Придумай личное имя.",
        )
    if uniqueness.name_conflict(ctx.bundle.world, ctx.bundle.heroes, name):
        return rejected(
            f"имя {name!r} уже занято",
            f"Имя не назначено: {name!r} уже занято (NPC, бог, фракция или герой). "
            "Придумай другое имя.",
        )
    return None


def memory_problem(ctx, npc, request):
    if request.memory_kind is None:
        if request.memory_text is None:
            return None
        return Invalid(code="memory_text_without_kind", message="memory_text нужен с memory_kind")
    if ctx.scene is None:
        return Invalid(code="no_scene", message="память NPC пишется в сцене, а сцены сейчас нет")
    if not events_full(npc, ctx.scene, ctx.cfg.npc_memory):
        return None
    # до любых изменений: отношение тоже не применяется
    return rejected(
        f"в сцене уже {ctx.cfg.npc_memory.max_events_per_scene} событий памяти",
        f"{npc_label(npc)} больше не запомнит в этой сцене: лимит событий памяти. Опиши по факту.",
        report_tag="limit-exceeded",
    )


def death_problem(ctx, npc, request):
    if request.status is None or not death_refused(ctx, request):
        return None
    # до любых изменений: отношение тоже не применяется
    return rejected(
        "у смерти должна быть причина (goal или hazard) и не потраченный бросок этого хода",
        f"{npc_label(npc)} остаётся жив: смерть без причины goal/hazard и "
        "evidence_ref на не потраченный бросок этого хода не принимается. Опиши иначе.",
        report_tag="invalid-death",
    )


def npc_update(ctx, request):
    npc = ctx.bundle.world.npcs.get(request.npc_id)
    if npc is None:
        return Invalid(
            code="unknown_npc",
            message=f"нет NPC {request.npc_id!r}" + allowed(ctx.bundle.world.npcs) + CREATE_FIRST,
        )
    problem = update_problem(ctx, npc, request)
    if problem is not None:
        return problem
    decision = Decision(status="accepted")
    if request.location_id is not None:
        change_location(ctx, npc, request, decision)
    if request.follows is not None:
        change_follows(ctx, npc, request, decision)
    if request.name is not None:
        change_name(npc, request, decision)
    if request.condition is not None:
        change_condition(ctx, npc, request, decision)
    change_identity(npc, request, decision)
    if request.attitude_delta is not None:
        change_attitude(ctx, npc, request.attitude_delta, decision)
    if request.memory_kind is not None:
        change_memory(ctx, npc, request, decision)
    if request.goal_kind is not None:
        change_goal(ctx, npc, request, decision)
    change_dream_aim(ctx, npc, request, decision)
    if request.status is not None:
        change_status(ctx, npc, request, decision)
    if request.trade_kind is not None:
        make_merchant(ctx, npc, request.trade_kind)
        decision.log.append(f"{npc_label(npc)} торгует: {request.trade_kind}")
        decision.result["trade_kind"] = request.trade_kind
    if request.services is not None:
        add_services(npc, request.services, decision)
    if request.open_hour is not None:
        npc.hours = work_hours.from_pair(request.open_hour, request.close_hour)
    return decision


def merchant_update_problem(ctx, npc, request):
    kind = request.trade_kind
    if kind is None:
        return None
    if npc.status != "alive":
        return Invalid(code="npc_not_alive", message=f"{npc_label(npc)} не жив: не торгует")
    if npc.trade is not None:
        return rejected(
            f"{npc_label(npc)} уже торговец",
            f"{npc_label(npc)} уже торгует: тип торговца не меняется.",
        )
    return new_merchant_problem(ctx, kind, npc.key)


def favor_change_for(ctx, owner, key, request, frozen=False):
    # общая часть favor_change: лимиты шага и сцены, хроника, слуга при -9
    world = ctx.bundle.world
    if request.god_id not in world.pantheon:
        return Invalid(
            code="unknown_god",
            message=f"нет бога {request.god_id!r}" + allowed(world.pantheon),
        )
    if request.delta == 0:
        return Invalid(code="bad_amount", message="сдвиг благосклонности не может быть нулевым")
    god = world.pantheon[request.god_id]
    if frozen:
        return rejected(
            "долг не выполнен",
            f"Благосклонность {god.name} заморожена: герой не выплатил долг за спасение. "
            "Опиши иначе.",
        )
    applied = divine.change_favor(
        owner, request.god_id, request.delta, ctx.favor_spent, key, ctx.cfg
    )
    decision = Decision(status="accepted")
    decision.result["mood"] = divine.approx_label(owner.favor[request.god_id])
    decision.result["applied"] = applied
    decision.log.append(
        f"Благосклонность {god.name} к {owner.name}: {applied:+d} ({request.reason})"
    )
    if applied != 0:
        add_entry(
            ctx.bundle, "favor",
            f"{god.name} к {owner.name}: {applied:+d} ({request.reason})",
            [owner.id, god.id],
        )
    if abs(applied) < abs(request.delta):
        decision.status = "clamped"
        decision.report_tag = "limit-exceeded"
        decision.reason = f"запрошено {request.delta:+d}, применено {applied:+d}"
        decision.signal_to_master = (
            f"Благосклонность изменена только на {applied:+d}: опиши реакцию по факту."
        )
    return decision


def favor_change(ctx, request):
    # мастер меняет только благосклонность героя; NPC -- роль world
    if request.target != "hero":
        return Invalid(
            code="hero_only", message="благосклонность NPC меняет только ход мира: target = hero"
        )
    hero = ctx.hero
    decision = favor_change_for(
        ctx, hero, request.god_id, request, frozen=request.god_id in hero.divine.frozen
    )
    if isinstance(decision, Invalid) or decision.status == "rejected":
        return decision
    note_favor(
        hero, ctx.bundle.world.pantheon[request.god_id],
        f"{decision.result['mood']} ({request.reason})", ctx.bundle.world.clock.now_s,
        ctx.cfg.knowledge,
    )
    hated = divine.tier(hero.favor[request.god_id]) == -3
    if hated and divine.add_servant_trigger(ctx.bundle.world, hero, request.god_id, ctx.cfg):
        decision.log.append("Бог пошлёт слугу охотиться на героя")
    return decision


def pray(ctx, request):
    hero = ctx.hero
    world = ctx.bundle.world
    if request.god_id not in world.pantheon:
        return Invalid(
            code="unknown_god",
            message=f"нет бога {request.god_id!r}" + allowed(world.pantheon),
        )
    god = world.pantheon[request.god_id]
    now_s = world.clock.now_s
    if hero.favor.get(request.god_id, 0) < 6:
        return rejected(
            "бог не слышит молитву",
            f"{god.name} не отвечает на молитву: благосклонности недостаточно. "
            "Опиши молитву без чудесного ответа.",
        )
    if request.god_id in hero.divine.frozen:
        return rejected(
            "бог ждёт услугу",
            f"{god.name} не отвечает на молитву: герой не выплатил долг. "
            "Опиши молитву без чудесного ответа.",
        )
    if not divine.can_pray(hero, request.god_id, now_s):
        return rejected(
            "сегодня герой уже молился",
            f"Сегодня герой уже молился: {god.name} больше не отвечает до завтра. "
            "Опиши молитву без чудесного ответа.",
        )
    divine.pray(hero, request.god_id, now_s)
    return Decision(
        status="accepted", result={"god_id": god.id},
        log=[f"Молитва {god.name} услышана: на сегодня преимущество в критический момент"],
    )


def change_deity(ctx, request):
    hero = ctx.hero
    world = ctx.bundle.world
    if request.god_id not in world.pantheon:
        return Invalid(
            code="unknown_god",
            message=f"нет бога {request.god_id!r}" + allowed(world.pantheon),
        )
    god = world.pantheon[request.god_id]
    if hero.deity_id == request.god_id:
        return Invalid(code="same_deity", message=f"{god.name} уже бог героя")
    applied = divine.change_deity(hero, request.god_id)
    bonus = f", благосклонность {applied:+d}" if applied else ""
    text = f"Герой сменил бога: теперь {god.name} ({request.reason}{bonus})"
    add_entry(ctx.bundle, "favor", text, [hero.id, god.id])
    note_favor(
        hero, god, f"новый бог героя ({request.reason})", world.clock.now_s, ctx.cfg.knowledge
    )
    return Decision(status="accepted", result={"god_id": god.id}, log=[text])


def offer_choices(ctx, request):
    if not 2 <= len(request.choices) <= 3:
        return Invalid(code="choices_count", message="нужно два или три варианта")
    ctx.bundle.session.offered_choices = list(request.choices)
    return Decision(status="accepted", log=["Варианты ответа предложены"])


def end_scene(ctx, request):
    if ctx.scene is not None:
        ctx.scene.closed_reason = "end_scene"
        if request.summary:
            ctx.scene.summary = request.summary
    ctx.scene_summary = request.summary
    return Decision(status="accepted", log=["Сцена закрыта"])


def end_chapter(ctx, request):
    ctx.chapter_title = request.title
    chapter = ctx.bundle.session.current_chapter
    if chapter is not None:
        chapter.closed_reason = "end_chapter"
        if request.title:
            chapter.title = request.title
    return Decision(status="accepted", log=["Глава закрыта"])


def reveal_secret(ctx, request):
    npc = ctx.bundle.world.npcs.get(request.npc_id)
    if npc is None:
        return Invalid(
            code="unknown_npc",
            message=f"нет NPC {request.npc_id!r}" + allowed(ctx.bundle.world.npcs),
        )
    secret = next((s for s in npc.secrets if s.id == request.secret_id), None)
    if secret is None:
        return Invalid(
            code="unknown_secret",
            message=f"у {npc.name} нет секрета {request.secret_id!r}"
            + allowed([s.id for s in npc.secrets]),
        )
    if secret.revealed:
        return Decision(status="accepted", log=[f"Секрет {npc.name} уже раскрыт"])
    done = reveal(
        npc, secret.id, ctx.bundle.world, ctx.hero, narrative_confirmed=secret.narrative_ok
    )
    if isinstance(done, Rejected):
        return rejected(
            "ещё рано",
            f"Секрет {npc.name} раскрывать ещё рано: условие не выполнено. Не раскрывай его.",
        )
    ctx.events.extend(done)
    note_secret(ctx.hero, npc, secret, ctx.bundle.world.clock.now_s, ctx.cfg.knowledge)
    return Decision(
        status="accepted", result={"npc_id": npc.id, "secret_id": secret.id, "text": secret.text},
        log=[f"Секрет раскрыт: {npc.name}"],
    )


def warn_danger(ctx, request):
    world = ctx.bundle.world
    if request.location_id not in world.locations:
        return Invalid(
            code="unknown_location",
            message=f"нет локации {request.location_id!r}" + allowed(world.locations),
        )
    now_s = world.clock.now_s
    mark = next((m for m in world.dangers if m.location_id == request.location_id), None)
    if mark is None:
        world.dangers.append(
            DangerMark(location_id=request.location_id, text=request.text, at_s=now_s)
        )
    else:
        mark.text = request.text
        mark.at_s = now_s
    world.flags[f"danger:{request.location_id}"] = True
    name = world.locations[request.location_id].name
    return Decision(
        status="accepted", result={"location_id": request.location_id},
        log=[f"Опасность в «{name}»: {request.text}"],
    )


def event_start(ctx, request):
    world = ctx.bundle.world
    if any(event.id == request.id for event in world.events):
        return Invalid(code="duplicate_event", message=f"событие {request.id!r} уже есть")
    for region in request.regions:
        if region not in world.locations:
            return Invalid(
                code="unknown_location",
                message=f"нет локации {region!r}" + allowed(world.locations),
            )
    if request.event_type in CAUSED_EVENT_TYPES:
        if not request.regions:
            return Invalid(
                code="regions_required",
                message=f"{request.event_type}: нужны regions (id локаций)",
            )
        fired = [item.ref for item in world.fired]
        if request.cause not in fired:
            return rejected(
                "война и чума возникают только из сработавшего триггера (cause)",
                f"Событие {request.event_type} не начато: cause должен быть ref сработавшего "
                "триггера. Опиши иначе.",
            )
    now_s = world.clock.now_s
    event = GlobalEvent(
        id=request.id, type=request.event_type, regions=list(request.regions), started_s=now_s,
        cause=request.cause,
        mortality_multiplier=ctx.cfg.world.event_multipliers.get(request.event_type, 1),
    )
    world.events.append(event)
    add_entry(ctx.bundle, "event", f"Началось событие: {event.type}", [event.id])
    return Decision(
        status="accepted", result={"event_id": event.id}, log=[f"Началось событие: {event.type}"]
    )


def event_end(ctx, request):
    world = ctx.bundle.world
    event = next((e for e in world.events if e.id == request.id), None)
    if event is None:
        return Invalid(
            code="unknown_event",
            message=f"нет события {request.id!r}" + allowed([e.id for e in world.events]),
        )
    now_s = world.clock.now_s
    if not event_active(event, now_s):
        return Decision(status="accepted", log=[f"Событие {event.type} уже закончено"])
    # закрытие запишет в хронику тик, один раз
    event.ends_at_s = now_s
    return Decision(status="accepted", log=[f"Событие закончилось: {event.type}"])


def unsupported_action(ctx, request):
    return Decision(
        status="accepted", report_tag="missing-mechanic",
        log=[f"Нет механики: {request.description}"],
    )
