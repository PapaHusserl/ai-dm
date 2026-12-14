from ai_dm.combat.actions import monk_focus, rogue, standard
from ai_dm.combat.actions.monk_focus import WIND_ALLY
from ai_dm.core.dice import parse_dice
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, ability_part, martial_arts_die, proficiency
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

# Монах в бою (К4, П3): Боевые искусства, фокус (Шквал ударов, Терпеливая защита, Поступь ветра),
# Открытая ладонь, Ошеломляющий удар, Движение без доспехов; то, что срабатывает само, -- monk_auto.
# Флаги хода -- ActiveEffect(kind="flag") до конца хода (rogue.turn_flag).
FOCUS = "focus"
# идут удары Шквала: на их попадания -- Открытая ладонь
FLURRY = "flurry_of_blows"
# выбран эффект Открытой ладони на ход (params["effect"])
OPEN_HAND = "open_hand"
# выбран Ошеломляющий удар / уже сработал в этом ходу
STUN = "stunning_strike"
STUN_USED = "stunning_strike_used"
# Ошеломляющий удар не прошёл: следующая атака по цели с преимуществом
STUN_MARK = "stunning_strike_mark"
FLAGS = (FLURRY, OPEN_HAND, STUN, STUN_USED, WIND_ALLY)
# варианты Открытой ладони в порядке меню (авто-герой берёт первый)
EFFECTS = {"addle": "Сбить с толку", "push": "Оттолкнуть", "topple": "Опрокинуть"}


def focus_left(engine, ref) -> int:
    pool = engine.creature(ref).resources.get(FOCUS)
    return 0 if pool is None else pool.current


def spend_focus(engine, ref) -> None:
    engine.creature(ref).resources[FOCUS].current -= 1


def focus_dc(engine, ref) -> int:
    # Сл спасброска фокуса: 8 + Мдр + мастерство
    hero = engine.heroes[ref]
    return 8 + ability_mod(hero, "wis") + proficiency(hero, engine.registry)


def flag(engine, ref, flag_id):
    found = [e for e in engine.creature(ref).active_effects if e.id == flag_id]
    return found[0] if found else None


def drop_flag(engine, ref, flag_id) -> None:
    effects = engine.creature(ref).active_effects
    effects[:] = [e for e in effects if e.id != flag_id]


def unarmored(engine, ref) -> bool:
    equipped = engine.heroes[ref].equipped
    return equipped.armor is None and equipped.shield is None


def martial_active(engine, ref) -> bool:
    # Боевые искусства действуют без доспеха и щита
    return rogue.has(engine, ref, "martial_arts") and unarmored(engine, ref)


def monk_weapon(weapon) -> bool:
    # оружие монаха: простое ближнего боя и воинское ближнего боя со свойством «лёгкое»
    if weapon.kind != "melee":
        return False
    return weapon.category == "simple" or (
        weapon.category == "martial" and "light" in weapon.properties
    )


def monk_attack(engine, info) -> bool:
    # безоружный удар или оружие монаха (Ошеломляющий удар, Боевые искусства)
    if info.id == "unarmed":
        return True
    if info.weapon_id is None:
        return False
    return monk_weapon(engine.registry.get("weapon", info.weapon_id))


def martial(engine, ref, info) -> None:
    # Боевые искусства: Ловкость вместо Силы, если она больше; кость боевых искусств вместо
    # кости оружия, если она больше; безоружный удар -- кость + характеристика
    if not martial_active(engine, ref) or not monk_attack(engine, info):
        return
    hero = engine.heroes[ref]
    old = info.bonus_parts[0]
    ability = "dex" if ability_mod(hero, "dex") > ability_mod(hero, "str") else "str"
    new = ability_part(hero, ability)
    info.ability = ability
    info.bonus += new[1] - old[1]
    info.bonus_parts = [new, *info.bonus_parts[1:]]
    die = martial_arts_die(hero, engine.registry)
    if info.dice is None:
        info.dice = f"1d{die}"
        info.damage_bonus = new[1]
        info.damage_parts = [new]
        return
    if info.damage_parts and info.damage_parts[0] == old:
        info.damage_bonus += new[1] - old[1]
        info.damage_parts = [new, *info.damage_parts[1:]]
    parsed = parse_dice(info.dice)
    if parsed.count == 1 and parsed.sides < die:
        info.dice = f"1d{die}"


