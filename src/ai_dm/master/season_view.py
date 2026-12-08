"""Сезон и бриф серии для рассказчика (Р3.6, docs/plan-r3.md)."""


def npc_ref(world, npc_id):
    npc = world.npcs.get(npc_id)
    return {"id": npc_id, "name": npc_id if npc is None else npc.name}


def season_data(world):
    # открытый сезон без финалов и отработанных ружей (решение 8); разрешённый -- не показываем
    season = world.season
    if season is None or season.outcome is not None:
        return {}
    data = {
        "number": season.number,
        "lead": npc_ref(world, season.lead_npc_id),
        "desire": season.desire,
        "obstacles": list(season.obstacles),
        "guns": [{"id": g.id, "text": g.text} for g in season.guns if g.state == "loaded"],
        "progress": season.progress,
        "episodes": season.episodes,
    }
    return {"season": {k: v for k, v in data.items() if v or k in ("progress", "episodes")}}


def episode_data(world, chapter):
    # бриф текущей главы; пустые поля не выводятся
    brief = None if chapter is None else chapter.brief
    if brief is None:
        return {}
    texts = {g.id: g.text for g in world.season.guns} if world.season is not None else {}
    data = {
        "kind": brief.kind,
        "hook": brief.hook,
        "goal": brief.goal,
        "done_when": brief.done_when,
        "tone": brief.tone,
        "npcs": [npc_ref(world, i) for i in brief.npc_ids],
        "a_thread": brief.a_thread,
        "b_thread": brief.b_thread,
        "guns": [{"id": i, "text": texts.get(i, "")} for i in brief.gun_ids],
    }
    return {"episode": {k: v for k, v in data.items() if v}}


def wrap_up_data(chapter, cfg):
    # «дожми развязку»: до лимита сцен главы осталось не больше wrap_up_scenes
    if chapter is None or chapter.closed_reason is not None:
        return {}
    left = cfg.scene.max_per_chapter - chapter.scene_count
    return {"wrap_up": True} if left <= cfg.season.wrap_up_scenes else {}
