# Ожидаемый API: ai_dm.protocol.apply.apply(ctx, request) -- см. контракт в protocol_kit.py.
# Мир и сцена (ТЗ 2.1, 2.3, 4.0, 4.1, 5.3, 8.1): set_flag, npc_create, location_create,
# npc_update, offer_choices, end_scene, end_chapter, unsupported_action.
#   * set_flag: префиксы npc_dead:, hero_dead:, visited:, combat_ended:, item_gained: заняты
#     (их ставит только движок по событиям) -> Invalid reserved_flag; прочие флаги ставятся;
#   * npc_create / location_create: нарушение уникальности (rules.uniqueness) -> Decision rejected
#     с signal_to_master, мир не меняется; имя локации в другом родителе -- можно;
#   * npc_update: attitude_delta урезается до +-cfg.attitude.step (10), сумма |delta| по NPC за
#     сцену -- до cfg.attitude.per_scene (20), всё через report_tag "limit-exceeded";
#     status dead|gone только с cause in {goal, hazard} И evidence_ref на бросок ЭТОГО хода,
#     иначе rejected, report_tag "invalid-death", NPC жив; принятая смерть -> событие npc_died,
#     флаг npc_dead:<id>, NPC.death.cause / by;
#     (ревью партии 2) условия смерти проверяются первыми, до мутаций; пустой запрос -> Invalid
#     empty_update; roll_ref тратится: один бросок -- одно смертельное последствие (damage deadly
#     или смерть NPC); у предела отношения +-100 лог и лимит сцены -- по фактическому изменению;
#   * offer_choices: 2-3 варианта (иначе Invalid choices_count), кладутся в session.offered_choices;
#   * end_scene: current_scene.closed_reason == "end_scene"; end_chapter: ctx.chapter_ended;
#   * unsupported_action: accepted + report_tag "missing-mechanic", метка в ctx.marks.
import pytest
from protocol_kit import ScriptedRng, dump, make_bundle, make_ctx, req

from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.handlers.world import change_status, evidence_ok

RESERVED = [
    "npc_dead:aldric", "hero_dead:hero", "visited:forest", "combat_ended:c1",
    "item_gained:crowbar", "lodging:hero", "paid_company:aldric",
]


# set_flag

def test_set_flag_sets_value(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="met_aldric", value="true"))
    assert isinstance(d, Decision)
    assert d.status == "accepted"
    assert ctx.bundle.world.flags["met_aldric"] is True
    assert d.log


@pytest.mark.parametrize("value, stored", [("true", True), ("false", False), ("friend", "friend")])
def test_set_flag_converts_string_value(value, stored, registry, cfg):
    # value в схеме -- одна строка: "true"/"false" становятся bool, прочее остаётся текстом
    ctx = make_ctx(registry, cfg)
    apply(ctx, req("set_flag", name="quest_state", value=value))
    assert ctx.bundle.world.flags["quest_state"] == stored
    assert type(ctx.bundle.world.flags["quest_state"]) is type(stored)


def test_set_flag_overwrites(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, req("set_flag", name="mood", value="a"))
    apply(ctx, req("set_flag", name="mood", value="b"))
    assert ctx.bundle.world.flags["mood"] == "b"


@pytest.mark.parametrize("name", RESERVED)
def test_set_flag_reserved_prefix_is_invalid(name, registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("set_flag", name=name, value="true"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"
    assert dump(ctx) == before


def test_set_flag_similar_but_not_reserved_prefix_is_ok(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="npc_dead_rumor", value="true"))
    assert d.status == "accepted"


# npc_create

def new_npc(**kwargs):
    fields = {"id": "brana", "name": "Бранка", "means": ["кузница"], "named": True}
    fields.update(kwargs)
    return req("npc_create", **fields)


def test_npc_create_adds_npc(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(motive="отомстить", key=False, location_id="vale"))
    assert d.status == "accepted"
    npc = ctx.bundle.world.npcs["brana"]
    assert npc.name == "Бранка"
    assert npc.named is True
    assert npc.motive == "отомстить"
    assert npc.means == ["кузница"]
    assert npc.location_id == "vale"
    assert npc.origin == "ai"
    assert d.log


def test_npc_create_key_flag_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(key=True))
    assert ctx.bundle.world.npcs["brana"].key is True


def test_npc_create_without_motive_has_empty_motive(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc())
    assert ctx.bundle.world.npcs["brana"].motive == ""


def test_npc_create_without_location_goes_to_hero_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc())
    assert ctx.bundle.world.npcs["brana"].location_id == ctx.hero.location_id == "vale"


def test_npc_create_with_empty_location_goes_to_hero_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(location_id=""))
    assert ctx.bundle.world.npcs["brana"].location_id == "vale"


def test_npc_create_follows_the_hero_after_travel(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.hero.location_id = "forest"
    apply(ctx, new_npc())
    assert ctx.bundle.world.npcs["brana"].location_id == "forest"


def test_npc_create_explicit_location_is_kept(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(location_id="forest"))
    assert ctx.bundle.world.npcs["brana"].location_id == "forest"


def test_npc_create_without_location_is_in_the_hero_scene_npcs(registry, cfg):
    from ai_dm.game.scene import scene_npc_ids

    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc())
    assert "brana" in scene_npc_ids(ctx.bundle)


def test_npc_create_named_defaults_to_false(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(id="guard_7", name="Стражник", named=False))
    assert ctx.bundle.world.npcs["guard_7"].named is False


def test_npc_create_taken_named_name_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(id="aldric_2", name="Олдрик"))
    assert isinstance(d, Decision)
    assert d.status == "rejected"
    assert d.signal_to_master
    assert "aldric_2" not in ctx.bundle.world.npcs
    assert dump(ctx) == before


def test_npc_create_name_clash_ignores_case(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric_2", name="  олдрик "))
    assert d.status == "rejected"


def test_npc_create_taken_id_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Совсем Другой"))
    assert d.status == "rejected"
    assert d.signal_to_master
    assert ctx.bundle.world.npcs["aldric"].name == "Олдрик"


def test_npc_create_hero_id_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(id="hero", name="Совсем Другой"))
    assert d.status == "rejected"
    assert d.signal_to_master
    assert dump(ctx) == before


def test_npc_create_hero_name_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(id="arn_2", name="Арн"))
    assert d.status == "rejected"
    assert d.signal_to_master
    assert dump(ctx) == before


def test_npc_create_unnamed_may_repeat_name(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(id="guard_1", name="Стражник", named=False))
    d = apply(ctx, new_npc(id="guard_2", name="Стражник", named=False))
    assert d.status == "accepted"


def test_npc_create_rejection_is_not_a_limit_mark(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(id="aldric_2", name="Олдрик"))
    assert "limit-exceeded" not in ctx.marks


def test_npc_create_name_clash_signal_names_npc_and_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].location_id = "forest"
    d = apply(ctx, new_npc(id="aldric_2", name="Олдрик"))
    assert d.status == "rejected"
    assert "Олдрик" in d.signal_to_master
    assert "Лес" in d.signal_to_master


