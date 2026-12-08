# Относительный срок «через N дней» (Р3.8, docs/plan-r3.md): arm_delays(world, owners) из
# campaign.delays взводит триггеры с delay_days у владельцев (NPC, фракции, боги); build_world --
# все владельцы нового мира, merge_new -- только добавленные. Срабатывание на N-й день -- через
# evaluate(if_) и is_ready.
from campaign_kit import (
    ROOT,
    SAVED_AT,
    bundle_from_world,
    default_files,
    load,
    world_from_pack,
    write_pack,
)

DAY = 86400
NOW = 100 * DAY


def delay_trigger(days, state="active", trigger_id="arrival"):
    return {"id": trigger_id, "if": {"time_after": 0}, "then": "приезжает", "delay_days": days,
            "state": state}


def faction_files(days=2, state="active"):
    files = default_files()
    files["factions.yaml"].append({
        "id": "ferry", "name": "Паромщики", "members": [], "regions": ["town"],
        "opportunity": [delay_trigger(days, state)],
    })
    return files


def world_at(tmp_path, registry, files=None, now_s=NOW):
    pack = load(write_pack(tmp_path, files), registry)
    world = world_from_pack(pack)
    world.clock.now_s = now_s
    return world


def arm(world, owners):
    from ai_dm.campaign.delays import arm_delays

    arm_delays(world, owners)


def rumors(world):
    return [n for n in world.notices if n.visibility == "rumor"]


def fires(world, trigger, now_s):
    from ai_dm.rules.triggers_eval import Truth, evaluate, is_ready

    world.clock.now_s = now_s
    return is_ready(trigger, now_s) and evaluate(trigger.if_, world).truth == Truth.TRUE


def test_trigger_is_armed_with_deadline_active_and_delay_cleared(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=2, state="disabled"))
    arm(world, [world.factions["ferry"]])
    trigger = world.factions["ferry"].opportunity[0]
    assert trigger.if_.type == "time_after"
    assert trigger.if_.seconds == NOW + 2 * DAY
    assert trigger.state == "active"
    assert trigger.delay_days is None


def test_rumor_text_is_engine_template(tmp_path, registry):
    from ai_dm.campaign.delays import RUMOR_TEMPLATE

    world = world_at(tmp_path, registry, faction_files())
    arm(world, [world.factions["ferry"]])
    assert RUMOR_TEMPLATE == "Ходят слухи: скоро даст о себе знать — {name}."
    assert rumors(world)[0].text == "Ходят слухи: скоро даст о себе знать — Паромщики."


def test_rumor_notice_fields(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=3))
    arm(world, [world.factions["ferry"]])
    [notice] = rumors(world)
    assert notice.id == f"delay_ferry_arrival_{NOW}"
    assert notice.at_s == NOW
    assert notice.deliver_at_s == NOW + 2 * DAY
    assert notice.refs == ["ferry"]


def test_two_days_rumor_on_day_one_trigger_on_day_two(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=2))
    arm(world, [world.factions["ferry"]])
    trigger = world.factions["ferry"].opportunity[0]
    [notice] = rumors(world)
    assert notice.deliver_at_s <= NOW + DAY
    assert not fires(world, trigger, NOW + DAY)
    assert fires(world, trigger, NOW + 2 * DAY)


def test_rumor_not_yet_due_before_last_day(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=2))
    arm(world, [world.factions["ferry"]])
    assert rumors(world)[0].deliver_at_s > NOW


def test_zero_days_deadline_and_rumor_now(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=0))
    arm(world, [world.factions["ferry"]])
    trigger = world.factions["ferry"].opportunity[0]
    [notice] = rumors(world)
    assert trigger.if_.seconds == NOW
    assert notice.deliver_at_s == NOW
    assert fires(world, trigger, NOW)


def test_one_day_rumor_now_trigger_next_day(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=1))
    arm(world, [world.factions["ferry"]])
    trigger = world.factions["ferry"].opportunity[0]
    assert rumors(world)[0].deliver_at_s == NOW
    assert not fires(world, trigger, NOW)
    assert fires(world, trigger, NOW + DAY)


def test_double_call_gives_one_notice_and_same_trigger(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files(days=2))
    owner = world.factions["ferry"]
    arm(world, [owner])
    before = world.model_dump()
    world.clock.now_s = NOW + 5 * DAY
    arm(world, [owner])
    world.clock.now_s = NOW
    assert len(rumors(world)) == 1
    assert world.model_dump() == before


