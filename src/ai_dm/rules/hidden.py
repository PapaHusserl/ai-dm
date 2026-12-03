from ai_dm.rules import tension
from ai_dm.rules.derived import ability_modifier, passive_perception
from ai_dm.rules.names import SKILL_NAMES
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.state.creature import CreatureState
from ai_dm.state.world import Ambush, Hidden, PlacedTrap

# source состояния, наложенного ловушкой: trap:<id реестра>
TRAP_SOURCE = "trap:"
# в названиях навыков для игрока Восприятие зовётся Внимательностью (как в листе героя)
NAMES = {**SKILL_NAMES, "perception": "Внимательность"}
TRAP_STATES = {
    "hidden": "скрыта", "found": "найдена", "disarmed": "обезврежена", "sprung": "сработала",
}
NO_HIDDEN = "[отладка] Скрытого здесь нет"


def trap_line(registry, trap, passive) -> str:
    entry = registry.get("trap", trap.trap_id)
    disarm = entry.disarm
    how = "без броска" if disarm.skill is None else f"{NAMES[disarm.skill]} СЛ {disarm.dc}"
    detect = entry.detect
    note = f" (пассивная {passive})" if detect.skill == "perception" else ""
    return (
        f"[отладка] Ловушка {trap.id}: {entry.name} — {TRAP_STATES[trap.state]}; "
        f"найти: {NAMES[detect.skill]} СЛ {detect.dc}{note}; обезвредить: {how}"
    )


def ambush_line(location, passive) -> str:
    ambush = location.hidden.ambush
    troop = ", ".join(f"{entry.monster_id} ×{entry.count}" for entry in location.garrison)
    noticed = "замечена" if ambush.noticed else "не замечена"
    state = "сыграна" if ambush.played else noticed
    return (
        f"[отладка] Засада: {troop} — Скрытность {ambush.stealth} против пассивной {passive}, "
        f"{state}"
    )


def hidden_lines(registry, hero, location) -> list[str]:
    # строки скрытого в локации: сначала ловушки, затем засада; нет скрытого -- одна строка
    hidden = location.hidden
    if hidden is None or not (hidden.traps or hidden.ambush):
        return [NO_HIDDEN]
    passive = passive_perception(hero, registry)
    lines = [trap_line(registry, trap, passive) for trap in hidden.traps]
    if hidden.ambush is not None:
        lines.append(ambush_line(location, passive))
    return lines


def is_hostile(world, location_id) -> bool:
    # метка hostile у самой локации или у предка по parent_id
    place = world.locations.get(location_id)
    seen = set()
    while place is not None and place.id not in seen:
        if place.hostile:
            return True
        seen.add(place.id)
        place = world.locations.get(place.parent_id)
    return False


def cut_route(world, route):
    # путь обрывается на первой враждебной локации, где скрытое ещё не расставлено
    for index, (location_id, _) in enumerate(route):
        if world.locations[location_id].hidden is None and is_hostile(world, location_id):
            return route[: index + 1]
    return route


def roll_traps(ctx, level) -> list[str]:
    # id ловушек реестра по броску к6 и уровню героя; без повторов
    config = ctx.cfg.traps
    roll = ctx.rng.randbelow(6) + 1
    count = 0 if roll < config.one_from else 1 if roll < config.two_from else 2
    pool = [
        trap_id for trap_id in ctx.registry.ids("trap")
        if ctx.registry.get("trap", trap_id).levels[0] <= level
        <= ctx.registry.get("trap", trap_id).levels[1]
    ]
    picked = []
    while len(picked) < min(count, len(pool)):
        trap_id = pool[ctx.rng.randbelow(len(pool))]
        if trap_id not in picked:
            picked.append(trap_id)
    return picked


def notice_traps(ctx, traps) -> None:
    # пассивная Внимательность героя против СЛ обнаружения; Анализ пассивно не находит
    passive = passive_perception(ctx.hero, ctx.registry)
    for trap in traps:
        detect = ctx.registry.get("trap", trap.trap_id).detect
        if detect.skill == "perception" and passive >= detect.dc:
            trap.state = "found"


def stealth_bonus(registry, garrison) -> int:
    # худший бонус Скрытности в отряде: из данных монстра, нет ключа -- модификатор Ловкости
    bonuses = []
    for entry in garrison:
        monster = registry.get("monster", entry.monster_id)
        bonuses.append(monster.skills.get("stealth", ability_modifier(monster.abilities["dex"])))
    return min(bonuses)


def ambush_noticed(ctx, stealth) -> bool:
    # итог Скрытности -- СЛ для пассивной Внимательности героя; равенство -- замечена
    return passive_perception(ctx.hero, ctx.registry) >= stealth


