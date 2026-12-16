# К8.2: Наложение рук вне боя через use_feature (docs/plan-k8.md, «Тестовые сценарии», К8.2).
# Ожидание: поля target / amount / cure; лечение очками запаса, 5 очков снимают отравление;
# отказы -- Invalid not_enough / bad_amount / unknown_npc / bad_target / full_hp / not_poisoned /
# no_uses / no_feature / in_combat; отказ ничего не меняет.
from pathlib import Path

from protocol_kit import ScriptedRng, combat_request, dump, make_bundle, make_ctx, req

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.state.creature import AppliedCondition, CreatureState

POOL = "lay_on_hands"
NARRATOR_RULES = (
    Path(__file__).parents[3] / "src" / "ai_dm" / "master" / "prompts" / "narrator_rules.md"
)


def ctx_with(registry, cfg, hero):
    bundle = make_bundle(registry)
    hero.location_id = "vale"
    bundle.heroes = [hero]
    return make_ctx(registry, cfg, ScriptedRng(), bundle=bundle)


def paladin_ctx(registry, cfg, missing=20, stock=25):
    # паладин 5 ур.: HP max 100, запас Наложения рук = stock
    hero = build_hero("paladin", 5, registry)
    hero.creature.hp_max = 100
    hero.creature.hp_current = 100 - missing
    hero.creature.resources[POOL].current = stock
    return ctx_with(registry, cfg, hero)


def add_npc_creature(ctx, hp=10, hp_max=30, npc_id="grakh"):
    npc = ctx.bundle.world.npcs[npc_id]
    npc.creature = CreatureState(hp_current=hp, hp_max=hp_max)
    return npc


def poison(creature):
    creature.conditions.append(AppliedCondition(id="poisoned", source="x"))


def is_poisoned(creature):
    return any(c.id == "poisoned" for c in creature.conditions)


def pool(ctx):
    return ctx.hero.creature.resources[POOL]


def lay(ctx, **fields):
    return apply(ctx, req("use_feature", feature_id=POOL, **fields))


# 1. amount на себя

def test_lay_on_hands_on_self_is_accepted(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    d = lay(ctx, amount=7)
    assert isinstance(d, Decision) and d.status == "accepted"


def test_lay_on_hands_on_self_heals_amount(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20)
    lay(ctx, amount=7)
    assert ctx.hero.creature.hp_current == 80 + 7


def test_lay_on_hands_on_self_spends_amount(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=25)
    lay(ctx, amount=7)
    assert pool(ctx).current == 25 - 7


def test_lay_on_hands_log_has_name_target_and_hp(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20)
    d = lay(ctx, amount=7)
    text = "\n".join(d.log)
    assert ctx.hero.name in text and "87/100" in text


def test_lay_on_hands_explicit_hero_target_is_self(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20)
    lay(ctx, amount=7, target="hero")
    assert ctx.hero.creature.hp_current == 87


# 2. без amount

def test_without_amount_heals_missing_when_stock_is_enough(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20, stock=25)
    lay(ctx)
    assert ctx.hero.creature.hp_current == 100 and pool(ctx).current == 5


def test_without_amount_heals_whole_stock_when_missing_is_bigger(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=40, stock=15)
    lay(ctx)
    assert ctx.hero.creature.hp_current == 75 and pool(ctx).current == 0


def test_amount_equal_to_stock_is_accepted(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=40, stock=5)
    d = lay(ctx, amount=5)
    assert isinstance(d, Decision) and d.status == "accepted"
    assert pool(ctx).current == 0


def test_heal_result_names_the_feature_and_healed_amount(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20, stock=25)
    assert lay(ctx, amount=7).result == {"feature_id": POOL, "healed": 7}


def test_cure_result_names_the_feature_and_cured_condition(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    poison(ctx.hero.creature)
    assert lay(ctx, cure=True).result == {"feature_id": POOL, "cured": "poisoned"}


# 3. amount больше недостающего

def test_amount_above_missing_heals_only_missing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=4, stock=25)
    lay(ctx, amount=10)
    assert ctx.hero.creature.hp_current == 100


def test_amount_above_missing_spends_only_missing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=4, stock=25)
    lay(ctx, amount=10)
    assert pool(ctx).current == 21


# 4. amount больше запаса / не положительный

