from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.rules import hygiene
from ai_dm.rules.builder import (
    CharacterChoices,
    HeroSheet,
    background_check,
    origin_feat_keys,
    sheet_check,
)
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.hero_options import order_choices, order_value
from ai_dm.rules.invocation_create import PATRON
from ai_dm.state.hero import BackgroundSpec, Companion
from ai_dm.state.triggers import Trigger


def background_spec(ctx, request):
    # свободная предыстория: ровно один принятый вызов, проверки -- общие с build_character
    if ctx.background is not None:
        return Invalid(code="already_done", message="Предыстория уже принята.")
    spec = BackgroundSpec(
        name=request.name, abilities=list(request.abilities), skills=list(request.skills),
        tool=request.tool, feat=request.feat, equipment=list(request.equipment),
        gold_cp=request.gold_cp, gold_option_cp=5000, description=request.description or "",
    )
    codes, messages = background_check(spec, ctx.registry, ctx.task.class_skills)
    if codes:
        return Invalid(code=codes[0], message="; ".join(messages))
    ctx.background = spec
    return Decision(status="accepted", log=["Предыстория принята"])


def condition_from_spec(spec) -> dict:
    # плоское условие инструмента -> короткая запись 4.01
    if spec.kind in ("narrative", "flag", "hero_has", "hero_at"):
        return {spec.kind: spec.ref}
    if spec.kind == "npc_status":
        return {"npc_status": {"id": spec.ref, "is": spec.status or "alive"}}
    if spec.gte is None:
        raise ValueError(f"возможность {spec.id!r}: для {spec.kind} нужен порог gte")
    if spec.kind == "attitude":
        return {"attitude": {"npc": spec.ref, "gte": spec.gte}}
    return {"favor": {"god": spec.ref, "gte": spec.gte}}


def level1_choices(request, registry) -> dict[str, list[str]]:
    # поле divine_order -> вариант умения 1 уровня класса (жрец, друид); без registry -- жрец
    if registry is None:
        return {"divine_order": [request.divine_order]} if request.divine_order else {}
    result = order_choices(registry, request.class_id, request.divine_order)
    return result | warlock_choices(request)


def warlock_choices(request) -> dict[str, list[str]]:
    # Книга теней и покровитель колдуна (К6 П4) -- ключи feature_choices, как у меню создания
    result = {}
    if request.tome_cantrips or request.tome_rituals:
        result["tome_cantrips"] = list(request.tome_cantrips)
        result["tome_rituals"] = list(request.tome_rituals)
    if request.patron_name or request.patron_look:
        result[PATRON] = [request.patron_name, request.patron_look]
    return result


def sheet_from_request(request, registry=None) -> HeroSheet:
    # плоские поля инструмента -> HeroSheet; ошибка разбора -- ValueError
    bonus = {ability: 1 for ability in request.bonus_plus1}
    if request.bonus_plus2 is not None:
        bonus[request.bonus_plus2] = 2
    species_choices = {}
    if request.species_skill is not None:
        species_choices["skill"] = request.species_skill
    if request.species_feat is not None:
        species_choices["feat"] = request.species_feat
    b = request.background
    spec = BackgroundSpec(
        name=b.name, abilities=list(b.abilities), skills=list(b.skills), tool=b.tool,
        feat=b.feat, equipment=list(b.equipment), gold_cp=b.gold_cp, gold_option_cp=5000,
        description=b.description or "",
    )
    feat_choices = {}
    picks = [request.feat_skills, request.species_feat_skills]
    for (key, _), chosen in zip(origin_feat_keys(spec, species_choices), picks, strict=False):
        if chosen:
            feat_choices[key] = list(chosen)
    choices = CharacterChoices(
        name=request.name, gender=request.gender, pronouns=request.pronouns or "",
        species_id=request.species_id, class_id=request.class_id,
        background=spec, ability_method=request.ability_method,
        ability_scores=request.ability_scores.model_dump(by_alias=True),
        background_bonus=bonus, class_skills=list(request.class_skills),
        weapon_masteries=list(request.weapon_masteries), expertise=list(request.expertise),
        fighting_style=request.fighting_style, species_choices=species_choices,
        spells=list(request.spells),
        prepared=list(request.prepared), feat_choices=feat_choices,
        background_gear=request.background_gear, class_kit=request.class_kit,
        feature_choices=level1_choices(request, registry),
    )
    opportunity = [
        Trigger.model_validate(
            {"id": t.id, "if": condition_from_spec(t), "then": t.then, "once": True}
        )
        for t in request.opportunity
    ]
    return HeroSheet(
        choices=choices, motive=request.motive, means=list(request.means), opportunity=opportunity
    )


