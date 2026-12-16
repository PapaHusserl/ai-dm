from ai_dm.core.clock import DAY
from ai_dm.rules.creatures import live_effects
from ai_dm.state.creature import ActiveEffect

# Оживление: тело мёртвого не старше минуты; под Покоем срок возвращения не идёт — до 10 дней.
# Оживление мёртвых: окно заклинания (window_s эффекта revive) — 10 дней.
WINDOW_S = 60
REPOSE_WINDOW_S = 10 * DAY
# штраф к d20 вернувшегося (Оживление мёртвых): снижается на 1 за каждый длинный отдых — у NPC
# отдых не ведётся, считаем сутки мира
ORDEAL = "revival_ordeal"


def window_of(spell) -> int:
    effect = next((e for e in spell.effects if e.type == "revive"), None)
    return WINDOW_S if effect is None or effect.window_s is None else effect.window_s


def revivable(npc, now_s, window_s=WINDOW_S) -> bool:
    # мёртвый именованный NPC с состоянием, смерть которого внутри окна (now_s — часы мира; в бою
    # проекция по раундам)
    if npc.status != "dead" or npc.creature is None or npc.death is None:
        return False
    window = window_s
    if any(e.kind == "gentle_repose" for e in live_effects(npc.creature, now_s)):
        window = max(window, REPOSE_WINDOW_S)
    return npc.death.at_s >= now_s - window


def raise_npc(npc, spell=None, now_s=0) -> None:
    npc.status = "alive"
    npc.creature.hp_current = 1
    # чистый лист: ни состояний, ни эффектов
    npc.creature.conditions = []
    npc.creature.active_effects = []
    npc.death = None
    effect = None if spell is None else next(e for e in spell.effects if e.type == "revive")
    if effect is not None and effect.penalty:
        npc.creature.active_effects.append(
            ActiveEffect(
                id=spell.id, source=spell.id, kind=ORDEAL,
                params={"amount": effect.penalty, "at_s": now_s},
            )
        )


def ordeal_penalty(effect, now_s) -> int:
    # штраф сейчас: исходный минус прошедшие сутки, не ниже 0; без часов — полный
    days = 0 if now_s is None else max(0, now_s - effect.params["at_s"]) // DAY
    return max(0, effect.params["amount"] - days)
