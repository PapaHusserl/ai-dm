# К8.1: запрос use_feature -- умение вне боя (docs/plan-k8.md, «Тестовые сценарии», К8.1).
# Ожидание: Второе дыхание воина и Неутомимость следопыта 10 применяются вне боя; отказы --
# Invalid no_uses / no_feature / unknown_feature / in_combat / hero_dead; отказ ничего не меняет.
from protocol_kit import ScriptedRng, combat_request, dump, make_bundle, make_ctx, req

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.rules.progression import sync_resources


def ctx_with(registry, cfg, hero, rng=None):
    bundle = make_bundle(registry)
    hero.location_id = "vale"
    bundle.heroes = [hero]
    return make_ctx(registry, cfg, rng, bundle=bundle)


def fighter_ctx(registry, cfg, rolls=(7,), missing=30):
    # воин 5 ур. (build_hero fighter 6+ падает: str > 20): HP max 100, Второе дыхание 1d10 + 5
    hero = build_hero("fighter", 5, registry)
    hero.creature.hp_max = 100
    hero.creature.hp_current = 100 - missing
    return ctx_with(registry, cfg, hero, ScriptedRng(d10=list(rolls)))


def ranger_ctx(registry, cfg, rolls=(5,), wis=16):
    # следопыт 10 ур.: Мдр 16 -> мод. +3, Неутомимость 1d8 + 3
    hero = build_hero("ranger", 10, registry)
    hero.sheet.abilities["wis"] = wis
    sync_resources(hero, registry)
    return ctx_with(registry, cfg, hero, ScriptedRng(d8=list(rolls)))


def pool(ctx, name):
    return ctx.hero.creature.resources[name]


def test_second_wind_outside_combat_is_accepted(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert isinstance(d, Decision) and d.status == "accepted"


def test_second_wind_heals_die_plus_fighter_level(registry, cfg):
    ctx = fighter_ctx(registry, cfg, rolls=(7,), missing=30)
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert ctx.hero.creature.hp_current == 70 + 7 + 5


def test_second_wind_does_not_exceed_max_hp(registry, cfg):
    ctx = fighter_ctx(registry, cfg, rolls=(10,), missing=5)
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert ctx.hero.creature.hp_current == 100


def test_second_wind_spends_one_charge(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    before = pool(ctx, "second_wind").current
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert pool(ctx, "second_wind").current == before - 1


def test_second_wind_log_has_name_and_hp(registry, cfg):
    ctx = fighter_ctx(registry, cfg, rolls=(7,), missing=30)
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    text = "\n".join(d.log)
    assert ctx.hero.name in text and "82/100" in text


def test_second_wind_result_names_the_feature_and_healed_amount(registry, cfg):
    ctx = fighter_ctx(registry, cfg, rolls=(7,), missing=30)
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert d.result == {"feature_id": "second_wind", "healed": 12}


def test_tireless_result_names_the_feature_and_temp_hp(registry, cfg):
    ctx = ranger_ctx(registry, cfg, rolls=(5,))
    d = apply(ctx, req("use_feature", feature_id="tireless"))
    assert d.result == {"feature_id": "tireless", "temp_hp": 8}


def test_tireless_outside_combat_is_accepted(registry, cfg):
    ctx = ranger_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="tireless"))
    assert isinstance(d, Decision) and d.status == "accepted"


def test_tireless_gives_roll_plus_wisdom_temp_hp(registry, cfg):
    ctx = ranger_ctx(registry, cfg, rolls=(5,))
    apply(ctx, req("use_feature", feature_id="tireless"))
    assert ctx.hero.creature.hp_temp == 8


def test_tireless_keeps_bigger_existing_temp_hp(registry, cfg):
    ctx = ranger_ctx(registry, cfg, rolls=(5,))
    ctx.hero.creature.hp_temp = 12
    apply(ctx, req("use_feature", feature_id="tireless"))
    assert ctx.hero.creature.hp_temp == 12


def test_tireless_gives_at_least_one_temp_hp(registry, cfg):
    # Мдр 8 -> мод. -1; бросок 1 -> итог 0 -> 1
    ctx = ranger_ctx(registry, cfg, rolls=(1,), wis=8)
    apply(ctx, req("use_feature", feature_id="tireless"))
    assert ctx.hero.creature.hp_temp == 1


def test_tireless_spends_one_charge(registry, cfg):
    ctx = ranger_ctx(registry, cfg)
    before = pool(ctx, "tireless").current
    apply(ctx, req("use_feature", feature_id="tireless"))
    assert pool(ctx, "tireless").current == before - 1


def test_empty_pool_is_invalid_no_uses(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    pool(ctx, "second_wind").current = 0
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert isinstance(d, Invalid) and d.code == "no_uses"


def test_empty_pool_changes_nothing(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    pool(ctx, "second_wind").current = 0
    before = dump(ctx)
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert dump(ctx) == before


def test_feature_the_hero_lacks_is_invalid_no_feature(registry, cfg):
    hero = build_hero("wizard", 10, registry)
    ctx = ctx_with(registry, cfg, hero, ScriptedRng())
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert isinstance(d, Invalid) and d.code == "no_feature"


def test_lacking_feature_changes_nothing(registry, cfg):
    hero = build_hero("wizard", 10, registry)
    ctx = ctx_with(registry, cfg, hero, ScriptedRng())
    before = dump(ctx)
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert dump(ctx) == before


def test_feature_outside_the_table_is_invalid_unknown_feature(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="rage"))
    assert isinstance(d, Invalid) and d.code == "unknown_feature"


def test_garbage_feature_id_is_invalid_unknown_feature(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="нет-такого"))
    assert isinstance(d, Invalid) and d.code == "unknown_feature"


def test_unknown_feature_message_lists_allowed_ones(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="rage"))
    assert "second_wind" in d.message and "tireless" in d.message


def test_active_combat_is_invalid_in_combat(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    apply(ctx, combat_request())
    assert ctx.bundle.session.active_combat is not None
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert isinstance(d, Invalid) and d.code == "in_combat"


def test_in_combat_message_points_to_combat_menu(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    apply(ctx, combat_request())
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert "меню боя" in d.message


def test_in_combat_does_not_spend_charge(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    apply(ctx, combat_request())
    before = pool(ctx, "second_wind").current
    apply(ctx, req("use_feature", feature_id="second_wind"))
    assert pool(ctx, "second_wind").current == before


def test_dead_hero_is_invalid_hero_dead(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    ctx.hero.status = "dead"
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert isinstance(d, Invalid) and d.code == "hero_dead"


def test_second_wind_outside_combat_has_no_tactical_shift(registry, cfg):
    # воин 5 ур. имеет Тактический сдвиг; вне боя ход не отмечается и ошибки нет
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert d.status == "accepted" and ctx.bundle.session.active_combat is None


def test_second_wind_outside_combat_log_has_no_shift_line(registry, cfg):
    ctx = fighter_ctx(registry, cfg)
    d = apply(ctx, req("use_feature", feature_id="second_wind"))
    assert not any("Тактический сдвиг" in line for line in d.log)
