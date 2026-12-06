# Реестр услуг, партия П1 (docs/plan-u0.md): инструмент service{npc_id, direction, service_id, qty}
# и связанные изменения trade/haggle/npc_update/npc_create.
#   list -- позиции NPC с ценами (id, name, unit, price_cp, description), без оплаты, без
#       траты scene.trades. buy -- проверки: бой -> Invalid in_combat, нет NPC -> unknown_npc,
#       NPC не здесь -> npc_absent, нет services -> no_services, услуги нет у NPC ->
#       unknown_service, qty < 1 -> bad_amount, attitude <= -50 -> rejected,
#       scene.trades >= ops_per_scene -> rejected.
#   qty урезается по деньгам (clamped); нет денег на одну -> rejected. Сделка тратит scene.trades
#       (общий лимит с trade).
#   heal: лечит героя бросками кости вида, при полных хитах -> rejected без списания,
#       мёртвому герою -> Invalid.
#   cure (П3): снимает состояния kind.cures разом за одну цену, qty всегда 1; нет состояния ->
#       rejected nothing_to_cure без списания; нет денег -> short_of_money; мёртвому -> Invalid.
#   haggle у NPC без лавки -- состояние во флаге haggle:<npc_id> (зарезервирован для set_flag),
#       с лавкой -- торг общий на товары и услуги.
#   npc_update/npc_create services: объединение без дублей, неизвестный id ->
#       Invalid unknown_service.
import pytest
from protocol_kit import ScriptedRng, combat_request, dump, make_ctx, req

from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.rules.derived import saving_throw_bonus, skill_bonus
from ai_dm.rules.trade import DAY_S
from ai_dm.state.creature import AppliedCondition
from ai_dm.state.relations import NpcGoal
from ai_dm.state.world import NPC, TradeProfile

FAR = 10**9


def service_ctx(
    registry, cfg, money=1000, rng=None, services=("room_modest", "meal_modest"), **fields
):
    ctx = make_ctx(registry, cfg, rng)
    ctx.hero.money_cp = money
    fields.setdefault("location_id", "vale")
    ctx.bundle.world.npcs["grok"] = NPC(
        id="grok", name="Грок", means=["трактир"], services=list(services), **fields
    )
    return ctx


def buy(ctx, service_id="meal_modest", qty=1, npc_id="grok"):
    return apply(
        ctx, req("service", npc_id=npc_id, direction="buy", service_id=service_id, qty=qty)
    )


def listing(ctx, npc_id="grok"):
    return apply(ctx, req("service", npc_id=npc_id, direction="list", service_id="", qty=0))


def prices(decision):
    return {item["id"]: item["price_cp"] for item in decision.result["items"]}


def grok(ctx):
    return ctx.bundle.world.npcs["grok"]


# list

def test_list_shows_services_with_prices(registry, cfg):
    d = listing(service_ctx(registry, cfg))
    assert isinstance(d, Decision)
    assert d.status == "accepted"
    assert d.result["npc_id"] == "grok"
    assert prices(d) == {"room_modest": 50, "meal_modest": 10}


def test_list_item_has_name_unit_and_description(registry, cfg):
    d = listing(service_ctx(registry, cfg, services=["room_modest"]))
    item = d.result["items"][0]
    assert item["name"] == "комната (скромная)"
    assert item["unit"] == "night"
    assert item["description"] == cfg.services.kinds["room_modest"].description


def test_list_keeps_npc_order(registry, cfg):
    d = listing(service_ctx(registry, cfg, services=["meal_modest", "ale", "room_modest"]))
    assert [i["id"] for i in d.result["items"]] == ["meal_modest", "ale", "room_modest"]


def test_list_does_not_spend_money_or_scene_trades(registry, cfg):
    ctx = service_ctx(registry, cfg)
    before = dump(ctx)
    listing(ctx)
    assert dump(ctx) == before
    assert ctx.scene.trades == 0
    assert ctx.events == []


