import json
from importlib import resources

from ai_dm.combat import minions
from ai_dm.llm.types import ChatRequest, Message, SystemBlock, Text, ToolSpec
from ai_dm.master.context import (
    Candidates,
    ContextPlan,
    budget,
    estimate_tokens,
    plan,
    recent_window,
    request_tokens,
    window_budget,
)
from ai_dm.master.leaks import cut_leaks
from ai_dm.master.recap import RECAP_MAX, scene_recap
from ai_dm.master.relevance import (
    absent_location_mention,
    absent_mentions,
    known_places,
    moved,
    nearby_locations,
    npc_reasons,
    previous_narration,
    rank_npcs,
)
from ai_dm.master.season_view import episode_data, season_data, wrap_up_data
from ai_dm.protocol.schema import tool_set
from ai_dm.rules import divine, growth, tension, wild_shape
from ai_dm.rules.aims import aims_data
from ai_dm.rules.attitude import tier_of
from ai_dm.rules.boons import BOONS
from ai_dm.rules.creatures import live_effects
from ai_dm.rules.derived import (
    always_prepared,
    bardic_die,
    clock_text,
    companion_due,
    hero_feature_ids,
    hero_speed,
    is_caster,
    martial_arts_die,
    pact_slots,
    speed_bonuses,
)
from ai_dm.rules.inventory import entry_name, find_item
from ai_dm.rules.invocations import SUB_PICKS
from ai_dm.rules.journey import journey_left_s, road_ends
from ai_dm.rules.knowledge import prompt_entries
from ai_dm.rules.npc_memory import goals_data, memory_data, memory_last
from ai_dm.rules.npc_names import name_hidden
from ai_dm.rules.patron import patron_data
from ai_dm.rules.rests import hit_dice_pools
from ai_dm.rules.secrets import hidden_secrets
from ai_dm.rules.services import haggle_slot, kinds_of
from ai_dm.rules.slots import pact_pools, slot_pools
from ai_dm.rules.time_ops import day_part, hero_transport
from ai_dm.rules.trade import (
    category_models,
    haggle_state,
    merchant_buy_quote,
    sell_factor,
)
from ai_dm.rules.work_hours import hours_text

DESCRIPTION_MAX = 120
LOST_ITEMS_MAX = 5
TRADE_STOCK_MAX = 25
SERVICE_ITEMS_MAX = 8


