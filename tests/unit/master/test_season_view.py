# Р3.6 (docs/plan-r3.md): сезон и бриф серии в памяти рассказчика, wrap_up в состоянии хода.
#   memory_block: без сезона/брифа ключей season/episode нет; открытый сезон -> season (без endings,
#     только заряженные ружья, progress/episodes выводятся и при 0); разрешённый сезон скрыт;
#     бриф текущей главы -> episode (пустые поля не выводятся, npcs с именами, guns с текстом).
#   state_data: wrap_up: true, когда глава не закрыта и до max_per_chapter осталось
#     <= wrap_up_scenes сцен.
#   narrator_rules.md: раздел «Сезон и серия».
import json
from importlib import resources

from master_kit import app_cfg, make_ctx

from ai_dm.master.context import Candidates
from ai_dm.master.prompt import PromptBuilder, draft_plan
from ai_dm.state.season import EpisodeBrief, Gun, Season
from ai_dm.state.session import ChapterState
from ai_dm.state.world import NPC


def rules_text():
    return (resources.files("ai_dm.master") / "prompts" / "narrator_rules.md").read_text(
        encoding="utf-8"
    )


def memory(ctx):
    return json.loads(PromptBuilder(app_cfg()).memory_block(ctx, draft_plan(Candidates())))


def state(ctx):
    return PromptBuilder(app_cfg()).state_data(ctx, "Осматриваюсь.", draft_plan(Candidates()))


def add_npc(ctx, npc_id="mira", name="Мира"):
    ctx.bundle.world.npcs[npc_id] = NPC(id=npc_id, name=name, means=["x"])


def make_season(**fields):
    data = {"number": 2, "lead_npc_id": "mira", "desire": "Вернуть дом"}
    return Season(**{**data, **fields})


def set_chapter(ctx, **fields):
    data = {"id": "ch_1", "number": 1}
    ctx.bundle.session.current_chapter = ChapterState(**{**data, **fields})


# --- без сезона и брифа

def test_memory_without_season_has_no_season_key(registry, cfg):
    assert "season" not in memory(make_ctx(registry, cfg))


def test_memory_without_brief_has_no_episode_key(registry, cfg):
    assert "episode" not in memory(make_ctx(registry, cfg))


def test_memory_keys_without_season_and_brief_are_the_old_ones(registry, cfg):
    assert set(memory(make_ctx(registry, cfg))) == {"game_summary", "chapters", "scenes"}


def test_memory_chapter_without_brief_has_no_episode_key(registry, cfg):
    ctx = make_ctx(registry, cfg)
    set_chapter(ctx)
    assert "episode" not in memory(ctx)


# --- season

def test_season_lead_has_id_and_name(registry, cfg):
    ctx = make_ctx(registry, cfg)
    add_npc(ctx)
    ctx.bundle.world.season = make_season()
    assert memory(ctx)["season"]["lead"] == {"id": "mira", "name": "Мира"}


