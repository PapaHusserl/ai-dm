from ai_dm.protocol.decision import Decision
from ai_dm.protocol.handlers.hazard import hazard_aftermath
from ai_dm.rules import tension


def with_pool(ctx, decision):
    # безрассудство: строки эффекта идут в log после строки проверки, блок -- в result
    lines, block = tension.reckless(ctx)
    decision.log += lines
    if block is not None:
        decision.result["tension"] = block
    return decision


def reckless_action(ctx, request):
    return with_pool(ctx, Decision(status="accepted"))


def settle(ctx, hazard):
    # хвост урона: в ходу с осложнением без записи герой на ногах не падает, а остаётся с 1 хитом
    if ctx.bare_complication and hazard.damage.dropped:
        ctx.hero.creature.hp_current = 1
        return [tension.FLOOR_LINE], "alive", "none"
    return hazard_aftermath(ctx, hazard)
