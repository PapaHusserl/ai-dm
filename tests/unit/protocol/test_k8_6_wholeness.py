# К8.6: Целостность тела вне боя через use_feature (docs/plan-k8.md, «Тестовые сценарии» К8.6, 4-5).
# Ожидание: HP + max(1, кость боевых искусств d8 + мод. Мдр), заряд -1, в логе имя и HP; отказы --
# Invalid no_uses / no_feature / in_combat / hero_dead / full_hp; отказ ничего не меняет.
# Монах Открытой ладони 6 ур.: HP max 100, Мдр 14 (+2), пул Целостности тела = 2.
from pathlib import Path

from protocol_kit import ScriptedRng, combat_request, dump, make_bundle, make_ctx, req

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.rules.progression import sync_resources

FEATURE = "wholeness_of_body"
NARRATOR_RULES = (
    Path(__file__).parents[3] / "src" / "ai_dm" / "master" / "prompts" / "narrator_rules.md"
)


def monk_hero(registry, missing=30, wis=14, level=6):
    hero = build_hero("monk", level, registry)
    hero.sheet.abilities["wis"] = wis
    sync_resources(hero, registry)
    if FEATURE in hero.creature.resources:
        pool = hero.creature.resources[FEATURE]
        pool.current = pool.max
    hero.creature.hp_max = 100
    hero.creature.hp_current = 100 - missing
    return hero


def ctx_of(registry, cfg, hero, rolls=(5,)):
    bundle = make_bundle(registry)
    hero.location_id = "vale"
    bundle.heroes = [hero]
    return make_ctx(registry, cfg, ScriptedRng(d8=list(rolls)), bundle=bundle)


def monk_ctx(registry, cfg, rolls=(5,), missing=30, wis=14, level=6):
    return ctx_of(registry, cfg, monk_hero(registry, missing, wis, level), rolls)


def pool(ctx):
    return ctx.hero.creature.resources[FEATURE]


def use(ctx):
    return apply(ctx, req("use_feature", feature_id=FEATURE))


def test_monk_hero_has_the_pool(registry):
    # без пула остальные тесты файла не про то
    assert monk_hero(registry).creature.resources[FEATURE].max == 2


def test_wholeness_result_names_the_feature_and_healed_amount(registry, cfg):
    # к8 5 + Мдр 2
    d = use(monk_ctx(registry, cfg, rolls=(5,)))
    assert d.result == {"feature_id": FEATURE, "healed": 7}


def test_wholeness_outside_combat_is_accepted(registry, cfg):
    d = use(monk_ctx(registry, cfg))
    assert isinstance(d, Decision) and d.status == "accepted"


def test_wholeness_heals_die_plus_wisdom(registry, cfg):
    ctx = monk_ctx(registry, cfg, rolls=(5,), missing=30)
    use(ctx)
    assert ctx.hero.creature.hp_current == 70 + 5 + 2


def test_wholeness_does_not_exceed_max_hp(registry, cfg):
    ctx = monk_ctx(registry, cfg, rolls=(8,), missing=3)
    use(ctx)
    assert ctx.hero.creature.hp_current == 100


def test_wholeness_heals_at_least_one(registry, cfg):
    # Мдр 8 -> мод. -1; бросок 1 -> 0 -> 1
    ctx = monk_ctx(registry, cfg, rolls=(1,), missing=30, wis=8)
    use(ctx)
    assert ctx.hero.creature.hp_current == 71


def test_wholeness_spends_one_charge(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    use(ctx)
    assert pool(ctx).current == 1


def test_wholeness_log_has_name_and_hp(registry, cfg):
    ctx = monk_ctx(registry, cfg, rolls=(5,), missing=30)
    d = use(ctx)
    text = "\n".join(d.log)
    assert ctx.hero.name in text and "77/100" in text


# отказы

def test_empty_pool_is_invalid_no_uses(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    pool(ctx).current = 0
    d = use(ctx)
    assert isinstance(d, Invalid) and d.code == "no_uses"


def test_empty_pool_changes_nothing(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    pool(ctx).current = 0
    before = dump(ctx)
    use(ctx)
    assert dump(ctx) == before


def test_monk_five_is_invalid_no_feature(registry, cfg):
    d = use(monk_ctx(registry, cfg, level=5))
    assert isinstance(d, Invalid) and d.code == "no_feature"


def test_non_monk_is_invalid_no_feature(registry, cfg):
    ctx = ctx_of(registry, cfg, build_hero("wizard", 6, registry))
    d = use(ctx)
    assert isinstance(d, Invalid) and d.code == "no_feature"


def test_lacking_feature_changes_nothing(registry, cfg):
    ctx = monk_ctx(registry, cfg, level=5)
    before = dump(ctx)
    use(ctx)
    assert dump(ctx) == before


def test_active_combat_is_invalid_in_combat(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    apply(ctx, combat_request())
    assert ctx.bundle.session.active_combat is not None
    d = use(ctx)
    assert isinstance(d, Invalid) and d.code == "in_combat"


def test_in_combat_does_not_spend_the_charge(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    apply(ctx, combat_request())
    use(ctx)
    assert pool(ctx).current == 2


def test_dead_hero_is_invalid_hero_dead(registry, cfg):
    ctx = monk_ctx(registry, cfg)
    ctx.hero.status = "dead"
    d = use(ctx)
    assert isinstance(d, Invalid) and d.code == "hero_dead"


def test_full_hp_is_invalid_full_hp(registry, cfg):
    d = use(monk_ctx(registry, cfg, missing=0))
    assert isinstance(d, Invalid) and d.code == "full_hp"


def test_full_hp_changes_nothing(registry, cfg):
    ctx = monk_ctx(registry, cfg, missing=0)
    before = dump(ctx)
    use(ctx)
    assert dump(ctx) == before


def test_full_hp_does_not_spend_the_charge_nor_the_roll(registry, cfg):
    ctx = monk_ctx(registry, cfg, missing=0)
    use(ctx)
    assert pool(ctx).current == 2 and ctx.rng.left("d8") == 1


# правило rules/feature_use.py напрямую

def test_rule_wholeness_heal_returns_healed_and_spends_a_charge(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    hero = monk_hero(registry, missing=30)
    healed = wholeness_heal(hero, registry, ScriptedRng(d8=[5]))
    assert healed == 7 and hero.creature.hp_current == 77 and pool_of(hero).current == 1


def test_rule_wholeness_heal_returns_only_what_fits(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    hero = monk_hero(registry, missing=3)
    assert wholeness_heal(hero, registry, ScriptedRng(d8=[8])) == 3


def test_rule_wholeness_heal_at_least_one(registry):
    from ai_dm.rules.feature_use import wholeness_heal

    hero = monk_hero(registry, missing=30, wis=8)
    assert wholeness_heal(hero, registry, ScriptedRng(d8=[1])) == 1


def pool_of(hero):
    return hero.creature.resources[FEATURE]


# 5. промпт и описание полей

def test_narrator_rules_mention_wholeness_of_body():
    assert FEATURE in NARRATOR_RULES.read_text(encoding="utf-8")


def test_use_feature_field_description_names_wholeness_of_body():
    from ai_dm.protocol.requests import UseFeature

    assert FEATURE in UseFeature.model_fields["feature_id"].description
