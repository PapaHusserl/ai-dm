from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.hints import allowed
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.feature_use import (
    LAY_CURE_COST,
    lay_on_hands_cure,
    lay_on_hands_heal,
    second_wind_heal,
    tireless_temp,
    wholeness_heal,
)


def _second_wind(hero, ctx, request):
    healed = second_wind_heal(hero, ctx.registry, ctx.rng)
    hp = f"{hero.creature.hp_current}/{hero.creature.hp_max}"
    return {"healed": healed}, f"{hero.name}: Второе дыхание +{healed} HP, {hp}"


def _tireless(hero, ctx, request):
    temp = tireless_temp(hero, ctx.registry, ctx.rng)
    return {"temp_hp": temp}, f"{hero.name}: Неутомимость, временные HP {temp}"


def _wholeness(hero, ctx, request):
    creature = hero.creature
    if creature.hp_current >= creature.hp_max:
        return Invalid(code="full_hp", message="герой здоров: лечить нечего"), None
    healed = wholeness_heal(hero, ctx.registry, ctx.rng)
    hp = f"{creature.hp_current}/{creature.hp_max}"
    return {"healed": healed}, f"{hero.name}: Целостность тела +{healed} HP, {hp}"


def _lay_target(ctx, target):
    # цель Наложения рук: (кто, его creature) или Invalid
    if target in (None, "", "hero"):
        return (ctx.hero, ctx.hero.creature), None
    npc = ctx.bundle.world.npcs.get(target)
    if npc is None:
        return None, Invalid(
            code="unknown_npc", message=f"нет NPC {target!r}" + allowed(ctx.bundle.world.npcs)
        )
    near = npc.status == "alive" and npc.location_id == ctx.hero.location_id
    if not near or npc.creature is None:
        return None, Invalid(
            code="bad_target", message=f"{npc.name} не рядом, не жив или без здоровья"
        )
    return (npc, npc.creature), None


def _lay_problem(request, pool, creature):
    # почему Наложение рук на эту цель нельзя; None -- можно
    poisoned = any(c.id == "poisoned" for c in creature.conditions)
    amount = request.amount
    checks = (
        (request.cure and not poisoned, "not_poisoned", "цель не отравлена"),
        (request.cure and pool.current < LAY_CURE_COST, "no_uses", "в запасе меньше 5 очков"),
        (not request.cure and amount < 0, "bad_amount", "очков > 0"),
        (not request.cure and amount > pool.current,
         "not_enough", f"в запасе только {pool.current} очков"),
        (not request.cure and creature.hp_current >= creature.hp_max,
         "full_hp", "цель здорова: лечить нечего"),
    )
    for failed, code, message in checks:
        if failed:
            return Invalid(code=code, message=message)
    return None


def _lay_on_hands(hero, ctx, request):
    who, problem = _lay_target(ctx, request.target)
    if problem is not None:
        return problem, None
    owner, creature = who
    pool = hero.creature.resources["lay_on_hands"]
    problem = _lay_problem(request, pool, creature)
    if problem is not None:
        return problem, None
    if request.cure:
        lay_on_hands_cure(pool, creature)
        return {"cured": "poisoned"}, f"{hero.name}: Наложение рук — {owner.name} не отравлен"
    amount = request.amount or pool.current
    healed = lay_on_hands_heal(pool, creature, amount)
    hp = f"{creature.hp_current}/{creature.hp_max}"
    return {"healed": healed}, f"{hero.name}: Наложение рук +{healed} → {owner.name}, {hp}"


# умения, которые применяются вне боя запросом use_feature
OUT_OF_COMBAT = {
    "second_wind": _second_wind, "tireless": _tireless, "lay_on_hands": _lay_on_hands,
    "wholeness_of_body": _wholeness,
}


def use_feature(ctx, request):
    problem = refusal(ctx, request.feature_id)
    if problem is not None:
        return problem
    result, line = OUT_OF_COMBAT[request.feature_id](ctx.hero, ctx, request)
    if isinstance(result, Invalid):
        return result
    return Decision(
        status="accepted", result={"feature_id": request.feature_id, **result}, log=[line]
    )


def refusal(ctx, feature_id):
    # почему умение нельзя применить вне боя; None -- можно
    hero = ctx.hero
    pool = hero.creature.resources.get(feature_id)
    checks = (
        (hero.status == "dead", "hero_dead", "герой мёртв и не применяет умений"),
        (
            ctx.bundle.session.active_combat is not None,
            "in_combat", "в бою умения применяются пунктами меню боя",
        ),
        (
            feature_id not in OUT_OF_COMBAT, "unknown_feature",
            f"умение {feature_id!r} не применяется вне боя" + allowed(OUT_OF_COMBAT),
        ),
        (
            feature_id not in hero_feature_ids(hero, ctx.registry),
            "no_feature", f"у героя нет умения {feature_id!r}",
        ),
        (pool is None or pool.current < 1, "no_uses", "заряды умения кончились: нужен отдых"),
    )
    for failed, code, message in checks:
        if failed:
            return Invalid(code=code, message=message)
    return None