def trigger_spec(trigger) -> dict:
    # Trigger героя -> плоская возможность инструмента (обратно к condition_from_spec)
    cond = trigger.if_
    spec = {"id": trigger.id, "then": trigger.then, "kind": cond.type, "status": "", "gte": 0}
    if cond.type == "npc_status":
        spec.update(ref=cond.id, status=cond.is_)
    elif cond.type in ("attitude", "favor"):
        spec.update(ref=cond.npc if cond.type == "attitude" else cond.god, gte=cond.gte or 0)
    else:
        fields = {"flag": "name", "hero_has": "item", "hero_at": "location", "narrative": "text"}
        spec["ref"] = getattr(cond, fields[cond.type])
    return spec


def request_from_sheet(sheet) -> dict:
    # HeroSheet -> аргументы инструмента hero_sheet (обратно к sheet_from_request), для previous
    c = sheet.choices
    plus2 = [a for a, n in c.background_bonus.items() if n == 2]
    spec = c.background
    keys = [key for key, _ in origin_feat_keys(spec, c.species_choices)]
    picks = [c.feat_choices.get(key, []) for key in keys] + [[], []]
    return {
        "type": "hero_sheet", "name": c.name, "gender": c.gender or "none",
        "pronouns": c.pronouns, "species_id": c.species_id, "class_id": c.class_id,
        "ability_method": c.ability_method, "ability_scores": dict(c.ability_scores),
        "bonus_plus2": plus2[0] if plus2 else "none",
        "bonus_plus1": [a for a, n in c.background_bonus.items() if n == 1],
        "class_skills": list(c.class_skills), "weapon_masteries": list(c.weapon_masteries),
        "expertise": list(c.expertise), "fighting_style": c.fighting_style or "",
        "divine_order": order_value(c.feature_choices),
        "tome_cantrips": list(c.feature_choices.get("tome_cantrips", [])),
        "tome_rituals": list(c.feature_choices.get("tome_rituals", [])),
        "patron_name": c.feature_choices.get(PATRON, ["", ""])[0],
        "patron_look": c.feature_choices.get(PATRON, ["", ""])[-1],
        "class_kit": c.class_kit or "",
        "spells": list(c.spells), "prepared": list(c.prepared),
        "species_skill": c.species_choices.get("skill", "none"),
        "species_feat": c.species_choices.get("feat", ""),
        "feat_skills": list(picks[0]), "species_feat_skills": list(picks[1]),
        "background": {
            "name": spec.name, "abilities": list(spec.abilities), "skills": list(spec.skills),
            "tool": spec.tool, "feat": spec.feat, "equipment": list(spec.equipment),
            "gold_cp": spec.gold_cp, "description": spec.description,
        },
        "background_gear": c.background_gear, "motive": sheet.motive, "means": list(sheet.means),
        "opportunity": [trigger_spec(t) for t in sheet.opportunity],
    }


def hero_sheet(ctx, request):
    # лист героя: ровно один принятый вызов; проверка -- общий sheet_check (как у ручной правки)
    if ctx.sheet is not None:
        return Invalid(code="already_done", message="Лист героя уже принят.")
    try:
        sheet = sheet_from_request(request, ctx.registry)
    except ValueError as err:
        return Invalid(code="invalid_request", message=str(err))
    codes, messages = sheet_check(
        sheet, ctx.registry, known=ctx.task.known, taken_names=ctx.task.taken_names
    )
    if codes:
        return Invalid(code=codes[0], message="; ".join(messages))
    ctx.sheet = sheet
    return Decision(status="accepted", log=["Лист героя принят"])


def wash(ctx, request):
    hero = ctx.hero
    if hero.status == "dead":
        return Invalid(code="hero_dead", message="герой мёртв, мыться некому")
    removed = hygiene.wash(ctx.bundle.world, hero, ctx.bundle.world.clock.now_s)
    return Decision(
        status="accepted", result={"washed": True, "smelly_removed": removed},
        log=["Вонь смыта" if removed else "Помылся"],
    )


def companion_problem(hero, registry, request):
    # Invalid, если запрос про зверя не принимается, иначе None
    if "beast_companion" not in hero_feature_ids(hero, registry):
        return Invalid(code="no_beast_feature", message="у героя нет умения Зверь-спутник")
    if request.action == "join":
        if hero.companions:
            return Invalid(
                code="companion_exists", message="зверь уже есть: сначала dead или gone"
            )
        if not request.name or not request.kind:
            return Invalid(code="companion_fields", message="для join нужны name и kind")
    elif not hero.companions:
        return Invalid(code="no_companion", message="у героя нет зверя-спутника")
    return None


def companion_update(ctx, request):
    hero = ctx.hero
    problem = companion_problem(hero, ctx.registry, request)
    if problem is not None:
        return problem
    if request.action == "join":
        beast = Companion(name=request.name, kind=request.kind, notes=request.notes or "")
        hero.companions = [beast]
        log = f"Зверь-спутник: {request.name} ({request.kind}) с героем"
    else:
        word = "погиб" if request.action == "dead" else "ушёл"
        log = f"Зверь-спутник {hero.companions[0].name} {word}"
        hero.companions = []
    return Decision(
        status="accepted", result={"companions": [c.model_dump() for c in hero.companions]},
        log=[log],
    )
