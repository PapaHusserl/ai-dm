"""Запросы режиссёра (режим direct_episode, Р3): результат в контексте, сейв не меняют."""

from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.rules import season as rules


def current_season(ctx):
    # сезон для review: копия мирового, чтобы разбор не менял рабочую копию до границы главы
    season = ctx.bundle.world.season
    return None if season is None else season.model_copy(deep=True)


def episode_review(ctx, request):
    if ctx.season_plan is not None:
        return Invalid(code="order", message="episode_review -- до season_plan в том же ответе.")
    season = current_season(ctx)
    problem = rules.review_problem(ctx.bundle.world, season, request, ctx.cfg.season)
    if problem:
        return Invalid(code="bad_review", message=problem)
    rules.apply_review(season, request)
    ctx.episode_review = request
    ctx.season_after = season
    return Decision(status="accepted", log=[f"Разбор серии {season.episodes} принят"])


def season_plan(ctx, request):
    world = ctx.bundle.world
    review = ctx.episode_review
    resolving = review is not None and review.outcome is not None
    problem = rules.plan_problem(world, request, ctx.cfg.season, resolving=resolving)
    if problem:
        return Invalid(code="bad_plan", message=problem)
    ctx.season_plan = request
    ctx.season_after = rules.open_season(world, request, world.clock.now_s)
    return Decision(status="accepted", log=[f"Сезон {ctx.season_after.number} открыт"])


def episode_brief(ctx, request):
    season = ctx.season_after if ctx.season_after is not None else ctx.bundle.world.season
    problem = rules.brief_problem(ctx.bundle.world, season, request)
    if problem:
        return Invalid(code="bad_brief", message=problem)
    ctx.episode_brief = rules.make_brief(request)
    return Decision(status="accepted", log=[f"Бриф серии ({request.kind}) принят"])