def can_martial_strike(engine, ref) -> bool:
    # бонусный безоружный удар (SRD 5.2.1): без условия «после Атаки», без доспеха и щита
    return engine.part(ref).turn.bonus and martial_active(engine, ref)


def can_flurry(engine, ref) -> bool:
    return engine.part(ref).turn.bonus and rogue.has(engine, ref, "monks_focus") \
        and focus_left(engine, ref) > 0


def unarmed_info(engine, ref):
    # локальный импорт: цикл импортов attack <-> monk
    from ai_dm.combat.actions.attack import attacks_of

    return [i for i in attacks_of(engine, ref) if i.id == "unarmed"][0]


def reachable(engine, ref, info) -> list[str]:
    # цели безоружного удара: боеспособные враги в досягаемости
    from ai_dm.combat.actions.attack import attack_targets, base_advantage

    return [
        t for t in attack_targets(engine, ref)
        if engine.part(t).status == "active" and base_advantage(engine, ref, t, info) is not None
    ]


def martial_strike(engine, ref, option) -> list[DomainEvent]:
    # бонусный безоружный удар Боевых искусств
    from ai_dm.combat.actions.attack import attack

    engine.part(ref).turn.bonus = False
    engine.log(f"{engine.name(ref)}: Боевые искусства — безоружный удар")
    return attack(engine, ref, option.params["target"], unarmed_info(engine, ref))


def flurry(engine, ref, option) -> list[DomainEvent]:
    # Шквал ударов: 1 очко, два безоружных удара бонусным; цель пала -- второй по другой
    # в досягаемости
    from ai_dm.combat.actions.attack import attack

    engine.part(ref).turn.bonus = False
    spend_focus(engine, ref)
    engine.log(f"{engine.name(ref)}: Шквал ударов (фокус {focus_left(engine, ref)})")
    rogue.turn_flag(engine, ref, FLURRY)
    events = []
    target = option.params["target"]
    for _ in range(monk_focus.flurry_count(engine, ref)):
        info = unarmed_info(engine, ref)
        targets = reachable(engine, ref, info)
        if target not in targets:
            target = targets[0] if targets else None
        if target is None:
            break
        events += attack(engine, ref, target, info)
    drop_flag(engine, ref, FLURRY)
    return events


def patient_defense(engine, ref, option) -> list[DomainEvent]:
    # Отход бонусным; за 1 очко -- ещё и Уклонение
    turn = engine.part(ref).turn
    turn.bonus = False
    turn.disengaged = True
    if option.params["focus"]:
        spend_focus(engine, ref)
        standard.guard(engine, ref)
        engine.log(f"{engine.name(ref)}: Терпеливая защита — отход и уклонение")
        monk_focus.focus_temp(engine, ref)
        return []
    engine.log(f"{engine.name(ref)}: Терпеливая защита — отход")
    return []


def step_of_wind(engine, ref, option) -> list[DomainEvent]:
    # Рывок бонусным; за 1 очко -- ещё и Отход
    turn = engine.part(ref).turn
    turn.bonus = False
    turn.move += 1
    if option.params["focus"]:
        spend_focus(engine, ref)
        turn.disengaged = True
        engine.log(f"{engine.name(ref)}: Поступь ветра — рывок и отход")
        monk_focus.take_ally(engine, ref, option)
        return []
    engine.log(f"{engine.name(ref)}: Поступь ветра — рывок")
    return []


def can_open_hand(engine, ref) -> bool:
    # выбор эффекта на ход -- пока возможен Шквал и эффект ещё не выбран
    return rogue.has(engine, ref, "open_hand_technique") and can_flurry(engine, ref) \
        and flag(engine, ref, OPEN_HAND) is None


def open_hand(engine, ref, option) -> list[DomainEvent]:
    effect = option.params["effect"]
    rogue.turn_flag(engine, ref, OPEN_HAND, {"effect": effect})
    engine.log(f"{engine.name(ref)}: Открытая ладонь — {EFFECTS[effect]}")
    return []


