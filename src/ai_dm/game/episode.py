"""Режиссёр серий на границе главы (шаг Р3.5): вызов и применение к рабочей копии."""

from ai_dm.llm.errors import LlmError
from ai_dm.master.session import TurnFailed
from ai_dm.state.memory import add_entry

OUTCOME_WORDS = {"achieved": "достиг", "abandoned": "отказался", "changed": "желание изменилось"}
# исход для игрока (решение 9 Р3.7): (мужской род, женский род)
FINALE_WORDS = {
    "achieved": ("достиг желаемого", "достигла желаемого"),
    "abandoned": ("отказался от желания", "отказалась от желания"),
    "changed": ("желание изменилось", "желание изменилось"),
}


def finale_line(season, npc) -> str:
    # строка ленты о финале сезона: «Сезон N: <имя> — <исход>»; род -- по полу главного НПС
    name = season.lead_npc_id if npc is None else npc.name
    female = npc is not None and npc.gender == "female"
    word = FINALE_WORDS[season.outcome][female]
    return f"Сезон {season.number}: {name} — {word}"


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
        old = work.world.season
        apply_episode(work, ctx)
        review = ctx.episode_review
        if review is not None and review.outcome != "none":
            closed = old.model_copy(update={"outcome": review.outcome})
            result.season_closed = finale_line(closed, work.world.npcs.get(old.lead_npc_id))
        return ctx.episode_brief

    return direct
