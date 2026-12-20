# Естественное восстановление друида Круга земли 6 (К9.10, решения 24–25): раз до длинного
# отдыха -- заклинание местности 1+ круга без ячейки (в бою и вне боя, один счётчик); раз до
# длинного -- ячейки на коротком отдыхе суммой кругов до половины уровня друида.
from ai_dm.rules.arcane_recovery import restore_slots
from ai_dm.rules.derived import hero_feature_ids

FEATURE = "natural_recovery"
POOL = "natural_recovery"
SLOTS_POOL = "natural_recovery_slots"
LAND = "circle_of_the_land_spells"
LABEL = "Естественное восстановление"


def has(hero, registry) -> bool:
    return FEATURE in hero_feature_ids(hero, registry)


def left(hero) -> bool:
    pool = hero.creature.resources.get(POOL)
    return pool is not None and pool.current > 0


def land_spells(hero, registry) -> list[str]:
    # заклинания выбранной местности, доступные по уровню друида (заговоры тоже -- фильтр в fits)
    level = hero.sheet.class_level("druid")
    result = []
    for land_id in hero.sheet.feature_choices.get(LAND, []):
        for effect in registry.get("feature", land_id).effects:
            if effect.type == "spell_access" and effect.spell and (effect.level or 0) <= level:
                result.append(effect.spell)
    return result


def fits(hero, spell, registry) -> bool:
    # заклинание местности 1+ круга, которое тратит действие
    return (
        spell.id in land_spells(hero, registry) and spell.level >= 1
        and spell.casting_time == "action"
    )


def offered(hero, registry) -> list[str]:
    # подменю боя: заклинания местности, годные для каста без ячейки
    spells = land_spells(hero, registry)
    return [s for s in spells if fits(hero, registry.get("spell", s), registry)]


def problem(hero, spell, circle, registry):
    # почему каст без ячейки невозможен: (код, сообщение) или None
    if not has(hero, registry):
        return ("no_feature", f"у {hero.name} нет Естественного восстановления")
    if not left(hero):
        return ("no_natural_recovery", f"{LABEL} уже было — до длинного отдыха")
    if not fits(hero, spell, registry):
        return ("bad_spell", f"{spell.name}: {LABEL} — заклинание местности 1+ круга за действие")
    if circle != spell.level:
        return ("bad_circle", f"{spell.name}: {LABEL} — только кругом {spell.level}")
    return None


def spend(hero) -> None:
    hero.creature.resources[POOL].current -= 1


def recover(hero, registry) -> list[str]:
    # ячейки на коротком отдыхе; пусто -- нет умения, пул потрачен или нечего возвращать
    pool = hero.creature.resources.get(SLOTS_POOL)
    if pool is None or pool.current <= 0:
        return []
    budget = (hero.sheet.class_level("druid") + 1) // 2
    return restore_slots(hero, pool, budget, LABEL)


# Защита природы (Земля 10, К9.10): иммунитет к отравлению, сопротивление по текущей местности
WARD = "natures_ward"
WARD_TYPES = {
    "land_arid": "fire", "land_polar": "cold", "land_temperate": "lightning",
    "land_tropical": "poison",
}


def ward_resistances(hero, registry) -> list[str]:
    if WARD not in hero_feature_ids(hero, registry):
        return []
    lands = hero.sheet.feature_choices.get(LAND, [])
    return [WARD_TYPES[land] for land in lands if land in WARD_TYPES]


def ward_blocks(hero, registry, condition_id) -> bool:
    return condition_id == "poisoned" and WARD in hero_feature_ids(hero, registry)
