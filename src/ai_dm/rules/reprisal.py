from collections import Counter

from ai_dm.rules.hidden import place_road_ambush
from ai_dm.rules.journey import hero_route
from ai_dm.rules.time_ops import route_path
from ai_dm.rules.trade import DAY_S
from ai_dm.state.memory import add_entry
from ai_dm.state.world import GarrisonEntry, Reprisal

# нет связи с местом героя -- логово «дальше всех» (порядок между такими -- по id)
FAR = float("inf")
VICTORY_OUTCOMES = ("victory", "ended_by_master")


def owner_of(world, location_id) -> str | None:
    # id хозяина у самой локации или ближайшего предка по parent_id; нет нигде -- None
    place = world.locations.get(location_id)
    seen = set()
    while place is not None and place.id not in seen:
        if place.owner is not None:
            return place.owner
        seen.add(place.id)
        place = world.locations.get(place.parent_id)
    return None


def owner_name(world, owner_id) -> str:
    # имя фракции или NPC; id нет в мире -- сам id
    owner = world.factions.get(owner_id) or world.npcs.get(owner_id)
    return owner.name if owner is not None else owner_id


def owner_alive(world, owner_id) -> bool:
    # хозяин-NPC выбыл (dead, gone, changed) -- новых записей по его логовам нет
    npc = world.npcs.get(owner_id)
    return npc is None or npc.status == "alive"


def is_chief(world, owner_id, npc) -> bool:
    # главарь хозяина: именной NPC -- сам хозяин или член его фракции
    if not npc.named:
        return False
    faction = world.factions.get(owner_id)
    return owner_id == npc.id or (faction is not None and npc.id in faction.members)


def lairs(world) -> list:
    # непобитые места с гарнизоном и хозяином
    return [
        place for place in world.locations.values()
        if place.garrison and place.beaten_s is None and owner_of(world, place.id) is not None
    ]


def travel_s(world, hero, cfg, place_id) -> float:
    # время пути героя пешком до места, секунд; пути нет -- дальше всех
    route = hero_route(world, hero, place_id, cfg, "normal")
    return FAR if route is None else sum(seconds for _, seconds in route)


def nearest_lair(world, hero, cfg, owner_id):
    # ближайшее по времени пути пешком непобитое логово хозяина с гарнизоном; при равенстве -- по id
    found = [place for place in lairs(world) if owner_of(world, place.id) == owner_id]
    return min(found, key=lambda place: (travel_s(world, hero, cfg, place.id), place.id))


def strike(world, cfg, owner_id, place, killed=None) -> list[str]:
    # killed -- убитый главарь (причина chief); None -- побит гарнизон (причина garrison)
    # запись удара за хозяином, если активной записи у него нет; строка отладки -- при /debug on
    if any(record.owner == owner_id for record in world.reprisals):
        return []
    days = cfg.reprisal.days
    world.reprisals.append(Reprisal(
        owner=owner_id, cause="garrison" if killed is None else "chief", source_id=place.id,
        troop=[entry.model_copy() for entry in place.garrison],
        ripe_s=world.clock.now_s + days * DAY_S,
    ))
    if not world.settings.get("debug"):
        return []
    head = f"[отладка] Ответ противника: {owner_name(world, owner_id)}"
    return [f"{head} — {strike_text(place, killed)}, ответ через {days} дн."]


def strike_text(place, killed) -> str:
    if killed is None:
        return f"удар по «{place.name}»"
    return f"убит главарь {killed.name}, ответит «{place.name}»"


def on_victory(world, cfg, hero, state) -> list[str]:
    # победа над гарнизоном места героя: отметка «побит» и запись за живым хозяином
    place = world.locations[hero.location_id]
    owner_id = owner_of(world, place.id)
    members = {entry.monster_id for entry in place.garrison}
    fought = any(p.side == "enemies" and p.monster_id in members for p in state.participants)
    if state.outcome not in VICTORY_OUTCOMES or not fought or place.beaten_s is not None:
        return []
    place.beaten_s = world.clock.now_s
    if owner_id is None or not owner_alive(world, owner_id):
        return []
    return strike(world, cfg, owner_id, place)


def on_chief_killed(world, cfg, hero, npc) -> list[str]:
    # герой убил именного NPC: по записи за каждого хозяина, чей он главарь, у кого есть логово
    lines = []
    for owner_id in sorted({owner_of(world, place.id) for place in lairs(world)}):
        if is_chief(world, owner_id, npc):
            place = nearest_lair(world, hero, cfg, owner_id)
            lines += strike(world, cfg, owner_id, place, npc)
    return lines


def debug_line(world, owner_id, text) -> list[str]:
    # одна строка отладки ответа противника; без /debug on -- пусто
    if not world.settings.get("debug"):
        return []
    return [f"[отладка] Ответ противника: {owner_name(world, owner_id)} — {text}"]


def troop_text(record) -> str:
    return ", ".join(f"{entry.monster_id} ×{entry.count}" for entry in record.troop)


