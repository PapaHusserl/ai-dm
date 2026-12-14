from ai_dm.rules import derived, rage

# Ауры паладина (К8.8, SRD 5.2.1): Аура защиты (6) — бонус Хар (не меньше +1) к спасброскам паладина
# и союзников в его ауре; Аура преданности (Преданность 7) и Аура отваги (10) — в ауре иммунитет к
# очарованию и испугу, наложенное состояние в ауре не действует. Аура неактивна, пока паладин
# недееспособен; от нескольких паладинов — одна, сильнейшая. В бою аура — зона паладина и его
# сторона; вне боя — вся партия (решение 16).
PROTECTION = "aura_of_protection"
WARDS = {"aura_of_devotion": "charmed", "aura_of_courage": "frightened"}


def active(hero, registry) -> bool:
    creature = hero.creature
    return (
        PROTECTION in derived.hero_feature_ids(hero, registry)
        and creature.hp_current > 0
        and not rage.incapacitated(creature)
    )


def protection_bonus(hero, registry) -> int:
    if not active(hero, registry):
        return 0
    return max(1, derived.ability_mod(hero, "cha"))


def warded_conditions(hero, registry) -> set[str]:
    if not active(hero, registry):
        return set()
    features = derived.hero_feature_ids(hero, registry)
    return {condition for feature, condition in WARDS.items() if feature in features}


def party_bonus(hero, party, registry) -> int:
    # вне боя: лучшая аура партии (с самим героем), не складывается
    heroes = [hero, *(party or [])]
    return max(protection_bonus(h, registry) for h in heroes)


def paladins_near(engine, ref) -> list:
    # дееспособные герои стороны ref в его зоне (и сам ref, если герой)
    here = engine.part(ref)
    return [
        engine.heroes[p.ref]
        for p in engine.state.participants
        if p.ref in engine.heroes and p.side == here.side and p.zone_id == here.zone_id
        and engine.is_capable(p.ref)
    ]


def combat_bonus(engine, ref) -> int:
    bonuses = [protection_bonus(h, engine.registry) for h in paladins_near(engine, ref)]
    return max(bonuses, default=0)


def combat_warded(engine, ref) -> set[str]:
    result = set()
    for hero in paladins_near(engine, ref):
        result |= warded_conditions(hero, engine.registry)
    return result
