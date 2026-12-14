import copy

from ai_dm.combat.actions import rogue
from ai_dm.combat.actions.monk import FOCUS, focus_dc, focus_left, spend_focus
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.dice import roll_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, martial_arts_die
from ai_dm.rules.modifiers.conditions import with_implied

# Монах (К4, П3): умения, которые срабатывают сами -- Отражение атак (решение 3), Необычный
# метаболизм, Медленное падение.
BPS = ("bludgeoning", "piercing", "slashing")
# Отражение атак: перенаправление снаряда -- в пределах 60 фт
DEFLECT_RANGE_FT = 60


def can_react(engine, ref, feature_id) -> bool:
    # монах с умением, реакция не потрачена, дееспособен
    if not rogue.has(engine, ref, feature_id) or not engine.part(ref).turn.reaction:
        return False
    conditions = {c.id for c in with_implied(engine.creature(ref))}
    return engine.is_capable(ref) and "incapacitated" not in conditions


def deflect(engine, ref, target_ref, total, info) -> tuple[int, list[DomainEvent]]:
    # Отражение атак: реакция монаха снижает дробящий/колющий/рубящий урон на 1к10 + Лов + уровень;
    # до 0 и есть очко -- перенаправление в атакующего, если он досягаем
    hit = total > 0 and info.damage_type in BPS
    if not hit or not can_react(engine, target_ref, "deflect_attacks"):
        return total, []
    engine.part(target_ref).turn.reaction = False
    hero = engine.heroes[target_ref]
    cut = roll_dice("1d10", engine.rng).total + ability_mod(hero, "dex")
    left = max(0, total - cut - hero.sheet.class_level("monk"))
    engine.log(f"  {engine.name(target_ref)}: Отражение атак: {total} → {left}")
    ready = left == 0 and focus_left(engine, target_ref) > 0
    if not ready or not in_reach(engine, target_ref, ref, info):
        return left, []
    return 0, redirect(engine, target_ref, ref, info)


def in_reach(engine, ref, other, info) -> bool:
    # ближняя атака -- атакующий в той же зоне, снаряд -- в пределах 60 фт
    zones = engine.state.zones
    steps = distance(zones, engine.part(ref).zone_id, engine.part(other).zone_id)
    if info.kind == "melee":
        return steps == 0
    return range_band_ft(steps) <= DEFLECT_RANGE_FT


def redirect(engine, ref, attacker, info) -> list[DomainEvent]:
    # 1 очко: спас Ловкости атакующего или 2 кости боевых искусств + Лов урона того же типа
    from ai_dm.combat import downed

    spend_focus(engine, ref)
    hero = engine.heroes[ref]
    dc = focus_dc(engine, ref)
    engine.log(f"  {engine.name(ref)} перенаправляет удар в {engine.name(attacker)} (СЛ {dc})")
    if engine.save(attacker, "dex", dc).outcome == "success":
        return []
    die = martial_arts_die(hero, engine.registry)
    amount = max(0, roll_dice(f"2d{die}", engine.rng).total + ability_mod(hero, "dex"))
    dealt = engine.damage(attacker, amount, info.damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(attacker)}: {engine.hp_text(attacker)}")
    return downed.after_damage(engine, attacker, dealt, ref)


def metabolism(engine) -> None:
    # Необычный метаболизм при броске инициативы: все очки фокуса и лечение кость б. и. + уровень,
    # раз за долгий отдых; автоматически, если потрачен фокус или есть урон
    for ref, hero in engine.heroes.items():
        creature = hero.creature
        pool = creature.resources.get("uncanny_metabolism")
        focus = creature.resources.get(FOCUS)
        if pool is None or pool.current <= 0 or focus is None or creature.hp_current <= 0:
            continue
        if focus.current >= focus.max and creature.hp_current >= creature.hp_max:
            continue
        pool.current -= 1
        focus.current = focus.max
        die = martial_arts_die(hero, engine.registry)
        heal = roll_dice(f"1d{die}", engine.rng).total + hero.sheet.class_level("monk")
        creature.hp_current = min(creature.hp_max, creature.hp_current + heal)
        engine.log(f"{engine.name(ref)}: Необычный метаболизм (фокус {focus.max}, +{heal} HP)")


def slow_fall(engine, ref) -> int:
    # Медленное падение: реакция снижает урон от падения на 5 × уровень монаха
    if not can_react(engine, ref, "slow_fall"):
        return 0
    engine.part(ref).turn.reaction = False
    cut = 5 * engine.heroes[ref].sheet.class_level("monk")
    engine.log(f"  {engine.name(ref)}: Медленное падение (−{cut})")
    return cut


def damage_rank(engine, ref, damage_type) -> int:
    # чем больше, тем больнее цели: иммунитет 0, сопротивление 1, обычный 2, уязвимость 3
    if not engine.monster_of(ref):
        return 2
    monster = engine.monster(ref)
    if damage_type in monster.damage_immunities:
        return 0
    if damage_type in monster.damage_resistances:
        return 1
    return 3 if damage_type in monster.damage_vulnerabilities else 2


def empowered(engine, ref, target_ref, info):
    # Мощные удары (монах 6, решение 13): безоружный удар -- силовой; дробящий, если его
    # цель режет меньше
    if info.id != "unarmed" or not rogue.has(engine, ref, "empowered_strikes"):
        return info
    force = damage_rank(engine, target_ref, "force")
    kind = "bludgeoning" if damage_rank(engine, target_ref, "bludgeoning") > force else "force"
    word = "силовым полем" if kind == "force" else "дробящим"
    engine.log(f"  {engine.name(ref)}: Мощные удары — {word}")
    changed = copy.copy(info)
    changed.damage_type = kind
    return changed


# Самовосстановление (монах 10): одно состояние за конец своего хода, по порядку
RESTORED = ("charmed", "frightened", "poisoned")


def self_restore(engine, ref) -> None:
    if not rogue.has(engine, ref, "self_restoration"):
        return
    creature = engine.creature(ref)
    for state in RESTORED:
        found = [c for c in creature.conditions if c.id == state]
        if found:
            creature.conditions.remove(found[0])
            name = engine.registry.get("condition", state).name
            engine.log(f"{engine.name(ref)}: Самовосстановление — снято «{name}»")
            return
