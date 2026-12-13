# Вызовы мастера роста по отыгранному (шаг 150.5, docs/plan-150.md): growth_mark, spell_learned.
# Принимаются при любом положении настройки мира growth.
from ai_dm.content.models.common import ABILITIES, SKILLS
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.state.hero import GrowthMark, LearnedSpell

# решение 5: черта и заклинание -- после удачной проверки героя Сл 20+
PROOF_DC = 20
PROOF_KINDS = ("feat", "spell")


def known_id(registry, kind, value) -> bool:
    if kind == "ability":
        return value in ABILITIES
    if kind == "skill":
        return value in SKILLS
    return value in registry.ids(kind)


def proof_problem(ctx, ref):
    result = ctx.rolls.get(ref) if ref else None
    if result is None or ctx.roll_actors.get(ref) != ctx.hero.id:
        return Invalid(code="growth_proof", message="нужен roll_ref проверки героя этого хода")
    if result.outcome != "success" or (result.dc or 0) < PROOF_DC:
        return Invalid(code="growth_proof", message=f"нужна удачная проверка Сл {PROOF_DC}+")
    return None


def growth_mark(ctx, request):
    if not known_id(ctx.registry, request.kind, request.id):
        return Invalid(code="unknown_id", message=f"неизвестный {request.kind}: {request.id!r}")
    reason = request.reason.strip()
    if not reason:
        return Invalid(code="empty_reason", message="нужна причина")
    if request.kind in PROOF_KINDS:
        problem = proof_problem(ctx, request.roll_ref)
        if problem is not None:
            return problem
    ctx.hero.growth.marks.append(GrowthMark(kind=request.kind, id=request.id, reason=reason))
    return Decision(status="accepted", log=[f"Отыграно: {request.id} — {reason}"])


def hero_appearance(ctx, request):
    text = request.text.strip()
    if not text:
        return Invalid(code="empty_text", message="нужен текст внешности")
    ctx.hero.appearance = text
    return Decision(status="accepted", log=[f"Внешность: {text}"])


def spell_learned(ctx, request):
    if request.spell_id not in ctx.registry.ids("spell"):
        return Invalid(
            code="unknown_spell", message=f"неизвестное заклинание: {request.spell_id!r}"
        )
    ctx.hero.growth.learned.append(LearnedSpell(spell_id=request.spell_id, source=request.source))
    return Decision(status="accepted", log=[f"Узнано заклинание: {request.spell_id}"])