def test_trigger_without_delay_days_untouched(tmp_path, registry):
    world = world_at(tmp_path, registry)
    before = world.npcs["aldric"].opportunity[0].model_copy(deep=True)
    arm(world, [world.npcs["aldric"]])
    assert world.npcs["aldric"].opportunity[0] == before
    assert world.notices == []


def test_npc_is_owner(tmp_path, registry):
    files = default_files()
    files["npcs.yaml"][1]["opportunity"] = [delay_trigger(2)]
    world = world_at(tmp_path, registry, files)
    arm(world, [world.npcs["guard"]])
    assert world.npcs["guard"].opportunity[0].if_.seconds == NOW + 2 * DAY
    [notice] = rumors(world)
    assert notice.refs == ["guard"]
    assert "Стражник" in notice.text


def test_god_is_owner(tmp_path, registry):
    files = default_files()
    files["pantheon.yaml"][0]["opportunity"] = [delay_trigger(2)]
    world = world_at(tmp_path, registry, files)
    arm(world, [world.pantheon["selune"]])
    assert world.pantheon["selune"].opportunity[0].if_.seconds == NOW + 2 * DAY
    [notice] = rumors(world)
    assert notice.refs == ["selune"]
    assert "Селунэ" in notice.text


def test_owners_not_passed_are_not_armed(tmp_path, registry):
    world = world_at(tmp_path, registry, faction_files())
    arm(world, [])
    assert world.factions["ferry"].opportunity[0].delay_days == 2
    assert world.notices == []


def test_two_triggers_two_notices(tmp_path, registry):
    files = faction_files()
    files["factions.yaml"][-1]["opportunity"].append(delay_trigger(3, trigger_id="second"))
    world = world_at(tmp_path, registry, files)
    arm(world, [world.factions["ferry"]])
    assert sorted(n.id for n in rumors(world)) == [
        f"delay_ferry_arrival_{NOW}", f"delay_ferry_second_{NOW}"]


def test_trigger_without_delay_does_not_stop_later_ones(tmp_path, registry):
    files = faction_files()
    plain = {"id": "plain", "if": {"time_after": 0}, "then": "ничего"}
    files["factions.yaml"][-1]["opportunity"].insert(0, plain)
    world = world_at(tmp_path, registry, files)
    arm(world, [world.factions["ferry"]])
    assert world.factions["ferry"].opportunity[1].delay_days is None
    assert [n.id for n in rumors(world)] == [f"delay_ferry_arrival_{NOW}"]


def test_pack_accepts_delay_days_with_disabled_state_and_placeholder_time(tmp_path, registry):
    pack = load(write_pack(tmp_path, faction_files(days=1, state="disabled")), registry)
    trigger = next(f for f in pack.factions if f.id == "ferry").opportunity[0]
    assert trigger.delay_days == 1
    assert trigger.state == "disabled"


# build_world: все владельцы нового мира

def build(tmp_path, registry, cfg, files):
    from ai_dm.game.starter import new_world_from_pack

    pack = load(write_pack(tmp_path, files), registry)
    return new_world_from_pack(
        registry, cfg, pack, hero="arn", seed=1, world_id="w1", saved_at=SAVED_AT
    ).world


def test_build_world_arms_faction_npc_and_god(tmp_path, registry, cfg):
    files = faction_files(days=2)
    files["npcs.yaml"][1]["opportunity"] = [delay_trigger(2)]
    files["pantheon.yaml"][0]["opportunity"] = [delay_trigger(2)]
    world = build(tmp_path, registry, cfg, files)
    now_s = world.clock.now_s
    owners = [world.factions["ferry"], world.npcs["guard"], world.pantheon["selune"]]
    for owner in owners:
        trigger = owner.opportunity[0]
        assert trigger.if_.seconds == now_s + 2 * DAY
        assert trigger.delay_days is None
        assert trigger.state == "active"
    assert sorted(n.refs[0] for n in rumors(world)) == ["ferry", "guard", "selune"]


