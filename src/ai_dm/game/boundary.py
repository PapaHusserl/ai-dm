from ai_dm.core.clock import DAY
from ai_dm.core.rng import Rng
from ai_dm.game.episode import director_step
from ai_dm.game.mood_fold import fold_mood
from ai_dm.game.scene import close_scene, ensure_chapter, scene_npc_ids, start_scene
from ai_dm.llm.errors import LlmError
from ai_dm.master.session import TurnFailed, soft_failure
from ai_dm.persistence.store import save_auto
from ai_dm.rules import reprisal
from ai_dm.state.memory import ChapterSummary, SceneSummary
from ai_dm.state.session import ChapterState
from ai_dm.world_sim import nudge, pending, tick, triggers, verdicts

# метка репорта: выжимка пришла не от первичной модели summarizer (до #22 -- refusal_fallback)
BACKUP_TAG = "summarizer_backup"


class BoundaryResult:
    def __init__(self, bundle):
        self.bundle = bundle
        # (номер, название) закрытой главы
        self.chapter_closed = None
        # тексты доставленных закадровых заметок
        self.notices = []
        # строки срока, наступившего при закрытии сцены (ставит run)
        self.lines = []
        self.error = None
        # run_id вызова world на границе (None -- вызова не было): по нему ход помечается в журнале
        self.world_run_id = None
        # run_id вызова summarizer на границе (None -- вызова не было)
        self.summary_run_id = None
        # роль, на которой оборвалась граница ("summarizer"), иначе None
        self.failed_role = None
        # метки репорта от запросов world на границе (limit-exceeded, invalid-death)
        self.report_tags = []
        # run_id вызова director на границе (None -- вызова не было)
        self.director_run_id = None
        # строка ленты о финале сезона (None -- сезон на границе не разрешён)
        self.season_closed = None


def close_boundary(bundle, cfg, reason) -> list[str]:
    # шаг 1: закрытие сцены; граница не завершена (выжимку пишет summarize_scene);
    # строки ленты о сроках, наступивших при закрытии
    ensure_chapter(bundle)
    lines = close_scene(bundle, reason, cfg)
    bundle.session.boundary_pending = True
    return lines


def boundary_lines(chapter_closed, offscreen, season_closed=None) -> list[str]:
    # строки для игрока: закрытая глава, финал сезона и закадровый блок
    # (пусто, если доставлять нечего)
    lines = []
    if chapter_closed is not None:
        number, title = chapter_closed
        lines.append(f"Глава {number}: {title}" if title else f"Глава {number} закончена.")
    if season_closed is not None:
        lines.append(season_closed)
    if offscreen:
        lines.append("За кадром:")
        lines += [f"— {text}" for text in offscreen]
    return lines


def fallback_summary(work, scene) -> str:
    # запасная выжимка без роли summarizer (тесты, инструменты): подсказка нарратора или строка
    if scene.summary:
        return scene.summary
    number = scene.id.removeprefix("scene_")
    place = work.world.locations.get(scene.location_id)
    name = scene.location_id if place is None else place.name
    return f"Сцена {number}: {name}, {work.world.clock.to_date()}"


def summarize_scene(work, cfg, registry, summarizer, run_id, result) -> None:
    # шаг 1 на копии: выжимка закрытой сцены в память; сбой summarizer -- исключение наверх
    chapter = ensure_chapter(work)
    scene = work.session.current_scene
    if any(s.id == scene.id for s in work.memory.scenes):
        # выжимка уже записана (граница, начатая до этапа 4)
        return
    if summarizer is None:
        title = scene.title
        text = fallback_summary(work, scene)
        source = "fallback"
    else:
        result.summary_run_id = run_id
        try:
            ctx, fell = summarizer.try_scene(work, registry, cfg, run_id)
        except (TurnFailed, LlmError):
            result.failed_role = "summarizer"
            raise
        if fell:
            result.report_tags.append(BACKUP_TAG)
        if ctx is None:
            title = scene.title
            text = fallback_summary(work, scene)
            source = "fallback"
        else:
            # название нарратора важнее
            title = scene.title or ctx.summary_title
            text = ctx.summary_text
            source = "summarizer"
            result.report_tags += ctx.marks
    # world видит закрытую сцену с итоговой выжимкой
    scene.summary = text
    scene.title = title
    work.memory.scenes.append(
        SceneSummary(
            id=scene.id, chapter_id=chapter.id, title=title, summary=text,
            at_s=work.world.clock.now_s, source=source,
        )
    )


