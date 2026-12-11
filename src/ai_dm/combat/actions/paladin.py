from ai_dm.combat import downed
from ai_dm.combat.actions import rogue
from ai_dm.combat.actions.attack import attack_event, roll_damage, split_dice
from ai_dm.combat.actions.cast_support import condition_expiry, hold_concentration, scaled_dice
from ai_dm.combat.actions.cleric import restore
from ai_dm.combat.zone_effects import silenced
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import always_prepared, free_cast_pool, spell_save_dc
from ai_dm.rules.slots import spend_slot
from ai_dm.rules.spellcasting import effect_of, modifier_params, usable_circles
from ai_dm.state.creature import ActiveEffect, Expiry

# Паладин в бою (К6, П3): кара после попадания (решение 1), Наложение рук, авто-герой;
# канал и скакун -- paladin_channel.py.
# окно кары: попадание рукопашной атакой; кара -- до другого пункта меню или конца хода
WINDOW = "smite_window"
SMITES = ("divine_smite", "searing_smite", "shining_smite")
POOL = "lay_on_hands"
CURE_COST = 5


# кара после попадания

def open_window(engine, ref, target_ref, info, crit) -> None:
    # попадание рукопашной атакой оружием или безоружным (не зверем облика): окно кары
    if not engine.is_hero(ref) or info.kind != "melee" or info.action is not None:
        return
    # атака по возможности в чужой ход: бонусного действия нет -- окна нет
    order = engine.state.initiative_order
    if not order or order[engine.state.turn_index] != ref:
        return
    if not smite_spells(engine, ref):
        return
    close_window(engine, ref)
    engine.creature(ref).active_effects.append(
        ActiveEffect(
            id=WINDOW, source=ref, kind="flag", params={"target": target_ref, "crit": crit},
            expires=Expiry(kind="end_of_turn", owner=ref),
        )
    )


def window_of(engine, ref):
    found = [e for e in engine.creature(ref).active_effects if e.id == WINDOW]
    return found[0] if found else None


def close_window(engine, ref, kind="") -> None:
    # любой другой пункт меню закрывает окно (кара -- «сразу после попадания»)
    if kind in ("smite", "smite_skip") or not engine.is_hero(ref):
        return
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != WINDOW]


def smite_spells(engine, ref) -> list:
    hero = engine.heroes[ref]
    ready = set(hero.sheet.all_prepared()) | set(always_prepared(hero, engine.registry))
    return [engine.registry.get("spell", s) for s in SMITES if s in ready]


def smite_choices(engine, ref) -> list[tuple]:
    # (заклинание, круг, даром) -- нужны окно с живой целью, бонусное действие и голос
    window = window_of(engine, ref)
    if window is None or not engine.part(ref).turn.bonus or silenced(engine, ref):
        return []
    target = window.params["target"]
    if not engine.is_capable(target):
        return []
    hero = engine.heroes[ref]
    result = []
    for spell in smite_spells(engine, ref):
        pool = free_cast_pool(hero, engine.registry, spell.id)
        if pool is not None and hero.creature.resources[pool].current > 0:
            result.append((spell, spell.level, True))
        result += [(spell, circle, False) for circle in usable_circles(hero, spell)]
    return result


def smite_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    if not engine.is_hero(ref):
        return []
    choices = smite_choices(engine, ref)
    if not choices:
        return []
    target = window_of(engine, ref).params["target"]
    result = []
    for spell, circle, free in choices:
        price = "даром" if free else f"ячейка {circle} круга"
        suffix = "free" if free else str(circle)
        result.append(
            ActionOption(
                id=f"smite:{spell.id}:{suffix}", kind="smite",
                label=f"Кара? {spell.name}, {price} → {engine.name(target)}",
                params={"spell": spell.id, "circle": circle, "free": free, "target": target},
                cost="bonus",
            )
        )
    result.append(ActionOption(id="smite_skip", kind="smite_skip", label="Кара? Нет", cost="free"))
    return result


def skip(engine, ref, option) -> list[DomainEvent]:
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != WINDOW]
    return []


def smite(engine, ref, option) -> list[DomainEvent]:
    # бонусным действием: ячейка (или бесплатная кара) -> урон цели; крит удваивает кости
    hero = engine.heroes[ref]
    spell = engine.registry.get("spell", option.params["spell"])
    circle = option.params["circle"]
    target = option.params["target"]
    crit = window_of(engine, ref).params["crit"]
    skip(engine, ref, option)
    engine.part(ref).turn.bonus = False
    if option.params["free"]:
        hero.creature.resources[free_cast_pool(hero, engine.registry, spell.id)].current -= 1
    else:
        spend_slot(hero.creature.resources, circle)
    engine.log(f"{engine.name(ref)}: {spell.name} ({circle} круг) → {engine.name(target)}")
    parts = [e for e in spell.effects if e.type == "smite"]
    tags = engine.tags(target)
    total = 0
    for effect in parts:
        if effect.vs and not tags & set(effect.vs):
            continue
        dice = scaled_dice(spell, hero, effect, circle) if not effect.vs else effect.dice
        base, bonus = split_dice(dice)
        total += roll_damage(
            engine, ref, base, bonus, crit, label=f"Урон ({spell.name})",
            damage_type=effect.damage_type,
        ).total
    dealt = engine.damage(target, total, parts[0].damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target)}: {engine.hp_text(target)}")
    events = [attack_event(ref, target, spell.id, "spell", "auto", dealt.final)]
    events += downed.after_damage(engine, target, dealt, ref, crit=crit)
    # после after_damage: убитую карой цель не поджигать и не подсвечивать
    smite_rider(engine, ref, spell, target, circle)
    return events