def test_npc_create_name_clash_signal_names_existing_id(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric_2", name="Олдрик"))
    assert "aldric" in d.signal_to_master


# 251: хозяин заведения без услуг и торговли (Р8)

def tavern_ctx(registry, cfg):
    # заведение — по имени локации: «Таверна» (vale_tavern)
    return make_ctx(registry, cfg)


def keeper(**kwargs):
    kwargs.setdefault("location_id", "vale_tavern")
    return new_npc(id="grok", name="Грок", means=["трактир"], **kwargs)


def test_npc_create_innkeeper_without_services_is_rejected(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, keeper(services=[], trade_kind="none"))
    assert d.status == "rejected"
    assert "services" in d.signal_to_master
    assert "trade_kind" in d.signal_to_master
    assert dump(ctx) == before


def test_npc_create_innkeeper_with_omitted_fields_is_rejected(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, keeper())
    assert d.status == "rejected"


def test_npc_create_innkeeper_with_services_is_accepted(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, keeper(services=["ale", "meal_modest"], open_hour=6, close_hour=21))
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["grok"].services == ["ale", "meal_modest"]


def test_npc_create_innkeeper_with_trade_kind_is_accepted(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, keeper(trade_kind="general", open_hour=8, close_hour=16))
    assert d.status == "accepted"


def test_npc_create_innkeeper_outside_establishment_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, keeper(location_id="vale"))
    assert d.status == "accepted"


def test_npc_create_smith_in_tavern_is_accepted(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="smith", name="Кузнец", means=["кузница"], location_id="vale_tavern"))
    assert d.status == "accepted"


def test_npc_update_keeper_without_location_is_not_checked(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].means = ["трактир"]
    ctx.bundle.world.npcs["aldric"].location_id = "vale_tavern"
    d = apply(ctx, req("npc_update", npc_id="aldric", attitude_delta=5))
    assert d.status != "rejected"


def test_npc_create_non_keeper_in_tavern_is_accepted(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="drunk", name="Пьяница", means=["кулаки"], location_id="vale_tavern"))
    assert d.status == "accepted"


def test_npc_update_moving_keeper_into_tavern_without_services_is_rejected(registry, cfg):
    # трактовка плана: npc_update, как и npc_create, не пускает хозяина в заведение без услуг
    ctx = tavern_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].means = ["трактир"]
    d = apply(ctx, req("npc_update", npc_id="aldric", location_id="vale_tavern"))
    assert d.status == "rejected"
    assert "services" in d.signal_to_master


def test_npc_update_moving_keeper_into_tavern_with_services_is_accepted(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].means = ["трактир"]
    d = apply(
        ctx,
        req(
            "npc_update", npc_id="aldric", location_id="vale_tavern", services=["ale"],
            open_hour=6, close_hour=21,
        ),
    )
    assert d.status != "rejected"
    assert ctx.bundle.world.npcs["aldric"].services == ["ale"]


def test_npc_create_without_location_in_tavern_hero_location_is_rejected(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    ctx.hero.location_id = "vale_tavern"
    d = apply(ctx, new_npc(id="grok", name="Грок", means=["трактир"]))
    assert d.status == "rejected"


def move_keeper(ctx, **request_fields):
    ctx.bundle.world.npcs["aldric"].means = ["трактир"]
    fields = {"npc_id": "aldric", "location_id": "vale_tavern", **request_fields}
    return apply(ctx, req("npc_update", **fields))


def test_npc_update_keeper_with_npc_services_is_moved(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].services = ["ale"]
    assert move_keeper(ctx).status != "rejected"


def test_npc_update_keeper_with_npc_trade_is_moved(registry, cfg):
    from ai_dm.state.world import TradeProfile
    ctx = tavern_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].trade = TradeProfile(kind="general")
    assert move_keeper(ctx).status != "rejected"


