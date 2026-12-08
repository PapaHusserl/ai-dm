# Р3.5 (docs/plan-r3.md, п. 5): режиссёр на границе главы. Критерии 1-7: finish_boundary / run /
# apply_episode с фейковым режиссёром (try_episode), без модели.
from types import SimpleNamespace

import pytest
from protocol_kit import make_bundle

from ai_dm.game.boundary import finish_boundary, run
from ai_dm.master.session import TurnFailed
from ai_dm.state.season import EpisodeBrief, Gun, Season
from ai_dm.state.session import ChapterState

DESIRE = "вернуть имя"


def brief(goal="найти след"):
    return EpisodeBrief(kind="story", goal=goal, done_when="след найден")


def season(number=1, desire=DESIRE, lead="aldric", outcome=None):
    return Season(
        number=number, lead_npc_id=lead, desire=desire, guns=[Gun(id="g1", text="нож")],
        outcome=outcome,
    )


def episode_ctx(brief_=None, season_after=None, season_plan=None, review=None):
    return SimpleNamespace(
        episode_brief=brief() if brief_ is None else brief_, season_after=season_after,
        season_plan=season_plan, episode_review=review,
    )


class FakeDirector:
    # try_episode как у DirectorSession; запоминает, что режиссёр увидел в рабочей копии
    def __init__(self, ctx=None, fell=False, error=None):
        self.ctx = episode_ctx() if ctx is None and not fell else ctx
        self.fell = fell
        self.error = error
        self.calls = []

    def try_episode(self, work, registry, cfg, run_id):
        chapter = work.session.current_chapter
        self.calls.append(SimpleNamespace(
            chapter=chapter.model_copy(deep=True), run_id=run_id, work=work,
            chapters=[c.model_copy(deep=True) for c in work.memory.chapters],
        ))
        if self.error is not None:
            raise self.error
        return self.ctx, self.fell


def chapter_bundle(registry, number=1, closed_reason=None, brief_=None, count=1):
    bundle = make_bundle(registry)
    bundle.session.current_chapter = ChapterState(
        id=f"ch_{number}", number=number, started_at_s=0, scene_count=count,
        closed_reason=closed_reason, brief=brief_,
    )
    return bundle


def closing_bundle(registry, **kwargs):
    return chapter_bundle(registry, closed_reason="end_chapter", **kwargs)


def entries(bundle):
    return [(e.kind, e.text, e.refs) for e in bundle.chronicle.entries]


# критерий 1: director=None

def test_finish_boundary_without_director_leaves_brief_empty_on_new_chapter(registry, cfg):
    done = finish_boundary(closing_bundle(registry), cfg, registry)
    assert done.error is None
    assert done.bundle.session.current_chapter.number == 2
    assert done.bundle.session.current_chapter.brief is None


def test_finish_boundary_without_director_leaves_season_empty(registry, cfg):
    done = finish_boundary(closing_bundle(registry), cfg, registry)
    assert done.bundle.world.season is None
    assert done.bundle.world.season_seq == 0
    assert done.bundle.chronicle.entries == []


def test_finish_boundary_without_director_has_no_run_id_and_no_tags(registry, cfg):
    done = finish_boundary(closing_bundle(registry), cfg, registry)
    assert done.director_run_id is None
    assert done.report_tags == []


def test_finish_boundary_without_director_keeps_open_chapter_without_brief(registry, cfg):
    done = finish_boundary(chapter_bundle(registry), cfg, registry)
    assert done.bundle.session.current_chapter.number == 1
    assert done.bundle.session.current_chapter.brief is None


def test_run_without_director_gives_no_brief_run_id_or_tags(registry, cfg, tmp_path):
    done = run(
        closing_bundle(registry), cfg, registry, "end_chapter", saves_root=tmp_path,
        saved_at="2026-01-01T12:00:00+00:00",
    )
    assert done.director_run_id is None
    assert done.report_tags == []
    assert done.bundle.session.current_chapter.brief is None


# критерий 2: глава закрыта