def tick_days(work, cfg, registry) -> None:
    # ход мира по дням: смертность, события, старость (rng бандла, состояние пишется обратно)
    rng = Rng.from_state(work.world.rng)
    tick.tick_days(work, rng, cfg, registry)
    work.world.rng = rng.state


def reprisals(work, cfg, registry, result) -> None:
    # созревание ответов противника (rng мира, как tick_days); строки отладки -- в ленту границы
    rng = Rng.from_state(work.world.rng)
    result.lines += reprisal.ripen(work, cfg, rng)
    work.world.rng = rng.state


def check_triggers(work, cfg, registry):
    # структурные триггеры: сработавшие и кандидаты для world
    return triggers.check(work, cfg)


def call_world(work, cfg, registry, check, world, run_id, result) -> None:
    # один пакетный вызов world по кандидатам; без кандидатов или без сессии world -- вызова нет;
    # мягкий сбой world (отказ, невалидные ответы, сеть) -- пропуск: граница идёт дальше
    if world is None:
        return
    # отложенные act прошлых границ (BACKLOG 46) идут в этот вызов вместе с новыми
    candidates = pending.take_acts(work, check.candidates)
    sim = work.world.sim
    day = work.world.clock.now_s // DAY
    calls_today = sim.world_calls_today if sim.world_calls_day == day else 0
    limit = world.max_calls_per_day
    if limit > 0 and calls_today >= limit:
        # потолок: нарративные проверки откладываются до следующей границы, структурные then идут
        candidates = [c for c in candidates if c.kind == "act"]
    if not candidates:
        return
    sim.world_calls_day = day
    sim.world_calls_today = calls_today + 1
    result.world_run_id = run_id
    try:
        ctx = world.run(work, registry, cfg, candidates, run_id)
    except TurnFailed as error:
        if not soft_failure(error):
            raise
        # мягкий сбой: world на этой границе пропущен; причина -- в записи журнала;
        # сработавшие act ждут следующей границы, если по ним ничего не применилось (откатов нет)
        pending.stash_unapplied(work, candidates, error.applied_refs)
        result.report_tags.append("world_skipped")
        return
    verdicts.apply_verdicts(work, candidates, ctx.verdicts or {})
    result.report_tags += ctx.marks


def update_nudge(work, cfg, check) -> None:
    # подталкивание к основной линии; кандидаты ступени 3 и пометки идут в check.candidates
    nudge.step(work, check)


def concat_chapter(work, chapter) -> tuple[str, str]:
    # запасная выжимка главы: склейка выжимок сцен
    texts = [s.summary for s in work.memory.scenes if s.chapter_id == chapter.id and s.summary]
    return chapter.title, " ".join(texts)