def test_npc_update_keeper_with_request_trade_kind_is_moved(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = move_keeper(ctx, trade_kind="general", open_hour=8, close_hour=16)
    assert d.status != "rejected"


def test_npc_create_name_and_id_clash_signal_names_both(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Олдрик"))
    assert d.status == "rejected"
    assert "id 'aldric' тоже занят" in d.signal_to_master
    assert " и id" in d.signal_to_master


def test_npc_create_unnamed_id_clash_keeps_old_signal(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Олдрик", named=False))
    assert d.status == "rejected"
    assert "уже занят" in d.signal_to_master
    assert "занято:" not in d.signal_to_master


def test_npc_create_god_name_clash_has_no_id_advice(registry, cfg):
    from ai_dm.state.world import God
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.pantheon["morrah"] = God(id="morrah", name="Моррах")
    d = apply(ctx, new_npc(id="morrah_2", name="Моррах"))
    assert d.status == "rejected"
    assert "занято: бог Моррах" in d.signal_to_master
    assert "используй его id" not in d.signal_to_master
    assert " и id" not in d.signal_to_master


def test_npc_create_smith_keeper_signal_hints_trade_kind_smith(registry, cfg):
    from ai_dm.state.world import Location
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["forge"] = Location(id="forge", name="Кузница")
    d = apply(ctx, new_npc(id="smith", name="Борин", means=["кузница"], location_id="forge"))
    assert d.status == "rejected"
    assert "trade_kind smith" in d.signal_to_master


def test_npc_create_innkeeper_signal_hints_room_poor(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, keeper())
    assert "room_poor" in d.signal_to_master


def test_npc_create_keeper_signal_text_is_exact(registry, cfg):
    ctx = tavern_ctx(registry, cfg)
    d = apply(ctx, keeper())
    assert d.reason == "хозяин заведения без услуг и торговли"
    assert d.signal_to_master == (
        "NPC не создан: Грок похож на хозяина «Таверна», а услуг и торговли у него нет. "
        "Укажи services или trade_kind (для «Таверна» обычно "
        "services (например room_poor, meal_modest, ale)); "
        "если он не хозяин — назови его занятие в means точнее."
    )


def test_npc_create_name_clash_with_npc_signal_advises_same_npc(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric_2", name="Олдрик", means=["кулаки"]))
    assert d.signal_to_master.startswith(
        "NPC не создан: имя «Олдрик» занято: NPC aldric («Олдрик»)"
    )
    assert d.signal_to_master.endswith(
        ". Если это тот же NPC — используй его id, иначе придумай другое имя."
    )


def test_npc_create_name_and_id_clash_signal_is_exact_tail(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Олдрик", means=["кулаки"]))
    assert d.signal_to_master.endswith(
        "; id 'aldric' тоже занят. Если это тот же NPC — используй его id, "
        "иначе придумай другое имя и id."
    )


def test_npc_create_name_and_id_clash_reason_joins_conflicts(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Олдрик", means=["кулаки"]))
    assert d.reason == (
        "id 'aldric' уже занят (NPC, фракция, бог, локация или герой); "
        "имя 'Олдрик' уже занято (NPC, бог, фракция или герой)"
    )


def test_npc_create_god_name_clash_signal_is_exact_tail(registry, cfg):
    from ai_dm.state.world import God
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.pantheon["morrah"] = God(id="morrah", name="Моррах")
    d = apply(ctx, new_npc(id="morrah_2", name="Моррах", means=["кулаки"]))
    assert d.signal_to_master == (
        "NPC не создан: имя «Моррах» занято: бог Моррах. Придумай другое имя."
    )


def test_npc_create_unnamed_id_clash_signal_is_exact(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(id="aldric", name="Олдрик", named=False, means=["кулаки"]))
    assert d.signal_to_master == (
        "NPC не создан: id 'aldric' уже занят (NPC, фракция, бог, локация или герой). "
        "Придумай другое имя и id."
    )


# 252: имя в прозе до npc_create

def test_npc_update_unknown_npc_hint_says_to_create_npc_first(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = attitude(ctx, 5, npc_id="nobody")
    assert d.code == "unknown_npc"
    assert "npc_create" in d.message


# location_create

def new_location(**kwargs):
    fields = {"id": "cellar", "name": "Подвал", "parent_id": "vale_tavern"}
    fields.update(kwargs)
    return req("location_create", **fields)


def test_location_create_adds_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_location(
        description="сырой", connections=[{"to": "vale_tavern", "distance_m": 10}]
    ))
    assert d.status == "accepted"
    loc = ctx.bundle.world.locations["cellar"]
    assert loc.name == "Подвал"
    assert loc.parent_id == "vale_tavern"
    assert loc.description == "сырой"
    assert loc.connections[0].to == "vale_tavern"
    assert loc.connections[0].distance_m == 10
    assert loc.origin == "ai"
    assert d.log


def test_location_create_hostile_true_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location(hostile=True))
    assert ctx.bundle.world.locations["cellar"].hostile is True


def test_location_create_without_description_stores_empty_string(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location())
    assert ctx.bundle.world.locations["cellar"].description == ""


def test_location_create_without_hostile_is_false(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location())
    assert ctx.bundle.world.locations["cellar"].hostile is False


def test_location_create_inside_hostile_parent_is_placed_on_entry(registry, cfg):
    # без поля hostile внутри враждебной локации: расстановка при входе (наследование)
    from ai_dm.rules import hidden

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["vale_tavern"].hostile = True
    apply(ctx, new_location())
    hidden.enter(ctx, "cellar")
    assert ctx.bundle.world.locations["cellar"].hidden is not None


def test_location_create_same_name_other_parent_is_rejected(registry, cfg):
    # имя локации уникально во всём мире (BACKLOG 170)
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_location(id="forest_tavern", name="Таверна", parent_id="forest"))
    assert d.status == "rejected"
    assert dump(ctx) == before


def test_location_create_name_conflict_signal_names_existing_id(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_location(id="forest_tavern", name="Таверна", parent_id="forest"))
    assert "vale_tavern" in d.signal_to_master
    assert "существующий id" in d.signal_to_master


# шаг 267 П1: owner в location_create (docs/plan-267.md, «Тесты» п. 2; «Решения» п. 8, 9)

def add_pact(ctx):
    from ai_dm.state.world import Faction

    ctx.bundle.world.factions["pact"] = Faction(id="pact", name="Хранители Пакта")


def test_location_create_owner_faction_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    add_pact(ctx)
    d = apply(ctx, new_location(owner="pact"))
    assert d.status == "accepted"
    assert ctx.bundle.world.locations["cellar"].owner == "pact"


def test_location_create_owner_npc_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location(owner="aldric"))
    assert ctx.bundle.world.locations["cellar"].owner == "aldric"


def test_location_create_without_owner_is_none(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_location())
    assert ctx.bundle.world.locations["cellar"].owner is None


def test_location_create_unknown_owner_is_invalid_with_allowed_ids(registry, cfg):
    ctx = make_ctx(registry, cfg)
    add_pact(ctx)
    before = dump(ctx)
    d = apply(ctx, new_location(owner="nobody"))
    assert isinstance(d, Invalid)
    assert d.code == "unknown_owner"
    assert "pact" in d.message
    assert "aldric" in d.message
    assert dump(ctx) == before


def test_location_create_owner_god_id_is_unknown_owner(registry, cfg):
    from ai_dm.state.world import God

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.pantheon["sun"] = God(id="sun", name="Солнце")
    d = apply(ctx, new_location(owner="sun"))
    assert d.code == "unknown_owner"
    assert "cellar" not in ctx.bundle.world.locations


def test_location_create_owner_location_id_is_unknown_owner(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_location(owner="vale"))
    assert d.code == "unknown_owner"
    assert "cellar" not in ctx.bundle.world.locations


def test_npc_create_then_location_create_with_owner_in_one_answer(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, new_npc(id="grok", name="Грок"))
    d = apply(ctx, new_location(owner="grok"))
    assert d.status == "accepted"
    assert ctx.bundle.world.locations["cellar"].owner == "grok"


# шаг 267 П1: главарь через npc_update («Тесты» п. 8, 8б; «Решения» п. 12, 21)

def chief_world(ctx, *, named=True, debug=False):
    # фракция pact (члены: grok) с логовом «Берлога» (garrison goblin_warrior x3) и героем в Вейле
    from ai_dm.state.world import NPC, Faction, GarrisonEntry, Location

    world = ctx.bundle.world
    world.factions["pact"] = Faction(id="pact", name="Хранители Пакта", members=["grok"])
    world.npcs["grok"] = NPC(id="grok", name="Грок", named=named, means=["m"])
    world.locations["den"] = Location(
        id="den", name="Берлога", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=3)],
    )
    world.settings["debug"] = debug


def kill_grok(ctx, by="hero"):
    ref = roll_ref(ctx)
    return apply(ctx, req(
        "npc_update", npc_id="grok", status="dead", cause="goal", evidence_ref=ref, by=by,
    ))


def test_npc_update_dead_by_hero_of_named_member_creates_chief_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.clock.now_s = 1000
    kill_grok(ctx)
    [record] = ctx.bundle.world.reprisals
    assert (record.owner, record.cause, record.source_id) == ("pact", "chief", "den")
    assert [(e.monster_id, e.count) for e in record.troop] == [("goblin_warrior", 3)]
    assert record.ripe_s == 1000 + 86400


def test_npc_update_dead_of_not_named_member_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx, named=False)
    kill_grok(ctx)
    assert ctx.bundle.world.reprisals == []


def test_npc_update_dead_by_not_hero_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    kill_grok(ctx, by="aldric")
    assert ctx.bundle.world.reprisals == []


def test_npc_update_dead_of_non_member_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.factions["pact"].members = []
    kill_grok(ctx)
    assert ctx.bundle.world.reprisals == []


def test_npc_update_dead_when_faction_has_no_lair_with_garrison_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.locations["den"].garrison = []
    kill_grok(ctx)
    assert ctx.bundle.world.reprisals == []


def test_npc_update_gone_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg)
    chief_world(ctx)
    apply(ctx, req("npc_update", npc_id="grok", status="gone", by="hero"))
    assert ctx.bundle.world.reprisals == []


def test_npc_update_chief_debug_line_goes_to_decision_log(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx, debug=True)
    d = kill_grok(ctx)
    line = (
        "[отладка] Ответ противника: Хранители Пакта — убит главарь Грок, ответит «Берлога», "
        "ответ через 1 дн."
    )
    assert line in d.log


def test_npc_update_chief_debug_line_is_not_the_garrison_strike_line(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx, debug=True)
    d = kill_grok(ctx)
    assert not [line for line in d.log if "— удар по" in line]