def test_director_sees_closed_chapter_number_and_reason(registry, cfg):
    director = FakeDirector()
    finish_boundary(closing_bundle(registry, number=3), cfg, registry, director=director)
    seen = director.calls[0].chapter
    assert (seen.number, seen.closed_reason) == (3, "end_chapter")


def test_director_sees_summary_of_closed_chapter(registry, cfg):
    director = FakeDirector()
    bundle = closing_bundle(registry, number=2)
    bundle.session.current_chapter.title = "Дорога"
    finish_boundary(bundle, cfg, registry, director=director)
    chapters = director.calls[0].chapters
    assert [(c.number, c.title) for c in chapters] == [(2, "Дорога")]


def test_director_sees_previous_brief_of_closed_chapter(registry, cfg):
    director = FakeDirector()
    bundle = closing_bundle(registry, brief_=brief("старая цель"))
    finish_boundary(bundle, cfg, registry, director=director)
    assert director.calls[0].chapter.brief.goal == "старая цель"


def test_director_brief_goes_to_new_chapter(registry, cfg):
    director = FakeDirector(episode_ctx(brief("новая цель")))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    chapter = done.bundle.session.current_chapter
    assert chapter.number == 2
    assert chapter.brief.goal == "новая цель"


def test_director_is_called_once_per_closed_chapter(registry, cfg):
    director = FakeDirector()
    finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert len(director.calls) == 1


def test_director_gets_boundary_run_id(registry, cfg):
    director = FakeDirector()
    finish_boundary(closing_bundle(registry), cfg, registry, run_id="bnd-7", director=director)
    assert director.calls[0].run_id == "bnd-7"


def test_director_gets_registry_of_boundary(registry, cfg):
    director = FakeDirector()
    director.try_episode = lambda work, reg, cfg_, run_id: setattr(director, "reg", reg) or (
        episode_ctx(), False)
    finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert director.reg is registry


def test_summarizer_gets_registry_of_boundary(registry, cfg):
    seen = []

    class FakeSummarizer:
        def try_scene(self, work, reg, cfg_, run_id):
            return None, False

        def try_chapter(self, work, reg, cfg_, run_id):
            seen.append(reg)
            ctx = SimpleNamespace(
                chapter_title_new="т", chapter_text="текст", game_text="игра", marks=[],
            )
            return ctx, False

    finish_boundary(closing_bundle(registry), cfg, registry, summarizer=FakeSummarizer())
    assert seen == [registry]


def test_director_works_on_copy_not_on_saved_bundle(registry, cfg):
    director = FakeDirector()
    bundle = closing_bundle(registry)
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert director.calls[0].work is not bundle
    assert director.calls[0].work is done.bundle


def test_run_passes_director_to_finish_boundary(registry, cfg, tmp_path):
    director = FakeDirector(episode_ctx(brief("из run")))
    done = run(
        closing_bundle(registry), cfg, registry, "end_chapter", saves_root=tmp_path,
        saved_at="2026-01-01T12:00:00+00:00", run_id="bnd-5", director=director,
    )
    assert done.bundle.session.current_chapter.brief.goal == "из run"
    assert done.director_run_id == "bnd-5"


# критерий 3: глава не закрыта

def test_director_sees_open_chapter_without_close_reason(registry, cfg):
    director = FakeDirector()
    finish_boundary(chapter_bundle(registry, number=1), cfg, registry, director=director)
    seen = director.calls[0].chapter
    assert (seen.number, seen.closed_reason) == (1, None)


def test_open_chapter_gets_brief_on_itself(registry, cfg):
    director = FakeDirector(episode_ctx(brief("для текущей")))
    done = finish_boundary(chapter_bundle(registry), cfg, registry, director=director)
    chapter = done.bundle.session.current_chapter
    assert chapter.number == 1
    assert chapter.brief.goal == "для текущей"


def test_open_chapter_with_brief_does_not_call_director(registry, cfg):
    director = FakeDirector()
    bundle = chapter_bundle(registry, brief_=brief("есть"))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert director.calls == []
    assert done.bundle.session.current_chapter.brief.goal == "есть"


