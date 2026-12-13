# Шаг 150.10 (docs/plan-150.md, решение 5, критерии 4, 7, 8): блок growth в state_data.
#   Режим выкл. -- ключа growth нет; вкл. -- rule (growth_mark, spell_learned, hero_appearance,
#   Сл 20), learned (названия узнанных заклинаний), justify -- при непустом owed,
#   scene -- при непустом scene.
from master_kit import app_cfg, make_ctx

from ai_dm.master.context import Candidates
from ai_dm.master.prompt import PromptBuilder, draft_plan
from ai_dm.state.hero import LearnedSpell


def state(ctx):
    return PromptBuilder(app_cfg()).state_data(ctx, "Осматриваюсь.", draft_plan(Candidates()))


def growth_ctx(registry, cfg, enabled=True):
    ctx = make_ctx(registry, cfg)
    if enabled:
        ctx.bundle.world.settings["growth"] = True
    return ctx


def test_off_has_no_growth_key(registry, cfg):
    ctx = growth_ctx(registry, cfg, enabled=False)
    ctx.hero.growth.owed.append("asi_or_feat: Сила +2")
    ctx.hero.growth.scene = "уровень 4"
    assert "growth" not in state(ctx)


def test_on_has_growth_block_with_rule(registry, cfg):
    data = state(growth_ctx(registry, cfg))
    assert isinstance(data["growth"], dict)
    assert isinstance(data["growth"]["rule"], str)


def test_on_rule_names_the_three_calls(registry, cfg):
    rule = state(growth_ctx(registry, cfg))["growth"]["rule"]
    for name in ("growth_mark", "spell_learned", "hero_appearance"):
        assert name in rule


def test_on_rule_mentions_dc_20(registry, cfg):
    assert "20" in state(growth_ctx(registry, cfg))["growth"]["rule"]


def test_on_rule_tells_to_offer_feat_and_spell_chances(registry, cfg):
    rule = state(growth_ctx(registry, cfg))["growth"]["rule"].lower()
    assert "черт" in rule
    assert "заклинан" in rule


def test_on_learned_empty_by_default(registry, cfg):
    assert state(growth_ctx(registry, cfg))["growth"]["learned"] == []


def test_on_learned_lists_spell_names(registry, cfg):
    ctx = growth_ctx(registry, cfg)
    ctx.hero.growth.learned.append(LearnedSpell(spell_id="magic_missile", source="book"))
    assert state(ctx)["growth"]["learned"] == [registry.get("spell", "magic_missile").name]


def test_on_without_owed_has_no_justify(registry, cfg):
    assert "justify" not in state(growth_ctx(registry, cfg))["growth"]


def test_on_owed_goes_to_justify(registry, cfg):
    ctx = growth_ctx(registry, cfg)
    ctx.hero.growth.owed.extend(["asi_or_feat: Сила +2", "spells: Огонь"])
    assert state(ctx)["growth"]["justify"] == ["asi_or_feat: Сила +2", "spells: Огонь"]


def test_on_without_scene_has_no_scene(registry, cfg):
    assert "scene" not in state(growth_ctx(registry, cfg))["growth"]


def test_on_scene_goes_to_scene(registry, cfg):
    ctx = growth_ctx(registry, cfg)
    ctx.hero.growth.scene = "уровень 4: Сила +2"
    assert state(ctx)["growth"]["scene"] == "уровень 4: Сила +2"