def test_npc_update_chief_without_debug_has_no_debug_line(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx, debug=False)
    d = kill_grok(ctx)
    assert not [line for line in d.log if "Ответ противника" in line]


def test_npc_update_dead_owner_npc_makes_chief_record_for_the_owner(registry, cfg):
    # Р8 (а) = (1): сам именной хозяин «Берлоги» -- главарь своего логова
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.factions["pact"].members = []
    ctx.bundle.world.locations["den"].owner = "grok"
    kill_grok(ctx)
    [record] = ctx.bundle.world.reprisals
    assert (record.owner, record.cause) == ("grok", "chief")


def test_npc_update_dead_owner_not_named_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx, named=False)
    ctx.bundle.world.factions["pact"].members = []
    ctx.bundle.world.locations["den"].owner = "grok"
    kill_grok(ctx)
    assert ctx.bundle.world.reprisals == []


def test_npc_update_dead_owner_by_not_hero_makes_no_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.factions["pact"].members = []
    ctx.bundle.world.locations["den"].owner = "grok"
    kill_grok(ctx, by="aldric")
    assert ctx.bundle.world.reprisals == []


def test_npc_update_dead_owner_and_member_makes_two_records(registry, cfg):
    # «Тесты» п. 8г: хозяин «Берлоги» (grok) и член pact с логовом -- по записи на каждого
    from ai_dm.state.world import GarrisonEntry, Location

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    world = ctx.bundle.world
    world.locations["hold"] = Location(
        id="hold", name="Оплот", hostile=True, owner="grok",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=1)],
    )
    kill_grok(ctx)
    assert sorted(r.owner for r in world.reprisals) == ["grok", "pact"]


def test_npc_update_chief_picks_the_lair_nearest_to_hero(registry, cfg):
    # из Вейла: до «Берлоги» 20000 м, до «Ближней берлоги» 1000 м
    from ai_dm.state.world import Connection, GarrisonEntry, Location

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    world = ctx.bundle.world
    world.locations["near_den"] = Location(
        id="near_den", name="Ближняя берлога", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=1)],
    )
    world.locations["vale"].connections = [
        Connection(to="den", distance_m=20000), Connection(to="near_den", distance_m=1000),
    ]
    kill_grok(ctx)
    assert world.reprisals[0].source_id == "near_den"


def test_npc_update_chief_counts_a_lair_two_hops_away_by_travel_time(registry, cfg):
    # «Берлога» напрямую 20000 м; «Дальний подвал» через узел: 1000 м + 1000 м -- он ближе по пути
    from ai_dm.state.world import Connection, GarrisonEntry, Location

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    world = ctx.bundle.world
    world.locations["hub"] = Location(
        id="hub", name="Перекрёсток", connections=[Connection(to="deep_den", distance_m=1000)],
    )
    world.locations["deep_den"] = Location(
        id="deep_den", name="Дальний подвал", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=1)],
    )
    world.locations["vale"].connections = [
        Connection(to="den", distance_m=20000), Connection(to="hub", distance_m=1000),
    ]
    kill_grok(ctx)
    assert world.reprisals[0].source_id == "deep_den"


def test_npc_update_chief_far_two_hop_lair_loses_to_a_near_direct_one(registry, cfg):
    from ai_dm.state.world import Connection, GarrisonEntry, Location

    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    world = ctx.bundle.world
    world.locations["hub"] = Location(
        id="hub", name="Перекрёсток", connections=[Connection(to="deep_den", distance_m=30000)],
    )
    world.locations["deep_den"] = Location(
        id="deep_den", name="Дальний подвал", hostile=True, owner="pact",
        garrison=[GarrisonEntry(monster_id="goblin_warrior", count=1)],
    )
    world.locations["vale"].connections = [
        Connection(to="den", distance_m=2000), Connection(to="hub", distance_m=1000),
    ]
    kill_grok(ctx)
    assert world.reprisals[0].source_id == "den"


def test_npc_update_chief_skips_beaten_lair(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    chief_world(ctx)
    ctx.bundle.world.locations["den"].beaten_s = 5
    kill_grok(ctx)
    assert ctx.bundle.world.reprisals == []


def test_location_create_same_name_same_parent_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_location(id="vale_tavern_2", name="Таверна", parent_id="vale"))
    assert d.status == "rejected"
    assert d.signal_to_master
    assert dump(ctx) == before


def test_location_create_taken_id_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_location(id="forest", name="Другая Чаща", parent_id="vale"))
    assert d.status == "rejected"
    assert ctx.bundle.world.locations["forest"].name == "Лес"


# М0 П2: род пути в location_create (решения 34, 35). Ожидаемый API (предположение доебы, вопрос
# к папе): ConnectionSpec.kind (необязательное, по умолчанию road) и ConnectionSpec.needs_transport.

def test_location_create_connection_kind_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "vale_tavern", "distance_m": 10, "kind": "trail"}
    apply(ctx, new_location(connections=[spec]))
    assert ctx.bundle.world.locations["cellar"].connections[0].kind == "trail"


def test_location_create_connection_without_kind_is_road(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_location(connections=[{"to": "vale_tavern", "distance_m": 10}]))
    assert d.status == "accepted"
    connection = ctx.bundle.world.locations["cellar"].connections[0]
    assert (connection.kind, connection.needs_transport) == ("road", False)


def test_location_create_needs_transport_is_stored(registry, cfg):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "forest", "distance_m": 100, "kind": "water", "needs_transport": True}
    apply(ctx, new_location(connections=[spec]))
    assert ctx.bundle.world.locations["cellar"].connections[0].needs_transport is True


def test_location_create_water_without_needs_transport_is_set_by_engine(registry, cfg):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "forest", "distance_m": 100, "kind": "water"}
    apply(ctx, new_location(connections=[spec]))
    assert ctx.bundle.world.locations["cellar"].connections[0].needs_transport is True


def test_location_create_mine_without_needs_transport_stays_open(registry, cfg):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "forest", "distance_m": 100, "kind": "mine"}
    apply(ctx, new_location(connections=[spec]))
    assert ctx.bundle.world.locations["cellar"].connections[0].needs_transport is False


def test_location_create_mine_with_needs_transport_is_closed(registry, cfg):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "forest", "distance_m": 100, "kind": "mine", "needs_transport": True}
    apply(ctx, new_location(connections=[spec]))
    assert ctx.bundle.world.locations["cellar"].connections[0].needs_transport is True


@pytest.mark.parametrize("kind", ["road", "trail", "offroad", "tract"])
def test_location_create_needs_transport_is_dropped_for_a_kind_without_transport(
    registry, cfg, kind
):
    ctx = make_ctx(registry, cfg)
    spec = {"to": "forest", "distance_m": 100, "kind": kind, "needs_transport": True}
    d = apply(ctx, new_location(connections=[spec]))
    assert d.status == "accepted"
    assert ctx.bundle.world.locations["cellar"].connections[0].needs_transport is False


def test_location_create_two_edges_to_one_place_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    specs = [{"to": "forest", "distance_m": 100}, {"to": "forest", "distance_m": 200}]
    d = apply(ctx, new_location(connections=specs))
    assert isinstance(d, Invalid)
    assert d.code == "edge_exists"
    assert d.message.endswith(": одно ребро на пару, время в обе стороны одно")
    assert "cellar" not in ctx.bundle.world.locations
    assert dump(ctx) == before