def test_season_lead_unknown_npc_name_is_id(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season(lead_npc_id="ghost")
    assert memory(ctx)["season"]["lead"] == {"id": "ghost", "name": "ghost"}


def test_season_has_number_desire_obstacles(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season(obstacles=["Долг", "Стража"])
    season = memory(ctx)["season"]
    assert (season["number"], season["desire"], season["obstacles"]) == (
        2, "Вернуть дом", ["Долг", "Стража"],
    )


def test_season_has_progress_and_episodes(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season(progress=3, episodes=4)
    season = memory(ctx)["season"]
    assert (season["progress"], season["episodes"]) == (3, 4)


def test_season_zero_progress_and_episodes_are_shown(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season()
    season = memory(ctx)["season"]
    assert (season["progress"], season["episodes"]) == (0, 0)


def test_season_empty_obstacles_and_guns_are_not_shown(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season()
    season = memory(ctx)["season"]
    assert "obstacles" not in season
    assert "guns" not in season


def test_season_hides_endings(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season(endings=["Тайный финал"])
    data = memory(ctx)
    assert "endings" not in data["season"]
    assert "Тайный финал" not in json.dumps(data, ensure_ascii=False)


def test_season_shows_only_loaded_guns(registry, cfg):
    ctx = make_ctx(registry, cfg)
    guns = [
        Gun(id="g1", text="Ключ"),
        Gun(id="g2", text="Письмо", state="fired"),
        Gun(id="g3", text="Кинжал", state="dropped"),
    ]
    ctx.bundle.world.season = make_season(guns=guns)
    assert memory(ctx)["season"]["guns"] == [{"id": "g1", "text": "Ключ"}]


def test_resolved_season_is_hidden(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.world.season = make_season(outcome="achieved")
    assert "season" not in memory(ctx)


# --- episode

def brief_ctx(registry, cfg, **fields):
    ctx = make_ctx(registry, cfg)
    add_npc(ctx)
    set_chapter(ctx, brief=EpisodeBrief(**{"kind": "story", **fields}))
    return ctx


def test_episode_full_brief(registry, cfg):
    ctx = brief_ctx(
        registry, cfg, hook="Крик ночью", goal="Найти Миру", done_when="Мира найдена",
        tone="тревога", npc_ids=["mira"], a_thread="Пропажа", b_thread="Долг",
    )
    assert memory(ctx)["episode"] == {
        "kind": "story", "hook": "Крик ночью", "goal": "Найти Миру", "done_when": "Мира найдена",
        "tone": "тревога", "npcs": [{"id": "mira", "name": "Мира"}],
        "a_thread": "Пропажа", "b_thread": "Долг",
    }


def test_episode_empty_fields_are_not_shown(registry, cfg):
    ctx = brief_ctx(registry, cfg, kind="respite")
    assert memory(ctx)["episode"] == {"kind": "respite"}


def test_episode_npcs_have_names(registry, cfg):
    ctx = brief_ctx(registry, cfg, npc_ids=["mira", "ghost"])
    assert memory(ctx)["episode"]["npcs"] == [
        {"id": "mira", "name": "Мира"}, {"id": "ghost", "name": "ghost"},
    ]


def test_episode_guns_have_text_from_season(registry, cfg):
    ctx = brief_ctx(registry, cfg, gun_ids=["g1"])
    ctx.bundle.world.season = make_season(guns=[Gun(id="g1", text="Ключ")])
    assert memory(ctx)["episode"]["guns"] == [{"id": "g1", "text": "Ключ"}]


def test_episode_gun_text_empty_without_season(registry, cfg):
    ctx = brief_ctx(registry, cfg, gun_ids=["g1"])
    assert memory(ctx)["episode"]["guns"] == [{"id": "g1", "text": ""}]


def test_episode_shown_with_resolved_season(registry, cfg):
    ctx = brief_ctx(registry, cfg, goal="Цель")
    ctx.bundle.world.season = make_season(outcome="changed")
    data = memory(ctx)
    assert "season" not in data
    assert data["episode"]["goal"] == "Цель"


# --- wrap_up

def limits(ctx):
    return ctx.cfg.scene.max_per_chapter, ctx.cfg.season.wrap_up_scenes


def test_wrap_up_at_boundary(registry, cfg):
    ctx = make_ctx(registry, cfg)
    maximum, wrap = limits(ctx)
    set_chapter(ctx, scene_count=maximum - wrap)
    assert state(ctx)["wrap_up"] is True


def test_wrap_up_absent_before_boundary(registry, cfg):
    ctx = make_ctx(registry, cfg)
    maximum, wrap = limits(ctx)
    set_chapter(ctx, scene_count=maximum - wrap - 1)
    assert "wrap_up" not in state(ctx)


def test_wrap_up_beyond_boundary(registry, cfg):
    ctx = make_ctx(registry, cfg)
    maximum, _ = limits(ctx)
    set_chapter(ctx, scene_count=maximum)
    assert state(ctx)["wrap_up"] is True


def test_wrap_up_absent_in_closed_chapter(registry, cfg):
    ctx = make_ctx(registry, cfg)
    maximum, _ = limits(ctx)
    set_chapter(ctx, scene_count=maximum, closed_reason="scene_limit")
    assert "wrap_up" not in state(ctx)


def test_wrap_up_absent_without_chapter(registry, cfg):
    ctx = make_ctx(registry, cfg)
    ctx.bundle.session.current_chapter = None
    assert "wrap_up" not in state(ctx)


# --- правило

def test_rules_have_season_section():
    assert "## Сезон и серия" in rules_text()


def test_rules_mention_done_when():
    assert "done_when" in rules_text()


def test_rules_mention_end_chapter_in_season_section():
    assert "end_chapter" in rules_text().split("## Сезон и серия")[1].split("\n## ")[0]


def test_rules_mention_wrap_up():
    assert "wrap_up" in rules_text()
