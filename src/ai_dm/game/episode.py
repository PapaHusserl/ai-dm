"""Режиссёр серий на границе главы (шаг Р3.5): вызов и применение к рабочей копии."""

from ai_dm.llm.errors import LlmError
from ai_dm.master.session import TurnFailed
from ai_dm.state.memory import add_entry

OUTCOME_WORDS = {"achieved": "достиг", "abandoned": "отказался", "changed": "желание изменилось"}


def apply_episode(bundle, ctx) -> None:
    # итог режиссёра в мир (граница главы): финал прошлого сезона и открытие нового -- в хронику;
    # пустая мечта главного НПС нового сезона -- его желание
    world = bundle.world
    review = ctx.episode_review
    if review is not None and review.outcome != "none":
        old = world.season
        word = OUTCOME_WORDS[review.outcome]
        add_entry(
            bundle, "season", f"Сезон {old.number} завершён: {old.desire} — {word}",
            refs=[old.lead_npc_id],
        )
    if ctx.season_after is not None:
        world.season = ctx.season_after
    if ctx.season_plan is None:
        return
    season = world.season
    world.season_seq = season.number
    lead = world.npcs[season.lead_npc_id]
    if not lead.dream:
        lead.dream = season.desire
    add_entry(
        bundle, "season", f"Открыт сезон {season.number}: {season.desire}",
        refs=[season.lead_npc_id],
    )


def director_step(cfg, registry, director, run_id, result):
    # шаг режиссёра на рабочей копии: бриф серии по текущей главе (закрытой или без брифа), сезон --
    # сразу в мир; без режиссёра -- None; мягкий сбой -- метка director_skipped и None,
    # жёсткий -- исключение наверх
    def direct(work):
        if director is None:
            return None
        result.director_run_id = run_id
        try:
            ctx, fell = director.try_episode(work, registry, cfg, run_id)
        except (TurnFailed, LlmError):
            result.failed_role = "director"
            raise
        if fell:
            result.report_tags.append("director_skipped")
            return None
        apply_episode(work, ctx)
        return ctx.episode_brief

    return direct
