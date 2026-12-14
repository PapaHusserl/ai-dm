from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.feature_use import second_wind_heal, tireless_temp
from ai_dm.state.creature import ActiveEffect, Expiry


def second_wind(engine, ref, option) -> list[DomainEvent]:
    hero = engine.heroes[ref]
    engine.part(ref).turn.bonus = False
    healed = second_wind_heal(hero, engine.registry, engine.rng)
    engine.log(f"{engine.name(ref)}: Второе дыхание +{healed}, {engine.hp_text(ref)}")
    if "tactical_shift" in hero_feature_ids(hero, engine.registry):
        engine.part(ref).turn.disengaged = True
        engine.log("  Тактический сдвиг: ход не провоцирует атаки")
    return []


def tireless(engine, ref, option) -> list[DomainEvent]:
    hero = engine.heroes[ref]
    engine.part(ref).turn.action = False
    temp = tireless_temp(hero, engine.registry, engine.rng)
    engine.log(f"{engine.name(ref)}: Неутомимость, временные HP {temp}")
    return []


def athlete_crit(engine, ref, crit) -> None:
    # Выдающийся атлет: после критического попадания ход не провоцирует атаки
    if not crit or not engine.is_hero(ref):
        return
    if "remarkable_athlete" in hero_feature_ids(engine.heroes[ref], engine.registry):
        engine.part(ref).turn.disengaged = True
        engine.log("  Выдающийся атлет: ход не провоцирует атаки")


def light_mark(engine, ref, info) -> None:
    # атака лёгким оружием в действии Атака открывает удар второй рукой (флаг до конца хода)
    if not engine.is_hero(ref) or info.weapon_id is None:
        return
    if "light" not in engine.registry.get("weapon", info.weapon_id).properties:
        return
    effects = engine.creature(ref).active_effects
    effects[:] = [e for e in effects if e.id != "light_attack"]
    effects.append(
        ActiveEffect(
            id="light_attack", source=ref, kind="flag", params={"weapon": info.weapon_id},
            expires=Expiry(kind="end_of_turn", value=0, owner=ref),
        )
    )


def horde_mark(engine, ref, info, target_ref) -> None:
    # Истребитель орд: первая атака оружием за ход открывает вторую (флаг до конца хода героя)
    if not engine.is_hero(ref) or info.weapon_id is None:
        return
    if "horde_breaker" not in hero_feature_ids(engine.heroes[ref], engine.registry):
        return
    if any(e.id == "horde_breaker" for e in engine.creature(ref).active_effects):
        return
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id="horde_breaker", source=ref, kind="flag",
            params={
                "weapon": info.id, "target": target_ref,
                "zone": engine.part(target_ref).zone_id, "used": False,
            },
            expires=Expiry(kind="end_of_turn", value=0, owner=ref),
        )
    )


def horde_breaker(engine, ref, option) -> list[DomainEvent]:
    # вторая атака тем же оружием без траты действия и атак
    # локальный импорт: цикл импортов attack <-> features
    from ai_dm.combat.actions import attack

    flag = [e for e in engine.creature(ref).active_effects if e.id == "horde_breaker"][0]
    flag.params["used"] = True
    infos = [i for i in attack.attacks_of(engine, ref) if i.id == option.params["weapon"]]
    if not infos:
        return []
    return attack.attack(engine, ref, option.params["target"], infos[0])