def test_open_chapter_with_brief_has_no_director_run_id(registry, cfg):
    bundle = chapter_bundle(registry, brief_=brief("есть"))
    done = finish_boundary(bundle, cfg, registry, run_id="bnd-1", director=FakeDirector())
    assert done.director_run_id is None


def test_director_run_id_is_boundary_run_id_when_called(registry, cfg):
    done = finish_boundary(
        chapter_bundle(registry), cfg, registry, run_id="bnd-9", director=FakeDirector()
    )
    assert done.director_run_id == "bnd-9"


# критерий 4: применение

def test_season_after_goes_to_world(registry, cfg):
    new = season()
    director = FakeDirector(episode_ctx(season_after=new, season_plan=object()))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.bundle.world.season == new


def test_season_plan_sets_season_seq_to_number(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(number=3), season_plan=object()))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.bundle.world.season_seq == 3


def test_season_plan_fills_empty_dream_of_lead(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    bundle = closing_bundle(registry)
    assert bundle.world.npcs["aldric"].dream == ""
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.world.npcs["aldric"].dream == DESIRE


def test_season_plan_keeps_non_empty_dream_of_lead(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    bundle = closing_bundle(registry)
    bundle.world.npcs["aldric"].dream = "своя мечта"
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.world.npcs["aldric"].dream == "своя мечта"


def test_season_plan_does_not_touch_dream_of_other_npcs(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.bundle.world.npcs["grakh"].dream == ""


def test_season_plan_writes_chronicle_entry_with_lead_ref(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(number=2), season_plan=object()))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert entries(done.bundle) == [("season", f"Открыт сезон 2: {DESIRE}", ["aldric"])]


def test_season_plan_chronicle_entry_has_world_time(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    bundle = closing_bundle(registry)
    bundle.world.clock.now_s = 4000
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.chronicle.entries[0].at_s == done.bundle.world.clock.now_s


def test_review_without_plan_updates_season_without_seq_or_chronicle(registry, cfg):
    old = season()
    bundle = closing_bundle(registry)
    bundle.world.season = old
    bundle.world.season_seq = 1
    after = old.model_copy(update={"episodes": 1, "progress": 2})
    review = SimpleNamespace(outcome="none")
    director = FakeDirector(episode_ctx(season_after=after, review=review))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.world.season == after
    assert done.bundle.world.season_seq == 1
    assert done.bundle.chronicle.entries == []


def test_brief_without_season_change_keeps_season_none(registry, cfg):
    director = FakeDirector(episode_ctx())
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.bundle.world.season is None
    assert done.bundle.chronicle.entries == []


def test_saved_bundle_is_not_changed_by_apply(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    bundle = closing_bundle(registry)
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle is not bundle
    assert bundle.world.season is None
    assert bundle.chronicle.entries == []
    assert bundle.world.npcs["aldric"].dream == ""


# критерий 5: финал сезона

@pytest.mark.parametrize(
    ("outcome", "word"),
    [("achieved", "достиг"), ("abandoned", "отказался"), ("changed", "желание изменилось")],
)
def test_review_outcome_writes_final_chronicle_entry(registry, cfg, outcome, word):
    old = season(number=2, desire="отомстить")
    bundle = closing_bundle(registry)
    bundle.world.season = old
    bundle.world.season_seq = 2
    resolved = old.model_copy(update={"outcome": outcome})
    review = SimpleNamespace(outcome=outcome)
    director = FakeDirector(episode_ctx(season_after=resolved, review=review))
    done = finish_boundary(bundle, cfg, registry, director=director)
    expected = ("season", f"Сезон 2 завершён: отомстить — {word}", ["aldric"])
    assert entries(done.bundle) == [expected]
    assert done.bundle.world.season.outcome == outcome


def test_review_outcome_none_writes_no_chronicle_entry(registry, cfg):
    old = season()
    bundle = closing_bundle(registry)
    bundle.world.season = old
    director = FakeDirector(episode_ctx(season_after=old, review=SimpleNamespace(outcome="none")))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.chronicle.entries == []


def test_review_outcome_with_plan_writes_final_then_opening(registry, cfg):
    old = season(number=1, desire="старое")
    bundle = closing_bundle(registry)
    bundle.world.season = old
    bundle.world.season_seq = 1
    new = season(number=2, desire="новое", lead="grakh")
    director = FakeDirector(episode_ctx(
        season_after=new, season_plan=object(), review=SimpleNamespace(outcome="achieved"),
    ))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert entries(done.bundle) == [
        ("season", "Сезон 1 завершён: старое — достиг", ["aldric"]),
        ("season", "Открыт сезон 2: новое", ["grakh"]),
    ]


def test_review_outcome_with_plan_opens_new_season_and_seq(registry, cfg):
    old = season(number=1)
    bundle = closing_bundle(registry)
    bundle.world.season = old
    bundle.world.season_seq = 1
    new = season(number=2, desire="новое", lead="grakh")
    director = FakeDirector(episode_ctx(
        season_after=new, season_plan=object(), review=SimpleNamespace(outcome="changed"),
    ))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.bundle.world.season == new
    assert done.bundle.world.season_seq == 2
    assert done.bundle.world.npcs["grakh"].dream == "новое"


# критерий 6: сбои

def test_soft_failure_adds_director_skipped_tag(registry, cfg):
    done = finish_boundary(
        closing_bundle(registry), cfg, registry, director=FakeDirector(fell=True)
    )
    assert "director_skipped" in done.report_tags
    assert done.error is None


def test_soft_failure_leaves_new_chapter_without_brief(registry, cfg):
    done = finish_boundary(
        closing_bundle(registry), cfg, registry, director=FakeDirector(fell=True)
    )
    chapter = done.bundle.session.current_chapter
    assert (chapter.number, chapter.brief) == (2, None)


def test_soft_failure_keeps_season_and_chronicle(registry, cfg):
    old = season()
    bundle = closing_bundle(registry)
    bundle.world.season = old
    done = finish_boundary(bundle, cfg, registry, director=FakeDirector(fell=True))
    assert done.bundle.world.season == old
    assert done.bundle.chronicle.entries == []


def test_soft_failure_commits_boundary(registry, cfg):
    bundle = closing_bundle(registry)
    bundle.session.boundary_pending = True
    done = finish_boundary(bundle, cfg, registry, director=FakeDirector(fell=True))
    assert done.bundle.session.boundary_pending is False
    assert done.bundle.session.current_scene.id == "scene_2"


def test_soft_failure_still_reports_director_run_id(registry, cfg):
    done = finish_boundary(
        closing_bundle(registry), cfg, registry, run_id="bnd-4",
        director=FakeDirector(fell=True),
    )
    assert done.director_run_id == "bnd-4"


def test_soft_failure_on_open_chapter_tags_and_keeps_no_brief(registry, cfg):
    director = FakeDirector(fell=True)
    done = finish_boundary(chapter_bundle(registry), cfg, registry, director=director)
    assert "director_skipped" in done.report_tags
    assert done.bundle.session.current_chapter.brief is None


def test_next_boundary_calls_director_again_after_soft_failure(registry, cfg):
    # решение 7: пока у главы нет брифа, режиссёр зовётся на каждой границе
    director = FakeDirector(fell=True)
    first = finish_boundary(chapter_bundle(registry), cfg, registry, director=director)
    second = finish_boundary(first.bundle, cfg, registry, director=director)
    assert len(director.calls) == 2
    assert second.bundle.session.current_chapter.brief is None


def test_next_boundary_after_soft_failure_gives_brief_when_director_recovers(registry, cfg):
    first = finish_boundary(
        chapter_bundle(registry), cfg, registry, director=FakeDirector(fell=True)
    )
    second = finish_boundary(
        first.bundle, cfg, registry, director=FakeDirector(episode_ctx(brief("со второго раза")))
    )
    assert second.bundle.session.current_chapter.brief.goal == "со второго раза"
    assert "director_skipped" not in second.report_tags


def test_hard_failure_rolls_boundary_back(registry, cfg):
    bundle = closing_bundle(registry)
    bundle.session.boundary_pending = True
    before = bundle.model_dump_json()
    director = FakeDirector(error=TurnFailed("fatal", "сбой"))
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.error is not None
    assert done.bundle is bundle
    assert bundle.model_dump_json() == before
    assert bundle.session.boundary_pending is True


def test_hard_failure_names_director_as_failed_role(registry, cfg):
    director = FakeDirector(error=TurnFailed("fatal", "сбой"))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.failed_role == "director"
    assert done.chapter_closed is None
    assert "director_skipped" not in done.report_tags


def test_hard_failure_on_open_chapter_names_director(registry, cfg):
    director = FakeDirector(error=TurnFailed("fatal", "сбой"))
    done = finish_boundary(chapter_bundle(registry), cfg, registry, director=director)
    assert done.failed_role == "director"
    assert done.error is not None


# критерий 7: director_run_id

def test_director_run_id_is_set_even_when_hard_failure(registry, cfg):
    director = FakeDirector(error=TurnFailed("fatal", "сбой"))
    done = finish_boundary(
        closing_bundle(registry), cfg, registry, run_id="bnd-2", director=director
    )
    assert done.director_run_id == "bnd-2"


# Р3.7, критерии 1 и 3: строка финала сезона для ленты (BoundaryResult.season_closed)

def resolving_director(outcome, old=None, new=None, plan=None):
    old = season(number=2, desire="отомстить") if old is None else old
    after = old.model_copy(update={"outcome": outcome}) if new is None else new
    return old, FakeDirector(episode_ctx(
        season_after=after, season_plan=plan, review=SimpleNamespace(outcome=outcome),
    ))


def resolve(registry, cfg, outcome, mutate=None, **kwargs):
    old, director = resolving_director(outcome, **kwargs)
    bundle = closing_bundle(registry)
    bundle.world.season = old
    bundle.world.season_seq = old.number
    if mutate is not None:
        mutate(bundle)
    return finish_boundary(bundle, cfg, registry, director=director)


@pytest.mark.parametrize(
    ("outcome", "line"),
    [
        ("achieved", "Сезон 2: Олдрик — достиг желаемого"),
        ("abandoned", "Сезон 2: Олдрик — отказался от желания"),
        ("changed", "Сезон 2: Олдрик — желание изменилось"),
    ],
)
def test_resolved_season_gives_final_line_with_male_verb(registry, cfg, outcome, line):
    assert resolve(registry, cfg, outcome).season_closed == line


@pytest.mark.parametrize(
    ("outcome", "line"),
    [
        ("achieved", "Сезон 2: Олдрик — достигла желаемого"),
        ("abandoned", "Сезон 2: Олдрик — отказалась от желания"),
        ("changed", "Сезон 2: Олдрик — желание изменилось"),
    ],
)
def test_resolved_season_with_female_lead_gives_female_verb(registry, cfg, outcome, line):
    def make_female(bundle):
        bundle.world.npcs["aldric"].gender = "female"

    assert resolve(registry, cfg, outcome, make_female).season_closed == line


@pytest.mark.parametrize("gender", [None, "male", "other"])
def test_resolved_season_with_non_female_lead_gives_male_verb(registry, cfg, gender):
    def set_gender(bundle):
        bundle.world.npcs["aldric"].gender = gender

    done = resolve(registry, cfg, "achieved", set_gender)
    assert done.season_closed == "Сезон 2: Олдрик — достиг желаемого"


def test_final_line_keeps_name_of_dead_lead(registry, cfg):
    def kill(bundle):
        bundle.world.npcs["aldric"].status = "dead"

    done = resolve(registry, cfg, "abandoned", kill)
    assert done.season_closed == "Сезон 2: Олдрик — отказался от желания"


def test_final_line_uses_npc_id_when_lead_is_not_in_world(registry, cfg):
    def drop(bundle):
        del bundle.world.npcs["aldric"]

    done = resolve(registry, cfg, "achieved", drop)
    assert done.season_closed == "Сезон 2: aldric — достиг желаемого"


def test_final_line_is_about_the_resolved_season_not_the_opened_one(registry, cfg):
    new = season(number=3, desire="новое", lead="grakh")
    done = resolve(registry, cfg, "achieved", new=new, plan=object())
    assert done.season_closed == "Сезон 2: Олдрик — достиг желаемого"
    assert done.bundle.world.season == new


def test_final_line_goes_to_result_for_open_chapter_too(registry, cfg):
    old, director = resolving_director("achieved")
    bundle = chapter_bundle(registry)
    bundle.world.season = old
    done = finish_boundary(bundle, cfg, registry, director=director)
    assert done.season_closed == "Сезон 2: Олдрик — достиг желаемого"


def test_season_continues_gives_no_final_line(registry, cfg):
    old = season()
    bundle = closing_bundle(registry)
    bundle.world.season = old
    director = FakeDirector(episode_ctx(season_after=old, review=SimpleNamespace(outcome="none")))
    assert finish_boundary(bundle, cfg, registry, director=director).season_closed is None


def test_new_season_without_final_gives_no_final_line(registry, cfg):
    director = FakeDirector(episode_ctx(season_after=season(), season_plan=object()))
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=director)
    assert done.season_closed is None


def test_brief_without_review_gives_no_final_line(registry, cfg):
    done = finish_boundary(closing_bundle(registry), cfg, registry, director=FakeDirector())
    assert done.season_closed is None


def test_no_director_gives_no_final_line(registry, cfg):
    assert finish_boundary(closing_bundle(registry), cfg, registry).season_closed is None


def test_soft_failure_gives_no_final_line(registry, cfg):
    bundle = closing_bundle(registry)
    bundle.world.season = season()
    done = finish_boundary(bundle, cfg, registry, director=FakeDirector(fell=True))
    assert done.season_closed is None


def test_hard_failure_of_director_gives_no_final_line(registry, cfg):
    bundle = closing_bundle(registry)
    bundle.world.season = season()
    director = FakeDirector(error=TurnFailed("fatal", "сбой"))
    assert finish_boundary(bundle, cfg, registry, director=director).season_closed is None


def test_hard_failure_after_final_resets_final_line(registry, cfg, monkeypatch):
    from ai_dm.game import boundary

    def broken(work):
        raise TurnFailed("fatal", "сбой")

    monkeypatch.setattr(boundary, "deliver_notices", broken)
    done = resolve(registry, cfg, "achieved")
    assert done.error is not None
    assert done.season_closed is None


def test_final_line_is_in_run_result(registry, cfg, tmp_path):
    old, director = resolving_director("achieved")
    bundle = closing_bundle(registry)
    bundle.world.season = old
    done = run(
        bundle, cfg, registry, "end_chapter", saves_root=tmp_path,
        saved_at="2026-01-01T12:00:00+00:00", director=director,
    )
    assert done.season_closed == "Сезон 2: Олдрик — достиг желаемого"


def test_boundary_lines_put_final_line_after_chapter_before_offscreen():
    from ai_dm.game.boundary import boundary_lines

    lines = boundary_lines((1, "Пролог"), ["упал камень"], "Сезон 1: Олдрик — достиг желаемого")
    assert lines == [
        "Глава 1: Пролог", "Сезон 1: Олдрик — достиг желаемого", "За кадром:", "— упал камень",
    ]


def test_boundary_lines_without_final_are_as_before():
    from ai_dm.game.boundary import boundary_lines

    assert boundary_lines((1, "Пролог"), ["упал камень"]) == [
        "Глава 1: Пролог", "За кадром:", "— упал камень",
    ]
    assert boundary_lines(None, [], None) == []


def test_finale_line_unit():
    from ai_dm.game.episode import finale_line
    from ai_dm.state.world import NPC

    resolved = season(number=4).model_copy(update={"outcome": "achieved"})
    woman = NPC(id="x", name="Ания", means=["связи"], gender="female")
    assert finale_line(resolved, woman) == "Сезон 4: Ания — достигла желаемого"
    assert finale_line(resolved, None) == "Сезон 4: aldric — достиг желаемого"
