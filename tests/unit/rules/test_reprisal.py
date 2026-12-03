# Шаг 267 П1 (docs/plan-267.md, «Тесты» п. 4): хозяин логова.
# API (контракт, выбран здесь -- сигнатуры плана не задают): ai_dm.rules.reprisal
#   owner_of(world, location_id) -> str | None -- id хозяина у самой локации или ближайшего предка
#     по parent_id; нет нигде -- None; цикл parent_id не зависает;
#   owner_name(world, owner_id) -> str -- Faction.name или NPC.name.
# Удар (on_victory / on_chief_killed) проверяется через TurnRunner.end_fight и npc_update:
#   tests/unit/game/test_game_survivors.py, tests/unit/protocol/test_apply_world.py.
from protocol_kit import make_world

from ai_dm.state.world import NPC, Faction, Location


def make_owned_world():
    world = make_world()
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")
    world.npcs["grok"] = NPC(id="grok", name="Грок", named=True, means=["m"])
    return world


def test_owner_of_returns_own_owner():
    from ai_dm.rules.reprisal import owner_of

    world = make_owned_world()
    world.locations["den"] = Location(id="den", name="Берлога", owner="grok")
    assert owner_of(world, "den") == "grok"


def test_owner_of_takes_owner_from_the_ancestor():
    from ai_dm.rules.reprisal import owner_of

    world = make_owned_world()
    world.locations["lodge"] = Location(id="lodge", name="Сторожка", owner="pact")
    world.locations["hall"] = Location(id="hall", name="Зал", parent_id="lodge")
    world.locations["vault"] = Location(id="vault", name="Склеп", parent_id="hall")
    assert owner_of(world, "vault") == "pact"


def test_owner_of_nearest_owner_wins_over_the_ancestor():
    from ai_dm.rules.reprisal import owner_of

    world = make_owned_world()
    world.locations["lodge"] = Location(id="lodge", name="Сторожка", owner="pact")
    world.locations["hall"] = Location(id="hall", name="Зал", parent_id="lodge", owner="grok")
    assert owner_of(world, "hall") == "grok"


def test_owner_of_without_owner_anywhere_is_none():
    from ai_dm.rules.reprisal import owner_of

    world = make_owned_world()
    assert owner_of(world, "vale_tavern") is None


def test_owner_of_parent_cycle_does_not_hang():
    from ai_dm.rules.reprisal import owner_of

    world = make_owned_world()
    world.locations["a"] = Location(id="a", name="А", parent_id="b")
    world.locations["b"] = Location(id="b", name="Б", parent_id="a")
    assert owner_of(world, "a") is None


def test_owner_name_of_faction_is_its_name():
    from ai_dm.rules.reprisal import owner_name

    assert owner_name(make_owned_world(), "pact") == "Хранители Пакта"


def test_owner_name_of_unknown_id_is_the_id_itself():
    from ai_dm.rules.reprisal import owner_name

    assert owner_name(make_owned_world(), "ghost") == "ghost"


def test_owner_name_of_npc_is_its_name():
    from ai_dm.rules.reprisal import owner_name

    assert owner_name(make_owned_world(), "grok") == "Грок"


# шаг 267 П2, выжившие мутанты: строки отладки по нескольким записям и текст состава

PACT = "[отладка] Ответ противника: Хранители Пакта — "


def two_records(world, *, kinds=(None, "ambush")):
    from ai_dm.state.world import GarrisonEntry, Reprisal

    troop = [
        GarrisonEntry(monster_id="goblin_warrior", count=3),
        GarrisonEntry(monster_id="wolf", count=1),
    ]
    world.settings["debug"] = True
    world.reprisals = [
        Reprisal(
            owner=owner, cause="garrison", source_id="a", ripe_s=0, kind=kind, troop=troop,
            gone_s=0 if kind == "ambush" else None,
        )
        for owner, kind in zip(("pact", "grok"), kinds, strict=True)
    ]


def test_troop_text_joins_entries_with_comma_and_space():
    from ai_dm.rules.reprisal import troop_text

    world = make_owned_world()
    two_records(world)
    assert troop_text(world.reprisals[0]) == "goblin_warrior ×3, wolf ×1"


def test_debug_lines_keep_the_line_of_every_record():
    from ai_dm.rules.reprisal import debug_lines

    world = make_owned_world()
    two_records(world)
    assert debug_lines(world) == [
        PACT + "зреет",
        "[отладка] Ответ противника: Грок — засада ждёт на дороге: goblin_warrior ×3, wolf ×1",
    ]


def test_lapse_keeps_the_drop_line_of_every_expired_record(cfg):
    from ai_dm.rules.reprisal import lapse

    world = make_owned_world()
    two_records(world, kinds=("ambush", "ambush"))
    assert lapse(world, cfg) == [
        PACT + "засада снята: не дождалась за 7 дн.",
        "[отладка] Ответ противника: Грок — засада снята: не дождалась за 7 дн.",
    ]
    assert world.reprisals == []
