# Шаг 150.5 (docs/plan-150.md, решения 5-6): вызовы мастера growth_mark и spell_learned.
#   * growth_mark{kind: ability|skill|feat|spell, id, reason, roll_ref}: пишет GrowthMark в
#     hero.growth.marks; неизвестный id и пустая причина -- Invalid; kind feat/spell принимается
#     только с roll_ref на успешную проверку героя Сл >= 20 этого хода (иначе Invalid);
#   * spell_learned{spell_id, source: teacher|scroll|book|seen}: пишет LearnedSpell в
#     hero.growth.learned; неизвестное заклинание -- Invalid, неизвестный источник -- не схема;
#   * оба принимаются и при выключенной настройке мира growth.
import pytest
from protocol_kit import ScriptedRng, dump, make_ctx, req
from pydantic import ValidationError

from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.state.hero import GrowthMark, LearnedSpell


def roll(ctx, category="hard", d20=20):
    # проверка героя движком: roll_ref в журнале хода
    ctx.rng = ScriptedRng(d20=[d20])
    decision = apply(ctx, req("skill_check", skill="athletics", category=category))
    return decision.result["roll_ref"]


def mark(ctx, kind, id, reason="поговорил с кузнецом", **fields):
    return apply(ctx, req("growth_mark", kind=kind, id=id, reason=reason, **fields))


def learned(ctx, spell_id="acid_arrow", source="scroll"):
    return apply(ctx, req("spell_learned", spell_id=spell_id, source=source))