def smite_rider(engine, ref, spell, target, circle) -> None:
    # Палящая: горение (спасбросок Тел в начале хода гасит); Сияющая: свет и преимущество атак
    # по цели, пока держится концентрация
    if engine.part(target).status != "active":
        return
    hero = engine.heroes[ref]
    creature = engine.creature(target)
    burn = effect_of(spell, "burn")
    if burn is not None:
        creature.active_effects.append(
            ActiveEffect(
                id=spell.id, source=ref, kind="burn",
                params={
                    "dice": scaled_dice(spell, hero, burn, circle),
                    "damage_type": burn.damage_type, "ability": burn.ability,
                    "dc": spell_save_dc(hero, engine.registry, spell.id),
                },
                expires=condition_expiry(engine, ref, spell),
            )
        )
        engine.log(f"  {engine.name(target)} горит")
    modifier = effect_of(spell, "modifier")
    if modifier is not None:
        hold_concentration(engine, ref, spell, circle)
        creature.active_effects.append(
            ActiveEffect(
                id=spell.id, source=ref, kind="modifier", params=modifier_params(modifier),
                expires=Expiry(kind="concentration", owner=ref),
            )
        )
        engine.log(f"  {engine.name(target)} сияет: атаки по нему с преимуществом")


def burn_save(engine, ref, effect) -> None:
    # Палящая кара: после урона горения спасбросок; успех гасит пламя
    if effect.id not in SMITES or not engine.is_capable(ref):
        return
    result = engine.save(ref, effect.params["ability"], effect.params["dc"])
    if result.outcome == "success":
        creature = engine.creature(ref)
        creature.active_effects = [e for e in creature.active_effects if e is not effect]
        engine.log(f"  {engine.name(ref)}: пламя гаснет")


# Наложение рук

def touch_targets(engine, ref) -> list[str]:
    # себя и союзников своей зоны (касание), живых
    p = engine.part(ref)
    return [
        q.ref for q in engine.state.participants
        if q.side == p.side and q.zone_id == p.zone_id and q.status in ("active", "down")
    ]


def lay_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    if not engine.is_hero(ref) or not rogue.has(engine, ref, POOL):
        return []
    left = engine.creature(ref).resources[POOL].current
    if left <= 0:
        return []
    result = []
    for target in touch_targets(engine, ref):
        creature = engine.creature(target)
        missing = creature.hp_max - creature.hp_current
        if missing > 0:
            amount = min(left, missing)
            result.append(
                ActionOption(
                    id=f"lay_on_hands:{target}", kind="lay_on_hands",
                    label=f"Наложение рук: +{amount} → {engine.name(target)} (запас {left})",
                    params={"target": target, "amount": amount}, cost="bonus",
                )
            )
        poisoned = any(c.id == "poisoned" for c in creature.conditions)
        if poisoned and left >= CURE_COST:
            result.append(
                ActionOption(
                    id=f"lay_on_hands_cure:{target}", kind="lay_on_hands",
                    label=f"Наложение рук: снять отравление → {engine.name(target)} (5 очков)",
                    params={"target": target, "amount": 0}, cost="bonus",
                )
            )
    return result


def lay_on_hands(engine, ref, option) -> list[DomainEvent]:
    target = option.params["target"]
    amount = option.params["amount"]
    pool = engine.creature(ref).resources[POOL]
    engine.part(ref).turn.bonus = False
    if amount == 0:
        pool.current -= CURE_COST
        creature = engine.creature(target)
        creature.conditions = [c for c in creature.conditions if c.id != "poisoned"]
        engine.log(f"{engine.name(ref)}: Наложение рук — {engine.name(target)} не отравлен")
        return []
    pool.current -= amount
    healed = restore(engine, target, amount)
    engine.log(
        f"{engine.name(ref)}: Наложение рук +{healed} → {engine.name(target)}, "
        f"{engine.hp_text(target)}"
    )
    return []


# авто-герой

def auto_pick(engine, options, ref):
    # кара: даром, иначе низшей ячейкой Божественной карой; лечение руками себя на половине хитов
    ids = {o.id: o for o in options}
    smites = [o for o in options if o.kind == "smite" and o.params["spell"] == "divine_smite"]
    if smites:
        free = [o for o in smites if o.params["free"]]
        return (free or sorted(smites, key=lambda o: o.params["circle"]))[0].id
    if "smite_skip" in ids:
        return "smite_skip"
    creature = engine.creature(ref)
    own = f"lay_on_hands:{ref}"
    if own in ids and creature.hp_current <= creature.hp_max // 2:
        return own
    return None