def test_amount_above_stock_is_invalid_not_enough(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=40, stock=5)
    d = lay(ctx, amount=6)
    assert isinstance(d, Invalid) and d.code == "not_enough"


def test_amount_above_stock_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=40, stock=5)
    before = dump(ctx)
    lay(ctx, amount=6)
    assert dump(ctx) == before


def test_zero_amount_heals_missing(registry, cfg):
    # amount 0 -- значение по умолчанию: сколько не хватает (в схеме нет null)
    ctx = paladin_ctx(registry, cfg, missing=20, stock=25)
    d = lay(ctx, amount=0)
    assert isinstance(d, Decision) and ctx.hero.creature.hp_current == 100


def test_negative_amount_is_invalid_bad_amount(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    d = lay(ctx, amount=-3)
    assert isinstance(d, Invalid) and d.code == "bad_amount"


def test_bad_amount_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    before = dump(ctx)
    lay(ctx, amount=-3)
    assert dump(ctx) == before


# 5. цель -- раненый NPC

def test_lay_on_hands_on_npc_is_accepted(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    add_npc_creature(ctx, hp=10, hp_max=30)
    d = lay(ctx, amount=8, target="grakh")
    assert isinstance(d, Decision) and d.status == "accepted"


def test_lay_on_hands_on_npc_raises_npc_hp(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    npc = add_npc_creature(ctx, hp=10, hp_max=30)
    lay(ctx, amount=8, target="grakh")
    assert npc.creature.hp_current == 18


def test_lay_on_hands_on_npc_does_not_heal_hero(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20)
    add_npc_creature(ctx, hp=10, hp_max=30)
    lay(ctx, amount=8, target="grakh")
    assert ctx.hero.creature.hp_current == 80


def test_lay_on_hands_on_npc_spends_stock(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=25)
    add_npc_creature(ctx, hp=10, hp_max=30)
    lay(ctx, amount=8, target="grakh")
    assert pool(ctx).current == 17


def test_lay_on_hands_on_npc_log_has_target_name(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    npc = add_npc_creature(ctx, hp=10, hp_max=30)
    d = lay(ctx, amount=8, target="grakh")
    assert npc.name in "\n".join(d.log)


# 6. неподходящий NPC

def test_unknown_npc_is_invalid_unknown_npc(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    d = lay(ctx, amount=5, target="nobody")
    assert isinstance(d, Invalid) and d.code == "unknown_npc"


def test_npc_in_other_location_is_invalid_bad_target(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    npc = add_npc_creature(ctx)
    npc.location_id = "forest"
    d = lay(ctx, amount=5, target="grakh")
    assert isinstance(d, Invalid) and d.code == "bad_target"


def test_dead_npc_is_invalid_bad_target(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    npc = add_npc_creature(ctx)
    npc.status = "dead"
    d = lay(ctx, amount=5, target="grakh")
    assert isinstance(d, Invalid) and d.code == "bad_target"


def test_npc_without_creature_is_invalid_bad_target(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    assert ctx.bundle.world.npcs["grakh"].creature is None
    d = lay(ctx, amount=5, target="grakh")
    assert isinstance(d, Invalid) and d.code == "bad_target"


def test_bad_npc_target_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    before = dump(ctx)
    lay(ctx, amount=5, target="grakh")
    assert dump(ctx) == before


# 7. цель здорова

def test_full_hp_target_is_invalid_full_hp(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    d = lay(ctx, amount=5)
    assert isinstance(d, Invalid) and d.code == "full_hp"


def test_full_hp_npc_is_invalid_full_hp(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    add_npc_creature(ctx, hp=30, hp_max=30)
    d = lay(ctx, target="grakh")
    assert isinstance(d, Invalid) and d.code == "full_hp"


def test_full_hp_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    before = dump(ctx)
    lay(ctx, amount=5)
    assert dump(ctx) == before


# 8. cure

def test_cure_removes_poison(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    poison(ctx.hero.creature)
    d = lay(ctx, cure=True)
    assert isinstance(d, Decision) and d.status == "accepted"
    assert not is_poisoned(ctx.hero.creature)


def test_cure_spends_five_points(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0, stock=25)
    poison(ctx.hero.creature)
    lay(ctx, cure=True)
    assert pool(ctx).current == 20


def test_cure_does_not_change_hp(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=20)
    poison(ctx.hero.creature)
    lay(ctx, cure=True)
    assert ctx.hero.creature.hp_current == 80


def test_cure_on_poisoned_npc(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=25)
    npc = add_npc_creature(ctx, hp=30, hp_max=30)
    poison(npc.creature)
    lay(ctx, cure=True, target="grakh")
    assert not is_poisoned(npc.creature) and pool(ctx).current == 20


def test_cure_keeps_other_conditions(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    poison(ctx.hero.creature)
    ctx.hero.creature.conditions.append(AppliedCondition(id="frightened", source="x"))
    lay(ctx, cure=True)
    assert [c.id for c in ctx.hero.creature.conditions] == ["frightened"]


# 9. cure: отказы

def test_cure_without_poison_is_invalid_not_poisoned(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    d = lay(ctx, cure=True)
    assert isinstance(d, Invalid) and d.code == "not_poisoned"


def test_cure_without_poison_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, missing=0)
    before = dump(ctx)
    lay(ctx, cure=True)
    assert dump(ctx) == before


def test_cure_with_stock_below_five_is_invalid_no_uses(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=4)
    poison(ctx.hero.creature)
    d = lay(ctx, cure=True)
    assert isinstance(d, Invalid) and d.code == "no_uses"


def test_cure_with_low_stock_keeps_poison(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=4)
    poison(ctx.hero.creature)
    lay(ctx, cure=True)
    assert is_poisoned(ctx.hero.creature) and pool(ctx).current == 4


def test_cure_with_exactly_five_points_works(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=5)
    poison(ctx.hero.creature)
    d = lay(ctx, cure=True)
    assert d.status == "accepted" and pool(ctx).current == 0


# 10. общие отказы

def test_empty_stock_is_invalid_no_uses(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=0)
    d = lay(ctx, amount=5)
    assert isinstance(d, Invalid) and d.code == "no_uses"


def test_empty_stock_without_amount_is_invalid_no_uses(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=0)
    d = lay(ctx)
    assert isinstance(d, Invalid) and d.code == "no_uses"


def test_empty_stock_changes_nothing(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=0)
    before = dump(ctx)
    lay(ctx, amount=5)
    assert dump(ctx) == before


def test_non_paladin_is_invalid_no_feature(registry, cfg):
    ctx = ctx_with(registry, cfg, build_hero("wizard", 5, registry))
    d = lay(ctx, amount=5)
    assert isinstance(d, Invalid) and d.code == "no_feature"


def test_active_combat_is_invalid_in_combat(registry, cfg):
    ctx = paladin_ctx(registry, cfg)
    apply(ctx, combat_request())
    assert ctx.bundle.session.active_combat is not None
    d = lay(ctx, amount=5)
    assert isinstance(d, Invalid) and d.code == "in_combat"


def test_in_combat_does_not_spend_stock(registry, cfg):
    ctx = paladin_ctx(registry, cfg, stock=25)
    apply(ctx, combat_request())
    lay(ctx, amount=5)
    assert pool(ctx).current == 25


# правило rules/feature_use.py напрямую

def test_rule_heal_returns_healed_and_spends_it(registry, cfg):
    from ai_dm.rules.feature_use import lay_on_hands_heal

    ctx = paladin_ctx(registry, cfg, missing=4, stock=25)
    healed = lay_on_hands_heal(pool(ctx), ctx.hero.creature, 10)
    assert healed == 4 and pool(ctx).current == 21
    assert ctx.hero.creature.hp_current == 100


def test_rule_cure_removes_poison_and_spends_five(registry, cfg):
    from ai_dm.rules.feature_use import lay_on_hands_cure

    ctx = paladin_ctx(registry, cfg, stock=25)
    poison(ctx.hero.creature)
    lay_on_hands_cure(pool(ctx), ctx.hero.creature)
    assert not is_poisoned(ctx.hero.creature) and pool(ctx).current == 20


# 12. промпт и описание полей

def test_narrator_rules_mention_lay_on_hands():
    assert "lay_on_hands" in NARRATOR_RULES.read_text(encoding="utf-8")


def test_use_feature_field_description_names_lay_on_hands():
    from ai_dm.protocol.requests import UseFeature

    desc = UseFeature.model_fields["feature_id"].description
    assert "lay_on_hands" in desc


def test_use_feature_has_target_amount_cure_fields():
    from ai_dm.protocol.requests import UseFeature

    assert {"target", "amount", "cure"} <= set(UseFeature.model_fields)