def test_location_create_unknown_kind_is_invalid_with_list_of_kinds(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_location(connections=[{"to": "vale_tavern", "distance_m": 10, "kind": "x"}]))
    assert isinstance(d, Invalid)
    assert d.code == "unknown_route_kind"
    assert "road" in d.message
    assert "trail" in d.message
    assert dump(ctx) == before


def test_location_create_opposite_edge_to_already_linked_pair_is_invalid(registry, cfg):
    # у Вейла уже есть ребро к ещё не созданному «cellar»: встречное от «cellar» к Вейлу — лишнее
    from ai_dm.state.world import Connection

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["vale"].connections.append(Connection(to="cellar", distance_m=50))
    before = dump(ctx)
    d = apply(ctx, new_location(parent_id="vale", connections=[{"to": "vale", "distance_m": 50}]))
    assert isinstance(d, Invalid)
    assert "cellar" not in ctx.bundle.world.locations
    assert dump(ctx) == before


# М0 П3: ребро к временной локации «дорога» отклоняется (решение 53)

def road_ctx(registry, cfg):
    from ai_dm.state.world import Location

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.locations["road_x"] = Location(
        id="road_x", name="Дорога: Вейл — Лес", temporary=True, origin="engine"
    )
    return ctx


def test_location_create_edge_to_the_road_is_invalid_and_names_both_ends(registry, cfg):
    ctx = road_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_location(parent_id="vale", connections=[{"to": "road_x", "distance_m": 50}]))
    assert isinstance(d, Invalid)
    assert d.code == "road_edge"
    assert "свяжи с узлом маршрута" in d.message
    assert "road_x" in d.message
    assert "cellar" in d.message
    assert "cellar" not in ctx.bundle.world.locations
    assert dump(ctx) == before


def test_location_create_edge_to_a_route_node_is_created(registry, cfg):
    ctx = road_ctx(registry, cfg)
    d = apply(ctx, new_location(parent_id="vale", connections=[{"to": "forest", "distance_m": 50}]))
    assert d.status == "accepted"
    assert "cellar" in ctx.bundle.world.locations


def hero_in_the_road(ctx):
    from ai_dm.state.hero import Journey

    ctx.hero.location_id = "road_x"
    ctx.hero.journey = Journey(
        to="forest", pace="normal", start_id="vale", road_id="road_x", from_id="vale",
        edge_to="forest", edge_done_s=100,
    )


def test_location_create_with_the_road_as_parent_is_invalid(registry, cfg):
    ctx = road_ctx(registry, cfg)
    hero_in_the_road(ctx)
    before = dump(ctx)
    d = apply(ctx, new_location(parent_id="road_x"))
    assert isinstance(d, Invalid)
    assert d.code == "temporary_location"
    assert "parent_id" in d.message
    assert "допустимые id: vale, forest" in d.message
    assert "cellar" not in ctx.bundle.world.locations
    assert dump(ctx) == before


def test_location_create_with_a_route_node_as_parent_from_the_road_is_created(registry, cfg):
    ctx = road_ctx(registry, cfg)
    hero_in_the_road(ctx)
    d = apply(ctx, new_location(parent_id="vale"))
    assert d.status == "accepted"
    assert ctx.bundle.world.locations["cellar"].parent_id == "vale"


# npc_update: attitude

def attitude(ctx, delta, npc_id="aldric"):
    return apply(ctx, req("npc_update", npc_id=npc_id, attitude_delta=delta))


def test_attitude_delta_within_step_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = attitude(ctx, 7)
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].attitude == 7
    assert d.log


