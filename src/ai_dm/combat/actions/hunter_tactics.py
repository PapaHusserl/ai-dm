"""Тактика защиты Охотника 7: Ускользание от орды и Защита от мультиатаки (К8.10)."""

from ai_dm.rules.derived import hero_feature_ids
from ai_dm.state.creature import ActiveEffect, Expiry

MARK = "multiattack_defense"


def has(engine, ref, option) -> bool:
    return engine.is_hero(ref) and option in hero_feature_ids(engine.heroes[ref], engine.registry)


def marked(engine, ref, target_ref) -> bool:
    return any(
        e.id == MARK and e.params.get("attacker") == ref
        for e in engine.creature(target_ref).active_effects
    )


def hindrance(engine, ref, target_ref, provoked) -> str:
    # помеха атаке по Охотнику: провоцированной -- Ускользание, после попадания в этот ход -- Защита
    if provoked and has(engine, target_ref, "escape_the_horde"):
        return "Ускользание от орды"
    if has(engine, target_ref, MARK) and marked(engine, ref, target_ref):
        return "Защита от мультиатаки"
    return ""


def hinder(base_adv, base_note, note):
    # помеха гасит преимущество в обычный бросок; None (атаковать нельзя) не трогаем
    if not note or base_adv is None:
        return base_adv, base_note
    base_adv = {"normal": "disadvantage", "advantage": "normal"}.get(base_adv, base_adv)
    return base_adv, ", ".join(n for n in (base_note, note) if n)


def mark(engine, ref, target_ref) -> None:
    # попавший по Охотнику с Защитой от мультиатаки до конца своего хода бьёт его с помехой
    if not has(engine, target_ref, MARK) or marked(engine, ref, target_ref):
        return
    engine.creature(target_ref).active_effects.append(
        ActiveEffect(
            id=MARK, source=ref, kind="flag", params={"attacker": ref},
            expires=Expiry(kind="end_of_turn", value=0, owner=ref),
        )
    )
