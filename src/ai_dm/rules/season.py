"""Правила сезона и серии (Р3, docs/plan-r3.md): проверки чистые, сезон меняет apply_review."""

from ai_dm.state.season import EpisodeBrief, Gun, Season

ENDINGS_MIN = 2
ENDINGS_MAX = 4
BRIEF_NPCS_MAX = 3
PROGRESS_STEP_MAX = 2


def first_problem(checks):
    # первая причина отказа из ленивых проверок или None
    for check in checks:
        problem = check()
        if problem:
            return problem
    return None


def is_open(season) -> bool:
    return season is not None and season.outcome is None


def lead_alive(world, season) -> bool:
    npc = world.npcs.get(season.lead_npc_id)
    return npc is not None and npc.status == "alive"


def lead_problem(world, npc_id):
    npc = world.npcs.get(npc_id)
    if npc is None:
        return f"нет НПС {npc_id!r}"
    if npc.status != "alive":
        return f"НПС {npc_id!r} не жив: главным быть не может"
    return None


def guns_problem(guns, cfg):
    if len(guns) > cfg.guns_max:
        return f"ружей {len(guns)}: не больше {cfg.guns_max}"
    ids = [gun.id for gun in guns]
    if len(set(ids)) != len(ids):
        return "id ружей повторяются"
    return None


def plan_problem(world, plan, cfg, *, resolving=False):
    # причина отказа season_plan или None; resolving -- текущий сезон разрешается в этом же ответе
    endings = len(plan.endings)
    return first_problem((
        lambda: None if resolving or not is_open(world.season)
        else "сезон ещё не разрешён: сначала episode_review с outcome",
        lambda: lead_problem(world, plan.lead_npc_id),
        lambda: None if plan.desire.strip() else "желание сезона пусто",
        lambda: None if ENDINGS_MIN <= endings <= ENDINGS_MAX
        else f"финалов {endings}: нужно от {ENDINGS_MIN} до {ENDINGS_MAX}",
        lambda: guns_problem(plan.guns, cfg),
    ))


def open_season(world, plan, now_s) -> Season:
    # новый сезон по плану; в мир не кладёт -- это делает граница главы
    return Season(
        number=world.season_seq + 1, lead_npc_id=plan.lead_npc_id, desire=plan.desire.strip(),
        obstacles=list(plan.obstacles), endings=list(plan.endings),
        guns=[Gun(id=gun.id, text=gun.text) for gun in plan.guns], started_at_s=now_s,
    )


def loaded_ids(season) -> set:
    return {gun.id for gun in season.guns if gun.state == "loaded"}


def unloaded_problem(season, gun_ids):
    loaded = loaded_ids(season)
    for gun_id in gun_ids:
        if gun_id not in loaded:
            return f"ружья {gun_id!r} нет среди заряженных"
    return None


def touched_problem(season, review):
    touched = list(review.fired_gun_ids) + list(review.dropped_gun_ids)
    if len(set(touched)) != len(touched):
        return "ружьё названо дважды"
    return unloaded_problem(season, touched)


def length_problem(world, season, review, cfg):
    # сезон разрешается не раньше episodes_min (если главный НПС жив) и не позже episodes_max
    episodes = season.episodes + 1
    if review.outcome is None:
        if episodes >= cfg.episodes_max:
            return f"серия {episodes} -- последняя (предел {cfg.episodes_max}): нужен outcome"
        return None
    if episodes < cfg.episodes_min and lead_alive(world, season):
        return f"рано разрешать сезон: серия {episodes}, минимум {cfg.episodes_min}"
    return None


def review_problem(world, season, review, cfg):
    # причина отказа episode_review или None
    if not is_open(season):
        return "нет открытого сезона"
    delta = review.progress_delta
    return first_problem((
        lambda: None if 0 <= delta <= PROGRESS_STEP_MAX
        else f"progress_delta {delta}: от 0 до {PROGRESS_STEP_MAX}",
        lambda: touched_problem(season, review),
        lambda: length_problem(world, season, review, cfg),
    ))


def apply_review(season, review) -> None:
    season.episodes += 1
    season.progress += review.progress_delta
    for gun in season.guns:
        if gun.id in review.fired_gun_ids:
            gun.state = "fired"
        elif gun.id in review.dropped_gun_ids:
            gun.state = "dropped"
    if review.outcome is not None:
        season.outcome = review.outcome


def npcs_problem(world, npc_ids):
    if len(npc_ids) > BRIEF_NPCS_MAX:
        return f"НПС брифа {len(npc_ids)}: не больше {BRIEF_NPCS_MAX}"
    for npc_id in npc_ids:
        if npc_id not in world.npcs:
            return f"нет НПС {npc_id!r}"
    return None


def brief_problem(world, season, brief):
    # причина отказа episode_brief или None; season -- сезон, в котором пойдёт серия
    return first_problem((
        lambda: None if is_open(season) else "нет открытого сезона: сначала season_plan",
        lambda: None if brief.goal.strip() else "цель серии пуста",
        lambda: None if brief.done_when.strip() else "условие завершения серии пусто",
        lambda: None if brief.kind == "respite" or brief.b_thread.strip()
        else "у серии story нужна нить B: чем она двигает сезон",
        lambda: npcs_problem(world, brief.npc_ids),
        lambda: unloaded_problem(season, brief.gun_ids),
    ))


def make_brief(brief) -> EpisodeBrief:
    return EpisodeBrief(
        kind=brief.kind, hook=brief.hook.strip(), goal=brief.goal.strip(),
        done_when=brief.done_when.strip(), tone=brief.tone.strip(), npc_ids=list(brief.npc_ids),
        a_thread=brief.a_thread.strip(), b_thread=brief.b_thread.strip(),
        gun_ids=list(brief.gun_ids),
    )


def respite_due(season, cfg) -> bool:
    # следующая серия -- передышка: её номер кратен respite_every
    if not is_open(season):
        return False
    return (season.episodes + 1) % cfg.respite_every == 0