def test_attitude_log_names_the_tier_after_change(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 30
    d = attitude(ctx, 10)
    assert d.log[0] == "Отношение Олдрик: +10 (теперь 40, приятель)"


def test_attitude_log_tier_is_by_the_new_number(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 25
    d = attitude(ctx, 10)
    assert d.log[0] == "Отношение Олдрик: +10 (теперь 35, приятель)"


def test_attitude_log_tier_neutral_at_minus_10(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = attitude(ctx, -10)
    assert d.log[0] == "Отношение Олдрик: -10 (теперь -10, нейтрален)"


def test_attitude_log_tier_by_actual_number_when_clamped_at_the_limit(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 95
    d = attitude(ctx, 10)
    assert d.status == "clamped"
    assert d.log[0] == "Отношение Олдрик: +5 (теперь 100, близкий)"


def test_attitude_log_tier_enemy_below_minus_50(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = -45
    d = attitude(ctx, -10)
    assert d.log[0] == "Отношение Олдрик: -10 (теперь -55, враг)"


def test_attitude_negative_delta(registry, cfg):
    ctx = make_ctx(registry, cfg)
    attitude(ctx, -8)
    assert ctx.bundle.world.npcs["aldric"].attitude == -8


def test_attitude_plus_15_is_clamped_to_10(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = attitude(ctx, 15)
    assert d.status == "clamped"
    assert d.report_tag is None
    assert d.signal_to_master
    assert ctx.bundle.world.npcs["aldric"].attitude == 10
    assert ctx.marks == []


def test_attitude_at_cap_plus_1_is_clamped_without_tag(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 100
    d = attitude(ctx, 1)
    assert d.status == "clamped"
    assert d.report_tag is None
    assert d.signal_to_master
    assert ctx.bundle.world.npcs["aldric"].attitude == 100


def test_attitude_minus_15_is_clamped_to_minus_10(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = attitude(ctx, -15)
    assert d.status == "clamped"
    assert ctx.bundle.world.npcs["aldric"].attitude == -10


def test_attitude_step_comes_from_config(registry, cfg):
    small = cfg.model_copy(deep=True)
    small.attitude.step = 3
    ctx = make_ctx(registry, small)
    d = attitude(ctx, 5)
    assert d.status == "clamped"
    assert ctx.bundle.world.npcs["aldric"].attitude == 3


def test_attitude_scene_total_is_clamped_to_30(registry, cfg):
    ctx = make_ctx(registry, cfg)
    steps = [attitude(ctx, 10) for _ in range(4)]
    assert [d.status for d in steps] == ["accepted", "accepted", "accepted", "clamped"]
    assert steps[3].report_tag is None
    assert ctx.bundle.world.npcs["aldric"].attitude == 30
    assert ctx.attitude_spent["aldric"] == 30


def test_attitude_scene_remainder_is_applied_partially(registry, cfg):
    ctx = make_ctx(registry, cfg)
    attitude(ctx, 10)
    attitude(ctx, 10)
    attitude(ctx, 8)
    d = attitude(ctx, 10)
    assert d.status == "clamped"
    assert ctx.bundle.world.npcs["aldric"].attitude == 30


def test_attitude_scene_cap_is_per_npc(registry, cfg):
    ctx = make_ctx(registry, cfg)
    attitude(ctx, 10)
    attitude(ctx, 10)
    d = attitude(ctx, 10, npc_id="grakh")
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["grakh"].attitude == 10


def test_attitude_scene_cap_comes_from_config(registry, cfg):
    small = cfg.model_copy(deep=True)
    small.attitude.per_scene = 12
    ctx = make_ctx(registry, small)
    attitude(ctx, 10)
    d = attitude(ctx, 10)
    assert d.status == "clamped"
    assert ctx.bundle.world.npcs["aldric"].attitude == 12


def test_attitude_spent_is_kept_in_scene_between_contexts(registry, cfg):
    # накопитель живёт в сцене бандла, а не в контексте хода
    bundle = make_bundle(registry)
    for _ in range(3):
        attitude(make_ctx(registry, cfg, bundle=bundle), 10)
    d = attitude(make_ctx(registry, cfg, bundle=bundle), 10)
    assert d.status == "clamped"
    assert bundle.world.npcs["aldric"].attitude == 30


def test_npc_update_unknown_npc_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = attitude(ctx, 5, npc_id="nobody")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_npc"
    assert dump(ctx) == before


# npc_update: смерть (4.1)

def kill(ctx, **kwargs):
    fields = {"npc_id": "aldric", "status": "dead"}
    fields.update(kwargs)
    return apply(ctx, req("npc_update", **fields))


def roll_ref(ctx):
    return apply(ctx, req("skill_check", skill="athletics", category="easy")).result["roll_ref"]


def assert_alive_and_invalid_death(ctx, d):
    assert isinstance(d, Decision)
    assert d.status == "rejected"
    assert d.report_tag == "invalid-death"
    assert d.signal_to_master
    assert ctx.bundle.world.npcs["aldric"].status == "alive"
    assert ctx.bundle.world.npcs["aldric"].death is None
    assert "npc_dead:aldric" not in ctx.bundle.world.flags
    assert "invalid-death" in ctx.marks


def test_death_without_cause_and_evidence_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert_alive_and_invalid_death(ctx, kill(ctx))


def test_death_without_evidence_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert_alive_and_invalid_death(ctx, kill(ctx, cause="goal"))


def test_death_without_cause_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert_alive_and_invalid_death(ctx, kill(ctx, evidence_ref=ref))


@pytest.mark.parametrize("cause", ["chance", "old_age"])
def test_death_by_chance_or_old_age_is_rejected(cause, registry, cfg):
    # случайность и старость бросает только движок, мастер так убить не может
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert_alive_and_invalid_death(ctx, kill(ctx, cause=cause, evidence_ref=ref))


def test_death_with_unknown_evidence_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert_alive_and_invalid_death(ctx, kill(ctx, cause="goal", evidence_ref="r42"))


def test_gone_without_cause_and_roll_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].follows = ctx.hero.id
    d = kill(ctx, status="gone")
    assert d.status == "accepted"
    npc = ctx.bundle.world.npcs["aldric"]
    assert npc.status == "gone"
    assert npc.death.cause == "left"
    assert npc.follows is None


def test_gone_does_not_spend_rolls(registry, cfg):
    ctx = make_ctx(registry, cfg)
    kill(ctx, status="gone")
    assert ctx.used_rolls == set()


def test_dead_without_cause_is_still_rejected_with_gone_allowed(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert_alive_and_invalid_death(ctx, kill(ctx, status="dead"))


def test_death_rejection_tells_master_what_is_missing(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = kill(ctx)
    assert d.reason == (
        "у смерти должна быть причина (goal или hazard) и не потраченный бросок этого хода"
    )
    assert d.signal_to_master == (
        "Олдрик остаётся жив: смерть без причины goal/hazard и "
        "evidence_ref на не потраченный бросок этого хода не принимается. Опиши иначе."
    )


def test_change_status_dead_keeps_cause_even_without_evidence(registry, cfg):
    # смерть как статус всегда «доказана» этим вызовом: причина не подменяется на left
    ctx = make_ctx(registry, cfg)
    npc = ctx.bundle.world.npcs["aldric"]
    request = req("npc_update", npc_id="aldric", status="dead", cause="hazard")
    change_status(ctx, npc, request, Decision(status="accepted"), own_roll=False)
    assert npc.status == "dead"
    assert npc.death.cause == "hazard"


def test_evidence_ok_requires_own_roll_by_default(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    request = req("npc_update", npc_id="aldric", status="dead", cause="goal", evidence_ref=ref)
    assert evidence_ok(ctx, request) is True
    assert evidence_ok(ctx, request, own_roll=False) is False


# npc_update: перенос рассказчиком (214)

def move(ctx, location_id, **kwargs):
    return apply(ctx, req("npc_update", npc_id="aldric", location_id=location_id, **kwargs))


def test_npc_update_moves_npc_to_location(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = move(ctx, "vale")
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].location_id == "vale"
    assert d.result["location_id"] == "vale"
    assert d.log


def test_npc_update_move_to_unknown_location_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = move(ctx, "nowhere")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_location"
    assert dump(ctx) == before


@pytest.mark.parametrize("status", ["dead", "gone"])
def test_npc_update_move_of_departed_npc_is_npc_not_alive(status, registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].status = status
    d = move(ctx, "vale")
    assert isinstance(d, Invalid)
    assert d.code == "npc_not_alive"


@pytest.mark.parametrize("cause", ["goal", "hazard"])
def test_gone_with_cause_but_without_roll_is_recorded_as_left(cause, registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert kill(ctx, status="gone", cause=cause).status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].death.cause == "left"


def test_gone_with_roll_but_without_cause_is_left_and_roll_is_not_spent(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert kill(ctx, status="gone", evidence_ref=ref).status == "accepted"
    npc = ctx.bundle.world.npcs["aldric"]
    assert npc.status == "gone"
    assert npc.death.cause == "left"
    assert ref not in ctx.used_rolls


def test_gone_with_unknown_roll_is_left_and_nothing_is_spent(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert kill(ctx, status="gone", cause="goal", evidence_ref="r42").status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].death.cause == "left"
    assert ctx.used_rolls == set()


def test_gone_with_already_spent_roll_is_left(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    ctx.used_rolls.add(ref)
    assert kill(ctx, status="gone", cause="goal", evidence_ref=ref).status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].death.cause == "left"


def test_gone_with_roll_keeps_its_own_cause(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    kill(ctx, status="gone", cause="hazard", evidence_ref=ref)
    assert ctx.bundle.world.npcs["aldric"].death.cause == "hazard"
    assert ref in ctx.used_rolls


def test_death_by_goal_with_evidence_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    d = kill(ctx, cause="goal", evidence_ref=ref, by="grakh")
    assert d.status == "accepted"
    assert d.report_tag is None
    npc = ctx.bundle.world.npcs["aldric"]
    assert npc.status == "dead"
    assert npc.death.cause == "goal"
    assert npc.death.by == "grakh"
    assert ctx.bundle.world.flags["npc_dead:aldric"] is True
    assert "npc_died" in [e.type for e in ctx.events]
    assert d.log


def test_death_by_hazard_with_evidence_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = apply(ctx, req("saving_throw", ability="dex", category="hard")).result["roll_ref"]
    d = kill(ctx, cause="hazard", evidence_ref=ref)
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].death.cause == "hazard"


def test_gone_by_goal_with_evidence_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    d = kill(ctx, status="gone", cause="goal", evidence_ref=ref)
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].status == "gone"
    assert "npc_died" not in [e.type for e in ctx.events]


def test_killing_dead_npc_again_is_not_a_second_death(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    kill(ctx, cause="goal", evidence_ref=ref)
    kill(ctx, cause="goal", evidence_ref=ref)
    assert [e.type for e in ctx.events].count("npc_died") == 1


def test_death_text_goes_to_death_record(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    kill(ctx, cause="goal", evidence_ref=ref, text="упал с башни")
    assert ctx.bundle.world.npcs["aldric"].death.text == "упал с башни"


def test_death_without_text_has_empty_record_text(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    kill(ctx, cause="goal", evidence_ref=ref)
    assert ctx.bundle.world.npcs["aldric"].death.text == ""


def test_death_result_carries_new_status(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert kill(ctx, cause="goal", evidence_ref=ref).result == {"status": "dead"}


def test_gone_result_carries_new_status(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert kill(ctx, status="gone", cause="goal", evidence_ref=ref).result == {"status": "gone"}


def test_killing_dead_npc_again_logs_nothing_changed(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1, 1]))
    kill(ctx, cause="goal", evidence_ref=roll_ref(ctx))
    again = kill(ctx, cause="goal", evidence_ref=roll_ref(ctx))
    assert again.log == ["Олдрик: уже мёртв, ничего не изменилось"]
    assert again.result == {"status": "dead"}


# offer_choices / end_scene / end_chapter / unsupported_action

@pytest.mark.parametrize("choices", [["Войти", "Уйти"], ["Войти", "Уйти", "Ждать"]])
def test_offer_choices_two_or_three(choices, registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("offer_choices", choices=choices))
    assert d.status == "accepted"
    assert ctx.bundle.session.offered_choices == choices


@pytest.mark.parametrize("choices", [[], ["Одно"], ["а", "б", "в", "г"]])
def test_offer_choices_wrong_count_is_invalid(choices, registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("offer_choices", choices=choices))
    assert isinstance(d, Invalid)
    assert d.code == "choices_count"
    assert dump(ctx) == before


def test_offer_choices_replaces_previous(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, req("offer_choices", choices=["а", "б"]))
    apply(ctx, req("offer_choices", choices=["в", "г", "д"]))
    assert ctx.bundle.session.offered_choices == ["в", "г", "д"]


def test_end_scene_marks_scene_closed(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("end_scene", summary="разговор окончен"))
    assert d.status == "accepted"
    assert ctx.bundle.session.current_scene.closed_reason == "end_scene"


def test_end_chapter_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("end_chapter", title="Глава 1: Таверна"))
    assert d.status == "accepted"


def test_unsupported_action_is_accepted_with_missing_mechanic(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("unsupported_action", description="приручить дракона"))
    assert d.status == "accepted"
    assert d.report_tag == "missing-mechanic"
    assert ctx.marks == ["missing-mechanic"]


def test_unsupported_action_changes_no_state(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    apply(ctx, req("unsupported_action", description="приручить дракона"))
    assert dump(ctx) == before


# B3: npc_update -- сначала условия смерти, до любых мутаций; пустой запрос -- Invalid

def test_combined_update_with_invalid_death_changes_nothing(registry, cfg):
    # attitude_delta=50 + status=dead + cause=chance: отказ до мутаций, отношение прежнее
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    d = apply(ctx, req(
        "npc_update", npc_id="aldric", attitude_delta=50, status="dead", cause="chance",
        evidence_ref=ref,
    ))
    assert isinstance(d, Decision)
    assert d.status == "rejected"
    assert d.report_tag == "invalid-death"
    assert ctx.bundle.world.npcs["aldric"].attitude == 0
    assert ctx.bundle.world.npcs["aldric"].status == "alive"
    assert ctx.attitude_spent.get("aldric", 0) == 0
    assert "invalid-death" in ctx.marks


def test_combined_update_with_invalid_death_does_not_spend_scene_limit(registry, cfg):
    ctx = make_ctx(registry, cfg)
    apply(ctx, req("npc_update", npc_id="aldric", attitude_delta=10, status="dead"))
    assert ctx.attitude_spent.get("aldric", 0) == 0
    assert ctx.bundle.world.npcs["aldric"].attitude == 0


def test_combined_update_with_valid_death_and_big_delta_keeps_both_marks(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    d = apply(ctx, req(
        "npc_update", npc_id="aldric", attitude_delta=50, status="dead", cause="goal",
        evidence_ref=ref,
    ))
    npc = ctx.bundle.world.npcs["aldric"]
    assert npc.status == "dead"
    assert npc.attitude == 10
    assert d.status == "clamped"
    assert d.report_tag is None
    assert "limit-exceeded" not in ctx.marks


def test_empty_npc_update_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("npc_update", npc_id="aldric"))
    assert isinstance(d, Invalid)
    assert d.code == "empty_update"
    assert dump(ctx) == before


def test_npc_update_with_only_neutral_values_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("npc_update", npc_id="aldric", attitude_delta=0, evidence_ref="", by=""))
    assert isinstance(d, Invalid)
    assert d.code == "empty_update"


# D2: roll_ref тратится -- один проваленный бросок, одно смертельное последствие

def test_same_roll_cannot_kill_two_npcs(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    first = kill(ctx, cause="goal", evidence_ref=ref)
    second = kill(ctx, npc_id="grakh", cause="goal", evidence_ref=ref)
    assert first.status == "accepted"
    assert isinstance(second, Decision)
    assert second.status == "rejected"
    assert second.report_tag == "invalid-death"
    assert ctx.bundle.world.npcs["grakh"].status == "alive"
    assert "npc_dead:grakh" not in ctx.bundle.world.flags


def test_two_rolls_can_kill_two_npcs(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1, 1]))
    first = kill(ctx, cause="goal", evidence_ref=roll_ref(ctx))
    second = kill(ctx, npc_id="grakh", cause="goal", evidence_ref=roll_ref(ctx))
    assert first.status == "accepted"
    assert second.status == "accepted"


def test_roll_spent_on_deadly_damage_cannot_kill_npc(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1], d10=[1, 1, 1, 1]))
    ref = apply(
        ctx, req("skill_check", skill="athletics", category="easy", position="desperate")
    ).result["roll_ref"]
    hit = apply(ctx, req("damage", severity="deadly", damage_type="fire", failed_roll_ref=ref))
    assert hit.status == "accepted"
    d = kill(ctx, cause="goal", evidence_ref=ref)
    assert d.status == "rejected"
    assert d.report_tag == "invalid-death"
    assert ctx.bundle.world.npcs["aldric"].status == "alive"


def test_roll_spent_on_npc_death_cannot_back_deadly_damage(registry, cfg):
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1], d10=[1, 1]))
    ref = roll_ref(ctx)
    assert kill(ctx, cause="goal", evidence_ref=ref).status == "accepted"
    d = apply(ctx, req("damage", severity="deadly", damage_type="fire", failed_roll_ref=ref))
    assert d.status == "clamped"
    assert d.report_tag == "limit-exceeded"


def test_rejected_death_does_not_spend_the_roll(registry, cfg):
    # отказ (cause=chance) бросок не тратит: потом тот же ref годится для goal
    ctx = make_ctx(registry, cfg, ScriptedRng(d20=[1]))
    ref = roll_ref(ctx)
    assert kill(ctx, cause="chance", evidence_ref=ref).status == "rejected"
    assert kill(ctx, cause="goal", evidence_ref=ref).status == "accepted"


# D3: отношение у предела +-100 -- лог и лимит сцены по фактическому изменению

def test_attitude_near_cap_logs_and_spends_actual_change(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 95
    d = attitude(ctx, 10)
    assert ctx.bundle.world.npcs["aldric"].attitude == 100
    assert ctx.attitude_spent["aldric"] == 5
    assert "+5 (" in d.log[-1]
    assert "+10 (" not in d.log[-1]


def test_attitude_near_negative_cap_logs_and_spends_actual_change(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = -95
    d = attitude(ctx, -10)
    assert ctx.bundle.world.npcs["aldric"].attitude == -100
    assert ctx.attitude_spent["aldric"] == 5
    assert "-5 (" in d.log[-1]
    assert "-10 (" not in d.log[-1]


def test_attitude_at_cap_spends_nothing_from_scene_limit(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 100
    attitude(ctx, 10)
    assert ctx.bundle.world.npcs["aldric"].attitude == 100
    assert ctx.attitude_spent.get("aldric", 0) == 0


def test_attitude_at_cap_does_not_eat_limit_for_later_opposite_change(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].attitude = 100
    attitude(ctx, 10)
    attitude(ctx, 10)
    d = attitude(ctx, -10)
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].attitude == 90


# М0 П4 (решения 44, 57, 61, 70, 72): часы работы в npc_create / npc_update (open_hour, close_hour);
# торговцу и NPC с услугами обязательны («назови часы работы»), прочим нет; 0-24 -- круглосуточно

def hours_of(ctx, npc_id):
    return ctx.bundle.world.npcs[npc_id].hours


def test_npc_create_with_hours_stores_them(registry, cfg):
    from ai_dm.state.world import WorkHours

    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(open_hour=21, close_hour=6))
    assert d.status == "accepted"
    assert hours_of(ctx, "brana") == WorkHours(open_hour=21, close_hour=6)


def test_npc_create_merchant_without_hours_is_rejected_and_not_created(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(trade_kind="smith"))
    assert d.status == "rejected"
    assert "назови часы работы" in d.signal_to_master
    assert "трактирщик" in d.signal_to_master
    assert "brana" not in ctx.bundle.world.npcs
    assert dump(ctx) == before


def test_npc_create_services_without_hours_is_rejected_and_not_created(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(services=["ale"]))
    assert d.status == "rejected"
    assert "назови часы работы" in d.signal_to_master
    assert "brana" not in ctx.bundle.world.npcs


def test_npc_create_merchant_with_hours_is_created(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(trade_kind="smith", open_hour=8, close_hour=16))
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["brana"].trade.kind == "smith"
    assert hours_of(ctx, "brana").open_hour == 8


def test_npc_create_without_trade_and_services_needs_no_hours(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc())
    assert d.status == "accepted"
    assert hours_of(ctx, "brana") is None


def test_npc_create_round_the_clock_is_allowed(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, new_npc(trade_kind="general", open_hour=0, close_hour=24))
    assert d.status == "accepted"
    assert hours_of(ctx, "brana").close_hour == 24


@pytest.mark.parametrize(
    ("open_hour", "close_hour"), [(8, 8), (25, 16), (8, 30), (5, 24), (0, 0)],
)
def test_npc_create_bad_hours_are_invalid(registry, cfg, open_hour, close_hour):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(open_hour=open_hour, close_hour=close_hour))
    assert isinstance(d, Invalid)
    assert dump(ctx) == before


def test_npc_update_services_without_hours_is_rejected_and_adds_nothing(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("npc_update", npc_id="aldric", services=["ale"]))
    assert d.status == "rejected"
    assert "назови часы работы" in d.signal_to_master
    assert ctx.bundle.world.npcs["aldric"].services == []
    assert dump(ctx) == before


def test_npc_update_trade_kind_without_hours_is_rejected(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(ctx, req("npc_update", npc_id="aldric", trade_kind="general"))
    assert d.status == "rejected"
    assert ctx.bundle.world.npcs["aldric"].trade is None


def test_npc_update_services_with_hours_in_the_same_request_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = apply(
        ctx, req("npc_update", npc_id="aldric", services=["ale"], open_hour=6, close_hour=21)
    )
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["aldric"].services == ["ale"]
    assert hours_of(ctx, "aldric").close_hour == 21


def test_npc_update_services_for_an_npc_that_has_hours_needs_none_in_request(registry, cfg):
    from ai_dm.state.world import WorkHours

    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].hours = WorkHours(open_hour=6, close_hour=21)
    d = apply(ctx, req("npc_update", npc_id="aldric", services=["ale"]))
    assert d.status == "accepted"
    assert hours_of(ctx, "aldric") == WorkHours(open_hour=6, close_hour=21)


def test_npc_update_other_fields_of_a_service_npc_without_hours_pass(registry, cfg):
    # NPC живого сейва: услуги есть, часов нет (решение 60) -- правка отношения и места проходит
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.npcs["aldric"].services = ["ale"]
    d = apply(ctx, req("npc_update", npc_id="aldric", attitude_delta=5, location_id="vale"))
    assert d.status == "accepted"
    assert hours_of(ctx, "aldric") is None


def test_npc_update_sets_new_hours_on_a_merchant_and_touches_nothing_else(registry, cfg):
    from ai_dm.state.world import TradeProfile, WorkHours

    ctx = make_ctx(registry, cfg)
    npc = ctx.bundle.world.npcs["aldric"]
    npc.trade = TradeProfile(kind="general")
    npc.hours = WorkHours(open_hour=8, close_hour=16)
    before = npc.model_dump(exclude={"hours"})
    d = apply(ctx, req("npc_update", npc_id="aldric", open_hour=21, close_hour=6))
    assert d.status == "accepted"
    assert npc.hours == WorkHours(open_hour=21, close_hour=6)
    assert npc.model_dump(exclude={"hours"}) == before
    assert d.log == []


@pytest.mark.parametrize(("open_hour", "close_hour"), [(8, 8), (25, 16), (8, 30), (5, 24)])
def test_npc_update_bad_hours_are_invalid(registry, cfg, open_hour, close_hour):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("npc_update", npc_id="aldric", open_hour=open_hour, close_hour=close_hour))
    assert isinstance(d, Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("given", [{"open_hour": 8}, {"close_hour": 16}])
def test_npc_create_only_one_of_two_hours_is_invalid(registry, cfg, given):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, new_npc(**given))
    assert isinstance(d, Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("given", [{"open_hour": 8}, {"close_hour": 16}])
def test_npc_update_only_one_of_two_hours_is_invalid(registry, cfg, given):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = apply(ctx, req("npc_update", npc_id="aldric", **given))
    assert isinstance(d, Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("given", [{"open_hour": 8}, {"close_hour": 16}])
def test_npc_update_one_hour_is_a_bad_hours_not_an_empty_update(registry, cfg, given):
    d = apply(make_ctx(registry, cfg), req("npc_update", npc_id="aldric", **given))
    assert (d.code, "оба числа" in d.message) == ("bad_hours", True)
