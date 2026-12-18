# Контрочарование (бард 7, К9.8, решение 19): провален спасбросок от эффекта, накладывающего
# «очарован» или «испуган», -- бард реакцией даёт переброс с преимуществом, новый бросок итоговый.
# Срабатывает само. В бою -- герой-бард стороны цели в 30 фт. (своя или соседняя зона) со свободной
# реакцией; вне боя -- бард в партии, без расстояния и реакции.
from ai_dm.rules import rage
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.roll_pipeline import RollLogEntry

FEATURE = "countercharm"
CHARMS = ("charmed", "frightened")
WORD = "Контрочарование"
ADVANTAGE = {"base_adv": "advantage", "base_adv_label": WORD}


def wanted(result, against) -> bool:
    return result.outcome == "fail" and any(c in CHARMS for c in against or ())


def able(hero, registry) -> bool:
    # бард с умением, в сознании и дееспособен
    creature = hero.creature
    return (
        FEATURE in hero_feature_ids(hero, registry)
        and creature.hp_current > 0 and not rage.incapacitated(creature)
    )


def outside_bard(hero, party, registry, result, against):
    # вне боя: первый дееспособный бард партии (сам герой -- тоже), если переброс нужен
    if not wanted(result, against):
        return None
    return next((h for h in [hero, *(party or [])] if able(h, registry)), None)


def joined(first, second, name):
    # итог -- второй бросок; строка лога -- оба
    text = f"{first.log.text}; {WORD} ({name}): {second.log.text}"
    return second.model_copy(update={"log": RollLogEntry(text=text)})


def combat_bard(engine, ref):
    # бард стороны ref в 30 фт. со свободной реакцией
    from ai_dm.combat.actions.cleric import zones_apart

    side = engine.part(ref).side
    for p in engine.state.participants:
        hero = engine.heroes.get(p.ref)
        if hero is None or p.side != side or not engine.is_capable(p.ref) or not p.turn.reaction:
            continue
        if able(hero, engine.registry) and zones_apart(engine, p.ref, ref) <= 1:
            return p.ref
    return None


def combat_save(engine, ref, ability, dc, against):
    # спасбросок в бою от очарования/испуга; провал -- переброс с преимуществом за реакцию барда
    result = engine.save(ref, ability, dc)
    if not wanted(result, against):
        return result
    bard = combat_bard(engine, ref)
    if bard is None:
        return result
    engine.part(bard).turn.reaction = False
    engine.log(f"  {WORD} ({engine.name(bard)}): переброс с преимуществом")
    return engine.save(ref, ability, dc, base_adv="advantage")
