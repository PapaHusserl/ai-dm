from ai_dm.rules.journey import hero_route
from ai_dm.rules.trade import DAY_S
from ai_dm.state.world import Reprisal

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


def debug_lines(world) -> list[str]:
    return [
        f"[отладка] Ответ противника: {owner_name(world, record.owner)} — зреет"
        for record in world.reprisals
    ]
