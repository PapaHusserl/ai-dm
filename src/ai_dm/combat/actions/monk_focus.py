from ai_dm.combat.actions import rogue
from ai_dm.core.dice import roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import martial_arts_die
from ai_dm.rules.feature_use import wholeness_heal
from ai_dm.rules.rage import incapacitated

# Монах 6–10 (К8.6): Целостность тела (Открытая ладонь 6) и Обострённый фокус (10) --
# три удара Шквала, временные HP Терпеливой защиты, Поступь ветра с союзником.
# Поступь ветра с союзником: params["ally"] идёт с монахом до конца хода
WIND_ALLY = "step_of_wind_ally"


def heightened(engine, ref) -> bool:
    return rogue.has(engine, ref, "heightened_focus")


def flurry_count(engine, ref) -> int:
    # удары Шквала: три с Обострённым фокусом
    return 3 if heightened(engine, ref) else 2


def focus_temp(engine, ref) -> None:
    # Терпеливая защита за очко с Обострённым фокусом: временные HP -- два броска кости боевых
    # искусств, не ниже имеющихся
    if not heightened(engine, ref):
        return
    die = martial_arts_die(engine.heroes[ref], engine.registry)
    creature = engine.creature(ref)
    creature.hp_temp = max(creature.hp_temp, roll_dice(f"2d{die}", engine.rng).total)
    engine.log(f"  Обострённый фокус: временные HP {creature.hp_temp}")


def take_ally(engine, ref, option) -> None:
    # Поступь ветра за очко с союзником (пункт с params["ally"])
    ally = option.params.get("ally")
    if ally is None:
        return
    rogue.turn_flag(engine, ref, WIND_ALLY, {"ally": ally})
    engine.log(f"  {engine.name(ally)} движется вместе с монахом")


def _carried(engine, ref, part) -> bool:
    # союзник, которого монах может взять: дееспособный, своей стороны и зоны, не больше Большого
    from ai_dm.combat.actions.attack import SIZES, target_size

    me = engine.part(ref)
    if part.ref == ref or part.side != me.side or part.zone_id != me.zone_id:
        return False
    small = SIZES.index(target_size(engine, part.ref)) <= SIZES.index("large")
    return small and _able(engine, part.ref)


def _able(engine, ref) -> bool:
    # согласный и в силах идти: жив, на ногах, без недееспособности
    return engine.is_capable(ref) and not incapacitated(engine.creature(ref))


def wind_allies(engine, ref) -> list[str]:
    return [p.ref for p in engine.state.participants if _carried(engine, ref, p)]


def wind_follow(engine, ref, from_zone, to_zone) -> None:
    # монах сменил зону: союзник Поступи ветра идёт следом без провокаций
    chosen = [e for e in engine.creature(ref).active_effects if e.id == WIND_ALLY]
    if not chosen:
        return
    ally = engine.part(chosen[0].params["ally"])
    if ally.zone_id != from_zone or not _able(engine, ally.ref):
        return
    engine.record_move(ally.ref, from_zone, to_zone)
    ally.zone_id = to_zone
    engine.log(f"  {engine.name(ally.ref)} следует за монахом (Поступь ветра)")


def wholeness(engine, ref, option) -> list[DomainEvent]:
    # Целостность тела: бонусным лечение кость боевых искусств + Мдр
    engine.part(ref).turn.bonus = False
    healed = wholeness_heal(engine.heroes[ref], engine.registry, engine.rng)
    engine.log(f"{engine.name(ref)}: Целостность тела +{healed}, {engine.hp_text(ref)}")
    return []