@pytest.mark.parametrize("kind, id", [("ability", "cha"), ("skill", "persuasion")])
def test_mark_ability_and_skill_accepted_without_roll_ref(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = mark(ctx, kind, id)
    assert isinstance(decision, Decision)
    assert decision.status == "accepted"
    assert ctx.hero.growth.marks == [GrowthMark(kind=kind, id=id, reason="поговорил с кузнецом")]


@pytest.mark.parametrize("kind, id", [("feat", "alert"), ("spell", "acid_arrow")])
def test_mark_feat_and_spell_accepted_with_successful_dc20_roll(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx)
    decision = mark(ctx, kind, id, roll_ref=ref)
    assert isinstance(decision, Decision)
    assert decision.status == "accepted"
    assert ctx.hero.growth.marks == [GrowthMark(kind=kind, id=id, reason="поговорил с кузнецом")]


def test_mark_feat_accepted_with_successful_dc25_roll(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "very_hard", 20)
    assert ctx.rolls[ref].outcome == "success"
    assert mark(ctx, "feat", "alert", roll_ref=ref).status == "accepted"


def test_two_marks_are_appended_in_order(registry, cfg):
    ctx = make_ctx(registry, cfg)
    mark(ctx, "ability", "cha")
    mark(ctx, "skill", "persuasion", reason="убедил стражу")
    assert [m.id for m in ctx.hero.growth.marks] == ["cha", "persuasion"]


@pytest.mark.parametrize(
    "kind, id", [("ability", "luck"), ("skill", "juggling"), ("feat", "no_such_feat"),
                 ("spell", "no_such_spell")],
)
def test_mark_unknown_id_is_invalid_and_keeps_hero(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx)
    before = dump(ctx)
    assert isinstance(mark(ctx, kind, id, roll_ref=ref), Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("reason", ["", "   "])
def test_mark_empty_reason_is_invalid_and_keeps_hero(reason, registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    assert isinstance(mark(ctx, "ability", "cha", reason=reason), Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("kind, id", [("feat", "alert"), ("spell", "acid_arrow")])
def test_mark_feat_and_spell_without_roll_ref_is_invalid(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    assert isinstance(mark(ctx, kind, id), Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("kind, id", [("feat", "alert"), ("spell", "acid_arrow")])
def test_mark_feat_and_spell_with_failed_roll_is_invalid(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "hard", 1)
    assert ctx.rolls[ref].outcome == "fail"
    before = dump(ctx)
    assert isinstance(mark(ctx, kind, id, roll_ref=ref), Invalid)
    assert dump(ctx) == before


@pytest.mark.parametrize("kind, id", [("feat", "alert"), ("spell", "acid_arrow")])
def test_mark_feat_and_spell_with_successful_dc15_roll_is_invalid(kind, id, registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "medium", 20)
    assert ctx.rolls[ref].outcome == "success"
    before = dump(ctx)
    assert isinstance(mark(ctx, kind, id, roll_ref=ref), Invalid)
    assert dump(ctx) == before


def test_mark_feat_with_unknown_roll_ref_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert isinstance(mark(ctx, "feat", "alert", roll_ref="r9"), Invalid)
    assert ctx.hero.growth.marks == []


def test_mark_feat_with_roll_of_another_actor_is_invalid(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx)
    other = ctx.add_roll(ctx.rolls[ref], "aldric")
    assert isinstance(mark(ctx, "feat", "alert", roll_ref=other), Invalid)
    assert ctx.hero.growth.marks == []


def test_mark_ability_with_failed_roll_ref_is_still_accepted(registry, cfg):
    # для характеристики и навыка roll_ref не нужен и не проверяется
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "hard", 1)
    assert mark(ctx, "ability", "cha", roll_ref=ref).status == "accepted"


def test_mark_accepted_when_growth_setting_is_off(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.settings["growth"] = False
    assert mark(ctx, "ability", "cha").status == "accepted"
    assert len(ctx.hero.growth.marks) == 1


def test_spell_learned_valid_writes_learned_spell(registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = learned(ctx)
    assert isinstance(decision, Decision)
    assert decision.status == "accepted"
    assert ctx.hero.growth.learned == [LearnedSpell(spell_id="acid_arrow", source="scroll")]


@pytest.mark.parametrize("source", ["teacher", "scroll", "book", "seen"])
def test_spell_learned_accepts_each_source(source, registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert learned(ctx, source=source).status == "accepted"
    assert ctx.hero.growth.learned[0].source == source


def test_spell_learned_unknown_spell_is_invalid_and_keeps_hero(registry, cfg):
    ctx = make_ctx(registry, cfg)
    before = dump(ctx)
    assert isinstance(learned(ctx, spell_id="no_such_spell"), Invalid)
    assert dump(ctx) == before


def test_spell_learned_unknown_source_is_rejected_by_schema(registry, cfg):
    with pytest.raises(ValidationError, match="Input should be"):
        req("spell_learned", spell_id="acid_arrow", source="dream")


def test_spell_learned_accepted_when_growth_setting_is_off(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.settings["growth"] = False
    assert learned(ctx).status == "accepted"
    assert len(ctx.hero.growth.learned) == 1


# Шаг 150.6: hero_appearance{text} пишет hero.appearance (замена, текст обрезается по краям);
# пустой текст -- Invalid; принимается и при выключенной настройке мира growth.
def look(ctx, text):
    return apply(ctx, req("hero_appearance", text=text))


def test_hero_appearance_valid_writes_text(registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = look(ctx, "Рыжая борода, шрам через бровь")
    assert isinstance(decision, Decision)
    assert decision.status == "accepted"
    assert ctx.hero.appearance == "Рыжая борода, шрам через бровь"


def test_hero_appearance_replaces_previous_text(registry, cfg):
    ctx = make_ctx(registry, cfg)
    look(ctx, "Рыжая борода")
    look(ctx, "Седые виски")
    assert ctx.hero.appearance == "Седые виски"


def test_hero_appearance_strips_edges(registry, cfg):
    ctx = make_ctx(registry, cfg)
    look(ctx, "  Седые виски \n")
    assert ctx.hero.appearance == "Седые виски"


def test_hero_appearance_empty_is_invalid_and_keeps_hero(registry, cfg):
    ctx = make_ctx(registry, cfg)
    look(ctx, "Рыжая борода")
    before = dump(ctx)
    assert isinstance(look(ctx, ""), Invalid)
    assert dump(ctx) == before


def test_hero_appearance_whitespace_is_invalid_and_keeps_hero(registry, cfg):
    ctx = make_ctx(registry, cfg)
    look(ctx, "Рыжая борода")
    before = dump(ctx)
    assert isinstance(look(ctx, "   \n "), Invalid)
    assert dump(ctx) == before


def test_hero_appearance_accepted_when_growth_setting_is_off(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.settings["growth"] = False
    assert look(ctx, "Седые виски").status == "accepted"
    assert ctx.hero.appearance == "Седые виски"


# коды отказов и строки журнала (разбор выживших мутантов, 150.11)
def test_mark_without_roll_ref_has_proof_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert mark(ctx, "feat", "alert").code == "growth_proof"


def test_mark_with_failed_roll_has_proof_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "hard", 1)
    assert mark(ctx, "feat", "alert", roll_ref=ref).code == "growth_proof"


def test_mark_with_low_dc_roll_has_proof_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ref = roll(ctx, "medium", 20)
    assert mark(ctx, "feat", "alert", roll_ref=ref).code == "growth_proof"


def test_mark_unknown_id_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert mark(ctx, "ability", "luck").code == "unknown_id"


def test_mark_empty_reason_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert mark(ctx, "ability", "cha", reason=" ").code == "empty_reason"


def test_mark_accepted_logs_id_and_reason(registry, cfg):
    ctx = make_ctx(registry, cfg)
    decision = mark(ctx, "ability", "cha", reason="убедил совет")
    assert decision.log == ["Отыграно: cha — убедил совет"]


def test_hero_appearance_empty_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert look(ctx, " ").code == "empty_text"


def test_hero_appearance_accepted_logs_text(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert look(ctx, " Седые виски ").log == ["Внешность: Седые виски"]


def test_spell_learned_unknown_spell_code(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert learned(ctx, spell_id="no_such_spell").code == "unknown_spell"


def test_spell_learned_accepted_logs_spell_id(registry, cfg):
    ctx = make_ctx(registry, cfg)
    assert learned(ctx).log == ["Узнано заклинание: acid_arrow"]
