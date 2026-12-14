from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.hints import allowed
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.feature_use import second_wind_heal, tireless_temp


def _second_wind(hero, ctx):
    healed = second_wind_heal(hero, ctx.registry, ctx.rng)
    hp = f"{hero.creature.hp_current}/{hero.creature.hp_max}"
    return {"healed": healed}, f"{hero.name}: Второе дыхание +{healed} HP, {hp}"


def _tireless(hero, ctx):
    temp = tireless_temp(hero, ctx.registry, ctx.rng)
    return {"temp_hp": temp}, f"{hero.name}: Неутомимость, временные HP {temp}"


# умения, которые применяются вне боя запросом use_feature
OUT_OF_COMBAT = {"second_wind": _second_wind, "tireless": _tireless}


def use_feature(ctx, request):
    problem = refusal(ctx, request.feature_id)
    if problem is not None:
        return problem
    result, line = OUT_OF_COMBAT[request.feature_id](ctx.hero, ctx)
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
