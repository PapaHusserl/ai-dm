# Колдун в бою (К6, П4): воззвания к заговору (Мучительный и Отталкивающий взрыв), Таинственная
# кара после попадания оружием договора, Благословение тёмного.
from ai_dm.combat import downed
from ai_dm.combat.actions.attack import SIZES, attack_event, roll_damage, target_size
from ai_dm.combat.actions.cast_effects import push_zone
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, hero_feature_ids, pact_blade
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry

INVOCATIONS = "eldritch_invocations"
# окно Таинственной кары: попадание оружием договора, раз в ход
WINDOW = "eldritch_smite_window"
USED = "eldritch_smite_used"
SMITE = "eldritch_smite"


def invoked(engine, ref, invocation, spell_id) -> bool:
    # у героя воззвание, и заговор выбран для него (решение 8)
    if not engine.is_hero(ref):
        return False
    choices = engine.heroes[ref].sheet.feature_choices
    return invocation in choices.get(INVOCATIONS, []) and spell_id in choices.get(
        f"{invocation}_cantrip", []
    )


def cantrip_bonus(engine, ref, spell) -> list[tuple[str, int]]:
    # Мучительный взрыв: + мод. Харизмы к урону выбранного заговора
    if not invoked(engine, ref, "agonizing_blast", spell.id):
        return []
    return [("Мучительный взрыв", ability_mod(engine.heroes[ref], "cha"))]


def repel(engine, ref, spell, target_ref) -> list[DomainEvent]:
    # Отталкивающий взрыв: попадание выбранным заговором -- цель не больше Большой отлетает
    # в соседнюю зону (10 фт. в зонах -- толчок в соседнюю, как Толчок)
    if not invoked(engine, ref, "repelling_blast", spell.id):
        return []
    if engine.part(target_ref).status != "active":
        return []
    if SIZES.index(target_size(engine, target_ref)) > SIZES.index("large"):
        return []
    engine.log(f"  Отталкивающий взрыв: {engine.name(target_ref)} отброшен")
    return push_zone(engine, ref, target_ref)


# Таинственная кара

def has_smite(engine, ref) -> bool:
    hero = engine.heroes[ref]
    return SMITE in hero.sheet.feature_choices.get(INVOCATIONS, [])


def pact_slot(engine, ref):
    # (круг, пул) ячейки договора с остатком или None
    for name, pool in engine.creature(ref).resources.items():
        if name.startswith("spell_slot:") and pool.current > 0:
            return int(name.split(":")[1]), pool
    return None


def open_window(engine, ref, target_ref, info, crit) -> None:
    # попадание оружием договора в свой ход, кара в этот ход ещё не была, есть ячейка
    if not engine.is_hero(ref) or info.kind != "melee" or info.weapon_id is None:
        return
    if not has_smite(engine, ref) or pact_slot(engine, ref) is None:
        return
    weapon = engine.registry.get("weapon", info.weapon_id)
    effects = engine.creature(ref).active_effects
    if not pact_blade(engine.heroes[ref], weapon) or any(e.id == USED for e in effects):
        return
    order = engine.state.initiative_order
    if not order or order[engine.state.turn_index] != ref:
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
    if kind in ("eldritch_smite", "eldritch_smite_skip") or not engine.is_hero(ref):
        return
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != WINDOW]


def smite_options(engine, ref) -> list:
    from ai_dm.combat.available import ActionOption

    if not engine.is_hero(ref):
        return []
    window = window_of(engine, ref)
    slot = pact_slot(engine, ref)
    if window is None or slot is None or not engine.is_capable(window.params["target"]):
        return []
    target = window.params["target"]
    circle = slot[0]
    return [
        ActionOption(
            id=f"eldritch_smite:{circle}", kind="eldritch_smite",
            label=f"Таинственная кара? ячейка {circle} круга → {engine.name(target)}",
            params={"circle": circle, "target": target}, cost="free",
        ),
        ActionOption(
            id="eldritch_smite_skip", kind="eldritch_smite_skip",
            label="Таинственная кара? Нет", cost="free",
        ),
    ]


def skip(engine, ref, option) -> list[DomainEvent]:
    creature = engine.creature(ref)
    creature.active_effects = [e for e in creature.active_effects if e.id != WINDOW]
    return []


