from ai_dm.core.dice import roll_damage_dice
from ai_dm.rules.damage import apply_damage, hazard_dice
from ai_dm.rules.roll_pipeline import damage_log_text
from ai_dm.state.world import Tension

BARE = "текст за рассказчиком"
SKIPPED = "эффект пропущен"
FLOOR_LINE = "Урон не добивает: остаётся 1 HP"
BARE_NOTE = (
    "случилось сейчас: придумай досаду сам — не смерть и не бой с нуля; не отменяй и не смягчай"
)
COMPLICATION_NOTE = (
    "случилось сейчас: опиши по факту, не отменяй и не смягчай; всё "
    "положенное движок уже применил — damage и advance_time за это не зови"
)


def zone_of(world, location_id):
    # самая верхняя враждебная локация в цепочке parent_id; нет -- None
    found = None
    seen = set()
    place = world.locations.get(location_id)
    while place is not None and place.id not in seen:
        if place.hostile:
            found = place
        seen.add(place.id)
        place = world.locations.get(place.parent_id)
    return found


def move(world, hero) -> None:
    # у зон, где героя нет, пул пуст и без метки; у зоны героя без метки -- метка «сейчас»
    here = zone_of(world, hero.location_id)
    for place in world.locations.values():
        if place.tension is not None and place is not here:
            place.tension = Tension(ticks=place.tension.ticks)
    if here is None:
        return
    if here.tension is None:
        here.tension = Tension()
    if here.tension.since_s is None:
        here.tension.since_s = world.clock.now_s


def grow(ctx, zone) -> bool:
    # кубики за прошедшее время (остаток шага не теряется); True -- пул полон
    pool = zone.tension
    config = ctx.cfg.tension
    steps = (ctx.bundle.world.clock.now_s - pool.since_s) // config.step_s
    pool.dice = min(config.full, pool.dice + steps)
    pool.since_s += steps * config.step_s
    return pool.dice >= config.full


def roll_pool(ctx, zone, reset=True) -> list[int]:
    # бросок всех кубиков пула; со сбросом -- в 0 и метка «сейчас», без -- пул как был
    pool = zone.tension
    faces = [ctx.rng.d(6) for _ in range(pool.dice)]
    if reset:
        pool.dice = 0
        pool.since_s = ctx.bundle.world.clock.now_s
    return faces


def pick(ctx, zone):
    # запись таблицы места, иначе общей; обе пусты -- None
    table = zone.complications or ctx.cfg.tension.complications
    return table[ctx.rng.randbelow(len(table))] if table else None


def lose_time(ctx, zone, record):
    # (хвост строки отладки, строки ленты, факт рассказчику)
    seconds = ctx.cfg.tension.lost_time_s
    ctx.bundle.world.clock.advance(seconds)
    ctx.lost_s += seconds
    minutes = seconds // 60
    return f"эффект: потеряно {minutes} мин", [f"Прошло минут: {minutes}."], {"lost_min": minutes}


def hurt(ctx, zone, record):
    # урон «досада» по уровню героя; хиты не ниже 1, хвоста урона (падение, спасброски) нет
    creature = ctx.hero.creature
    if creature.hp_current <= 1:
        return SKIPPED, [], None
    dice = hazard_dice(ctx.hero.sheet.level, "nuisance", ctx.registry)
    rolled = roll_damage_dice(dice, 0, ctx.rng)
    applied = apply_damage(
        ctx.hero, rolled.total, record.damage_type, ctx.registry,
        now_s=ctx.bundle.world.clock.now_s,
    )
    lines = [
        damage_log_text(rolled, 0, False, label="Урон (опасность)", damage_type=record.damage_type),
        *applied.notes,
    ]
    if creature.hp_current == 0:
        creature.hp_current = 1
        lines.append(FLOOR_LINE)
    fact = {"damage": applied.final, "hp_left": creature.hp_current}
    return f"эффект: урон {applied.final}", lines, fact


def alarm(ctx, zone, record):
    zone.tension.alert = True
    return "эффект: гарнизон настороже", [], None


EFFECTS = {"time": lose_time, "damage": hurt, "alert": alarm}


def apply_effect(ctx, zone, record):
    if record is None or record.effect is None:
        return "", [], None
    return EFFECTS[record.effect](ctx, zone, record)


def roll_line(faces, record, tail) -> str:
    shown = ", ".join(str(face) for face in faces)
    head = f"[отладка] Бросок напряжения {len(faces)}к6: {shown} — "
    if 1 not in faces:
        return head + "без осложнения"
    text = BARE if record is None else record.text
    return head + f"осложнение: {text}" + (f"; {tail}" if tail else "")


def discharge(ctx, zone, reset=True):
    # бросок пула: единица -- осложнение (тик зоны, запись, эффект); (строки, осложнение | None)
    faces = roll_pool(ctx, zone, reset)
    record = pick(ctx, zone) if 1 in faces else None
    tail, lines, fact = apply_effect(ctx, zone, record)
    out = []
    if ctx.bundle.world.settings.get("debug"):
        out.append(roll_line(faces, record, tail))
    if 1 not in faces:
        return out, None
    zone.tension.ticks += 1
    complication = {} if record is None else {"text": record.text}
    if record is None:
        complication["note"] = BARE_NOTE
        ctx.bare_complication = True
    if fact is not None:
        complication["effect"] = fact
    return out + lines, complication


def tick(ctx) -> None:
    # начало хода вне боя: учёт зон, рост пула за прошедшее время, бросок на полном пуле
    world = ctx.bundle.world
    move(world, ctx.hero)
    zone = zone_of(world, ctx.hero.location_id)
    if zone is not None and grow(ctx, zone):
        lines, complication = discharge(ctx, zone)
        ctx.pool_lines += lines
        if complication is not None:
            ctx.complication = complication


def tension_block(ctx, zone, complication) -> dict:
    # блок рассказчику: ступень словом, признак «настороже», осложнение с note; чисел пула нет
    data = {"stage": stage(zone.tension.dice, ctx.cfg)}
    if zone.tension.alert:
        data["alert"] = "гарнизон настороже"
    if complication is not None:
        data["complication"] = {"note": COMPLICATION_NOTE, **complication}
    return data


def reckless(ctx):
    # безрассудство: раз за ход, вне боя, в зоне -- рост, +1 кубик, бросок (последний кубик --
    # со сбросом); (строки для log решения, блок рассказчику); иначе ([], None)
    zone = zone_of(ctx.bundle.world, ctx.hero.location_id)
    if zone is None or ctx.reckless_done or ctx.bundle.session.active_combat is not None:
        return [], None
    ctx.reckless_done = True
    grow(ctx, zone)
    pool = zone.tension
    pool.dice = min(ctx.cfg.tension.full, pool.dice + 1)
    lines, complication = discharge(ctx, zone, pool.dice >= ctx.cfg.tension.full)
    return lines, tension_block(ctx, zone, complication)


def stage(dice, cfg) -> str:
    low, high = cfg.tension.stages
    return "тихо" if dice < low else "неспокойно" if dice < high else "вот-вот"


def debug_lines(zone, cfg) -> list[str]:
    pool = zone.tension
    lines = [
        f"[отладка] Напряжение: {pool.dice}/{cfg.tension.full}",
        f"[отладка] Тики часам угроз: {pool.ticks}",
    ]
    if pool.alert:
        lines.append("[отладка] Гарнизон настороже")
    return lines
