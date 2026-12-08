"""Сезон и бриф серии в /debug (шаг Р3.7, решение 11): всё, включая финалы и ружья."""

from ai_dm.rules.season import respite_due

GUN_STATES = {"loaded": "заряжено", "fired": "выстрелило", "dropped": "снято"}
OUTCOMES = {"achieved": "достиг", "abandoned": "отказался", "changed": "желание изменилось"}
KINDS = {"story": "сюжетная", "respite": "передышка"}
# поля брифа: (подпись, имя поля); пустые не выводятся
BRIEF_FIELDS = (
    ("завязка", "hook"), ("цель", "goal"), ("условие", "done_when"), ("тон", "tone"),
    ("нить A", "a_thread"), ("нить B", "b_thread"),
)


def npc_label(world, npc_id) -> str:
    npc = world.npcs.get(npc_id)
    return npc_id if npc is None else f"{npc.name} ({npc_id})"


def season_lines(world, cfg) -> list[str]:
    # cfg -- SeasonConfig; нет сезона -- одна строка
    season = world.season
    if season is None:
        return ["Сезон: нет"]
    lines = [
        f"Сезон {season.number}: {npc_label(world, season.lead_npc_id)}",
        f"— желание: {season.desire}",
    ]
    lines += [f"— помеха: {text}" for text in season.obstacles]
    lines += [f"— финал: {text}" for text in season.endings]
    lines += [f"— ружьё {gun.id} ({GUN_STATES[gun.state]}): {gun.text}" for gun in season.guns]
    lines.append(f"— прогресс {season.progress}, серий {season.episodes}")
    if season.outcome is not None:
        lines.append(f"— исход: {OUTCOMES[season.outcome]}")
    if respite_due(season, cfg):
        lines.append("— пора передышку")
    return lines


def episode_lines(world, chapter) -> list[str]:
    brief = None if chapter is None else chapter.brief
    if brief is None:
        return ["Серия: брифа нет"]
    lines = [f"Серия ({KINDS[brief.kind]})"]
    for label, name in BRIEF_FIELDS:
        if value := getattr(brief, name):
            lines.append(f"— {label}: {value}")
    if brief.npc_ids:
        lines.append("— НПС: " + ", ".join(npc_label(world, i) for i in brief.npc_ids))
    if brief.gun_ids:
        guns = {gun.id: gun.text for gun in (world.season.guns if world.season else [])}
        lines += [f"— ружьё {i}: {guns.get(i, '?')}" for i in brief.gun_ids]
    return lines


def debug_lines(bundle, cfg) -> list[str]:
    world = bundle.world
    return season_lines(world, cfg) + episode_lines(world, bundle.session.current_chapter)