def close_chapter(
    work, cfg, registry, summarizer, run_id, result, direct=None
) -> tuple[int, str] | None:
    # шаг 3: глава закрыта -- свёртка summarizer (выжимка главы и новый game_summary);
    # без summarizer (тесты, инструменты) -- склейка выжимок сцен, game_summary не меняется;
    # режиссёр разбирает закрытую главу, его бриф -- новой главе
    chapter = ensure_chapter(work)
    if chapter.closed_reason is None and chapter.scene_count >= cfg.scene.max_per_chapter:
        chapter.closed_reason = "scene_limit"
    if chapter.closed_reason is None:
        return None
    ctx = None
    if summarizer is not None:
        result.summary_run_id = run_id
        try:
            ctx, fell = summarizer.try_chapter(work, registry, cfg, run_id)
        except (TurnFailed, LlmError):
            result.failed_role = "summarizer"
            raise
        if fell:
            result.report_tags.append(BACKUP_TAG)
    if ctx is None:
        title, text = concat_chapter(work, chapter)
        source = "concat"
    else:
        # название нарратора важнее
        title = chapter.title or ctx.chapter_title_new
        text = ctx.chapter_text
        source = "summarizer"
        work.memory.game_summary = ctx.game_text
        work.memory.game_summary_chapter = chapter.number
        result.report_tags += ctx.marks
    work.memory.chapters.append(
        ChapterSummary(
            id=chapter.id, number=chapter.number, title=title, summary=text, source=source,
            at_s=work.world.clock.now_s,
        )
    )
    for hero in work.heroes:
        hero.divine.intervention_chapter = None
    closed = (chapter.number, title)
    brief = None if direct is None else direct(work)
    work.session.current_chapter = ChapterState(
        id=f"ch_{chapter.number + 1}", number=chapter.number + 1,
        started_at_s=work.world.clock.now_s, brief=brief,
    )
    return closed


def brief_open_chapter(work, direct) -> None:
    # глава не закрыта и без брифа (новый мир, старый сейв, прошлый сбой) -- бриф ей же
    chapter = work.session.current_chapter
    if chapter.brief is None:
        chapter.brief = direct(work)


def deliver_notices(work) -> list[str]:
    now = work.world.clock.now_s
    texts = []
    left = []
    for notice in work.world.notices:
        if notice.deliver_at_s <= now and notice.visibility != "hidden":
            texts.append(notice.text)
        else:
            left.append(notice)
    work.world.notices = left
    return texts


def finish_boundary(
    bundle, cfg, registry, world=None, run_id=None, summarizer=None, director=None
) -> BoundaryResult:
    # шаги 2-4: на копии; сбой -- бандл остаётся как был, boundary_pending=True;
    # world -- WorldSession (None: вызова роли world нет), summarizer -- SummarizerSession
    # (None: запасная выжимка), director -- DirectorSession (None: без брифа и сезона),
    # run_id -- id границы, общий для вызовов ролей
    work = bundle.model_copy(deep=True)
    result = BoundaryResult(bundle)
    try:
        present = scene_npc_ids(work)
        summarize_scene(work, cfg, registry, summarizer, run_id, result)
        fold_mood(work)
        tick_days(work, cfg, registry)
        reprisals(work, cfg, registry, result)
        check = check_triggers(work, cfg, registry)
        # до вызова world: кандидат ступени 3 отдаётся ему в этом же вызове
        update_nudge(work, cfg, check)
        call_world(work, cfg, registry, check, world, run_id, result)
        direct = director_step(cfg, registry, director, run_id, result)
        result.chapter_closed = close_chapter(
            work, cfg, registry, summarizer, run_id, result, direct
        )
        if result.chapter_closed is None:
            brief_open_chapter(work, direct)
        work.session.boundary_pending = False
        start_scene(work, npcs_before=present)
        # scene_count считает сцены главы, включая текущую
        work.session.current_chapter.scene_count += 1
        result.notices = deliver_notices(work)
    except (TurnFailed, LlmError) as error:
        result.chapter_closed = None
        result.season_closed = None
        result.notices = []
        result.lines = []
        result.error = f"{type(error).__name__}: {error}"
        return result
    result.bundle = work
    return result


def run(
    bundle, cfg, registry, reason, *, saves_root, saved_at, world=None, run_id=None,
    summarizer=None, director=None,
) -> BoundaryResult:
    lines = close_boundary(bundle, cfg, reason)
    save_auto(saves_root, bundle, saved_at=saved_at, cfg=cfg)
    done = finish_boundary(bundle, cfg, registry, world, run_id, summarizer, director)
    done.lines = lines + done.lines
    return done