def debug_lines(world) -> list[str]:
    # /debug: зреющая запись -- «зреет», ждущая засада -- «ждёт на дороге»; подмога, ждущая слуха,
    # строки не имеет (она показана в ленте границы)
    lines = []
    for record in world.reprisals:
        texts = {None: "зреет", "ambush": f"засада ждёт на дороге: {troop_text(record)}"}
        if record.kind in texts:
            lines += debug_line(world, record.owner, texts[record.kind])
    return lines


def drop_expired(world, cfg, record) -> list[str]:
    # засада не дождалась героя за ambush_days: запись снята
    world.reprisals.remove(record)
    return debug_line(
        world, record.owner, f"засада снята: не дождалась за {cfg.reprisal.ambush_days} дн."
    )


def expired(world, record) -> bool:
    return record.kind == "ambush" and world.clock.now_s >= record.gone_s


def reinforce(bundle, cfg, record):
    # подмога: состав побитого гарнизона прибавляется в ближайшее от него непобитое логово того же
    # хозяина без героя; цели нет -- None
    world = bundle.world
    here = {hero.location_id for hero in bundle.heroes}
    found = [
        place for place in lairs(world)
        if owner_of(world, place.id) == record.owner and place.id != record.source_id
        and place.id not in here
    ]
    if not found:
        return None

    def distance(place):
        route = route_path(world, record.source_id, place.id, cfg)
        return (FAR if route is None else sum(seconds for _, seconds in route), place.id)

    target = min(found, key=distance)
    counts = Counter()
    for entry in target.garrison + record.troop:
        counts[entry.monster_id] += entry.count
    target.garrison = [GarrisonEntry(monster_id=m, count=n) for m, n in counts.items()]
    if target.hidden is not None:
        target.hidden.ambush = None
    record.kind, record.target_id = "reinforce", target.id
    return target


def chronicle(bundle, record, what) -> None:
    world = bundle.world
    if record.cause == "chief":
        text = f"{owner_name(world, record.owner)}: ответ на убийство главаря — {what}"
    else:
        place = world.locations[record.source_id].name
        text = f"{owner_name(world, record.owner)}: ответ на разгром «{place}» — {what}"
    add_entry(bundle, "trigger", text)


def ripen_record(bundle, cfg, rng, record) -> list[str]:
    # один бросок к6 на созревшую запись: без ответа, подмога или засада (нет цели -- засада)
    world = bundle.world
    config = cfg.reprisal
    roll = rng.d(6)
    if roll < config.help_from:
        world.reprisals.remove(record)
        return debug_line(world, record.owner, f"бросок к6: {roll} — без ответа")
    target = reinforce(bundle, cfg, record) if roll < config.ambush_from else None
    if target is not None:
        chronicle(bundle, record, f"подмога в «{target.name}»")
        what = f"подмога в «{target.name}»: {troop_text(record)}"
    else:
        record.kind = "ambush"
        record.gone_s = world.clock.now_s + config.ambush_days * DAY_S
        chronicle(bundle, record, "засада на дороге")
        reason = "подмоге некуда, " if roll < config.ambush_from else ""
        what = f"{reason}засада на дороге: {troop_text(record)}"
    return debug_line(world, record.owner, f"бросок к6: {roll} — {what}")


def ripen(bundle, cfg, rng) -> list[str]:
    # граница сцены: созревшие записи бросают к6, ждущая засада с истёкшим сроком снимается;
    # строки отладки -- вызывающему
    world = bundle.world
    lines = lapse(world, cfg)
    for record in list(world.reprisals):
        if record.kind is None and world.clock.now_s >= record.ripe_s:
            lines += ripen_record(bundle, cfg, rng, record)
    return lines


def lapse(world, cfg) -> list[str]:
    # все ждущие засады с истёкшим сроком снимаются
    lines = []
    for record in list(world.reprisals):
        if expired(world, record):
            lines += drop_expired(world, cfg, record)
    return lines


def waylay(ctx, here, log) -> None:
    # остановка героя: истёкшие засады снимаются; на «дороге» без скрытого встаёт первая ждущая
    world = ctx.bundle.world
    log.extend(lapse(world, ctx.cfg))
    road = world.locations[here]
    waiting = next((r for r in world.reprisals if r.kind == "ambush" and r.hinted), None)
    if road.temporary and road.hidden is None and waiting is not None:
        place_road_ambush(ctx, road, waiting.troop, log)
        world.reprisals.remove(waiting)


NOTES = {
    "reinforce": "хозяин стянул подмогу в это место",
    "ambush": "хозяин выслал людей по следу героя",
}


def hint(ctx) -> None:
    # слух: блок рассказчику на один ход по первой созревшей записи; подмога после слуха снимается,
    # засада ждёт с hinted
    world = ctx.bundle.world
    record = next((r for r in world.reprisals if r.kind is not None and not r.hinted), None)
    if record is None:
        return
    block = {
        "owner": owner_name(world, record.owner), "kind": record.kind, "note": NOTES[record.kind],
    }
    if record.kind == "reinforce":
        block["place"] = world.locations[record.target_id].name
        world.reprisals.remove(record)
    else:
        record.hinted = True
    if not owner_alive(world, record.owner):
        block["owner_dead"] = True
    ctx.reprisal = block