def test_build_world_on_day_two_trigger_fires(tmp_path, registry, cfg):
    world = build(tmp_path, registry, cfg, faction_files(days=2))
    now_s = world.clock.now_s
    trigger = world.factions["ferry"].opportunity[0]
    assert not fires(world, trigger, now_s + DAY)
    assert fires(world, trigger, now_s + 2 * DAY)
    [notice] = rumors(world)
    assert notice.deliver_at_s <= now_s + DAY


# merge_new: только добавленные

def merge_into(tmp_path, registry, edit, now_s=NOW):
    from ai_dm.campaign.merge import merge_new

    v1 = load(write_pack(tmp_path / "v1"), registry)
    world = world_from_pack(v1)
    world.clock.now_s = now_s
    bundle = bundle_from_world(world)
    files = default_files()
    files["campaign.yaml"]["version"] = "2.0"
    edit(files)
    merge_new(bundle, load(write_pack(tmp_path / "v2", files), registry))
    return bundle.world


def test_merge_new_reports_added_faction(tmp_path, registry):
    # хвост BACKLOG 174: запись "вид:id" в report.added
    from ai_dm.campaign.merge import merge_new

    world = world_from_pack(load(write_pack(tmp_path / "v1"), registry))
    bundle = bundle_from_world(world)
    files = faction_files()
    files["campaign.yaml"]["version"] = "2.0"
    report = merge_new(bundle, load(write_pack(tmp_path / "v2", files), registry))
    assert "faction:ferry" in report.added


def test_merge_new_faction_armed_from_live_clock(tmp_path, registry):
    def edit(files):
        files["factions.yaml"].append({"id": "ferry", "name": "Паромщики", "members": [],
                                       "regions": ["town"], "opportunity": [delay_trigger(2)]})

    world = merge_into(tmp_path, registry, edit, now_s=NOW + 7 * DAY)
    trigger = world.factions["ferry"].opportunity[0]
    assert trigger.if_.seconds == NOW + 9 * DAY
    assert trigger.delay_days is None
    [notice] = rumors(world)
    assert notice.at_s == NOW + 7 * DAY
    assert notice.deliver_at_s == NOW + 8 * DAY
    assert notice.refs == ["ferry"]


def test_merge_new_npc_and_god_armed(tmp_path, registry):
    def edit(files):
        files["npcs.yaml"].append({"id": "brana", "name": "Бранка", "named": True,
                                   "means": ["топор"], "location_id": "tavern",
                                   "opportunity": [delay_trigger(1)]})
        files["pantheon.yaml"].append({"id": "tymora", "name": "Тимора", "rivals": [],
                                       "opportunity": [delay_trigger(1)]})

    world = merge_into(tmp_path, registry, edit)
    assert world.npcs["brana"].opportunity[0].if_.seconds == NOW + DAY
    assert world.pantheon["tymora"].opportunity[0].if_.seconds == NOW + DAY
    assert sorted(n.refs[0] for n in rumors(world)) == ["brana", "tymora"]


def test_merge_existing_faction_with_delay_not_touched(tmp_path, registry):
    def edit(files):
        files["factions.yaml"][0]["opportunity"] = [delay_trigger(2)]

    world = merge_into(tmp_path, registry, edit)
    assert world.factions["guild"].opportunity == []
    assert world.notices == []


def test_merge_existing_npc_with_delay_not_touched(tmp_path, registry):
    def edit(files):
        files["npcs.yaml"][1]["opportunity"] = [delay_trigger(2)]

    world = merge_into(tmp_path, registry, edit)
    assert world.npcs["guard"].opportunity == []
    assert world.notices == []


# пак dusk_academy

def test_dusk_academy_loads_with_three_one_day_delays():
    from ai_dm.campaign.loader import load_pack, pack_content_dir
    from ai_dm.content.loader import load_registry

    path = ROOT / "campaigns" / "dusk_academy"
    content = pack_content_dir(path)
    pack = load_pack(path, load_registry([content] if content is not None else []))
    owners = {o.id: o for o in [*pack.factions, *pack.npcs, *pack.pantheon]}
    for owner_id, trigger_id in [
        ("mainland_ferry", "arrival"),
        ("pact_keepers", "fortune_visit"),
        ("wandering_moon_crew", "arrival"),
    ]:
        trigger = next(t for t in owners[owner_id].opportunity if t.id == trigger_id)
        assert trigger.delay_days == 1
        assert trigger.state == "active"