def place_ambush(ctx, location) -> Ambush | None:
    # один бросок Скрытности на отряд гарнизона; пустой гарнизон -- нет засады
    if not location.garrison:
        return None
    zone = tension.zone_of(ctx.bundle.world, location.id)
    alert = zone is not None and zone.tension is not None and zone.tension.alert
    request = RollRequest(
        kind="check", actor=CreatureState(hp_current=1, hp_max=1), ability="dex", skill="stealth",
        bonus=stealth_bonus(ctx.registry, location.garrison),
        now_s=ctx.bundle.world.clock.now_s, base_adv="advantage" if alert else "normal",
    )
    result = roll(request, ctx.rng, ctx.registry)
    ctx.add_roll(result, engine=True)
    return Ambush(stealth=result.total, noticed=ambush_noticed(ctx, result.total))


def mark_played(location, enemies) -> None:
    # засада сыграна: среди врагов боя есть монстр гарнизона
    if location.hidden is None or location.hidden.ambush is None:
        return
    members = {entry.monster_id for entry in location.garrison}
    if any(spec.monster_id in members for spec in enemies):
        location.hidden.ambush.played = True


def place(ctx, location) -> None:
    # расстановка: ловушки пака ровно как заданы, иначе бросок по таблице
    level = ctx.hero.sheet.level
    ids = location.traps or roll_traps(ctx, level)
    traps = [PlacedTrap(id=f"t{n}", trap_id=trap_id) for n, trap_id in enumerate(ids, 1)]
    notice_traps(ctx, traps)
    location.hidden = Hidden(level=level, traps=traps, ambush=place_ambush(ctx, location))


def origin_of(world, hero) -> str | None:
    # откуда герой уходит: его место, на «дороге» -- узел, откуда он шёл (нет -- None)
    if world.locations[hero.location_id].temporary:
        return hero.journey and hero.journey.from_id or None
    return hero.location_id


def trap_condition(registry, creature):
    # (состояние, ловушка) первого состояния от ловушки с освобождением или None
    for condition in creature.conditions:
        if (condition.source or "").startswith(TRAP_SOURCE) and condition.dc is not None:
            return condition, registry.get("trap", condition.source[len(TRAP_SOURCE):])
    return None


def spring_on_exit(ctx, route):
    # страховка: скрытая ловушка «на пути» в месте героя -- первая по id срабатывает, если путь
    # ведёт не туда, откуда герой пришёл (откуда -- неизвестно: не срабатывает); нет -- None
    hidden = ctx.bundle.world.locations[ctx.hero.location_id].hidden
    if hidden is None or hidden.entered_from in (None, route[0][0]):
        return None
    return next(
        (
            t for t in hidden.traps
            if t.state == "hidden" and ctx.registry.get("trap", t.trap_id).trigger.kind == "path"
        ),
        None,
    )


def place_road_ambush(ctx, road, troop, log) -> None:
    # засада ответа противника на «дороге»: состав как у побитого гарнизона, ловушек нет
    road.garrison = [entry.model_copy() for entry in troop]
    road.hidden = Hidden(
        level=ctx.hero.sheet.level, traps=[], ambush=place_ambush(ctx, road)
    )
    if ctx.bundle.world.settings.get("debug"):
        log.extend(hidden_lines(ctx.registry, ctx.hero, road))


def rearm(ctx, location, log) -> None:
    # довзвод: у расставленной локации засады нет (подмога сбросила), гарнизон есть -- новый бросок
    # Скрытности; ловушки не трогаются
    location.hidden.ambush = place_ambush(ctx, location)
    if log is not None and ctx.bundle.world.settings.get("debug"):
        passive = passive_perception(ctx.hero, ctx.registry)
        log.append(ambush_line(location, passive))


def enter(ctx, location_id, came_from=None, log=None) -> str:
    # вход героя в локацию (came_from -- откуда); возвращает сигнал рассказчику о найденных при
    # первом входе ловушках ("" -- нет); при включённой отладке строки скрытого -- в log ленты
    world = ctx.bundle.world
    tension.move(world, ctx.hero)
    location = world.locations[location_id]
    fresh = location.hidden is None and is_hostile(world, location_id)
    if fresh:
        place(ctx, location)
        if log is not None and world.settings.get("debug"):
            log.extend(hidden_lines(ctx.registry, ctx.hero, location))
    elif location.hidden is not None and location.hidden.ambush is None and location.garrison:
        rearm(ctx, location, log)
    if location.hidden is None:
        return ""
    location.hidden.entered_from = came_from
    if not fresh:
        return ""
    names = [
        ctx.registry.get("trap", t.trap_id).name for t in location.hidden.traps
        if t.state == "found"
    ]
    if not names:
        return ""
    return "Герой сразу заметил ловушки: " + ", ".join(names) + ". Опиши, как он их заметил."