def can_stun(engine, ref) -> bool:
    if not rogue.has(engine, ref, "stunning_strike") or focus_left(engine, ref) <= 0:
        return False
    return flag(engine, ref, STUN) is None and flag(engine, ref, STUN_USED) is None


def choose_stun(engine, ref, option) -> list[DomainEvent]:
    rogue.turn_flag(engine, ref, STUN)
    engine.log(f"{engine.name(ref)}: Ошеломляющий удар — при попадании")
    return []


def after_hit(engine, ref, target_ref, info) -> list[DomainEvent]:
    # попадание монаха по живой цели: эффект Открытой ладони (удар Шквала), Ошеломляющий удар
    if not engine.is_hero(ref) or engine.creature(target_ref).hp_current <= 0:
        return []
    events = []
    chosen = flag(engine, ref, OPEN_HAND)
    if chosen is not None and flag(engine, ref, FLURRY) is not None:
        events += palm(engine, ref, target_ref, chosen.params["effect"])
    if flag(engine, ref, STUN) is not None and monk_attack(engine, info):
        stun(engine, ref, target_ref)
    return events


def palm(engine, ref, target_ref, effect) -> list[DomainEvent]:
    # Сбить с толку -- без реакций до начала своего хода; Оттолкнуть -- спас Силы или в соседнюю
    # зону; Опрокинуть -- спас Ловкости или сбит с ног
    from ai_dm.combat import mastery

    name = EFFECTS[effect]
    target = engine.name(target_ref)
    if effect == "addle":
        engine.part(target_ref).turn.reaction = False
        engine.log(f"  Открытая ладонь ({name}): {target} без атак по возможности")
        return []
    dc = focus_dc(engine, ref)
    engine.log(f"  Открытая ладонь ({name}): СЛ {dc}")
    ability = "str" if effect == "push" else "dex"
    if engine.save(target_ref, ability, dc).outcome == "success":
        return []
    if effect == "push":
        return mastery.push(engine, ref, target_ref)
    if engine.impose(target_ref, AppliedCondition(id="prone", source=ref)):
        engine.log(f"  {target} сбит с ног")
    return []


def stun(engine, ref, target_ref) -> None:
    # 1 очко: спас Телосложения или ошеломлён до начала следующего хода монаха; успех --
    # следующая атака по цели с преимуществом
    drop_flag(engine, ref, STUN)
    rogue.turn_flag(engine, ref, STUN_USED)
    spend_focus(engine, ref)
    dc = focus_dc(engine, ref)
    engine.log(f"  Ошеломляющий удар: СЛ {dc}")
    expires = Expiry(kind="start_of_turn", owner=ref)
    if engine.save(target_ref, "con", dc).outcome != "success":
        condition = AppliedCondition(id="stunned", source=ref, expires=expires)
        if engine.impose(target_ref, condition):
            engine.log(f"  {engine.name(target_ref)} ошеломлён")
        return
    engine.creature(target_ref).active_effects.append(
        ActiveEffect(
            id=STUN_MARK, source=ref, kind="modifier",
            params={"target": "attack_roll", "mode": "advantage", "side": "target",
                    "consume": True},
            expires=expires,
        )
    )
    engine.log(f"  {engine.name(target_ref)}: следующая атака по нему с преимуществом")


def slips(engine, ref, from_zone_id) -> bool:
    # Движение без доспехов (решение 1): выход из зоны врага не провоцирует, без доспеха и щита
    if not rogue.has(engine, ref, "unarmored_movement") or not unarmored(engine, ref):
        return False
    side = engine.part(ref).side
    if any(
        p.side != side and p.zone_id == from_zone_id and engine.is_capable(p.ref)
        for p in engine.state.participants
    ):
        engine.log(f"  {engine.name(ref)}: Движение без доспехов — уход без провокации")
    return True


def after_combat(engine) -> None:
    # флаги хода монаха не переживают бой
    for hero in engine.heroes.values():
        effects = hero.creature.active_effects
        effects[:] = [e for e in effects if e.id not in FLAGS]