def test_list_works_at_the_scene_limit(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene
    assert listing(ctx).status == "accepted"


def test_list_prices_follow_attitude(registry, cfg):
    ctx = service_ctx(registry, cfg, attitude=60)
    ctx.bundle.world.flags.update({
        "free_service:grok:room_modest": 0, "free_service:grok:meal_modest": 0,
    })
    assert prices(listing(ctx)) == {"room_modest": 45, "meal_modest": 9}


def test_list_works_with_no_money(registry, cfg):
    assert listing(service_ctx(registry, cfg, money=0)).status == "accepted"


# buy: успех

def test_buy_spends_money_and_reports(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, "meal_modest", 3)
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 970
    assert d.result["service_id"] == "meal_modest"
    assert d.result["qty"] == 3
    assert d.result["price_cp"] == 10
    assert d.result["total_cp"] == 30
    assert d.result["money_cp"] == 970


def test_buy_log_names_service_npc_and_total(registry, cfg):
    d = buy(service_ctx(registry, cfg), "meal_modest", 2)
    assert len(d.log) == 1
    assert "еда (скромная)" in d.log[0]
    assert "x2" in d.log[0]
    assert "Грок" in d.log[0]
    assert "2 см" in d.log[0]


def test_buy_meal_log_starts_with_meal_word(registry, cfg):
    assert buy(service_ctx(registry, cfg), "meal_modest").log[0].startswith("Заказано")


def test_buy_spends_one_scene_trade(registry, cfg):
    ctx = service_ctx(registry, cfg)
    buy(ctx, "meal_modest", 5)
    assert ctx.scene.trades == 1


def test_buy_without_scene_still_works(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.bundle.session.current_scene = None
    assert buy(ctx).status == "accepted"


def test_buy_price_follows_attitude(registry, cfg):
    ctx = service_ctx(registry, cfg, attitude=60)
    ctx.bundle.world.flags["free_service:grok:room_modest"] = 0
    assert buy(ctx, "room_modest").result["price_cp"] == 45
    assert ctx.hero.money_cp == 955


def test_buy_exact_money_leaves_zero(registry, cfg):
    ctx = service_ctx(registry, cfg, money=10)
    assert buy(ctx).status == "accepted"
    assert ctx.hero.money_cp == 0


def test_buy_without_haggle_has_no_haggle_percent(registry, cfg):
    assert "haggle_percent" not in buy(service_ctx(registry, cfg)).result


def test_buy_free_service_takes_requested_qty(registry, cfg):
    ctx = service_ctx(registry, cfg, money=0)
    cfg_free = cfg.model_copy(deep=True)
    cfg_free.services.kinds["meal_modest"].price_cp = 0
    ctx.cfg = cfg_free
    d = buy(ctx, "meal_modest", 3)
    assert d.status == "accepted"
    assert d.result["qty"] == 3


def test_buy_qty_is_capped_by_give_item_max_qty(registry, cfg):
    ctx = service_ctx(registry, cfg, money=10**6)
    d = buy(ctx, "meal_modest", cfg.limits.give_item_max_qty + 5)
    assert d.result["qty"] == cfg.limits.give_item_max_qty
    assert d.status == "clamped"
    assert "лимит количества за раз" in d.signal_to_master
    assert "не хватило денег" not in d.signal_to_master


def test_buy_over_limit_and_money_blames_money(registry, cfg):
    cap = cfg.limits.give_item_max_qty
    ctx = service_ctx(registry, cfg, money=10 * (cap - 1))
    d = buy(ctx, "meal_modest", cap + 5)
    assert d.result["qty"] == cap - 1
    assert "не хватило денег" in d.signal_to_master
    assert "(не хватило денег)" in d.signal_to_master


def test_buy_over_limit_with_money_exactly_for_limit_blames_limit(registry, cfg):
    cap = cfg.limits.give_item_max_qty
    ctx = service_ctx(registry, cfg, money=10 * cap)
    d = buy(ctx, "meal_modest", cap + 5)
    assert d.result["qty"] == cap
    assert "(лимит количества за раз: " in d.signal_to_master


def test_buy_free_service_over_limit_blames_limit(registry, cfg):
    cap = cfg.limits.give_item_max_qty
    ctx = service_ctx(registry, cfg, money=0)
    cfg_free = cfg.model_copy(deep=True)
    cfg_free.services.kinds["meal_modest"].price_cp = 0
    ctx.cfg = cfg_free
    d = buy(ctx, "meal_modest", cap + 5)
    assert d.result["qty"] == cap
    assert "лимит количества за раз" in d.signal_to_master


def test_buy_one_cp_service_short_of_money_blames_money(registry, cfg):
    cap = cfg.limits.give_item_max_qty
    ctx = service_ctx(registry, cfg, money=cap - 1)
    cfg_cheap = cfg.model_copy(deep=True)
    cfg_cheap.services.kinds["meal_modest"].price_cp = 1
    ctx.cfg = cfg_cheap
    d = buy(ctx, "meal_modest", cap + 5)
    assert d.result["qty"] == cap - 1
    assert "(не хватило денег)" in d.signal_to_master


def test_buy_without_money_names_the_service_in_signal(registry, cfg):
    d = buy(service_ctx(registry, cfg, money=9), "meal_modest")
    assert "на еда (скромная)" in d.signal_to_master


def test_heal_over_limit_blames_limit(registry, cfg):
    cap = cfg.limits.give_item_max_qty
    ctx = heal_ctx(registry, cfg, hp=1, die=0, rolls=[1] * (cap + 1), money=10**6)
    ctx.hero.creature.hp_max = 10**4
    d = buy(ctx, "heal_barber", cap + 1)
    assert d.status == "clamped"
    assert d.result["qty"] == cap
    assert "лимит количества за раз" in d.signal_to_master


# buy: урезание и нехватка денег

def test_buy_is_clamped_by_money(registry, cfg):
    ctx = service_ctx(registry, cfg, money=25)
    d = buy(ctx, "meal_modest", 3)
    assert d.status == "clamped"
    assert d.result["qty"] == 2
    assert ctx.hero.money_cp == 5
    assert d.signal_to_master
    assert "x2" in d.log[0]


def test_clamped_buy_still_spends_scene_trade(registry, cfg):
    ctx = service_ctx(registry, cfg, money=25)
    buy(ctx, "meal_modest", 3)
    assert ctx.scene.trades == 1


def test_buy_without_money_for_one_is_rejected(registry, cfg):
    ctx = service_ctx(registry, cfg, money=9)
    before = dump(ctx)
    d = buy(ctx, "meal_modest")
    assert d.status == "rejected"
    assert d.signal_to_master
    assert dump(ctx) == before
    assert ctx.events == []


def test_rejected_for_money_does_not_spend_scene_trade(registry, cfg):
    ctx = service_ctx(registry, cfg, money=0)
    buy(ctx)
    assert ctx.scene.trades == 0


# buy: проверки

def test_buy_in_combat_is_invalid(registry, cfg):
    ctx = service_ctx(registry, cfg)
    apply(ctx, combat_request())
    before = dump(ctx)
    d = buy(ctx)
    assert isinstance(d, Invalid)
    assert d.code == "in_combat"
    assert dump(ctx) == before


def test_list_in_combat_is_invalid(registry, cfg):
    ctx = service_ctx(registry, cfg)
    apply(ctx, combat_request())
    assert listing(ctx).code == "in_combat"


def test_unknown_npc_is_invalid_with_provider_hint(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, npc_id="nobody")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_npc"
    assert "grok" in d.message


def test_unknown_npc_hint_says_to_create_npc_first(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, npc_id="nobody")
    assert d.code == "unknown_npc"
    assert "npc_create" in d.message


def test_npc_in_another_location_is_absent(registry, cfg):
    ctx = service_ctx(registry, cfg, location_id="forest")
    before = dump(ctx)
    d = buy(ctx)
    assert isinstance(d, Invalid)
    assert d.code == "npc_absent"
    assert dump(ctx) == before


def test_npc_without_services_is_invalid_no_services(registry, cfg):
    ctx = service_ctx(registry, cfg)
    before = dump(ctx)
    d = buy(ctx, npc_id="grakh")
    assert isinstance(d, Invalid)
    assert d.code == "no_services"
    assert "grok" in d.message
    assert dump(ctx) == before


def test_merchant_without_services_is_no_services(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    grok(ctx).trade = TradeProfile(kind="general", purse_cp=100, restock_at_s=FAR)
    assert buy(ctx).code == "no_services"


def test_list_for_npc_without_services_is_no_services(registry, cfg):
    assert listing(service_ctx(registry, cfg), npc_id="grakh").code == "no_services"


def test_dead_provider_is_invalid(registry, cfg):
    ctx = service_ctx(registry, cfg, status="dead")
    d = buy(ctx)
    assert isinstance(d, Invalid)
    assert d.code in ("unknown_npc", "npc_absent")


def test_service_the_npc_does_not_provide_is_unknown(registry, cfg):
    ctx = service_ctx(registry, cfg)
    before = dump(ctx)
    d = buy(ctx, "heal_temple")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_service"
    assert "meal_modest" in d.message
    assert dump(ctx) == before


def test_service_id_missing_in_registry_is_unknown(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_modest", "no_such"])
    d = buy(ctx, "no_such")
    assert d.code == "unknown_service"
    assert "no_such" not in d.message.split("допустимые id:")[1]


@pytest.mark.parametrize("qty", [0, -1])
def test_qty_below_one_is_invalid(registry, cfg, qty):
    ctx = service_ctx(registry, cfg)
    before = dump(ctx)
    d = buy(ctx, qty=qty)
    assert isinstance(d, Invalid)
    assert d.code == "bad_amount"
    assert dump(ctx) == before


@pytest.mark.parametrize("attitude", [-50, -100])
def test_hostile_provider_refuses(registry, cfg, attitude):
    ctx = service_ctx(registry, cfg, attitude=attitude)
    before = dump(ctx)
    d = buy(ctx)
    assert d.status == "rejected"
    assert d.signal_to_master
    assert dump(ctx) == before


def test_hostile_provider_refuses_list_too(registry, cfg):
    assert listing(service_ctx(registry, cfg, attitude=-50)).status == "rejected"


def test_attitude_just_above_refusal_serves(registry, cfg):
    assert buy(service_ctx(registry, cfg, attitude=-49)).status == "accepted"


# лимит сцены

def test_scene_limit_is_shared_20th_passes_21st_rejected(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene - 1
    assert buy(ctx).status == "accepted"
    assert ctx.scene.trades == cfg.trade.ops_per_scene
    before = dump(ctx)
    d = buy(ctx)
    assert d.status == "rejected"
    assert d.signal_to_master
    assert d.signal_to_master.startswith("В этой сцене")
    assert d.signal_to_master.endswith("опиши по факту.")
    assert dump(ctx) == before


def test_trade_deals_count_toward_service_limit(registry, cfg):
    ctx = service_ctx(registry, cfg, money=10**6)
    ctx.bundle.world.npcs["mara"] = NPC(
        id="mara", name="Mara", means=["товары"], location_id="vale",
        trade=TradeProfile(kind="general", purse_cp=5000, restock_at_s=FAR),
    )
    for _ in range(cfg.trade.ops_per_scene):
        d = apply(ctx, req(
            "trade", npc_id="mara", direction="buy", item_id="arrows", qty=1, quality="any"
        ))
        assert d.status == "accepted"
    assert buy(ctx).status == "rejected"


def test_service_deals_count_toward_trade_limit(registry, cfg):
    ctx = service_ctx(registry, cfg, money=10**6)
    ctx.bundle.world.npcs["mara"] = NPC(
        id="mara", name="Mara", means=["товары"], location_id="vale",
        trade=TradeProfile(kind="general", purse_cp=5000, restock_at_s=FAR),
    )
    for _ in range(cfg.trade.ops_per_scene):
        assert buy(ctx).status == "accepted"
    d = apply(ctx, req(
        "trade", npc_id="mara", direction="buy", item_id="arrows", qty=1, quality="any"
    ))
    assert d.status == "rejected"


# heal

def heal_ctx(registry, cfg, hp, die, money=1000, service="heal_barber", rolls=None):
    ctx = service_ctx(
        registry, cfg, money=money, rng=ScriptedRng(d8=rolls or [die]), services=[service]
    )
    ctx.hero.creature.hp_max = 10
    ctx.hero.creature.hp_current = hp
    return ctx


def test_heal_adds_rolled_hp_and_spends_money(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=3, die=5)
    d = buy(ctx, "heal_barber")
    assert d.status == "accepted"
    assert ctx.hero.creature.hp_current == 8
    assert ctx.hero.money_cp == 950
    assert d.result["healed"] == 5
    assert d.result["hp"] == 8
    assert d.result["hp_max"] == 10


def test_heal_caps_at_max_hp(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=8, die=8)
    d = buy(ctx, "heal_barber")
    assert ctx.hero.creature.hp_current == 10
    assert d.result["healed"] == 2


def test_heal_log_has_hp_and_price(registry, cfg):
    d = buy(heal_ctx(registry, cfg, hp=3, die=5), "heal_barber")
    assert len(d.log) == 1
    assert d.log[0].startswith("Лечение")
    assert "+5 HP" in d.log[0]
    assert "8/10" in d.log[0]
    assert "5 см" in d.log[0]


def test_heal_at_full_hp_is_rejected_without_charge(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=10, die=5)
    before = dump(ctx)
    d = buy(ctx, "heal_barber")
    assert d.status == "rejected"
    assert d.reason == "лечить нечего"
    assert d.signal_to_master.startswith("Герой здоров")
    assert d.signal_to_master.endswith("Опиши по факту.")
    assert dump(ctx) == before
    assert ctx.rng.calls == []


def test_heal_without_money_is_rejected(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=3, die=5, money=49)
    before = dump(ctx)
    d = buy(ctx, "heal_barber")
    assert d.status == "rejected"
    assert "на лечение цирюльника" in d.signal_to_master
    assert dump(ctx) == before


def test_heal_to_dead_hero_is_invalid(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=0, die=5)
    ctx.hero.status = "dead"
    before = dump(ctx)
    d = buy(ctx, "heal_barber")
    assert isinstance(d, Invalid)
    assert d.code == "hero_dead"
    assert d.message.startswith("герой мёртв")
    assert d.message.endswith("не нужна")
    assert dump(ctx) == before


def test_heal_spends_scene_trade(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=3, die=5)
    buy(ctx, "heal_barber")
    assert ctx.scene.trades == 1


def test_rejected_heal_does_not_spend_scene_trade(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=10, die=5)
    buy(ctx, "heal_barber")
    assert ctx.scene.trades == 0
    assert ctx.events == []


def test_heal_qty_two_rolls_twice_and_charges_twice(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, rolls=[2, 3])
    d = buy(ctx, "heal_barber", 2)
    assert d.status == "accepted"
    assert ctx.rng.calls == ["d8", "d8"]
    assert ctx.hero.creature.hp_current == 6
    assert ctx.hero.money_cp == 900
    assert d.result["qty"] == 2
    assert d.result["total_cp"] == 100
    assert d.result["healed"] == 5
    assert "+5 HP" in d.log[0]


def test_heal_qty_stops_when_hp_is_full(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=7, die=0, rolls=[8, 8])
    d = buy(ctx, "heal_barber", 2)
    assert ctx.rng.calls == ["d8"]
    assert ctx.hero.money_cp == 950
    assert d.status == "clamped"
    assert d.result["qty"] == 1
    assert "(герой исцелён раньше)" in d.signal_to_master
    assert "не хватило денег" not in d.signal_to_master


def test_heal_qty_is_clamped_by_money(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, rolls=[1, 1], money=60)
    d = buy(ctx, "heal_barber", 2)
    assert d.status == "clamped"
    assert d.result["qty"] == 1
    assert ctx.hero.money_cp == 10
    assert "не хватило денег" in d.signal_to_master


def test_temple_heal_rolls_2d8_plus_4(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, service="heal_temple", rolls=[1, 1])
    ctx.hero.creature.hp_max = 30
    d = buy(ctx, "heal_temple")
    assert d.result["healed"] == 6
    assert ctx.hero.creature.hp_current == 7
    assert ctx.hero.money_cp == 800


def test_heal_price_follows_attitude(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=3, die=5)
    grok(ctx).attitude = 60
    ctx.bundle.world.flags["free_service:grok:heal_barber"] = 0
    assert buy(ctx, "heal_barber").result["price_cp"] == 45


# cure (У0 П3): uncurse_temple снимает cursed за 2500 мм; нет проклятия -> nothing_to_cure

def cure_ctx(registry, cfg, money=3000, cursed=True, service="uncurse_temple"):
    ctx = service_ctx(registry, cfg, money=money, services=[service])
    if cursed:
        ctx.hero.creature.conditions.append(AppliedCondition(id="cursed", source="master:t1"))
    return ctx


def test_cure_removes_the_curse_and_spends_money(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    d = buy(ctx, "uncurse_temple")
    assert d.status == "accepted"
    assert ctx.hero.creature.conditions == []
    assert ctx.hero.money_cp == 500
    assert d.result["cured"] == ["cursed"]
    assert d.result["service_id"] == "uncurse_temple"
    assert d.result["qty"] == 1
    assert d.result["price_cp"] == 2500
    assert d.result["total_cp"] == 2500
    assert d.result["money_cp"] == 500


def test_cure_log_says_curse_lifted_with_npc_and_price(registry, cfg):
    d = buy(cure_ctx(registry, cfg), "uncurse_temple")
    assert len(d.log) == 1
    assert d.log[0].startswith("Проклятие снято")
    assert "снятие проклятия" in d.log[0]
    assert "Грок" in d.log[0]
    assert "25 зм" in d.log[0]


def test_cure_emits_cured_event(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    buy(ctx, "uncurse_temple")
    [event] = [e for e in ctx.events if e.type == "cured"]
    assert event.data == {"id": ctx.hero.id, "conditions": "cursed"}


def test_cure_keeps_other_conditions(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    ctx.hero.creature.conditions.insert(0, AppliedCondition(id="poisoned"))
    buy(ctx, "uncurse_temple")
    assert [c.id for c in ctx.hero.creature.conditions] == ["poisoned"]


def test_cure_spends_scene_trade(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    buy(ctx, "uncurse_temple")
    assert ctx.scene.trades == 1


def test_cure_with_qty_three_charges_once(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    d = buy(ctx, "uncurse_temple", 3)
    assert d.status == "accepted"
    assert d.result["qty"] == 1
    assert ctx.hero.money_cp == 500


def test_cure_exact_money_leaves_zero(registry, cfg):
    ctx = cure_ctx(registry, cfg, money=2500)
    assert buy(ctx, "uncurse_temple").status == "accepted"
    assert ctx.hero.money_cp == 0


def test_cure_price_follows_attitude(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    grok(ctx).attitude = 60
    ctx.bundle.world.flags["free_service:grok:uncurse_temple"] = 0
    d = buy(ctx, "uncurse_temple")
    assert d.result["price_cp"] == 2250
    assert ctx.hero.money_cp == 750


def test_cure_without_curse_is_rejected_without_charge(registry, cfg):
    ctx = cure_ctx(registry, cfg, cursed=False)
    before = dump(ctx)
    d = buy(ctx, "uncurse_temple")
    assert d.status == "rejected"
    assert d.report_tag == "nothing_to_cure"
    assert d.signal_to_master.endswith("Опиши по факту.")
    assert dump(ctx) == before
    assert ctx.events == []


def test_cure_with_only_other_condition_is_rejected(registry, cfg):
    ctx = cure_ctx(registry, cfg, cursed=False)
    ctx.hero.creature.conditions.append(AppliedCondition(id="poisoned"))
    d = buy(ctx, "uncurse_temple")
    assert d.report_tag == "nothing_to_cure"
    assert [c.id for c in ctx.hero.creature.conditions] == ["poisoned"]
    assert ctx.hero.money_cp == 3000


def test_rejected_cure_does_not_spend_scene_trade(registry, cfg):
    ctx = cure_ctx(registry, cfg, cursed=False)
    buy(ctx, "uncurse_temple")
    assert ctx.scene.trades == 0


def test_cure_without_money_is_short_of_money_and_keeps_curse(registry, cfg):
    ctx = cure_ctx(registry, cfg, money=2499)
    before = dump(ctx)
    d = buy(ctx, "uncurse_temple")
    assert d.status == "rejected"
    assert "на снятие проклятия" in d.signal_to_master
    assert d.report_tag != "nothing_to_cure"
    assert dump(ctx) == before
    assert ctx.events == []


def test_cure_nothing_to_cure_wins_over_no_money(registry, cfg):
    d = buy(cure_ctx(registry, cfg, money=0, cursed=False), "uncurse_temple")
    assert d.report_tag == "nothing_to_cure"


def test_cure_dead_hero_is_invalid(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    ctx.hero.status = "dead"
    before = dump(ctx)
    d = buy(ctx, "uncurse_temple")
    assert isinstance(d, Invalid)
    assert d.code == "hero_dead"
    assert dump(ctx) == before


def test_cure_at_npc_without_the_service_is_unknown_service(registry, cfg):
    ctx = cure_ctx(registry, cfg, service="heal_temple")
    d = buy(ctx, "uncurse_temple")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_service"
    assert [c.id for c in ctx.hero.creature.conditions] == ["cursed"]


def test_cure_at_npc_without_services_is_no_services(registry, cfg):
    ctx = service_ctx(registry, cfg, money=3000, services=[])
    ctx.hero.creature.conditions.append(AppliedCondition(id="cursed"))
    d = buy(ctx, "uncurse_temple")
    assert isinstance(d, Invalid)
    assert d.code == "no_services"


def test_cure_cures_every_listed_condition_for_one_price(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    cfg_two = cfg.model_copy(deep=True)
    cfg_two.services.kinds["uncurse_temple"].cures = ["cursed", "poisoned"]
    ctx.cfg = cfg_two
    ctx.hero.creature.conditions.append(AppliedCondition(id="poisoned"))
    d = buy(ctx, "uncurse_temple")
    assert d.result["cured"] == ["cursed", "poisoned"]
    assert ctx.hero.creature.conditions == []
    assert ctx.hero.money_cp == 500
    [event] = [e for e in ctx.events if e.type == "cured"]
    assert event.data["conditions"] == "cursed,poisoned"


def test_cure_of_other_condition_uses_generic_log_title(registry, cfg):
    ctx = cure_ctx(registry, cfg, cursed=False)
    cfg_poison = cfg.model_copy(deep=True)
    cfg_poison.services.kinds["uncurse_temple"].cures = ["poisoned"]
    ctx.cfg = cfg_poison
    ctx.hero.creature.conditions.append(AppliedCondition(id="poisoned"))
    d = buy(ctx, "uncurse_temple")
    assert d.status == "accepted"
    assert d.result["cured"] == ["poisoned"]
    assert d.log[0].startswith("Состояние снято")
    assert ctx.hero.creature.conditions == []


def test_cure_list_shows_uncurse_temple_price(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["uncurse_temple"])
    assert prices(listing(ctx)) == {"uncurse_temple": 2500}


def test_cure_does_not_roll_dice(registry, cfg):
    ctx = cure_ctx(registry, cfg)
    ctx.rng = ScriptedRng()
    buy(ctx, "uncurse_temple")
    assert ctx.rng.calls == []


# haggle у NPC только с услугами

def haggle_ctx(registry, cfg, total, **fields):
    probe = service_ctx(registry, cfg)
    face = total - skill_bonus(probe.hero, registry, "persuasion")
    return service_ctx(registry, cfg, rng=ScriptedRng(d20=[face, face]), **fields)


def haggle(ctx, npc_id="grok"):
    return apply(ctx, req("haggle", npc_id=npc_id))


def test_haggle_with_services_only_npc_rolls_and_sets_percent(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    d = haggle(ctx)
    assert d.status == "accepted"
    assert d.result["haggle_percent"] == -10
    assert ctx.rng.calls == ["d20"]


def test_haggle_with_services_only_npc_writes_flag(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    haggle(ctx)
    assert ctx.bundle.world.flags["haggle:grok"] == "0:-10"
    assert grok(ctx).trade is None


def test_haggle_makes_list_prices_10_percent_cheaper(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    before = prices(listing(ctx))
    haggle(ctx)
    after = prices(listing(ctx))
    assert before == {"room_modest": 50, "meal_modest": 10}
    assert after == {"room_modest": 45, "meal_modest": 9}


def test_haggle_makes_buy_cheaper_and_reports_percent(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    haggle(ctx)
    d = buy(ctx, "room_modest")
    assert d.result["price_cp"] == 45
    assert d.result["haggle_percent"] == -10
    assert ctx.hero.money_cp == 955


def test_failed_haggle_makes_services_dearer(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 14)
    haggle(ctx)
    assert buy(ctx, "room_modest").result["price_cp"] == 55


def test_second_haggle_same_day_is_rejected_without_roll(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    haggle(ctx)
    before = dump(ctx)
    d = haggle(ctx)
    assert d.status == "rejected"
    assert d.signal_to_master
    assert ctx.rng.calls == ["d20"]
    assert dump(ctx) == before


def test_next_day_haggle_is_allowed_again_and_old_flag_is_ignored(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    haggle(ctx)
    ctx.bundle.world.clock.advance(DAY_S)
    assert prices(listing(ctx))["room_modest"] == 50
    assert haggle(ctx).status == "accepted"
    assert ctx.bundle.world.flags["haggle:grok"] == "1:-10"


def test_haggle_does_not_spend_scene_trades_for_services_npc(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    haggle(ctx)
    assert ctx.scene.trades == 0


def test_haggle_with_merchant_and_services_shares_one_haggle(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    grok(ctx).trade = TradeProfile(kind="general", purse_cp=5000, restock_at_s=FAR)
    haggle(ctx)
    assert grok(ctx).trade.haggle_percent == -10
    assert "haggle:grok" not in ctx.bundle.world.flags
    assert prices(listing(ctx))["room_modest"] == 45
    assert haggle(ctx).status == "rejected"


def test_merchant_trade_haggle_applies_to_services(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 20)
    grok(ctx).trade = TradeProfile(kind="general", purse_cp=5000, restock_at_s=FAR)
    haggle(ctx)
    assert buy(ctx, "room_modest").result["price_cp"] == 40


def test_haggle_with_npc_without_trade_or_services_is_not_merchant(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    before = dump(ctx)
    d = haggle(ctx, npc_id="grakh")
    assert isinstance(d, Invalid)
    assert d.code == "not_merchant"
    assert dump(ctx) == before


def test_haggle_unknown_npc_hint_lists_merchants_and_providers(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15)
    d = haggle(ctx, npc_id="nobody")
    assert d.code == "unknown_npc"
    assert "grok" in d.message


def test_haggle_hostile_services_npc_refuses(registry, cfg):
    ctx = haggle_ctx(registry, cfg, 15, attitude=-50)
    assert haggle(ctx).status == "rejected"
    assert ctx.rng.calls == []


def test_trade_with_services_only_npc_is_not_merchant(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req(
        "trade", npc_id="grok", direction="buy", item_id="arrows", qty=1, quality="any"
    ))
    assert isinstance(d, Invalid)
    assert d.code == "not_merchant"


def test_set_flag_cannot_forge_haggle_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="haggle:grok", value="0:-20"))
    assert isinstance(d, Invalid) or d.status == "rejected"
    assert "haggle:grok" not in ctx.bundle.world.flags


# У0 П2: ночлег (флаг lodging:<hero>), платный отдых

def test_buy_lodging_sets_flag_to_today(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.bundle.world.clock.advance(DAY_S * 2 + 10)
    buy(ctx, "room_modest")
    assert ctx.bundle.world.flags["lodging:hero"] == 2


def test_buy_lodging_spends_money(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, "room_modest")
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 950


def test_buy_lodging_log_is_one_line_with_total(registry, cfg):
    d = buy(service_ctx(registry, cfg), "room_modest")
    assert len(d.log) == 1
    assert d.log[0].startswith("Ночлег оплачен")
    assert "комната (скромная)" in d.log[0]
    assert "Грок" in d.log[0]
    assert "5 см" in d.log[0]


def test_buy_lodging_signal_points_to_rest_long(registry, cfg):
    d = buy(service_ctx(registry, cfg), "room_modest")
    assert d.signal_to_master == "Ночлег оплачен: теперь rest long в этом же ходу."


def test_buy_lodging_qty_is_forced_to_one(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, "room_modest", qty=3)
    assert d.result["qty"] == 1
    assert d.result["total_cp"] == 50
    assert ctx.hero.money_cp == 950


def test_buy_lodging_twice_same_day_is_rejected(registry, cfg):
    ctx = service_ctx(registry, cfg)
    buy(ctx, "room_modest")
    d = buy(ctx, "room_modest")
    assert d.status == "rejected"
    assert d.reason == "ночлег уже оплачен"
    assert "rest long" in d.signal_to_master


def test_second_lodging_signal_text_tells_not_to_pay_again(registry, cfg):
    ctx = service_ctx(registry, cfg)
    buy(ctx, "room_modest")
    d = buy(ctx, "room_modest")
    assert d.signal_to_master == (
        "Ночлег на сегодня уже оплачен: повторно не плати, вызови rest long."
    )


def test_second_lodging_does_not_charge_or_spend_scene_trade(registry, cfg):
    ctx = service_ctx(registry, cfg)
    buy(ctx, "room_modest")
    money, trades = ctx.hero.money_cp, ctx.scene.trades
    buy(ctx, "room_modest")
    assert ctx.hero.money_cp == money
    assert ctx.scene.trades == trades


def test_other_room_same_day_is_also_rejected(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_poor", "room_modest"])
    buy(ctx, "room_modest")
    assert buy(ctx, "room_poor").status == "rejected"
    assert ctx.hero.money_cp == 950


def test_lodging_next_day_can_be_paid_again(registry, cfg):
    ctx = service_ctx(registry, cfg)
    buy(ctx, "room_modest")
    ctx.bundle.world.clock.advance(DAY_S + 7 * 3600)
    d = buy(ctx, "room_modest")
    assert d.status == "accepted"
    assert ctx.bundle.world.flags["lodging:hero"] == 1


def test_lodging_after_midnight_before_morning_is_still_paid(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.bundle.world.clock.advance(20 * 3600)
    buy(ctx, "room_modest")
    ctx.bundle.world.clock.advance(8 * 3600)
    assert buy(ctx, "room_modest").reason == "ночлег уже оплачен"


def test_lodging_without_money_sets_no_flag(registry, cfg):
    ctx = service_ctx(registry, cfg, money=10)
    d = buy(ctx, "room_modest")
    assert d.status == "rejected"
    assert "lodging:hero" not in ctx.bundle.world.flags
    assert ctx.hero.money_cp == 10


def test_lodging_over_scene_limit_sets_no_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene
    assert buy(ctx, "room_modest").status == "rejected"
    assert "lodging:hero" not in ctx.bundle.world.flags


def test_list_lodging_does_not_set_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    listing(ctx)
    assert "lodging:hero" not in ctx.bundle.world.flags


def test_buy_meal_sets_no_lodging_flag_and_no_signal(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = buy(ctx, "meal_modest")
    assert "lodging:hero" not in ctx.bundle.world.flags
    assert d.signal_to_master is None


def test_buy_rest_short_signal_points_to_rest_short(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["bed_hour"])
    d = buy(ctx, "bed_hour")
    assert d.status == "accepted"
    assert d.signal_to_master == "Платный отдых оплачен: теперь rest short в этом же ходу."
    assert "lodging:hero" not in ctx.bundle.world.flags


def test_buy_rest_short_keeps_requested_qty(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["bed_hour"])
    assert buy(ctx, "bed_hour", qty=2).result["qty"] == 2
    assert ctx.hero.money_cp == 980


def test_set_flag_cannot_forge_lodging_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="lodging:hero", value="0"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"
    assert "lodging:hero" not in ctx.bundle.world.flags


# У1 П1: effect = "plain", бонусы услуг (boon), компания

def barber_ctx(registry, cfg, money=1000, rng=None, services=("haircut", "shave")):
    return service_ctx(registry, cfg, money=money, rng=rng, services=services)


def effects(ctx, effect_id="groomed"):
    return [e for e in ctx.hero.creature.active_effects if e.id == effect_id]


def test_plain_service_spends_money_without_signal_or_boon(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["bard_song"])
    d = buy(ctx, "bard_song")
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 990
    assert d.signal_to_master is None
    assert "boon" not in d.result
    assert d.log[0].startswith("Оплачено")
    assert ctx.hero.creature.active_effects == []


def test_plain_service_spends_scene_trade(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["fortune"])
    buy(ctx, "fortune")
    assert ctx.scene.trades == 1


def test_haircut_spends_two_copper_and_grants_groomed(registry, cfg):
    ctx = barber_ctx(registry, cfg)
    d = buy(ctx, "haircut")
    assert ctx.hero.money_cp == 998
    [effect] = effects(ctx)
    assert effect.expires.kind == "seconds"
    assert effect.expires.value == ctx.bundle.world.clock.now_s + 86400
    assert d.result["boon"] == "groomed"


def test_haircut_log_names_the_boon(registry, cfg):
    d = buy(barber_ctx(registry, cfg), "haircut")
    assert d.log[0].startswith("Оплачено")
    assert "Бонус: ухожен" in d.log
    assert "уже действует" not in d.log[-1]


def test_haircut_signal_tells_master_about_boon(registry, cfg):
    d = buy(barber_ctx(registry, cfg), "haircut")
    assert "ухожен" in d.signal_to_master


def test_shave_costs_one_copper_and_grants_groomed(registry, cfg):
    ctx = barber_ctx(registry, cfg)
    buy(ctx, "shave")
    assert ctx.hero.money_cp == 999
    assert len(effects(ctx)) == 1


def test_second_haircut_charges_but_does_not_double_the_boon(registry, cfg):
    ctx = barber_ctx(registry, cfg)
    buy(ctx, "haircut")
    d = buy(ctx, "haircut")
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 996
    assert len(effects(ctx)) == 1
    assert "уже действует" in d.log[-1]


def test_second_groomed_service_signal_has_no_new_boon_note(registry, cfg):
    ctx = barber_ctx(registry, cfg)
    buy(ctx, "haircut")
    d = buy(ctx, "shave")
    assert not d.signal_to_master or "достался" not in d.signal_to_master


def test_haircut_without_money_is_rejected_without_boon(registry, cfg):
    ctx = barber_ctx(registry, cfg, money=1)
    d = buy(ctx, "haircut")
    assert d.status == "rejected"
    assert effects(ctx) == []
    assert ctx.hero.money_cp == 1
    assert "boon" not in (d.result or {})


def test_haircut_boon_applies_to_next_persuasion_check(registry, cfg):
    ctx = barber_ctx(registry, cfg, rng=ScriptedRng(d20=[10], d4=[3]))
    buy(ctx, "haircut")
    d = apply(ctx, req("skill_check", skill="persuasion", category="medium"))
    assert "1d4 (3)" in d.log[0]
    assert "ухожен" in d.log[0]
    assert effects(ctx) == []


def test_haircut_boon_stays_after_athletics_check(registry, cfg):
    ctx = barber_ctx(registry, cfg, rng=ScriptedRng(d20=[10]))
    buy(ctx, "haircut")
    d = apply(ctx, req("skill_check", skill="athletics", category="medium"))
    assert "ухожен" not in d.log[0]
    assert len(effects(ctx)) == 1


def test_haircut_boon_is_gone_after_a_day(registry, cfg):
    ctx = barber_ctx(registry, cfg, rng=ScriptedRng(d20=[10]))
    buy(ctx, "haircut")
    ctx.bundle.world.clock.advance(86400 + 1)
    d = apply(ctx, req("skill_check", skill="persuasion", category="medium"))
    assert "ухожен" not in d.log[0]


def test_bath_marks_hero_washed_now(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["bath"])
    ctx.bundle.world.clock.advance(5000)
    d = buy(ctx, "bath")
    assert ctx.bundle.world.flags[f"washed:{ctx.hero.id}"] == 5000
    assert ctx.hero.money_cp == 990
    assert d.result["boon"] == "washed"
    assert "Бонус: чист" in d.log


def test_bath_adds_no_active_effect(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["bath"])
    buy(ctx, "bath")
    assert ctx.hero.creature.active_effects == []


def test_set_flag_cannot_forge_washed_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="washed:hero", value="0"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"


def companion_ctx(registry, cfg, kind="companion_common", money=10000, rng=None):
    # по умолчанию все спасброски последствий (У1 П3) удаются: d20 = 20
    if rng is None:
        rng = ScriptedRng(d20=[20] * 8)
    ctx = service_ctx(registry, cfg, money=money, rng=rng, services=[kind])
    ctx.hero.heroic_inspiration = False
    return ctx


def test_companion_gives_inspiration_and_rest_short_signal(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    d = buy(ctx, "companion_common")
    assert d.status == "accepted"
    assert ctx.hero.heroic_inspiration is True
    assert "rest short" in d.signal_to_master
    assert d.result["boon"] == "inspired"
    assert "Бонус: вдохновение" in d.log


def test_companion_signal_joins_rest_short_and_boon_note_with_one_space(registry, cfg):
    d = buy(companion_ctx(registry, cfg), "companion_common")
    assert d.signal_to_master == (
        "Платный отдых оплачен: теперь rest short в этом же ходу. "
        "Герою достался бонус: вдохновение."
    )


def test_companion_prices_follow_the_classes(registry, cfg):
    classes = (("companion_cheap", 20), ("companion_common", 100), ("companion_fine", 500))
    for kind, price in classes:
        ctx = companion_ctx(registry, cfg, kind)
        buy(ctx, kind)
        assert ctx.hero.money_cp == 10000 - price


def test_companion_when_already_inspired_charges_and_says_so(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    ctx.hero.heroic_inspiration = True
    d = buy(ctx, "companion_common")
    assert ctx.hero.money_cp == 10000 - 100
    assert ctx.hero.heroic_inspiration is True
    assert any("уже воодушевлён" in line for line in d.log)
    assert "rest short" in d.signal_to_master


def test_companion_clamped_by_money_still_grants_boon(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_cheap", money=30)
    d = buy(ctx, "companion_cheap", qty=2)
    assert d.status == "clamped"
    assert d.result["qty"] == 1
    assert ctx.hero.heroic_inspiration is True


def test_companion_without_money_gives_no_inspiration(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_common", money=99)
    d = buy(ctx, "companion_common")
    assert d.status == "rejected"
    assert ctx.hero.heroic_inspiration is False


def test_companion_over_scene_limit_gives_no_inspiration(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene
    assert buy(ctx, "companion_common").status == "rejected"
    assert ctx.hero.heroic_inspiration is False


# У1 П2: платная близость -- флаг paid_company и память deal

def deals(ctx):
    return [e for m in grok(ctx).memory for e in m.events if e.kind == "deal"]


def test_intimate_buy_sets_paid_company_flag(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    buy(ctx, "companion_common")
    assert ctx.bundle.world.flags["paid_company:hero:grok"] is True


def test_intimate_buy_writes_deal_event_with_service_name(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    buy(ctx, "companion_common")
    [event] = deals(ctx)
    assert event.text == "купил(а) услугу: компания на час (обычная)"
    assert event.turn_seq == ctx.turn_seq


def test_intimate_buy_log_mentions_memory(registry, cfg):
    d = buy(companion_ctx(registry, cfg), "companion_common")
    assert any("запомнит это" in line and "Грок" in line for line in d.log)


def test_second_intimate_buy_in_scene_writes_one_deal(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    buy(ctx, "companion_common")
    d = buy(ctx, "companion_common")
    assert len(deals(ctx)) == 1
    assert not any("запомнит это" in line for line in d.log)
    assert ctx.bundle.world.flags["paid_company:hero:grok"] is True


def test_purchase_then_romance_at_low_attitude_leaves_one_deal(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    grok(ctx).attitude = 40
    buy(ctx, "companion_common")
    apply(ctx, req("npc_update", npc_id="grok", memory_kind="romance", memory_text="остался"))
    assert [e.kind for m in grok(ctx).memory for e in m.events] == ["deal"]


def test_intimate_buy_sets_exactly_one_paid_company_flag_keyed_by_hero(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    buy(ctx, "companion_common")
    flags = {name for name in ctx.bundle.world.flags if name.startswith("paid_company")}
    assert flags == {"paid_company:hero:grok"}


def test_intimate_buy_in_new_scene_writes_new_deal(registry, cfg):
    from ai_dm.state.scene import SceneState

    ctx = companion_ctx(registry, cfg)
    buy(ctx, "companion_common")
    ctx.bundle.session.current_scene = SceneState(id="scene_2", started_at_s=500)
    buy(ctx, "companion_common")
    assert len(deals(ctx)) == 2


def test_intimate_buy_without_scene_sets_flag_without_memory(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    ctx.bundle.session.current_scene = None
    assert buy(ctx, "companion_common").status == "accepted"
    assert ctx.bundle.world.flags["paid_company:hero:grok"] is True
    assert deals(ctx) == []


def test_clamped_intimate_buy_still_remembers(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_cheap", money=30)
    d = buy(ctx, "companion_cheap", qty=2)
    assert d.status == "clamped"
    assert len(deals(ctx)) == 1
    assert ctx.bundle.world.flags["paid_company:hero:grok"] is True


def test_rejected_intimate_buy_sets_no_flag_and_no_memory(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_common", money=99)
    assert buy(ctx, "companion_common").status == "rejected"
    assert "paid_company:hero:grok" not in ctx.bundle.world.flags
    assert deals(ctx) == []


def test_intimate_buy_over_scene_limit_sets_no_flag(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene
    buy(ctx, "companion_common")
    assert "paid_company:hero:grok" not in ctx.bundle.world.flags


def test_non_intimate_services_set_no_paid_company_flag(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["meal_modest", "haircut", "bath"])
    for service_id in ("meal_modest", "haircut", "bath"):
        buy(ctx, service_id)
    assert not [name for name in ctx.bundle.world.flags if name.startswith("paid_company")]
    assert deals(ctx) == []


def test_list_of_intimate_service_sets_no_flag(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    listing(ctx)
    assert "paid_company:hero:grok" not in ctx.bundle.world.flags


def test_intimate_buy_deal_does_not_block_romance_at_high_attitude(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    grok(ctx).attitude = 90
    ctx.bundle.world.flags["free_service:grok:companion_common"] = 0  # даровая сегодня взята
    buy(ctx, "companion_common")
    d = apply(ctx, req("npc_update", npc_id="grok", memory_kind="romance", memory_text="остался"))
    assert d.status == "accepted"
    assert [e.kind for m in grok(ctx).memory for e in m.events] == ["deal", "romance"]


def test_set_flag_cannot_forge_paid_company_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="paid_company:hero:grok", value="true"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"
    assert "paid_company:hero:grok" not in ctx.bundle.world.flags


# У1 П3: последствия платной близости (ревность -> кража -> болезнь), вонь и лечение болезни

def face(ctx, ability, dc, ok):
    # грань d20, при которой спасбросок удаётся (total == СЛ) или проваливается (total == СЛ - 1)
    bonus = saving_throw_bonus(ctx.hero, ctx.registry, ability)
    return dc - bonus if ok else dc - bonus - 1


def risky_ctx(registry, cfg, theft_ok, disease_ok, kind="companion_cheap", d4=(2,), money=10000):
    # companion_cheap: кража СЛ 12 (Мдр), болезнь СЛ 10 (Тел); порядок бросков: кража, болезнь
    probe = companion_ctx(registry, cfg, kind, money)
    risks = cfg.services.kinds[kind].risks
    faces = [
        face(probe, "wis", risks.theft_dc, theft_ok),
        face(probe, "con", risks.disease_dc, disease_ok),
    ]
    rng = ScriptedRng(d20=faces, d4=list(d4))
    return companion_ctx(registry, cfg, kind, money, rng=rng)


def sick(ctx):
    return [c for c in ctx.hero.creature.conditions if c.id == "diseased"]


def add_lover(ctx, attitude=50):
    ctx.bundle.world.npcs["lira"] = NPC(
        id="lira", name="Лира", means=["спутница"], location_id="vale", follows=ctx.hero.id,
        attitude=attitude, goals=[NpcGoal(kind="love", target=ctx.hero.id, since_s=0)],
    )
    return ctx.bundle.world.npcs["lira"]


def test_all_saves_passed_gives_no_consequences_key(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, True)
    d = buy(ctx, "companion_cheap")
    assert "consequences" not in d.result
    assert sick(ctx) == []
    assert ctx.hero.money_cp == 10000 - 20


def test_both_saves_are_rolled_and_logged_for_the_player(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, True)
    d = buy(ctx, "companion_cheap")
    assert ctx.rng.calls == ["d20", "d20"]
    saves = [line for line in d.log if line.startswith("Спасбросок")]
    assert len(saves) == 2
    assert "Мдр" in saves[0]
    assert "Тел" in saves[1]


def test_disease_fail_sets_diseased_and_reports(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, False)
    d = buy(ctx, "companion_cheap")
    [condition] = sick(ctx)
    assert condition.source == "service:grok"
    assert d.result["consequences"] == ["diseased"]
    assert f"{ctx.hero.name}: болезнь" in d.log
    assert "болезнь" in d.signal_to_master
    assert any(e.type == "diseased" for e in ctx.events)


def test_theft_fail_takes_money_and_reports(registry, cfg):
    # кошелёк после оплаты 1000 мм, 20 % = 200 мм
    ctx = risky_ctx(registry, cfg, False, True, d4=(2,), money=1020)
    d = buy(ctx, "companion_cheap")
    assert d.result["consequences"] == ["robbed"]
    assert ctx.hero.money_cp == 800
    assert "Кошелёк полегчал на 2 зм" in d.log
    assert "Кошелёк" in d.signal_to_master
    assert sick(ctx) == []


def test_theft_percent_is_taken_from_the_wallet_after_the_price(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, True, d4=(1,), money=1220)
    buy(ctx, "companion_cheap")
    assert ctx.hero.money_cp == 1200 - 120


def test_consequence_order_is_jealousy_theft_disease(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False)
    add_lover(ctx)
    d = buy(ctx, "companion_cheap")
    assert d.result["consequences"] == ["jealousy", "robbed", "diseased"]


def test_consequence_signals_are_joined_with_single_spaces(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False)
    d = buy(ctx, "companion_cheap")
    assert d.signal_to_master.startswith(
        "Платный отдых оплачен: теперь rest short в этом же ходу. "
        "Герою достался бонус: вдохновение. Кошелёк героя полегчал"
    )
    assert "  " not in d.signal_to_master
    assert "подхватил болезнь" in d.signal_to_master


def test_jealousy_through_service_lowers_lover_attitude_and_remembers(registry, cfg):
    ctx = companion_ctx(registry, cfg)
    lira = add_lover(ctx)
    d = buy(ctx, "companion_common")
    assert d.result["consequences"] == ["jealousy"]
    assert lira.attitude == 40
    assert [e.kind for m in lira.memory for e in m.events] == ["betrayal"]
    assert any("Лира" in line and "измена раскрыта" in line for line in d.log)


def test_jealousy_comes_before_the_saves_in_the_log(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, True)
    add_lover(ctx)
    d = buy(ctx, "companion_cheap")
    jealous = next(i for i, line in enumerate(d.log) if "измена раскрыта" in line)
    first_save = next(i for i, line in enumerate(d.log) if line.startswith("Спасбросок"))
    assert jealous < first_save


def test_consequence_rolls_lists_refs_of_both_saves_in_order(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, True)
    d = buy(ctx, "companion_cheap")
    refs = d.result["consequence_rolls"]
    assert len(refs) == 2
    assert refs[0] != refs[1]
    assert [ctx.rolls[r].outcome for r in refs] == ["success", "success"]


def test_consequence_rolls_are_engine_rolls(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False)
    d = buy(ctx, "companion_cheap")
    assert set(d.result["consequence_rolls"]) == ctx.engine_rolls
    assert [ctx.rolls[r].outcome for r in d.result["consequence_rolls"]] == ["fail", "fail"]


def test_consequence_rolls_absent_without_risks(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_fine", rng=ScriptedRng())
    d = buy(ctx, "companion_fine")
    assert "consequence_rolls" not in d.result
    assert ctx.engine_rolls == set()


def test_jealousy_alone_adds_no_consequence_rolls(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_fine", rng=ScriptedRng())
    add_lover(ctx)
    d = buy(ctx, "companion_fine")
    assert "consequence_rolls" not in d.result


def test_failed_service_save_ref_does_not_curse(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, False)
    d = buy(ctx, "companion_cheap")
    ref = d.result["consequence_rolls"][1]
    c = apply(ctx, req("curse", failed_roll_ref=ref, cause="злой обряд"))
    assert c.status == "rejected"
    assert c.report_tag == "curse_needs_fail"
    assert ref not in ctx.used_rolls
    assert [x.id for x in ctx.hero.creature.conditions] == ["diseased"]


def test_failed_service_save_ref_cannot_make_damage_deadly(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, False)
    d = buy(ctx, "companion_cheap")
    ref = d.result["consequence_rolls"][1]
    ctx.rng = ScriptedRng(d10=[5, 5])
    hit = apply(ctx, req("damage", severity="deadly", damage_type="fire", failed_roll_ref=ref))
    assert hit.status == "clamped"
    assert ref not in ctx.used_rolls


def test_qty_two_checks_once_per_purchase(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False, d4=(1,))
    d = buy(ctx, "companion_cheap", qty=2)
    assert d.result["qty"] == 2
    assert ctx.rng.calls == ["d20", "d4", "d20"]
    assert len(sick(ctx)) == 1
    assert d.result["consequences"] == ["robbed", "diseased"]


def test_fine_companion_has_no_risks_and_rolls_nothing(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_fine", rng=ScriptedRng())
    d = buy(ctx, "companion_fine")
    assert d.status == "accepted"
    assert ctx.rng.calls == []
    assert "consequences" not in d.result


def test_fine_companion_still_triggers_jealousy(registry, cfg):
    ctx = companion_ctx(registry, cfg, "companion_fine", rng=ScriptedRng())
    lira = add_lover(ctx)
    d = buy(ctx, "companion_fine")
    assert d.result["consequences"] == ["jealousy"]
    assert lira.attitude == 40


def test_non_intimate_services_roll_no_saves(registry, cfg):
    ctx = service_ctx(
        registry, cfg, rng=ScriptedRng(), services=["bath", "haircut", "meal_modest"]
    )
    add_lover(ctx)
    for service_id in ("bath", "haircut", "meal_modest"):
        d = buy(ctx, service_id)
        assert "consequences" not in d.result
    assert ctx.rng.calls == []
    assert ctx.bundle.world.npcs["lira"].attitude == 50


def test_rejected_intimate_buy_has_no_consequences(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False, money=19)
    add_lover(ctx)
    d = buy(ctx, "companion_cheap")
    assert d.status == "rejected"
    assert ctx.rng.calls == []
    assert ctx.bundle.world.npcs["lira"].attitude == 50
    assert sick(ctx) == []


def test_clamped_intimate_buy_still_has_consequences(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, False, money=30)
    d = buy(ctx, "companion_cheap", qty=2)
    assert d.status == "clamped"
    assert d.result["consequences"] == ["diseased"]


def test_listing_intimate_service_rolls_nothing(registry, cfg):
    ctx = companion_ctx(registry, cfg, rng=ScriptedRng())
    add_lover(ctx)
    listing(ctx)
    assert ctx.rng.calls == []
    assert ctx.bundle.world.npcs["lira"].attitude == 50


def test_theft_does_not_touch_the_boon(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, True)
    d = buy(ctx, "companion_cheap")
    assert ctx.hero.heroic_inspiration is True
    assert d.result["boon"] == "inspired"


def test_failed_disease_save_does_not_spend_the_boon(registry, cfg):
    ctx = risky_ctx(registry, cfg, True, False)
    d = buy(ctx, "companion_cheap")
    assert [c.id for c in ctx.hero.creature.conditions] == ["diseased"]
    assert ctx.hero.heroic_inspiration is True
    assert d.result["boon"] == "inspired"


# лечение болезни храмом (решение 34)

def temple_ctx(registry, cfg, *conditions, money=3000):
    ctx = service_ctx(registry, cfg, money=money, services=["uncurse_temple"])
    ctx.hero.creature.conditions.extend(AppliedCondition(id=c) for c in conditions)
    return ctx


def test_temple_cures_diseased(registry, cfg):
    ctx = temple_ctx(registry, cfg, "diseased")
    d = buy(ctx, "uncurse_temple")
    assert d.status == "accepted"
    assert ctx.hero.creature.conditions == []
    assert d.result["cured"] == ["diseased"]
    assert ctx.hero.money_cp == 500


def test_temple_cure_of_disease_logs_disease_lifted(registry, cfg):
    d = buy(temple_ctx(registry, cfg, "diseased"), "uncurse_temple")
    assert d.log[0].startswith("Болезнь снята")
    assert "Грок" in d.log[0]
    assert "25 зм" in d.log[0]


def test_temple_cure_of_curse_still_logs_curse_lifted(registry, cfg):
    d = buy(temple_ctx(registry, cfg, "cursed"), "uncurse_temple")
    assert d.log[0].startswith("Проклятие снято")


def test_temple_cures_curse_and_disease_for_one_price(registry, cfg):
    ctx = temple_ctx(registry, cfg, "cursed", "diseased")
    d = buy(ctx, "uncurse_temple")
    assert d.result["cured"] == ["cursed", "diseased"]
    assert ctx.hero.creature.conditions == []
    assert ctx.hero.money_cp == 500
    assert d.log[0].startswith("Проклятие и болезнь сняты")


def test_temple_cure_event_names_diseased(registry, cfg):
    ctx = temple_ctx(registry, cfg, "diseased")
    buy(ctx, "uncurse_temple")
    [event] = [e for e in ctx.events if e.type == "cured"]
    assert event.data == {"id": ctx.hero.id, "conditions": "diseased"}


def test_temple_does_not_cure_smelly(registry, cfg):
    ctx = temple_ctx(registry, cfg, "smelly")
    d = buy(ctx, "uncurse_temple")
    assert d.report_tag == "nothing_to_cure"
    assert [c.id for c in ctx.hero.creature.conditions] == ["smelly"]
    assert ctx.hero.money_cp == 3000


# вонь: баня и удобные комнаты (решение 23, Р9б)

def smelly_ctx(registry, cfg, service):
    ctx = service_ctx(registry, cfg, services=[service])
    ctx.hero.creature.conditions.append(AppliedCondition(id="smelly", source="hygiene"))
    return ctx


def test_bath_removes_smelly(registry, cfg):
    ctx = smelly_ctx(registry, cfg, "bath")
    d = buy(ctx, "bath")
    assert ctx.hero.creature.conditions == []
    assert "Бонус: чист — вонь смыта" in d.log


def test_comfortable_room_removes_smelly_and_marks_washed(registry, cfg):
    ctx = smelly_ctx(registry, cfg, "room_comfortable")
    ctx.bundle.world.clock.advance(5000)
    d = buy(ctx, "room_comfortable")
    assert d.status == "accepted"
    assert ctx.hero.creature.conditions == []
    assert ctx.bundle.world.flags[f"washed:{ctx.hero.id}"] == 5000
    assert d.result["boon"] == "washed"


def test_wealthy_room_removes_smelly(registry, cfg):
    ctx = smelly_ctx(registry, cfg, "room_wealthy")
    buy(ctx, "room_wealthy")
    assert ctx.hero.creature.conditions == []


@pytest.mark.parametrize("room", ["room_poor", "room_modest"])
def test_cheap_rooms_keep_smelly(registry, cfg, room):
    ctx = smelly_ctx(registry, cfg, room)
    buy(ctx, room)
    assert [c.id for c in ctx.hero.creature.conditions] == ["smelly"]
    assert f"washed:{ctx.hero.id}" not in ctx.bundle.world.flags


def test_comfortable_room_keeps_lodging_flag_and_signal(registry, cfg):
    ctx = smelly_ctx(registry, cfg, "room_comfortable")
    d = buy(ctx, "room_comfortable")
    assert ctx.bundle.world.flags["lodging:hero"] == 0
    assert d.signal_to_master.startswith("Ночлег оплачен: теперь rest long в этом же ходу.")


def test_rejected_comfortable_room_keeps_smelly(registry, cfg):
    ctx = smelly_ctx(registry, cfg, "room_comfortable")
    ctx.hero.money_cp = 10
    d = buy(ctx, "room_comfortable")
    assert d.status == "rejected"
    assert [c.id for c in ctx.hero.creature.conditions] == ["smelly"]


def test_second_comfortable_room_same_day_is_rejected_and_keeps_smelly(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_comfortable"])
    buy(ctx, "room_comfortable")
    ctx.hero.creature.conditions.append(AppliedCondition(id="smelly"))
    d = buy(ctx, "room_comfortable")
    assert d.status == "rejected"
    assert [c.id for c in ctx.hero.creature.conditions] == ["smelly"]


# npc_update services

def with_hours(fields):
    # М0 П4 (решение 61): запрос с services или trade_kind несёт часы работы
    if fields.get("services") or fields.get("trade_kind", "none") != "none":
        fields = {"open_hour": 0, "close_hour": 24, **fields}
    return fields


def update(ctx, npc_id="grok", **fields):
    return apply(ctx, req("npc_update", npc_id=npc_id, **with_hours(fields)))


def create(ctx, npc_id="cook_1", **fields):
    data = {"name": "Повар Ганс", "means": ["кухня"], "named": True}
    data.update(with_hours(fields))
    return apply(ctx, req("npc_create", id=npc_id, **data))


def test_update_adds_services_to_npc(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    d = update(ctx, services=["room_modest"])
    assert d.status == "accepted"
    assert grok(ctx).services == ["room_modest"]
    assert d.result["services"] == ["room_modest"]


def test_update_accepts_the_default_ferry_service(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    d = update(ctx, services=["ferry"])
    assert d.status == "accepted"
    assert grok(ctx).services == ["ferry"]


def test_update_merges_without_duplicates_keeping_order(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_modest"])
    update(ctx, services=["ale", "room_modest", "ale"])
    assert grok(ctx).services == ["room_modest", "ale"]


def test_update_repeat_of_same_id_does_not_duplicate(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_modest"])
    update(ctx, services=["room_modest"])
    assert grok(ctx).services == ["room_modest"]


def test_update_never_removes_services(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_modest", "ale"])
    update(ctx, services=["meal_modest"])
    assert grok(ctx).services == ["room_modest", "ale", "meal_modest"]


def test_update_logs_services(registry, cfg):
    d = update(service_ctx(registry, cfg, services=[]), services=["room_modest", "ale"])
    assert any("оказывает" in line and "room_modest, ale" in line for line in d.log)
    assert any("Грок" in line for line in d.log)


def test_update_unknown_service_is_invalid_and_changes_nothing(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    before = dump(ctx)
    d = update(ctx, services=["room_modest", "castle"])
    assert isinstance(d, Invalid)
    assert d.code == "unknown_service"
    assert "castle" in d.message
    assert "room_modest" in d.message
    assert dump(ctx) == before


def test_update_with_only_services_is_not_empty(registry, cfg):
    d = update(service_ctx(registry, cfg, services=[]), services=["ale"])
    assert not (isinstance(d, Invalid) and d.code == "empty_update")


def test_update_with_empty_services_alone_is_empty_update(registry, cfg):
    d = update(service_ctx(registry, cfg), services=[])
    assert isinstance(d, Invalid)
    assert d.code == "empty_update"


def test_update_allowed_for_key_npc(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = update(ctx, npc_id="grakh", services=["ale"])
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["grakh"].services == ["ale"]


def test_update_services_have_no_scene_limit(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    ctx.scene.merchants_created = 5
    assert update(ctx, services=["ale"]).status == "accepted"


def test_update_services_together_with_trade_kind(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    d = update(ctx, services=["ale"], trade_kind="general")
    assert d.status == "accepted"
    assert grok(ctx).trade.kind == "general"
    assert grok(ctx).services == ["ale"]


def test_updated_npc_becomes_a_provider(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    update(ctx, services=["ale"])
    assert prices(listing(ctx)) == {"ale": 4}


def test_create_with_services(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = create(ctx, services=["meal_modest", "ale"])
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["cook_1"].services == ["meal_modest", "ale"]
    assert any("оказывает" in line for line in d.log)


def test_create_dedups_services(registry, cfg):
    ctx = make_ctx(registry, cfg)
    create(ctx, services=["ale", "ale"])
    assert ctx.bundle.world.npcs["cook_1"].services == ["ale"]


def test_create_without_services_has_none(registry, cfg):
    ctx = make_ctx(registry, cfg)
    create(ctx)
    assert ctx.bundle.world.npcs["cook_1"].services == []


def test_create_with_unknown_service_is_invalid_and_changes_nothing(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    d = create(ctx, services=["castle"])
    assert isinstance(d, Invalid)
    assert d.code == "unknown_service"
    assert dump(ctx) == before


def test_create_key_npc_with_services_is_allowed(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = create(ctx, key=True, services=["room_modest"])
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["cook_1"].services == ["room_modest"]


def test_create_with_services_and_trade_kind(registry, cfg):
    ctx = make_ctx(registry, cfg)
    create(ctx, services=["ale"], trade_kind="general")
    npc = ctx.bundle.world.npcs["cook_1"]
    assert npc.trade.kind == "general"
    assert npc.services == ["ale"]


# М0 П2: перевозка услугой за плату (решения 41, 48). Ожидаемый API (предположение доебы, вопрос
# к папе): ServiceKind(effect="passage", transport="water"); место назначения —
# поле Service.destination (id локации); часы сдвигаются на время ребра по роду пути.

def passage_ctx(registry, cfg, money=1000):
    from ai_dm.config.settings import ServiceKind
    from ai_dm.state.world import Connection, Location

    ferry = cfg.model_copy(deep=True)
    ferry.services.kinds["ferry"] = ServiceKind(
        name="перевозка", price_cp=50, unit="once", effect="passage", transport="water"
    )
    ctx = service_ctx(registry, ferry, money=money, services=["ferry"])
    world = ctx.bundle.world
    world.locations["island"] = Location(id="island", name="Остров")
    world.locations["vale"].connections.append(
        Connection(to="island", distance_m=4800, kind="water", needs_transport=True)
    )
    return ctx


def ferry(ctx):
    return apply(ctx, req(
        "service", npc_id="grok", direction="buy", service_id="ferry", qty=1, destination="island"
    ))


def test_passage_moves_hero_across_and_charges(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    price = prices(listing(ctx))["ferry"]
    d = ferry(ctx)
    assert d.status == "accepted"
    assert ctx.hero.location_id == "island"
    assert ctx.hero.money_cp == 1000 - price
    assert price > 0


def test_passage_into_hostile_location_places_hidden(registry, cfg):
    # шаг 262, П2: тот же вход, что и у travel
    ctx = passage_ctx(registry, cfg)
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    d = ferry(ctx)
    assert [t.trap_id for t in island.hidden.traps] == ["falling_net"]
    assert "Падающая сеть" in d.signal_to_master


def test_passage_signal_keeps_base_and_appends_found_traps_after_period(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    d = ferry(ctx)
    base, found = d.signal_to_master.split(". Герой сразу", 1)
    assert "ждёт здесь" in base
    assert found == " заметил ловушки: Падающая сеть. Опиши, как он их заметил."


def test_passage_with_debug_puts_trap_lines_in_the_feed(registry, cfg):
    # шаг 262, П5: вход перевозкой -- те же строки «[отладка]», что и у travel
    ctx = passage_ctx(registry, cfg)
    ctx.bundle.world.settings["debug"] = True
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    d = ferry(ctx)
    assert d.log[-1].startswith("[отладка] Ловушка t1: Падающая сеть — ")


def ferry_into_hostile_island(registry, cfg):
    # шаг 266, П2 (отчёт мамы): вход в зону перевозкой посреди хода, пула у зоны ещё нет
    from ai_dm.core.rng import Rng

    ctx = passage_ctx(registry, cfg)
    ctx.rng = Rng(7)
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    ferry(ctx)
    return ctx, island


def test_reckless_action_after_a_ferry_into_a_zone_grows_the_new_pool(registry, cfg):
    ctx, island = ferry_into_hostile_island(registry, cfg)
    d = apply(ctx, req("reckless_action", cause="закричал"))
    assert d.status == "accepted"
    assert island.tension.dice == 1


def test_desperate_check_after_a_ferry_into_a_zone_grows_the_new_pool(registry, cfg):
    ctx, island = ferry_into_hostile_island(registry, cfg)
    d = apply(ctx, req("skill_check", skill="athletics", category="easy", position="desperate"))
    assert d.status == "accepted"
    assert island.tension.dice == 1


def test_passage_without_debug_has_no_debug_lines(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    d = ferry(ctx)
    assert [line for line in d.log if "[отладка]" in line] == []


def test_passage_records_departure_place_as_entered_from(registry, cfg):
    # шаг 262, П3 (ответ папы 5): passage_service пишет Hidden.entered_from -- место отплытия
    ctx = passage_ctx(registry, cfg)
    island = ctx.bundle.world.locations["island"]
    island.hostile = True
    island.traps = ["falling_net"]
    ferry(ctx)
    assert island.hidden.entered_from == "vale"


def test_passage_into_peaceful_location_leaves_hidden_empty(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    assert ctx.bundle.world.locations["island"].hidden is None


def test_passage_shifts_clock_by_edge_time(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    # 4800 м водой: 50 % от часа
    assert ctx.bundle.world.clock.now_s == 1800


def test_passage_takes_companion_with_follows(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ctx.bundle.world.npcs["bran"] = NPC(
        id="bran", name="Бран", named=True, means=["m"], location_id="vale", follows=ctx.hero.id
    )
    ctx.bundle.world.npcs["tom"] = NPC(
        id="tom", name="Том", named=True, means=["m"], location_id="vale"
    )
    price = prices(listing(ctx))["ferry"]
    ferry(ctx)
    assert ctx.bundle.world.npcs["bran"].location_id == "island"
    assert ctx.bundle.world.npcs["tom"].location_id == "vale"
    assert ctx.hero.money_cp == 1000 - price


def test_passage_without_money_is_rejected_and_hero_stays(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    before = dump(ctx)
    d = ferry(ctx)
    assert d.status == "rejected"
    assert ctx.hero.location_id == "vale"
    assert dump(ctx) == before


# шаг 262, П3, Р33 (п. 54): перевозка опутанного ловушкой героя -- отказ, как у travel

def netted_passage_ctx(registry, cfg, condition):
    ctx = passage_ctx(registry, cfg)
    ctx.hero.creature.conditions.append(condition)
    return ctx


def test_passage_refuses_a_hero_netted_by_a_trap(registry, cfg):
    ctx = netted_passage_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    d = ferry(ctx)
    assert isinstance(d, Decision)
    assert d.status == "rejected"
    assert d.reason == "герой опутан: сначала освободись"
    assert "Падающая сеть" in d.signal_to_master
    assert "trap_escape" in d.signal_to_master


def test_refused_passage_of_a_netted_hero_changes_nothing(registry, cfg):
    ctx = netted_passage_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    before = dump(ctx)
    ferry(ctx)
    assert ctx.hero.location_id == "vale"
    assert dump(ctx) == before


def test_netted_hero_with_a_wrong_destination_gets_no_passage_not_the_net_refusal(registry, cfg):
    # порядок как в travel: Invalid о цели раньше отказа опутанному
    ctx = netted_passage_ctx(
        registry, cfg, AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    before = dump(ctx)
    d = ferry_to(ctx, "atlantis")
    assert isinstance(d, Invalid)
    assert d.code == "no_passage"
    assert dump(ctx) == before


def test_netted_hero_without_money_gets_the_net_refusal_not_the_money_one(registry, cfg):
    # причина по состоянию героя раньше цены: проверка опутанности стоит до short_of_money
    ctx = passage_ctx(registry, cfg, money=0)
    ctx.hero.creature.conditions.append(
        AppliedCondition(id="restrained", source="trap:falling_net", dc=10)
    )
    before = dump(ctx)
    d = ferry(ctx)
    assert d.status == "rejected"
    assert d.reason == "герой опутан: сначала освободись"
    assert dump(ctx) == before


def test_passage_carries_a_poisoned_hero(registry, cfg):
    ctx = netted_passage_ctx(
        registry, cfg, AppliedCondition(id="poisoned", source="trap:poisoned_needle")
    )
    assert ferry(ctx).status == "accepted"
    assert ctx.hero.location_id == "island"


def test_passage_carries_a_hero_with_a_foreign_restraint(registry, cfg):
    ctx = netted_passage_ctx(registry, cfg, AppliedCondition(id="restrained", source="hero"))
    assert ferry(ctx).status == "accepted"


def ferry_to(ctx, destination, qty=1):
    return apply(ctx, req(
        "service", npc_id="grok", direction="buy", service_id="ferry", qty=qty,
        destination=destination,
    ))


@pytest.mark.parametrize("destination", ["", "atlantis", "cellar", "forest"])
def test_passage_bad_destination_is_invalid_and_nothing_changes(registry, cfg, destination):
    # пусто; неизвестный id; существующая, но не сосед; сосед по суше (род ребра не водный)
    from ai_dm.state.world import Location

    ctx = passage_ctx(registry, cfg)
    ctx.bundle.world.locations["cellar"] = Location(id="cellar", name="Погреб")
    before = dump(ctx)
    d = ferry_to(ctx, destination)
    assert isinstance(d, Invalid)
    assert d.code == "no_passage"
    assert dump(ctx) == before


def test_passage_bad_destination_lists_ids_the_npc_takes_to(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    d = ferry_to(ctx, "forest")
    assert "island" in d.message
    assert "forest" not in d.message


def test_passage_qty_three_charges_one_price(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    price = prices(listing(ctx))["ferry"]
    d = ferry_to(ctx, "island", qty=3)
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 1000 - price


def test_passage_feed_line(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert "Перевозка: Грок, 5 см — «Остров»" in ferry(ctx).log


def test_passage_with_exact_money_is_accepted(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=50)
    d = ferry(ctx)
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 0
    assert ctx.hero.location_id == "island"


def test_passage_records_location_visited_event(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    assert [(e.type, e.data) for e in ctx.events] == [("location_visited", {"id": "island"})]


def test_passage_result_names_destination_and_one_unit_whatever_the_qty(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    d = ferry_to(ctx, "island", qty=3)
    assert d.result["location_id"] == "island"
    assert d.result["qty"] == 1
    assert d.result["total_cp"] == d.result["price_cp"] == 50


def test_passage_lists_all_companions_comma_separated(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    for npc_id, name in (("bran", "Бран"), ("tom", "Том")):
        ctx.bundle.world.npcs[npc_id] = NPC(
            id=npc_id, name=name, named=True, means=["m"], location_id="vale", follows=ctx.hero.id
        )
    assert "С тобой: Бран, Том" in ferry(ctx).log


# М0 П2, правки по ревью: перевозка после сдвига часов делает то же, что travel

def test_passage_ends_expired_concentration(registry, cfg):
    from ai_dm.state.creature import Concentration

    ctx = passage_ctx(registry, cfg)
    ctx.hero.creature.concentration = Concentration(spell_id="bless", circle=1, until_s=1000)
    d = ferry(ctx)
    assert d.result["concentration_ended"] == "bless"
    assert ctx.hero.creature.concentration is None
    assert "Концентрация: Благословение кончилась" in d.log


def test_passage_keeps_concentration_that_outlasts_the_crossing(registry, cfg):
    from ai_dm.state.creature import Concentration

    ctx = passage_ctx(registry, cfg)
    ctx.hero.creature.concentration = Concentration(spell_id="bless", circle=1, until_s=1801)
    d = ferry(ctx)
    assert "concentration_ended" not in d.result
    assert ctx.hero.creature.concentration is not None


def test_passage_reverts_expired_max_hp_effect(registry, cfg):
    from ai_dm.state.creature import ActiveEffect, Expiry

    ctx = passage_ctx(registry, cfg)
    creature = ctx.hero.creature
    creature.hp_max += 5
    creature.hp_current += 5
    top = creature.hp_max
    creature.active_effects.append(ActiveEffect(
        id="aid", source="x", kind="max_hp", params={"amount": 5},
        expires=Expiry(kind="seconds", value=1800),
    ))
    d = ferry(ctx)
    assert creature.hp_max == top - 5
    assert any(line.startswith("Помощь кончилась") for line in d.log)


def test_passage_purges_expired_effect(registry, cfg):
    from ai_dm.state.creature import ActiveEffect, Expiry

    ctx = passage_ctx(registry, cfg)
    creature = ctx.hero.creature
    creature.active_effects = [
        ActiveEffect(id="gone", source="x", kind="buff",
                     expires=Expiry(kind="seconds", value=1800)),
        ActiveEffect(id="kept", source="x", kind="buff",
                     expires=Expiry(kind="seconds", value=1801)),
    ]
    ferry(ctx)
    assert [e.id for e in creature.active_effects] == ["kept"]


def test_passage_log_names_companions(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    for npc_id, name in (("bran", "Бран"), ("jorgen", "Йорген")):
        ctx.bundle.world.npcs[npc_id] = NPC(
            id=npc_id, name=name, named=True, means=["m"], location_id="vale",
            follows=ctx.hero.id,
        )
    ctx.bundle.world.npcs["tom"] = NPC(
        id="tom", name="Том", named=True, means=["m"], location_id="vale"
    )
    line = next(line for line in ferry(ctx).log if "С тобой:" in line)
    assert "Бран" in line
    assert "Йорген" in line
    assert "Том" not in line


def test_passage_log_has_no_companions_line_without_followers(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert not [line for line in ferry(ctx).log if "С тобой:" in line]


# М0 П2, решения 94, 95, 97, 98, 102: перевозчик плывёт с героем, сигнал мастеру

def ferry_back(ctx):
    return apply(ctx, req(
        "service", npc_id="grok", direction="buy", service_id="ferry", qty=1, destination="vale"
    ))


def add_companion(ctx, npc_id="bran", name="Бран"):
    ctx.bundle.world.npcs[npc_id] = NPC(
        id=npc_id, name=name, named=True, means=["m"], location_id="vale", follows=ctx.hero.id
    )


def test_passage_takes_the_ferryman_along(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ctx.bundle.world.npcs["tom"] = NPC(
        id="tom", name="Том", named=True, means=["m"], location_id="vale"
    )
    ferry(ctx)
    assert grok(ctx).location_id == "island"
    assert ctx.bundle.world.npcs["tom"].location_id == "vale"


def test_passage_without_money_leaves_the_ferryman(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    assert ferry(ctx).status != "accepted"
    assert grok(ctx).location_id == "vale"


def test_passage_to_non_neighbour_leaves_the_ferryman(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert ferry_to(ctx, "forest").code == "no_passage"
    assert grok(ctx).location_id == "vale"


def test_passage_log_does_not_name_the_ferryman_among_companions(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    add_companion(ctx)
    line = next(line for line in ferry(ctx).log if "С тобой:" in line)
    assert "Бран" in line
    assert "Грок" not in line


def test_passage_back_with_the_same_ferryman(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    add_companion(ctx)
    price = prices(listing(ctx))["ferry"]
    ferry(ctx)
    d = ferry_back(ctx)
    assert d.status == "accepted"
    assert ctx.hero.location_id == "vale"
    assert ctx.bundle.world.npcs["bran"].location_id == "vale"
    assert grok(ctx).location_id == "vale"
    assert ctx.hero.money_cp == 1000 - 2 * price
    assert ctx.bundle.world.clock.now_s == 3600


def test_passage_leaves_no_provider_on_the_left_shore(registry, cfg):
    from ai_dm.rules.services import passage_providers

    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    assert passage_providers(ctx.bundle.world, "vale", "water", ctx.cfg) == []


def test_passage_providers_skip_passage_of_another_transport(registry, cfg):
    from ai_dm.config.settings import ServiceKind
    from ai_dm.rules.services import passage_providers

    ctx = passage_ctx(registry, cfg)
    ctx.cfg.services.kinds["balloon"] = ServiceKind(
        name="шар", price_cp=50, unit="once", effect="passage", transport="air"
    )
    grok(ctx).services = ["balloon"]
    assert passage_providers(ctx.bundle.world, "vale", "water", ctx.cfg) == []
    assert passage_providers(ctx.bundle.world, "vale", "air", ctx.cfg) == [grok(ctx)]


def test_service_entries_keep_other_services_before_passage_lines(registry, cfg):
    from ai_dm.rules.services import service_entries

    ctx = passage_ctx(registry, cfg)
    grok(ctx).services = ["ferry", "bath"]
    labels = [label for label, _id, _kind in service_entries(grok(ctx), ctx.bundle.world, ctx.cfg)]
    assert labels == ["перевозка: Остров", "баня"]
    grok(ctx).services = ["bath", "ferry", "bath"]
    labels = [label for label, _id, _kind in service_entries(grok(ctx), ctx.bundle.world, ctx.cfg)]
    assert labels == ["баня", "перевозка: Остров", "баня"]


def test_travel_after_passage_has_no_ferryman_in_no_route(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    ctx.hero.location_id = "vale"
    d = apply(ctx, req("advance_time", travel_to="island"))
    assert d.code == "no_route"
    assert "перевозят:" not in d.message
    assert "Грок" not in d.message


def test_service_to_ferryman_left_on_the_island_is_absent(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    ctx.hero.location_id = "vale"
    before = (ctx.hero.money_cp, ctx.hero.location_id)
    d = ferry(ctx)
    assert isinstance(d, Invalid)
    assert d.code == "npc_absent"
    assert (ctx.hero.money_cp, ctx.hero.location_id) == before


def test_ferryman_with_a_shop_sails_with_his_stock(registry, cfg):
    from ai_dm.state.hero import InventoryEntry

    ctx = passage_ctx(registry, cfg)
    grok(ctx).trade = TradeProfile(
        kind="general", purse_cp=5000, restock_at_s=FAR,
        stock=[InventoryEntry(item_id="dagger", qty=2, cost_cp=200)],
    )
    assert ferry(ctx).status == "accepted"
    assert grok(ctx).location_id == "island"
    assert [(e.item_id, e.qty) for e in grok(ctx).trade.stock] == [("dagger", 2)]


def test_update_ferry_service_with_trade_kind_is_accepted(registry, cfg):
    ctx = service_ctx(registry, cfg, services=[])
    d = update(ctx, services=["ferry"], trade_kind="general")
    assert d.status == "accepted"
    assert grok(ctx).services == ["ferry"]
    assert grok(ctx).trade.kind == "general"


def test_create_ferry_service_with_trade_kind_is_accepted(registry, cfg):
    ctx = make_ctx(registry, cfg)
    d = create(ctx, services=["ferry"], trade_kind="general")
    assert d.status == "accepted"
    assert ctx.bundle.world.npcs["cook_1"].services == ["ferry"]


def test_passage_signals_the_master_about_the_ferryman(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert ferry(ctx).signal_to_master == (
        "Грок переправился с героем и ждёт здесь; обратно — ещё одна плата. "
        "Его берег — «Вейл»"
    )


def test_refused_passage_has_no_signal(registry, cfg):
    # у отказа «нет денег» свой прежний сигнал о деньгах (short_of_money); сигнала перевозчика нет
    ctx = passage_ctx(registry, cfg, money=0)
    signal = ferry(ctx).signal_to_master
    assert "на перевозка" in signal
    assert "переправился" not in signal
    assert getattr(ferry_to(ctx, "forest"), "signal_to_master", None) is None


def test_passage_log_has_only_the_feed_line_and_companions_line(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert ferry(ctx).log == ["Перевозка: Грок, 5 см — «Остров»"]
    ctx = passage_ctx(registry, cfg)
    add_companion(ctx)
    assert ferry(ctx).log == ["Перевозка: Грок, 5 см — «Остров»", "С тобой: Бран"]


# М0 П2б, решения 96, 99–102: берег перевозчика и возврат на него

HOME = "ferry_home:grok"
TEXT_WAITS = "переправился с героем и ждёт здесь; обратно — ещё одна плата."


def add_ferryman_at(ctx, npc_id="gus", name="Гус", location_id="island"):
    ctx.bundle.world.npcs[npc_id] = NPC(
        id=npc_id, name=name, named=True, means=["лодка"], services=["ferry"],
        location_id=location_id,
    )


def walk_to_vale(ctx):
    # герой без перевозчика приходит на берег пешком: из сухого соседа Вейла
    ctx.hero.location_id = "forest"
    return apply(ctx, req("advance_time", travel_to="vale"))


def test_first_passage_records_the_home_shore(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    assert ctx.bundle.world.flags[HOME] == "vale"


def test_refused_passage_records_no_home_shore(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    ferry(ctx)
    assert HOME not in ctx.bundle.world.flags
    ctx = passage_ctx(registry, cfg)
    assert ferry_to(ctx, "forest").code == "no_passage"
    assert HOME not in ctx.bundle.world.flags


def test_third_shore_keeps_the_first_home(registry, cfg):
    from ai_dm.state.world import Connection, Location

    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    world = ctx.bundle.world
    world.locations["reef"] = Location(id="reef", name="Риф")
    world.locations["island"].connections.append(
        Connection(to="reef", distance_m=4800, kind="water", needs_transport=True)
    )
    assert ferry_to(ctx, "reef").status == "accepted"
    assert grok(ctx).location_id == "reef"
    assert world.flags[HOME] == "vale"


def test_set_flag_cannot_forge_ferry_home_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name=HOME, value="island"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"
    assert HOME not in ctx.bundle.world.flags


def test_passage_home_with_the_hero_drops_the_record(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    d = ferry_back(ctx)
    assert grok(ctx).location_id == "vale"
    assert HOME not in ctx.bundle.world.flags
    assert "вернулся" not in d.signal_to_master


def test_passage_signal_names_the_home_shore(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert ferry(ctx).signal_to_master == f"Грок {TEXT_WAITS} Его берег — «Вейл»"


def test_passage_home_signal_names_the_shore_where_he_stands(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    assert ferry_back(ctx).signal_to_master == f"Грок {TEXT_WAITS} Его берег — «Вейл»"


def test_passage_signal_names_the_recorded_home_not_the_current_shore(registry, cfg):
    from ai_dm.state.world import Connection, Location

    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    world = ctx.bundle.world
    world.locations["reef"] = Location(id="reef", name="Риф")
    world.locations["island"].connections.append(
        Connection(to="reef", distance_m=4800, kind="water", needs_transport=True)
    )
    assert ferry_to(ctx, "reef").signal_to_master == f"Грок {TEXT_WAITS} Его берег — «Вейл»"


def test_other_ferryman_brings_hero_home_and_grok_returns(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    add_ferryman_at(ctx)
    d = apply(ctx, req(
        "service", npc_id="gus", direction="buy", service_id="ferry", qty=1, destination="vale"
    ))
    world = ctx.bundle.world
    assert d.status == "accepted"
    assert grok(ctx).location_id == "vale"
    assert HOME not in world.flags
    assert world.flags["ferry_home:gus"] == "island"
    assert d.signal_to_master == (
        f"Гус {TEXT_WAITS} Его берег — «Остров»; Грок вернулся на свой берег — «Вейл»"
    )


def test_other_ferryman_returning_adds_no_feed_line(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    ferry(ctx)
    add_ferryman_at(ctx)
    d = apply(ctx, req(
        "service", npc_id="gus", direction="buy", service_id="ferry", qty=1, destination="vale"
    ))
    assert d.log == ["Перевозка: Гус, 5 см — «Вейл»"]


def test_ferryman_with_a_shop_trades_on_his_shore_after_returning(registry, cfg):
    from ai_dm.state.hero import InventoryEntry

    ctx = passage_ctx(registry, cfg)
    grok(ctx).trade = TradeProfile(
        kind="smith", purse_cp=5000, restock_at_s=FAR,
        stock=[InventoryEntry(item_id="dagger", qty=2, cost_cp=200)],
    )
    ferry(ctx)
    walk_to_vale(ctx)
    d = apply(ctx, req(
        "trade", npc_id="grok", direction="list", item_id="", qty=0, category="weapon"
    ))
    assert d.status == "accepted"
    assert "dagger" in [i["item_id"] for i in d.result["items"]]


# М0 П4: часы работы -- вне npc.hours услуга отказывает (rejected, «закрыто до H:00»), деньги и
# мир не тронуты; hours is None -- как раньше

def hours_service_ctx(registry, cfg, hour, minute=0, open_hour=8, close_hour=16, **fields):
    from ai_dm.state.world import WorkHours

    ctx = service_ctx(
        registry, cfg, hours=WorkHours(open_hour=open_hour, close_hour=close_hour), **fields
    )
    ctx.bundle.world.clock.now_s = DAY_S + hour * 3600 + minute * 60
    return ctx


def test_service_at_a_closed_provider_is_rejected_and_costs_nothing(registry, cfg):
    ctx = hours_service_ctx(registry, cfg, 23)
    before = dump(ctx)
    d = buy(ctx)
    assert d.status == "rejected"
    assert "закрыто до 8:00" in d.reason
    assert dump(ctx) == before


def test_service_provider_is_open_at_15_59(registry, cfg):
    assert buy(hours_service_ctx(registry, cfg, 15, 59)).status == "accepted"


def test_service_provider_is_closed_at_16_00(registry, cfg):
    assert buy(hours_service_ctx(registry, cfg, 16)).status == "rejected"


def test_service_provider_without_hours_is_open_at_night(registry, cfg):
    ctx = service_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = DAY_S + 23 * 3600
    assert buy(ctx).status == "accepted"


def test_overnight_service_provider_is_open_after_midnight(registry, cfg):
    ctx = hours_service_ctx(registry, cfg, 3, open_hour=20, close_hour=4)
    assert buy(ctx).status == "accepted"


# М0 П6б: услуги друга даром (решения 141-143, 148-156). Друг -- отношение 50, близкий -- 90;
# первая за день услуга вида у NPC -- даром, вторая -- по цене друга; перевозка -- всегда даром.

def friend_ctx(registry, cfg, money=0, attitude=50, **kwargs):
    return service_ctx(registry, cfg, money=money, attitude=attitude, **kwargs)


@pytest.mark.parametrize("attitude", [50, 90])
def test_friend_meal_is_free_and_spends_nothing(registry, cfg, attitude):
    ctx = friend_ctx(registry, cfg, attitude=attitude)
    d = buy(ctx, "meal_modest")
    assert d.status == "accepted"
    assert ctx.hero.money_cp == 0
    assert (d.result["price_cp"], d.result["total_cp"]) == (0, 0)


def test_below_friend_meal_is_full_price(registry, cfg):
    d = buy(friend_ctx(registry, cfg, attitude=49), "meal_modest")
    assert d.status == "rejected"


def test_free_meal_log_line(registry, cfg):
    d = buy(friend_ctx(registry, cfg), "meal_modest")
    assert d.log == ["Заказано: еда (скромная) x1 у Грок — даром"]


def test_free_meal_spends_one_scene_trade(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    buy(ctx, "meal_modest")
    assert ctx.scene.trades == 1


def test_free_meal_writes_the_day_into_the_flag(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    buy(ctx, "meal_modest")
    assert ctx.bundle.world.flags["free_service:grok:meal_modest"] == 0


def test_second_meal_the_same_day_costs_friend_price(registry, cfg):
    ctx = friend_ctx(registry, cfg, money=100)
    buy(ctx, "meal_modest")
    d = buy(ctx, "meal_modest")
    assert d.status == "accepted"
    assert d.result["price_cp"] == 9
    assert ctx.hero.money_cp == 91
    assert d.log == ["Заказано: еда (скромная) x1 у Грок за 9 мм"]


def test_second_meal_without_money_is_rejected(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    buy(ctx, "meal_modest")
    d = buy(ctx, "meal_modest")
    assert d.status == "rejected"
    assert "не хватает денег" in d.reason


def test_other_kind_the_same_day_is_free(registry, cfg):
    ctx = friend_ctx(registry, cfg, services=["meal_modest", "ale"])
    buy(ctx, "meal_modest")
    d = buy(ctx, "ale")
    assert d.result["price_cp"] == 0
    assert ctx.hero.money_cp == 0


def test_same_kind_at_another_friend_is_free(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    ctx.bundle.world.npcs["mara"] = NPC(
        id="mara", name="Мара", means=["трактир"], services=["meal_modest"],
        location_id="vale", attitude=50,
    )
    buy(ctx, "meal_modest")
    d = buy(ctx, "meal_modest", npc_id="mara")
    assert d.result["price_cp"] == 0


def test_free_meal_again_the_next_day(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    buy(ctx, "meal_modest")
    ctx.bundle.world.clock.advance(DAY_S)
    assert buy(ctx, "meal_modest").result["price_cp"] == 0


def test_free_meal_again_after_midnight(registry, cfg):
    # решение 155: граница суток -- полночь, не утро
    ctx = friend_ctx(registry, cfg)
    ctx.bundle.world.clock.now_s = DAY_S - 600
    buy(ctx, "meal_modest")
    ctx.bundle.world.clock.advance(1200)
    assert buy(ctx, "meal_modest").result["price_cp"] == 0


def test_free_meal_a_minute_before_midnight_is_taken(registry, cfg):
    ctx = friend_ctx(registry, cfg, money=100)
    ctx.bundle.world.clock.now_s = DAY_S - 600
    buy(ctx, "meal_modest")
    ctx.bundle.world.clock.advance(300)
    assert buy(ctx, "meal_modest").result["price_cp"] == 9


def test_save_without_the_free_flag_gives_a_free_service(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    assert not [n for n in ctx.bundle.world.flags if n.startswith("free_service")]
    assert buy(ctx, "meal_modest").status == "accepted"


def test_rejected_free_attempt_does_not_use_up_the_free_one(registry, cfg):
    # лечить нечего: попытка отклонена, флаг не ставится, раненый в тот же день лечится даром
    ctx = heal_ctx(registry, cfg, hp=10, die=5, money=0, service="heal_temple")
    grok(ctx).attitude = 50
    assert buy(ctx, "heal_temple").status == "rejected"
    assert "free_service:grok:heal_temple" not in ctx.bundle.world.flags
    ctx.hero.creature.hp_current = 3
    ctx.rng = ScriptedRng(d8=[4, 4])
    d = buy(ctx, "heal_temple")
    assert d.status == "accepted"
    assert d.result["price_cp"] == 0


def test_rejected_free_curse_removal_does_not_use_up_the_free_one(registry, cfg):
    ctx = cure_ctx(registry, cfg, money=0, cursed=False)
    grok(ctx).attitude = 50
    assert buy(ctx, "uncurse_temple").status == "rejected"
    assert "free_service:grok:uncurse_temple" not in ctx.bundle.world.flags
    ctx.hero.creature.conditions.append(AppliedCondition(id="cursed", source="master:t1"))
    d = buy(ctx, "uncurse_temple")
    assert d.status == "accepted"
    assert ctx.hero.creature.conditions == []


def test_rejected_free_lodging_does_not_use_up_the_free_one(registry, cfg):
    ctx = friend_ctx(registry, cfg, services=["room_poor", "room_modest"])
    assert buy(ctx, "room_poor").status == "accepted"
    assert buy(ctx, "room_modest").status == "rejected"
    assert "free_service:grok:room_modest" not in ctx.bundle.world.flags


def test_scene_limit_rejection_does_not_use_up_the_free_one(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    ctx.scene.trades = cfg.trade.ops_per_scene
    buy(ctx, "meal_modest")
    assert "free_service:grok:meal_modest" not in ctx.bundle.world.flags


def test_free_service_list_shows_zero_for_untaken_kinds(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    ctx.bundle.world.flags["free_service:grok:meal_modest"] = 0
    assert prices(listing(ctx)) == {"room_modest": 0, "meal_modest": 9}


def test_free_service_list_does_not_use_up_the_free_one(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    listing(ctx)
    assert "free_service:grok:room_modest" not in ctx.bundle.world.flags


def test_free_service_ignores_flag_haggle(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    ctx.bundle.world.flags["haggle:grok"] = "0:10"
    assert buy(ctx, "meal_modest").result["price_cp"] == 0


def test_set_flag_cannot_forge_free_service_flag(registry, cfg):
    ctx = service_ctx(registry, cfg)
    d = apply(ctx, req("set_flag", name="free_service:grok:meal_modest", value="0"))
    assert isinstance(d, Invalid)
    assert d.code == "reserved_flag"
    assert "free_service:grok:meal_modest" not in ctx.bundle.world.flags


# количество у даровой услуги (решение 153): урезается до 1

def test_free_meal_qty_three_is_clamped_to_one(registry, cfg):
    ctx = friend_ctx(registry, cfg)
    d = buy(ctx, "meal_modest", 3)
    assert d.status == "clamped"
    assert d.result["qty"] == 1
    assert d.reason == "запрошено 3, оплачено 1"
    assert d.log == ["Заказано: еда (скромная) x1 у Грок — даром"]
    assert d.signal_to_master == (
        "Оплачено только 1 из 3 (у друга даром раз в день): опиши по факту."
    )


def test_free_bed_hour_clamped_signal_adds_rest_short_after_clamp_text(registry, cfg):
    d = buy(friend_ctx(registry, cfg, services=["bed_hour"]), "bed_hour", 3)
    assert d.status == "clamped"
    assert d.signal_to_master == (
        "Оплачено только 1 из 3 (у друга даром раз в день): опиши по факту. "
        "Отдых у Грок даром: теперь rest short в этом же ходу."
    )


def test_paid_bed_hour_clamped_signal_adds_rest_short_after_clamp_text(registry, cfg):
    ctx = service_ctx(registry, cfg, money=15, services=["bed_hour"])
    d = buy(ctx, "bed_hour", 3)
    assert d.status == "clamped"
    assert d.signal_to_master == (
        "Оплачено только 1 из 3 (не хватило денег): опиши по факту. "
        "Платный отдых оплачен: теперь rest short в этом же ходу."
    )


def test_free_qty_one_is_not_clamped(registry, cfg):
    assert buy(friend_ctx(registry, cfg), "meal_modest", 1).status == "accepted"


def test_after_the_free_one_the_rest_is_bought_by_price(registry, cfg):
    ctx = friend_ctx(registry, cfg, money=100)
    buy(ctx, "meal_modest", 3)
    d = buy(ctx, "meal_modest", 2)
    assert (d.status, d.result["qty"], d.result["total_cp"]) == ("accepted", 2, 18)


def test_free_heal_qty_three_heals_once(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, money=0, service="heal_temple", rolls=[1, 1, 1, 1])
    ctx.hero.creature.hp_max = 100
    grok(ctx).attitude = 50
    d = buy(ctx, "heal_temple", 3)
    assert d.status == "clamped"
    assert d.result["qty"] == 1
    assert ctx.hero.creature.hp_current == 7


# все виды даром (решение 148)

def test_free_temple_heal_log_and_no_charge(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, money=0, service="heal_temple", rolls=[1, 1])
    ctx.hero.creature.hp_max = 20
    grok(ctx).attitude = 50
    d = buy(ctx, "heal_temple")
    assert d.log == ["Лечение: исцеление в храме x1 у Грок: +6 HP (теперь 7/20) — даром"]
    assert ctx.hero.money_cp == 0


def test_free_curse_removal_works_without_money(registry, cfg):
    ctx = cure_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    d = buy(ctx, "uncurse_temple")
    assert d.status == "accepted"
    assert ctx.hero.creature.conditions == []
    assert d.log == ["Проклятие снято: снятие проклятия у Грок — даром"]


def test_free_disease_removal_title_has_free_word(registry, cfg):
    ctx = temple_ctx(registry, cfg, "diseased", money=0)
    grok(ctx).attitude = 50
    assert buy(ctx, "uncurse_temple").log == ["Болезнь снята: снятие проклятия у Грок — даром"]


def test_free_curse_and_disease_removal_title_has_free_word(registry, cfg):
    ctx = temple_ctx(registry, cfg, "cursed", "diseased", money=0)
    grok(ctx).attitude = 50
    assert buy(ctx, "uncurse_temple").log == [
        "Проклятие и болезнь сняты: снятие проклятия у Грок — даром"
    ]


def test_paid_curse_removal_log_is_as_before(registry, cfg):
    d = buy(cure_ctx(registry, cfg), "uncurse_temple")
    assert d.log == ["Проклятие снято: снятие проклятия у Грок за 25 зм"]


def test_free_bath_gives_the_boon_and_log_line(registry, cfg):
    ctx = friend_ctx(registry, cfg, services=["bath"])
    d = buy(ctx, "bath")
    assert d.log[0] == "Даром: баня x1 у Грок"
    assert d.result["boon"] == "washed"
    assert f"washed:{ctx.hero.id}" in ctx.bundle.world.flags


def test_free_bed_hour_log_and_signal(registry, cfg):
    d = buy(friend_ctx(registry, cfg, services=["bed_hour"]), "bed_hour")
    assert d.log == ["Даром: час в постели x1 у Грок"]
    assert d.signal_to_master == "Отдых у Грок даром: теперь rest short в этом же ходу."


def test_paid_bed_hour_signal_is_as_before(registry, cfg):
    d = buy(service_ctx(registry, cfg, services=["bed_hour"]), "bed_hour")
    assert d.signal_to_master == "Платный отдых оплачен: теперь rest short в этом же ходу."
    assert d.log == ["Оплачено: час в постели x1 у Грок за 1 см"]


def test_free_lodging_log_signal_and_flag(registry, cfg):
    ctx = friend_ctx(registry, cfg, services=["room_poor"])
    d = buy(ctx, "room_poor")
    assert d.log == ["Ночлег: комната (бедная) у Грок — даром"]
    assert d.signal_to_master == "Ночлег у Грок даром: теперь rest long в этом же ходу."
    assert ctx.bundle.world.flags["lodging:hero"] == 0
    assert ctx.hero.money_cp == 0


def test_free_lodging_twice_the_same_night_is_rejected_as_paid(registry, cfg):
    ctx = friend_ctx(registry, cfg, services=["room_poor"])
    buy(ctx, "room_poor")
    d = buy(ctx, "room_poor")
    assert d.status == "rejected"
    assert d.reason == "ночлег уже оплачен"


def test_paid_lodging_signal_and_log_are_as_before(registry, cfg):
    ctx = service_ctx(registry, cfg, services=["room_poor"])
    d = buy(ctx, "room_poor")
    assert d.signal_to_master == "Ночлег оплачен: теперь rest long в этом же ходу."
    assert d.log == ["Ночлег оплачен: комната (бедная) у Грок — 1 см"]


def test_free_services_have_no_free_word_for_a_non_friend(registry, cfg):
    d = buy(service_ctx(registry, cfg, attitude=49), "meal_modest")
    assert "даром" not in " ".join(d.log)


# перевозка у друга (решения 141, 142, 154): всегда даром, без счёта «раз в день»

@pytest.mark.parametrize("attitude", [50, 90])
def test_friend_ferry_is_free_with_zero_money(registry, cfg, attitude):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = attitude
    grok(ctx).name = "Финн"
    d = ferry(ctx)
    assert d.status == "accepted"
    assert ctx.hero.location_id == "island"
    assert ctx.hero.money_cp == 0
    assert d.log[0] == "Финн перевёз даром"
    assert (d.result["price_cp"], d.result["total_cp"]) == (0, 0)


def test_below_friend_ferry_is_paid_as_before(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=1000)
    grok(ctx).attitude = 49
    grok(ctx).name = "Финн"
    d = ferry(ctx)
    assert d.log[0] == "Перевозка: Финн, 5 см — «Остров»"
    assert ctx.hero.money_cp == 950


def test_free_ferry_keeps_destination_shore_and_scene_trade(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    ferry(ctx)
    assert grok(ctx).location_id == "island"
    assert ctx.bundle.world.flags["ferry_home:grok"] == "vale"
    assert ctx.scene.trades == 1


def test_free_ferry_lists_companions_line(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    add_companion(ctx)
    assert ferry(ctx).log[1] == "С тобой: Бран"


def test_free_ferry_back_the_same_day_is_free_too(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    ferry(ctx)
    d = ferry_back(ctx)
    assert d.status == "accepted"
    assert ctx.hero.location_id == "vale"
    assert ctx.hero.money_cp == 0


def test_free_ferry_signal_has_no_second_fare_words(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    signal = ferry(ctx).signal_to_master
    assert "обратно — ещё одна плата" not in signal
    assert "ждёт здесь" in signal
    assert "Его берег — «" in signal


def test_free_ferry_signal_has_no_text_between_waits_and_shore(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    signal = ferry(ctx).signal_to_master
    assert signal.startswith("Грок переправился с героем и ждёт здесь. Его берег — «")


def test_free_heal_qty_three_signal_names_the_friend_cause(registry, cfg):
    ctx = heal_ctx(registry, cfg, hp=1, die=0, money=0, service="heal_temple", rolls=[1, 1, 1, 1])
    ctx.hero.creature.hp_max = 100
    grok(ctx).attitude = 50
    d = buy(ctx, "heal_temple", 3)
    assert "Оплачено только 1 из 3 (у друга даром раз в день)" in d.signal_to_master


def test_free_ferry_sets_no_free_service_flag(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    assert ferry(ctx).status == "accepted"
    assert not [n for n in ctx.bundle.world.flags if n.startswith("free_service")]


def test_paid_ferry_signal_keeps_second_fare_words(registry, cfg):
    ctx = passage_ctx(registry, cfg)
    assert "обратно — ещё одна плата" in ferry(ctx).signal_to_master


def test_free_ferry_list_price_is_zero(registry, cfg):
    ctx = passage_ctx(registry, cfg, money=0)
    grok(ctx).attitude = 50
    assert prices(listing(ctx))["ferry"] == 0


# близость даром (решения 148, 156): не сделка, последствия остаются

def test_free_company_log_boon_and_signal(registry, cfg):
    ctx = companion_ctx(registry, cfg, kind="companion_cheap", money=0)
    grok(ctx).attitude = 50
    d = buy(ctx, "companion_cheap")
    assert d.status == "accepted"
    assert d.log[0] == "Даром: компания на час (простая) x1 у Грок"
    assert d.result["boon"] == "inspired"
    assert ctx.hero.heroic_inspiration is True
    assert "Отдых у Грок даром: теперь rest short в этом же ходу." in d.signal_to_master
    assert ctx.hero.money_cp == 0


@pytest.mark.parametrize("attitude", [50, 90])
def test_free_company_is_not_a_deal(registry, cfg, attitude):
    ctx = companion_ctx(registry, cfg, kind="companion_cheap", money=0)
    grok(ctx).attitude = attitude
    d = buy(ctx, "companion_cheap")
    assert d.status == "accepted"
    assert "paid_company:hero:grok" not in ctx.bundle.world.flags
    assert deals(ctx) == []
    assert not any("запомнит это" in line for line in d.log)


def test_free_company_still_triggers_jealousy(registry, cfg):
    ctx = companion_ctx(registry, cfg, kind="companion_cheap", money=0)
    grok(ctx).attitude = 50
    lira = add_lover(ctx)
    d = buy(ctx, "companion_cheap")
    assert lira.attitude < 50
    assert any("Лира: измена раскрыта" in line for line in d.log)


def test_free_company_still_rolls_theft_and_disease(registry, cfg):
    ctx = risky_ctx(registry, cfg, False, False, money=1000)
    grok(ctx).attitude = 50
    d = buy(ctx, "companion_cheap")
    assert d.result["consequences"] == ["robbed", "diseased"]
    assert ctx.hero.money_cp == 800
    assert len(d.result["consequence_rolls"]) == 2
    assert len(sick(ctx)) == 1


def test_second_company_the_same_day_is_paid_and_a_deal(registry, cfg):
    ctx = companion_ctx(registry, cfg, kind="companion_cheap", money=1000)
    grok(ctx).attitude = 50
    buy(ctx, "companion_cheap")
    d = buy(ctx, "companion_cheap")
    assert d.result["price_cp"] > 0
    assert ctx.bundle.world.flags["paid_company:hero:grok"] is True
    assert len(deals(ctx)) == 1
    assert any("запомнит это" in line for line in d.log)


def test_service_buy_keeps_scene_mood_pk_p3a(registry, cfg):
    # ПК П3а: услуги (вино, комната, компания) метку не снимают -- только trade (товар)
    ctx = service_ctx(registry, cfg)
    ctx.scene.scene_mood = "romance"
    ctx.bundle.session.turn_seq = 4
    assert buy(ctx, "meal_modest").status == "accepted"
    assert (ctx.scene.scene_mood, ctx.scene.mood_to_seq) == ("romance", None)


def test_company_buy_keeps_scene_mood_pk_p3a(registry, cfg):
    ctx = companion_ctx(registry, cfg, kind="companion_common")
    ctx.scene.scene_mood = "romance"
    assert buy(ctx, "companion_common").status == "accepted"
    assert ctx.scene.scene_mood == "romance"


def test_free_company_does_not_close_romance_for_a_friend(registry, cfg):
    ctx = companion_ctx(registry, cfg, kind="companion_cheap", money=0)
    grok(ctx).attitude = 60
    assert buy(ctx, "companion_cheap").status == "accepted"
    d = apply(ctx, req("npc_update", npc_id="grok", memory_kind="romance", memory_text="остался"))
    assert d.status == "accepted"

