"""Роль режиссёра (Р3): на границе главы -- разбор серии, план сезона и бриф следующей серии."""

import time
from datetime import UTC, datetime
from importlib import resources

from ai_dm.llm.types import ChatRequest, Message, SystemBlock, Text, ToolSpec
from ai_dm.master.prompt import dump
from ai_dm.master.session import MasterSession, TurnFailed, soft_failure
from ai_dm.protocol.apply import apply
from ai_dm.protocol.context import TurnContext
from ai_dm.protocol.requests import DIRECTOR_MODE
from ai_dm.protocol.schema import tool_set
from ai_dm.rules import season as season_rules
from ai_dm.rules.npc_names import shown_name

# поводы поворота из хроники главы и кандидаты в главные НПС -- не больше
EVENTS_MAX = 20
CANDIDATES_MAX = 12


def npc_data(npc) -> dict:
    # НПС для режиссёра: пустые dream/motive/aims не выводятся
    data = {
        "id": npc.id, "name": shown_name(npc), "attitude": npc.attitude,
        "known": bool(npc.known_to_player),
    }
    aims = [a.text for a in npc.aims if a.status == "active"]
    for key, value in (("dream", npc.dream), ("motive", npc.motive), ("aims", aims)):
        if value:
            data[key] = value
    return data


def candidates(world) -> list:
    # живые именованные НПС: знакомые герою первыми, затем по id
    alive = [n for n in world.npcs.values() if n.named and n.status == "alive"]
    alive.sort(key=lambda n: (not n.known_to_player, n.id))
    return [npc_data(n) for n in alive[:CANDIDATES_MAX]]


def chapter_events(bundle, chapter) -> list:
    entries = [e for e in bundle.chronicle.entries if e.at_s >= chapter.started_at_s]
    return [{"kind": e.kind, "text": e.text} for e in entries[-EVENTS_MAX:]]


class DirectorPromptBuilder:
    # запрос роли director: system[0] -- правила, system[1] -- мир (оба в кэш),
    # messages[0] -- вход серии
    def __init__(self, app_cfg, *, model=None):
        self.app_cfg = app_cfg
        self.role = "director"
        self.role_cfg = self.find_role_cfg(model)
        self.model = model or self.role_cfg.model
        self.rules = (
            resources.files("ai_dm.master") / "prompts" / "director_rules.md"
        ).read_text(encoding="utf-8")

    def find_role_cfg(self, model):
        # своей роли в конфиге нет: модель рассказчика (решение 4)
        default = self.app_cfg.roles.narrator
        if model is None:
            return default
        for candidate in [default] + [p.narrator for p in self.app_cfg.profiles.values()]:
            if candidate.model == model:
                return candidate
        return default

    def build(self, ctx, user_input, mode, *, world_text=""):
        # user_input и world_text не используются: интерфейс общий с PromptBuilder
        tools = [ToolSpec.model_validate(d) for d in tool_set(mode)]
        world = ctx.bundle.world
        world_text = dump({"world_id": world.world_id, "tone": world.tone.model_dump(mode="json")})
        system = [
            SystemBlock(text=self.rules, cache=True),
            SystemBlock(text=world_text, cache=True),
        ]
        return ChatRequest(
            role="director", model=self.model, system=system, tools=tools,
            messages=[
                Message(role="user", content=[Text(text=dump(self.episode_data(ctx)))], cache=True)
            ],
            max_tokens=self.role_cfg.max_tokens, effort=self.role_cfg.effort,
        )

    def episode_data(self, ctx):
        bundle = ctx.bundle
        world = bundle.world
        chapter = bundle.session.current_chapter
        season = world.season
        cfg = ctx.cfg.season
        chapters = bundle.memory.chapters
        summary = next((c.summary for c in chapters if c.number == chapter.number), "")
        scenes = [
            {"title": s.title, "summary": s.summary}
            for s in bundle.memory.scenes if s.chapter_id == chapter.id
        ]
        data = {
            "game_summary": bundle.memory.game_summary,
            "chapter": {
                "number": chapter.number, "title": chapter.title,
                "closed_reason": chapter.closed_reason, "date": world.clock.to_date(),
                "summary": summary, "scenes": scenes,
            },
            "season": None if season is None else season.model_dump(mode="json"),
            "brief": None if chapter.brief is None else chapter.brief.model_dump(mode="json"),
            "respite_due": season_rules.respite_due(season, cfg),
            "season_cfg": {
                "episodes_min": cfg.episodes_min, "episodes_max": cfg.episodes_max,
                "guns_max": cfg.guns_max,
            },
            "hero_name": ctx.hero.name,
            "events": chapter_events(bundle, chapter),
        }
        if season is None or season.outcome is not None:
            data["candidates"] = candidates(world)
        else:
            lead = world.npcs.get(season.lead_npc_id)
            data["lead"] = None if lead is None else npc_data(lead)
        return data


class DirectorSession:
    """Роль director: один вызов на серию поверх цикла MasterSession, модель рассказчика."""

    # настройки сессии -- те же, что у SummarizerSession, без запасной
    OPTIONS = {
        "journal": None, "ledger": None, "sleeper": time.sleep, "now": None, "model": None,
        "call_numbers": None, "policy": None,
    }

    def __init__(self, adapter, app_cfg, **options):
        unknown = set(options) - set(self.OPTIONS)
        if unknown:
            raise TypeError(f"неизвестные настройки: {sorted(unknown)}")
        self.adapter = adapter
        self.app_cfg = app_cfg
        for name, default in self.OPTIONS.items():
            setattr(self, name, options.get(name, default))
        if self.now is None:
            self.now = lambda: datetime.now(UTC)

    def try_episode(self, bundle, registry, cfg, run_id):
        # (ctx, был ли сбой): мягкий сбой или ответ без брифа -- (None, True); запасного нет
        try:
            ctx = self.run_episode(bundle, registry, cfg, run_id)
        except TurnFailed as error:
            if not soft_failure(error):
                raise
            return None, True
        if ctx.episode_brief is None:
            return None, True
        return ctx, False

    def run_episode(self, bundle, registry, cfg, run_id) -> TurnContext:
        # bundle -- рабочая копия границы; результат -- контекст с запросами режиссёра;
        # сейв не меняется
        ctx = TurnContext(bundle, registry, cfg, mode=DIRECTOR_MODE)
        session = MasterSession(
            self.adapter, self.app_cfg, journal=self.journal, ledger=self.ledger, run_id=run_id,
            sleeper=self.sleeper, now=self.now, role="director", call_numbers=self.call_numbers,
            builder=DirectorPromptBuilder(self.app_cfg, model=self.model), policy=self.policy,
        )
        session.run(ctx, "", apply, DIRECTOR_MODE, run_id=run_id)
        return ctx