def clip(text, limit):
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def dump(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def absent_data(ctx, user_input):
    # {"absent_npcs": [...]} -- NPC, названные в рассказе прошлого хода этой сцены, но не в локации
    # героя (214), и {"absent_location": [...]} -- места, названные там же, но не локация героя
    # (Л1); пусто -- {}
    bundle = ctx.bundle
    world = bundle.world
    text = previous_narration(bundle)
    data = {}
    ids = absent_mentions(bundle, text)
    if ids:
        data["absent_npcs"] = [
            {"id": i, "name": world.npcs[i].name, "location_id": world.npcs[i].location_id}
            for i in ids
        ]
    # ход, где герой сам дошёл (пометка во вводе), покинутое место не сигналит
    places = [] if moved(user_input, []) else absent_location_mention(bundle, text)
    if places:
        data["absent_location"] = [{"id": i, "name": world.locations[i].name} for i in places]
    return data


def journey_data(world, hero, cfg):
    # путь отрезками: цель, темп, остаток; в «дороге» ещё выходы с ребра для travel_to
    journey = hero.journey
    to = world.locations[journey.to]
    data = {
        "to": {"id": to.id, "name": to.name},
        "pace": journey.pace,
        "left_s": journey_left_s(world, hero, cfg),
    }
    if hero.location_id == journey.road_id:
        data["edge"] = [
            {"id": end, "name": world.locations[end].name, "seconds": seconds}
            for end, seconds in road_ends(world, journey, cfg, hero_transport(hero))
        ]
    return data


def identity_data(who):
    # пол и местоимения NPC или героя: ключи только если заданы
    data = {}
    if who.gender is not None:
        data["gender"] = who.gender
    if who.pronouns:
        data["pronouns"] = who.pronouns
    return data


def survivor_data(npc):
    # выживший боя: вид существа; unnamed -- имени ещё нет (дай его npc_update), name_hidden --
    # игрок имени ещё не слышал (зови по виду); у прочих NPC ключей нет
    if npc.origin != "engine":
        return {}
    data = {"kind": (npc.combat or {}).get("monster_id")}
    if not npc.named:
        data["unnamed"] = True
    if name_hidden(npc):
        data["name_hidden"] = True
    return data


def conditions_data(npc):
    # id состояний NPC сцены (без вложенных); ключа нет, если их нет
    if npc.creature is None or not npc.creature.conditions:
        return {}
    return {"conditions": [c.id for c in npc.creature.conditions]}


def links_data(world, npc):
    # связи NPC--NPC пака (одна сторона); связь на NPC, которого нет в мире, пропускается
    links = [
        {"npc_id": x.npc_id, "name": world.npcs[x.npc_id].name, "text": x.text}
        for x in npc.links if x.npc_id in world.npcs
    ]
    return {"links": links} if links else {}


def npc_memory_data(npc, short=False):
    # заметки, память о герое и цели NPC: ключи только если непусты;
    # short (known_npcs) -- заметки, цели и последнее событие вместо всей памяти
    data = {}
    if npc.notes:
        data["notes"] = npc.notes
    if short:
        last = memory_last(npc)
        if last is not None:
            data["memory_last"] = last
    elif npc.memory:
        data["memory"] = memory_data(npc)
    goals = goals_data(npc)
    if goals:
        data["goals"] = goals
    if npc.dream:
        data["dream"] = npc.dream
    aims = aims_data(npc)
    if aims:
        data["aims"] = aims
    return data


def turn_data(turn):
    # прошлый ход для рассказчика: без requests, rolls и scene_id (их модель копировала)
    return {
        "turn_seq": turn.turn_seq, "at_s": turn.at_s, "player_input": turn.player_input,
        "narration": cut_leaks(turn.narration, choices_taken=True)[0],
        "outcomes": list(turn.outcomes),
    }


def inventory_data(hero, registry):
    # стек с названием и ценой одной вещи; качество только если оно есть (экономия токенов);
    # у сюжетных предметов мира ещё описание и признак квестового
    result = []
    for i in hero.inventory:
        found = find_item(registry, i.item_id)
        item = {"item_id": i.item_id}
        # значения по умолчанию (qty 1, cost_cp 0, quest false) опускаем
        if i.qty != 1:
            item["qty"] = i.qty
        if i.cost_cp:
            item["cost_cp"] = i.cost_cp
        if found is not None:
            item["name"] = found[1].name
            if found[1].source == "world":
                item["description"] = clip(found[1].description, DESCRIPTION_MAX)
                if found[1].category == "quest":
                    item["quest"] = True
        if i.quality is not None:
            item["quality"] = i.quality
        result.append(item)
    return result


def items_trail_data(world, session, registry):
    """Украденные квестовые и неразобранное снаряжение боя — только непустые ключи."""
    data = {}
    lost = lost_items_data(world)
    if lost:
        data["lost_items"] = lost
    last_combat = last_combat_data(session.last_combat, registry)
    if last_combat is not None:
        data["last_combat"] = last_combat
    return data


def lost_items_data(world):
    # квестовые вещи героя у других (самые свежие); в контекст идут только квестовые с держателем
    lost = [c for c in world.custom_items.values() if c.quest and c.holder is not None]
    lost.sort(key=lambda c: (-c.holder.since_s, c.id))
    return [
        {
            "item_id": c.id, "name": c.name, "qty": c.holder.qty,
            "holder": {
                "label": c.holder.label, "location_id": c.holder.location_id,
                "since_s": c.holder.since_s,
            },
        }
        for c in lost[:LOST_ITEMS_MAX]
    ]


def boons_data(hero, now_s):
    # живые бонусы услуг с концом срока (секунды мира); вдохновение -- отдельным флагом
    return [
        {"id": e.id, "until_s": e.expires.value}
        for e in live_effects(hero.creature, now_s)
        if e.id in BOONS and e.expires is not None
    ]


def spells_data(hero, registry, now_s):
    # действующие заклинания героя со сроком по часам мира (Языки, Фокусы, Помощь с прибавкой HP):
    # [{id, name, until_s}]
    result = []
    for effect in live_effects(hero.creature, now_s):
        if effect.kind not in ("spell", "max_hp", "zone"):
            continue
        # зона на концентрации (боевая Тьма) срока по часам не имеет, круг вне боя -- имеет
        if effect.expires.kind != "seconds":
            continue
        item = {
            "id": effect.id, "name": registry.get("spell", effect.id).name,
            "until_s": effect.expires.value,
        }
        if effect.kind == "max_hp":
            item["hp_bonus"] = effect.params["amount"]
        result.append(item)
    return result


def language_data(hero, registry, now_s):
    # языки героя (+ «все» под Языками) и действующие заклинания; now_s None -- только языки листа
    languages = list(hero.sheet.languages)
    data = {}
    if now_s is not None:
        active = spells_data(hero, registry, now_s)
        if active:
            data["active_spells"] = active
        if any(e.kind == "languages" for e in live_effects(hero.creature, now_s)):
            languages.append("все")
    if languages:
        data["languages"] = languages
    return data


# умения скорости варвара и монаха: при них рассказчику -- speed_ft
K4_SPEED = ("fast_movement", "unarmored_movement")


def class_extras(hero, registry):
    # пулы ярости и фокуса, кость боевых искусств, скорость с прибавкой умений (решение 1 К4)
    data = {}
    resources = hero.creature.resources
    for pool_id in ("rage", "focus"):
        if pool_id in resources:
            pool = resources[pool_id]
            data[pool_id] = {"current": pool.current, "max": pool.max}
    if "martial_arts" in hero_feature_ids(hero, registry):
        data["martial_arts_die"] = f"d{martial_arts_die(hero, registry)}"
    names = {registry.get("feature", f).name for f in K4_SPEED if registry.has("feature", f)}
    if any(name in names for name, _ in speed_bonuses(hero, registry)):
        data["speed_ft"] = hero_speed(hero, registry)
    data.update(caster_extras(hero, registry))
    return data


# пулы барда, друида, чародея для рассказчика
K5_POOLS = ("bardic_inspiration", "wild_shape", "sorcery_points", "innate_sorcery")
# выборы классов К5 (feature_choices): порядок, местность, метамагия -- названиями умений
K5_CHOICES = ("primal_order", "circle_of_the_land_spells", "metamagic")


def caster_extras(hero, registry):
    # пулы вдохновения, облика, очков чародейства; кость вдохновения; порядок, местность,
    # метамагия -- названиями; формы облика -- id зверей
    data = {}
    resources = hero.creature.resources
    for pool_id in K5_POOLS:
        if pool_id in resources:
            pool = resources[pool_id]
            data[pool_id] = {"current": pool.current, "max": pool.max}
    if "bardic_inspiration" in hero_feature_ids(hero, registry):
        data["bardic_die"] = f"d{bardic_die(hero, registry)}"
    choices = hero.sheet.feature_choices
    for key in K5_CHOICES:
        if choices.get(key):
            data[key] = [registry.get("feature", f).name for f in choices[key]]
    if choices.get("wild_shape_forms"):
        data["wild_shape_forms"] = list(choices["wild_shape_forms"])
    # облик сейчас (только в бою: с концом боя облик кончается)
    form = wild_shape.form_id(hero)
    if form is not None:
        data["wild_shape_form"] = form
    data.update(oath_pact_extras(hero, registry))
    return data


# пулы паладина и колдуна (К6): наложение рук, канал, бесплатные кара и скакун, хитрость
K6_POOLS = (
    "lay_on_hands", "channel_divinity", "paladins_smite", "faithful_steed", "magical_cunning",
)


def oath_pact_extras(hero, registry):
    # пулы К6; ячейки договора (круг и число); воззвания -- названиями
    data = {}
    resources = hero.creature.resources
    for pool_id in K6_POOLS:
        if pool_id in resources:
            pool = resources[pool_id]
            data[pool_id] = {"current": pool.current, "max": pool.max}
    slots = pact_slots(hero, registry)
    if slots:
        circle = max(slots)
        pool = pact_pools(resources).get(circle)
        current = pool.current if pool is not None else 0
        data["pact_slots"] = {"circle": circle, "current": current, "max": slots[circle]}
    invocations = hero.sheet.feature_choices.get("eldritch_invocations", [])
    if invocations:
        data["eldritch_invocations"] = [registry.get("feature", f).name for f in invocations]
    data.update(invocation_picks(hero, registry))
    return data


def prepared_data(hero, registry):
    # подготовленные (все классы; при 2+ заклинательских -- ещё и по классам), всегда
    # подготовленные, ячейки; договор рядом с обычными -- только в pact_slots (К-мульти, КМ14)
    sheet = hero.sheet
    data = {
        "spells_prepared": list(sheet.all_prepared()),
        "spells_always_prepared": always_prepared(hero, registry),
    }
    casters = [
        c.class_id for c in sheet.classes
        if registry.get("class", c.class_id).spellcasting is not None
    ]
    if len(casters) > 1:
        data["spells_by_class"] = {c: list(sheet.prepared_of(c)) for c in casters}
    resources = hero.creature.resources
    pools = slot_pools(resources) or pact_pools(resources)
    data["spell_slots"] = {
        str(circle): {"current": pool.current, "max": pool.max} for circle, pool in pools.items()
    }
    return data


def invocation_picks(hero, registry):
    # подвыборы воззваний (заговор взрыва, черта Уроков Первых, Книга теней) -- названиями,
    # как в /sheet; ключи feature_choices из SUB_PICKS
    data = {}
    for key in SUB_PICKS:
        picks = hero.sheet.feature_choices.get(key, [])
        kind = "feat" if key == "first_ones_feat" else "spell"
        names = [registry.get(kind, p).name if registry.has(kind, p) else p for p in picks]
        if names:
            data[key] = names
    return data


def gear_names(gear, registry):
    names = []
    for entry in gear:
        name = entry_name(entry, registry)
        names.append(f"{name} ×{entry.qty}" if entry.qty > 1 else name)
    return names


def last_combat_data(last, registry):
    # снаряжение на телах последнего боя; None, если его нет или оно уже забрано
    if last is None or not last.gear or last.gear_looted:
        return None
    return {"gear": gear_names(last.gear, registry)}


def merchant_data(npc, ctx, world, level):
    # торговец сцены: кошелёк, коэффициент продажи, до 25 позиций stock и сводка категорий пресета
    registry, cfg, now_s, customs = ctx.registry, ctx.cfg, world.clock.now_s, world.custom_items
    preset = cfg.trade.presets[npc.trade.kind]
    stock = []
    for entry in npc.trade.stock[:TRADE_STOCK_MAX]:
        price = merchant_buy_quote(entry.cost_cp, npc, now_s, cfg)
        position = {"item_id": entry.item_id, "price_cp": price}
        # предмет мира (товар прилавка на лету): имени нет больше нигде в запросе
        if entry.item_id in customs:
            position["name"] = customs[entry.item_id].name
        if entry.quality:
            position["quality"] = entry.quality
        stock.append(position)
    categories = []
    for category, models in sorted(category_models(registry, preset, level, cfg).items()):
        prices = [merchant_buy_quote(m.cost_cp, npc, now_s, cfg) for m in models]
        categories.append({
            "category": category, "count": len(models),
            "min_cp": min(prices), "max_cp": max(prices),
        })
    return {
        "npc_id": npc.id, "kind": npc.trade.kind, "purse_cp": npc.trade.purse_cp,
        "sell_factor": sell_factor(npc.attitude, cfg), "stock": stock, "categories": categories,
        "hours": hours_text(npc.hours), **haggle_state(npc.trade, now_s),
    }


def trade_data(world, scene_npcs, ctx, level):
    # ключ trade: торговцы сцены; пусто, если их нет
    merchants = [
        merchant_data(world.npcs[n["id"]], ctx, world, level)
        for n in scene_npcs if "merchant" in n
    ]
    return {"trade": merchants} if merchants else {}


def provider_data(npc, world, cfg):
    # услуги NPC сцены: до SERVICE_ITEMS_MAX позиций без цен (цену мастер узнаёт через service list)
    items = [
        {
            "id": kind_id, "name": kind.name,
            "unit": kind.unit, **({"description": kind.description} if kind.description else {}),
        }
        for kind_id, kind in kinds_of(npc, cfg)[:SERVICE_ITEMS_MAX]
    ]
    data = {"npc_id": npc.id, "hours": hours_text(npc.hours), "items": items}
    if npc.trade is None:
        data.update(haggle_state(haggle_slot(npc, world), world.clock.now_s))
    return data


def services_data(world, scene_npcs, cfg):
    # ключ services: NPC сцены с услугами; пусто, если их нет
    providers = [
        provider_data(world.npcs[n["id"]], world, cfg) for n in scene_npcs if "services" in n
    ]
    return {"services": providers} if providers else {}


def services_item(npc):
    # поле services в записи NPC сцены: id услуг, только если они есть
    return {"services": list(npc.services)} if npc.services else {}


def monster_trait_notes(participants, registry):
    # черты монстров боя для рассказчика: «Имя: Черта — текст», строка не длиннее 100
    notes = []
    for p in participants:
        if p.monster_id is None or p.status == "dead":
            continue
        monster = registry.get("monster", p.monster_id)
        for trait in monster.traits:
            feature = registry.get("feature", trait)
            text = feature.description.split(" Движок:")[0]
            line = clip(f"{monster.name}: {feature.name} — {text}", 100)
            if line not in notes:
                notes.append(line)
    return notes


def draft_plan(c):
    # черновик плана для оценки запроса при вытеснении (budget/cap/estimate не используются)
    return ContextPlan(
        budget=0, cap=0, estimate=0, turns=c.turns, scene_summaries=c.scenes,
        npc_ids=c.fixed_npcs + c.npcs, location_ids=c.fixed_locations,
        dropped=[], raised=False, overflow=False, chapters=c.chapters + c.fixed_chapters,
    )


class PromptBuilder:
    def __init__(self, app_cfg, *, role="narrator", model=None, provider=None):
        self.app_cfg = app_cfg
        self.role = role
        self.role_cfg = self.find_role_cfg(role, model)
        self.model = model or self.role_cfg.model
        self.last_plan = None
        prompts = resources.files("ai_dm.master") / "prompts"
        self.rules = (prompts / "narrator_rules.md").read_text(encoding="utf-8")
        # добавка правил по провайдеру: внутри блока system[0], в замер static_tokens не входит
        self.rules_extra = ""
        provider = provider or self.role_cfg.provider
        host = app_cfg.providers.get(provider)
        if provider == "openai" or (host is not None and host.narrator_rules == "openai"):
            self.rules_extra = (prompts / "narrator_rules_openai.md").read_text(encoding="utf-8")

    def find_role_cfg(self, role, model):
        # effort и max_tokens берутся у роли выбранной модели (основная, альтернативная, профили)
        default = getattr(self.app_cfg.roles, role)
        if model is None or role != "narrator":
            return default
        candidates = [default, self.app_cfg.alternatives.narrator]
        candidates += [profile.narrator for profile in self.app_cfg.profiles.values()]
        for candidate in candidates:
            if candidate.model == model:
                return candidate
        return default

    def build(self, ctx, user_input, mode, *, world_text=""):
        tools = [ToolSpec.model_validate(d) for d in tool_set(mode)]

        def render(c):
            return self.request(ctx, user_input, tools, world_text, draft_plan(c))

        cpt = self.app_cfg.master.cpt_for(self.role_cfg.provider)
        static = self.static_estimate(ctx, tools, world_text, cpt)
        result = plan(
            self.candidates(ctx), render,
            cap=budget(self.app_cfg, self.model, static),
            window80=window_budget(self.app_cfg, self.model),
            cpt=cpt, static=static,
        )
        self.last_plan = result
        return self.request(ctx, user_input, tools, world_text, result)

    def static_estimate(self, ctx, tools, world_text, cpt):
        # кэшируемая статика запроса: правила, блок мира и схемы инструментов, без сообщений
        req = ChatRequest(
            role=self.role, model=self.model, system=self.static_system(ctx, world_text),
            tools=tools, messages=[], max_tokens=self.role_cfg.max_tokens,
        )
        return request_tokens(req, cpt)

    def static_system(self, ctx, world_text):
        # кэшируемые блоки system, общие для запроса и оценки статики
        rules = f"{self.rules}\n\n{self.rules_extra}" if self.rules_extra else self.rules
        return [
            SystemBlock(text=rules, cache=True),
            SystemBlock(text=self.world_block(ctx, world_text), cache=True),
        ]

    def static_tokens(self, mode):
        # статика запроса: правила и схемы инструментов режима (общий chars_per_token, без пака)
        cpt = self.app_cfg.master.chars_per_token
        tools = [ToolSpec.model_validate(d) for d in tool_set(mode)]
        rules = estimate_tokens(self.rules, cpt)
        schemas = [t.model_dump(mode="json") for t in tools]
        tools = estimate_tokens(json.dumps(schemas, ensure_ascii=False), cpt)
        return {"rules": rules, "tools": tools, "total": rules + tools}

    def request(self, ctx, user_input, tools, world_text, context_plan):
        system = [
            *self.static_system(ctx, world_text),
            SystemBlock(text=self.memory_block(ctx, context_plan), cache=True, stable=False),
        ]
        text = dump(self.state_data(ctx, user_input, context_plan))
        return ChatRequest(
            role=self.role, model=self.model, system=system, tools=tools,
            messages=[Message(role="user", content=[Text(text=text)], cache=True)],
            max_tokens=self.role_cfg.max_tokens, effort=self.role_cfg.effort,
        )

    def candidates(self, ctx):
        # всё, что можно вытеснить, в порядке вытеснения (ТЗ 11); неустранимое -- в fixed_*
        bundle = ctx.bundle
        world = bundle.world
        chapter = bundle.session.current_chapter
        chapter_id = "" if chapter is None else chapter.id
        cfg = self.app_cfg.master
        memory = bundle.memory
        folded = [c for c in memory.chapters if c.number <= memory.game_summary_chapter]
        fixed_chapters = [c for c in memory.chapters if c.number > memory.game_summary_chapter]
        fixed_locations = []
        nearby = []
        if ctx.hero.location_id is not None:
            place = world.locations[ctx.hero.location_id]
            nearby = nearby_locations(world, place, ctx.cfg, hero_transport(ctx.hero))[1:]
            # соседние -- цели travel_to, вытеснять нельзя (129)
            fixed_locations = [place.id, *(x["id"] for x in nearby)]
        reasons = npc_reasons(bundle, {x["id"] for x in nearby})
        fixed_npcs, npcs = rank_npcs(reasons)
        # назван в прошлом ходу, а не в локации героя (214): его location_id нужен в known_npcs
        absent = absent_mentions(bundle, previous_narration(bundle))
        fixed_npcs = sorted({*fixed_npcs, *absent})
        npcs = [npc_id for npc_id in npcs if npc_id not in absent]
        return Candidates(
            turns=recent_window(memory, cfg.recent_turns),
            floor=cfg.recent_turns_floor,
            scenes_floor=cfg.recent_scenes_floor,
            scenes=[s for s in memory.scenes if s.chapter_id == chapter_id],
            npcs=npcs, chapters=folded,
            fixed_npcs=fixed_npcs, fixed_locations=fixed_locations,
            fixed_chapters=fixed_chapters,
        )

    def world_block(self, ctx, world_text):
        world = ctx.bundle.world
        data = {
            "world_id": world.world_id,
            "tone": world.tone.model_dump(mode="json"),
            "settings": world.settings,
            "world_text": world_text,
            "monster_ids": ctx.registry.narrator_monster_ids(),
            "item_ids": [i.id for i in ctx.registry.all("item") if i.source != "world"],
        }
        return dump(data)

    def memory_block(self, ctx, context_plan):
        # память: свёртка игры, выжимки глав, выжимки сцен текущей главы; блок есть всегда (Т-11)
        memory = ctx.bundle.memory
        data = {
            "game_summary": memory.game_summary,
            "chapters": [
                {"number": c.number, "title": c.title, "summary": c.summary}
                for c in context_plan.chapters
            ],
            "scenes": [
                {"title": s.title, "summary": s.summary} for s in context_plan.scene_summaries
            ],
        }
        # сезон и бриф меняются только на границе главы -- в памяти, кэш входа цел (Р3.6)
        data.update(season_data(ctx.bundle.world))
        data.update(episode_data(ctx.bundle.world, ctx.bundle.session.current_chapter))
        return dump(data)

    def divine_data(self, world, hero):
        # благосклонность приблизительно (без чисел), знамения от ±3, молитва, долги
        gods = []
        can_pray = []
        for god_id in sorted(hero.favor):
            favor = hero.favor[god_id]
            god = world.pantheon.get(god_id)
            name = god_id if god is None else god.name
            item = {"id": god_id, "name": name, "mood": divine.approx_label(favor)}
            if favor >= 3:
                item["omens"] = "знамения"
            if favor <= -3:
                item["omens"] = "дурные знамения"
            bonus = divine.season_bonus(god, world.clock.season())
            if bonus > 0:
                item["power"] = "растёт"
            elif bonus < 0:
                item["power"] = "убывает"
            elif god is not None and god.season_power:
                item["power"] = "обычна"
            if god_id in hero.divine.frozen:
                item["frozen"] = "бог ждёт услугу за спасение от смерти"
            gods.append(item)
            if divine.can_pray(hero, god_id, world.clock.now_s):
                can_pray.append(god_id)
        return {
            "gods": gods, "can_pray": can_pray, "debts": list(hero.divine.debts),
            "deity": hero.deity_id,
        }

    def sheet_data(self, hero, registry, now_s=None):
        # класс, подкласс, текстовые и выбранные умения, заклинания, ячейки, спутник;
        # now_s -- действующие заклинания и языки на этот момент
        sheet = hero.sheet
        features = []
        for feature_id in hero_feature_ids(hero, registry):
            feature = registry.get("feature", feature_id)
            # умения с механикой движок считает сам, с вариантами -- мастеру нужен выбранный
            if not feature.effects and not feature.options:
                features.append(
                    {"id": feature.id, "name": feature.name, "description": feature.description}
                )
        data = {
            "class": sheet.class_id,
            "subclass": sheet.subclass_id,
            "classes": [
                {"class": c.class_id, "subclass": c.subclass_id, "level": c.level}
                for c in sheet.classes
            ],
            "features": features,
        }
        data.update(language_data(hero, registry, now_s))
        if sheet.skill_expertise:
            data["expertise"] = list(sheet.skill_expertise)
        if is_caster(hero, registry):
            data.update(prepared_data(hero, registry))
        resources = hero.creature.resources

        if "favored_enemy" in resources:
            pool = resources["favored_enemy"]
            data["favored_enemy"] = {"current": pool.current, "max": pool.max}
        data.update(class_extras(hero, registry))
        pools = hit_dice_pools(hero.creature)
        if pools:
            data["hit_dice"] = {
                "current": sum(pool.current for _, pool, _ in pools),
                "max": sum(pool.max for _, pool, _ in pools),
            }
        if hero.companions:
            data["companion"] = hero.companions[0].model_dump(mode="json")
        if hero.appearance:
            data["appearance"] = hero.appearance
        if companion_due(hero, registry):
            data["companion_due"] = True
        summoned = minions.texts(hero, registry, now_s) if now_s is not None else []
        if summoned:
            data["minions"] = summoned
        return data

    def nudge_signal(self, world):
        # ступень 2 подталкивания: NPC сам выходит на героя (сигнал нарратору, без инструмента)
        nudge = world.sim.nudge
        if nudge.stage == 2 and nudge.contact_npc:
            return f"contact {nudge.contact_npc}"
        return None

    def combat_data(self, ctx):
        session = ctx.bundle.session
        world = ctx.bundle.world
        hero = ctx.hero
        combat = None
        if session.active_combat is not None:
            c = session.active_combat
            combat = {
                "id": c.id, "round": c.round, "outcome": c.outcome,
                "participants": [
                    {"ref": p.ref, "side": p.side, "zone_id": p.zone_id, "status": p.status}
                    for p in c.participants
                ],
            }
            # состояния монстров и NPC (сон, яд); герой -- в блоке hero; пусто -- ключа нет
            for entry, p in zip(combat["participants"], c.participants, strict=True):
                creature = p.creature
                if creature is None and p.ref in world.npcs:
                    creature = world.npcs[p.ref].creature
                if creature is not None and creature.conditions:
                    entry["conditions"] = [cond.id for cond in creature.conditions]
            # спутники героя в бою мех. не участвуют (этап 7), но рядом: для повествования
            combat["companions_nearby"] = [
                {"id": n.id, "name": n.name}
                for n in world.npcs.values()
                if n.status == "alive" and n.follows == hero.id
            ]
            combat["companions_nearby"].sort(key=lambda n: n["id"])
            traits = monster_trait_notes(c.participants, ctx.registry)
            if traits:
                combat["monster_traits"] = traits
            if ctx.mode == "combat_classify":
                combat["options"] = ctx.combat_options or []
        return combat

    def knowledge_refs(self, ctx, context_plan, scene_npcs):
        # отбор журнала знаний по сцене: вид -> множество ref (None -- все ref вида)
        hero = ctx.hero
        refs = {
            "npc": {n["id"] for n in scene_npcs} | set(context_plan.npc_ids),
            "location": {hero.location_id} | set(context_plan.location_ids),
            "god": set(hero.favor),
            "faction": None,
            "situation": None,
        }
        combat = ctx.bundle.session.active_combat
        if combat is not None and ctx.mode in ("combat_classify", "combat_narrate"):
            refs["creature"] = {p.monster_id for p in combat.participants if p.monster_id}
        return refs

    def knowledge_data(self, ctx, context_plan, scene_npcs):
        # блок knowledge состояния хода: ключа нет, если отбор пуст или блок выключен
        refs = self.knowledge_refs(ctx, context_plan, scene_npcs)
        entries = prompt_entries(ctx.hero, refs, self.app_cfg.master.knowledge_max)
        return {"knowledge": entries} if entries else {}

    def traps_data(self, ctx, location_id):
        # ловушки локации героя: незамеченные с пометкой «скрыто»; СЛ рассказчику не даём
        place = ctx.bundle.world.locations.get(location_id)
        if place is None or place.hidden is None:
            return []
        items = []
        for trap in place.hidden.traps:
            kind = ctx.registry.get("trap", trap.trap_id)
            item = {
                "id": trap.id, "name": kind.name, "state": trap.state,
                "trigger": kind.trigger.text, "disarm": kind.disarm.text,
            }
            if trap.state == "hidden":
                item["note"] = "скрыто: играй с учётом, не раскрывай; найдёт движок или поиск героя"
            items.append(item)
        return items

    def ambush_data(self, ctx, location_id):
        # засада локации героя: гарнизон и замеченность, числа Скрытности нет; сыгранная -- {}
        place = ctx.bundle.world.locations.get(location_id)
        if place is None or place.hidden is None or place.hidden.ambush is None:
            return {}
        ambush = place.hidden.ambush
        if ambush.played:
            return {}
        garrison = [
            {
                "monster_id": e.monster_id,
                "name": ctx.registry.get("monster", e.monster_id).name,
                "count": e.count,
            }
            for e in place.garrison
        ]
        data = {"garrison": garrison, "noticed": ambush.noticed}
        if not ambush.noticed:
            data["note"] = "скрыто: играй с учётом, не раскрывай; бой начни сам, герой застигнут"
        return data

    def tension_data(self, ctx, location_id):
        # пул напряжения зоны героя: ступень словом, чисел пула нет; осложнение этого хода и
        # признак «гарнизон настороже» -- факты движка, рассказчик их не отменяет; вне зоны {}
        zone = tension.zone_of(ctx.bundle.world, location_id)
        if zone is None or zone.tension is None:
            return {}
        return tension.tension_block(ctx, zone, ctx.complication)

    def reprisal_data(self, ctx):
        # слух об ответе противника на этот ход (факт движка, рассказчик не отменяет); нет -- {}
        return {"reprisal": ctx.reprisal} if ctx.reprisal else {}

    def state_data(self, ctx, user_input, context_plan):
        world = ctx.bundle.world
        session = ctx.bundle.session
        hero = ctx.hero
        location = None
        scene_npcs = []
        locations = []
        known_locations = []
        if hero.location_id is not None:
            place = world.locations[hero.location_id]
            location = {"id": place.id, "name": place.name}
            near = nearby_locations(world, place, ctx.cfg, hero_transport(hero))
            locations = [x for x in near if x["id"] in context_plan.location_ids]
            # посещённые не соседние места: цели travel_to по пути карты (132); блок фиксированный
            near_ids = {x["id"] for x in near}
            known_locations = [
                {"id": p.id, "name": p.name} for p in known_places(world, near_ids)
            ]
            for npc in world.npcs.values():
                if npc.status == "alive" and npc.location_id == hero.location_id:
                    item = {
                        "id": npc.id, "name": npc.name, "attitude": npc.attitude,
                        "attitude_tier": tier_of(npc.attitude, ctx.cfg).name,
                    }
                    if npc.follows == hero.id:
                        item["follows"] = hero.id
                    item.update(identity_data(npc))
                    item.update(survivor_data(npc))
                    if npc.trade is not None:
                        item["merchant"] = npc.trade.kind
                    item.update(services_item(npc))
                    item.update(npc_memory_data(npc))
                    item.update(conditions_data(npc))
                    scene_npcs.append(item)
            scene_npcs.sort(key=lambda n: n["id"])
        known_npcs = []
        for npc_id in sorted(context_plan.npc_ids):
            n = world.npcs[npc_id]
            item = {
                "id": n.id, "name": n.name, "location_id": n.location_id, "key": n.key,
                "attitude_tier": tier_of(n.attitude, ctx.cfg).name,
            }
            item.update(identity_data(n))
            item.update(survivor_data(n))
            if n.follows == hero.id:
                item["follows"] = hero.id
            item.update(npc_memory_data(n, short=True))
            item.update(links_data(world, n))
            known_npcs.append(item)
        secrets = []
        # секреты только у NPC сцены (локация героя: ход идёт)
        for npc, secret in hidden_secrets(world, hero.location_id):
            secrets.append(
                {
                    "npc_id": npc.id, "id": secret.id, "text": secret.text,
                    "note": (
                        "скрыто: играй с учётом, не раскрывай; "
                        "раскрытие — только через reveal_secret"
                    ),
                }
            )
        combat = self.combat_data(ctx)
        hero_data = {
            "name": hero.name,
            "hp": hero.creature.hp_current,
            "hp_max": hero.creature.hp_max,
            "conditions": [c.id for c in hero.creature.conditions],
            "inventory": inventory_data(hero, ctx.registry),
            "gold_cp": hero.money_cp,
            "level": hero.sheet.level,
            "xp": hero.sheet.xp,
        }
        hero_data.update(self.sheet_data(hero, ctx.registry, world.clock.now_s))
        # покровитель колдуна -- NPC мира (К6, решение 3): рассказчик выводит его на связь
        patron = patron_data(world, hero)
        if patron is not None:
            hero_data["patron"] = patron
        hero_data.update(identity_data(hero))
        boons = boons_data(hero, world.clock.now_s)
        if boons:
            hero_data["boons"] = boons
        if hero.heroic_inspiration:
            hero_data["heroic_inspiration"] = True
        if hero.transport is not None:
            hero_data["transport"] = {"kind": hero.transport.kind, "name": hero.transport.name}
        if hero.motive:
            hero_data["motive"] = hero.motive
        if hero.means:
            hero_data["means"] = list(hero.means)
        if hero.sheet.background.description:
            hero_data["background_description"] = hero.sheet.background.description
        data = {
            "time": {
                "date": world.clock.to_date(),
                "now_s": world.clock.now_s,
                "hour": clock_text(world.clock.now_s),
                "part": day_part(world.clock.now_s, ctx.cfg),
            },
            "location": location,
            "locations": locations,
            "known_npcs": known_npcs,
            "hero": hero_data,
            "scene_npcs": scene_npcs,
            "secrets": secrets,
            "divine": self.divine_data(world, hero),
            "nudge": self.nudge_signal(world),
            "combat": combat,
            "recent_turns": [turn_data(t) for t in context_plan.turns],
            "offered_choices": session.offered_choices,
            "player_input": user_input,
        }
        if known_locations:
            data["known_locations"] = known_locations
        data.update(wrap_up_data(session.current_chapter, ctx.cfg))
        traps = self.traps_data(ctx, hero.location_id)
        if traps:
            data["traps"] = traps
        ambush = self.ambush_data(ctx, hero.location_id)
        if ambush:
            data["ambush"] = ambush
        pressure = self.tension_data(ctx, hero.location_id)
        if pressure:
            data["tension"] = pressure
        data.update(self.reprisal_data(ctx))
        if hero.journey is not None:
            data["journey"] = journey_data(world, hero, ctx.cfg)
        data.update(absent_data(ctx, user_input))
        kept = {t.turn_seq for t in context_plan.turns}
        recap = scene_recap(ctx.bundle, kept, max_chars=RECAP_MAX)
        if recap:
            data["scene_recap"] = recap
        data.update(self.knowledge_data(ctx, context_plan, scene_npcs))
        data.update(items_trail_data(world, session, ctx.registry))
        data.update(trade_data(world, scene_npcs, ctx, hero.sheet.level))
        data.update(services_data(world, scene_npcs, ctx.cfg))
        if growth.enabled(world):
            data["growth"] = growth.prompt_block(hero, ctx.registry)
        if session.current_scene is not None and session.current_scene.full_text:
            data["full_text"] = True
        return data
