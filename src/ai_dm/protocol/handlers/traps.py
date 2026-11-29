from ai_dm.content.models.common import SKILLS
from ai_dm.protocol.decision import Decision, Invalid
from ai_dm.protocol.handlers.hazard import spring
from ai_dm.protocol.handlers.resources import spent_fail_ref
from ai_dm.protocol.handlers.world import rejected
from ai_dm.rules import checks
from ai_dm.rules.derived import skill_bonus, skill_parts
from ai_dm.rules.hidden import trap_condition
from ai_dm.rules.roll_pipeline import RollRequest, roll, spent_lines

DISARM_POSITION = "risky"


def hero_dead():
    return Invalid(code="hero_dead", message="герой мёртв: ловушки его уже не касаются")


def placed_of(ctx, trap_id):
    # (локация героя, размещённая ловушка) или Invalid: нет такого id в месте героя
    location = ctx.bundle.world.locations[ctx.hero.location_id]
    hidden = location.hidden
    placed = next((t for t in (hidden.traps if hidden else []) if t.id == trap_id), None)
    if placed is None:
        return Invalid(
            code="unknown_trap", message=f"в этом месте нет ловушки {trap_id!r} (id из блока traps)"
        )
    return location, placed


def trap_search(ctx, request):
    # бросок героя без СЛ и без цены (исхода у него нет); находит скрытые ловушки своего навыка
    if ctx.hero.status == "dead":
        return hero_dead()
    hero = ctx.hero
    request_roll = RollRequest(
        kind="check", actor=hero, actor_id=hero.id, ability=SKILLS[request.skill],
        skill=request.skill, bonus=skill_bonus(hero, ctx.registry, request.skill),
        bonus_parts=skill_parts(hero, ctx.registry, request.skill),
        now_s=ctx.bundle.world.clock.now_s,
    )
    result = roll(request_roll, ctx.rng, ctx.registry)
    ref = ctx.add_roll(result, hero.id)
    hidden = ctx.bundle.world.locations[hero.location_id].hidden
    found = []
    for placed in hidden.traps if hidden else []:
        detect = ctx.registry.get("trap", placed.trap_id).detect
        if placed.state == "hidden" and detect.skill == request.skill and result.total >= detect.dc:
            placed.state = "found"
            found.append(placed)
    signal = None
    if found:
        names = ", ".join(ctx.registry.get("trap", t.trap_id).name for t in found)
        signal = f"Герой нашёл ловушки: {names}. Опиши, как он их заметил."
    return Decision(
        status="accepted", result={"roll_ref": ref, "found": [t.id for t in found]},
        log=[f"Поиск ловушек: {result.log.text}"], signal_to_master=signal,
    )


def disarm_target(ctx, request):
    # (локация, найденная ловушка) или Invalid / отказ: мёртв, нет id, скрыта, уже не действует
    if ctx.hero.status == "dead":
        return hero_dead()
    found = placed_of(ctx, request.trap_id)
    if isinstance(found, Invalid):
        return found
    placed = found[1]
    if placed.state == "hidden":
        return Invalid(code="trap_hidden", message=f"ловушка {placed.id!r} ещё не найдена")
    if placed.state != "found":
        name = ctx.registry.get("trap", placed.trap_id).name
        return rejected(
            f"ловушка {placed.id} уже не действует",
            f"Ловушка «{name}» уже обезврежена или сработала: обезвреживать нечего. "
            "Опиши по факту.",
        )
    return found


def trap_disarm(ctx, request):
    target = disarm_target(ctx, request)
    if not isinstance(target, tuple):
        return target
    location, placed = target
    trap = ctx.registry.get("trap", placed.trap_id)
    disarm = trap.disarm
    done = f"Ловушка обезврежена: {trap.name}"
    if disarm.skill is None:
        placed.state = "disarmed"
        return Decision(status="accepted", result={"disarmed": True}, log=[done])
    result = checks.skill_check(
        ctx.hero, ctx.registry, ctx.rng, disarm.skill, dc=disarm.dc,
        tags={"position": DISARM_POSITION}, now_s=ctx.bundle.world.clock.now_s,
    )
    ref = ctx.add_roll(result, ctx.hero.id)
    data = {
        "roll_ref": ref, "outcome": result.outcome, "dc": result.dc, "total": result.total,
        "position": DISARM_POSITION, "disarmed": result.outcome != "fail",
    }
    log = [result.log.text, *spent_lines(result)]
    if result.outcome != "fail":
        placed.state = "disarmed"
        return Decision(status="accepted", result=data, log=[*log, done])
    # провал платится срабатыванием ловушки: цена шага 265 закрыта, бросок потрачен
    ctx.used_rolls.add(ref)
    spring_log, spring_data = spring(ctx, location, placed)
    return Decision(status="accepted", result={**data, **spring_data}, log=[*log, *spring_log])


def trap_trigger(ctx, request):
    if ctx.hero.status == "dead":
        return hero_dead()
    found = placed_of(ctx, request.trap_id)
    if isinstance(found, Invalid):
        return found
    location, placed = found
    if placed.state in ("disarmed", "sprung"):
        return rejected(
            f"ловушка {placed.id} уже не действует",
            f"Ловушка «{ctx.registry.get('trap', placed.trap_id).name}» уже обезврежена или "
            "сработала: повторно не срабатывает. Опиши по факту.",
        )
    ref = request.failed_roll_ref
    if ref is not None and not spent_fail_ref(ctx, ref):
        return rejected(
            "ловушка по негодному броску",
            "failed_roll_ref — только ещё не использованный проваленный бросок героя этого хода: "
            "ловушка не сработала. Опиши по факту.",
        )
    log, data = spring(ctx, location, placed)
    return Decision(status="accepted", result=data, log=log)


def trap_escape(ctx, request):
    # бросок без позиции и цены: провал оставляет героя опутанным, повтор допустим
    hero = ctx.hero
    if hero.status == "dead":
        return hero_dead()
    net = trap_condition(ctx.registry, hero.creature)
    if net is None:
        return rejected(
            "освобождаться не от чего",
            "На герое нет состояния от ловушки, из которого можно освободиться. Опиши по факту.",
        )
    condition, trap = net
    result = checks.skill_check(
        hero, ctx.registry, ctx.rng, trap.escape.skill, dc=condition.dc,
        now_s=ctx.bundle.world.clock.now_s,
    )
    ref = ctx.add_roll(result, hero.id)
    freed = result.outcome != "fail"
    log = [result.log.text, *spent_lines(result)]
    if freed:
        hero.creature.conditions.remove(condition)
        log.append(f"Освободился из ловушки: {trap.name}")
    data = {"roll_ref": ref, "outcome": result.outcome, "freed": freed}
    return Decision(status="accepted", result=data, log=log)