def smite(engine, ref, option) -> list[DomainEvent]:
    # ячейка договора: 1d8 + 1d8 за круг силовым полем (крит удваивает кости); цель не больше
    # Огромной сбита с ног
    circle = option.params["circle"]
    target = option.params["target"]
    crit = window_of(engine, ref).params["crit"]
    skip(engine, ref, option)
    creature = engine.creature(ref)
    creature.resources[f"spell_slot:{circle}"].current -= 1
    creature.active_effects.append(
        ActiveEffect(
            id=USED, source=ref, kind="flag", expires=Expiry(kind="end_of_turn", owner=ref),
        )
    )
    engine.log(f"{engine.name(ref)}: Таинственная кара ({circle} круг) → {engine.name(target)}")
    rolled = roll_damage(
        engine, ref, f"{circle + 1}d8", 0, crit, label="Урон (Таинственная кара)",
        damage_type="force",
    )
    dealt = engine.damage(target, rolled.total, "force")
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target)}: {engine.hp_text(target)}")
    events = [attack_event(ref, target, SMITE, "spell", "auto", dealt.final)]
    events += downed.after_damage(engine, target, dealt, ref, crit=crit)
    huge = SIZES.index(target_size(engine, target)) <= SIZES.index("huge")
    active = engine.part(target).status == "active"
    if active and huge and engine.impose(target, AppliedCondition(id="prone", source=ref)):
        engine.log(f"  {engine.name(target)} сбит с ног")
    return events


# Благословение тёмного

def dark_blessing(engine, target_ref, attacker_ref) -> None:
    # враг упал до 0 хитов от удара колдуна -- или союзника колдуна в его зоне (10 фт. -- одна
    # зона): временные хиты = мод. Хар + уровень колдуна (не меньше 1), не складываются
    if attacker_ref is None or attacker_ref not in {p.ref for p in engine.state.participants}:
        return
    side = engine.part(attacker_ref).side
    for ref, hero in engine.heroes.items():
        if "dark_ones_blessing" not in hero_feature_ids(hero, engine.registry):
            continue
        p = engine.part(ref)
        if p.side != side or p.status != "active" or engine.part(target_ref).side == side:
            continue
        if ref != attacker_ref and p.zone_id != engine.part(target_ref).zone_id:
            continue
        amount = max(1, ability_mod(hero, "cha") + hero.sheet.class_level("warlock"))
        creature = engine.creature(ref)
        if amount > creature.hp_temp:
            creature.hp_temp = amount
            engine.log(f"  {engine.name(ref)}: Благословение тёмного, временные хиты {amount}")


# авто-герой (О2)

def auto_pick(engine, options, ref):
    # Таинственная кара -- всегда, если окно открыто; Сглаз -- на слабейшего врага, пока Сглаза
    # колдуна ни на ком нет (дальше бьёт Мистический заряд из ATTACK_SPELLS)
    if not engine.is_hero(ref):
        return None
    return smite_pick(options) or mage_armor_pick(engine, options, ref) or hex_pick(
        engine, options, ref
    )


def smite_pick(options):
    # окно кары: кара, если есть, иначе «без кары»
    smites = [o.id for o in options if o.kind == "eldritch_smite"]
    smites += [o.id for o in options if o.id == "eldritch_smite_skip"]
    return smites[0] if smites else None


def hex_pick(engine, options, ref):
    hexes = [o for o in options if o.kind == "cast" and o.params["spell"] == "hex"]
    if not hexes or hexed(engine, ref):
        return None
    targets = {o.params["target"] for o in hexes}
    target = sorted(targets, key=lambda t: (engine.creature(t).hp_current, t))[0]
    return sorted(
        (o for o in hexes if o.params["target"] == target), key=lambda o: o.params["circle"]
    )[0].id


def mage_armor_pick(engine, options, ref):
    # Доспехи теней (Доспехи мага без ячейки) -- первым делом, пока их на себе нет; ячейку
    # договора на Доспехи мага не тратит (их мало)
    if any(e.id == "mage_armor" for e in engine.creature(ref).active_effects):
        return None
    armor = [
        o for o in options
        if o.kind == "cast" and o.params["spell"] == "mage_armor" and o.params["target"] == ref
    ]
    free = [o.id for o in armor if o.params.get("free")]
    return free[0] if free else None


def hexed(engine, ref) -> bool:
    return any(
        e.id == "hex" and e.source == ref
        for p in engine.state.participants if p.status == "active"
        for e in engine.creature(p.ref).active_effects
    )
