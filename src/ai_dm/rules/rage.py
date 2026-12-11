from ai_dm.rules.creatures import creature_of, is_hero

# Ярость варвара (К4, решение 2): флаг ActiveEffect(id="rage", kind="flag") на герое, только в бою.
# Здесь -- то, что нужно правилам вне боевого модуля: активна ли ярость, бонус урона,
# навыки Первобытного знания.
RAGE = "rage"
# Безрассудная атака: флаг до начала следующего хода варвара
RECKLESS = "reckless_attack"
# бонус урона ярости по уровню варвара (SRD 5.2.1: +2, +3 с 9-го, +4 с 16-го)
DAMAGE_BY_LEVEL = {1: 2, 9: 3, 16: 4}
# Первобытное знание: эти проверки в ярости -- через Силу
PRIMAL_SKILLS = ("acrobatics", "intimidation", "perception", "stealth", "survival")
# состояния, при которых существо недееспособно (ярость кончается)
INCAPACITATING = ("incapacitated", "unconscious", "paralyzed", "stunned", "petrified", "bound")


def incapacitated(creature) -> bool:
    return any(c.id in INCAPACITATING for c in creature.conditions)


def heavy_armor(hero, registry) -> bool:
    armor_id = hero.equipped.armor
    return armor_id is not None and registry.get("armor", armor_id).category == "heavy"


def has_flag(target, flag_id) -> bool:
    return any(e.id == flag_id for e in creature_of(target).active_effects)


def raging(target, registry) -> bool:
    # ярость действует: флаг есть, герой не недееспособен и не в тяжёлом доспехе
    if not is_hero(target) or not has_flag(target, RAGE):
        return False
    return not incapacitated(target.creature) and not heavy_armor(target, registry)


def damage_bonus(hero) -> int:
    level = hero.sheet.class_level("barbarian")
    return max(value for start, value in DAMAGE_BY_LEVEL.items() if start <= level)


def skill_ability(hero, registry, skill, default) -> str:
    # Первобытное знание: в ярости пять навыков проверяются Силой
    # (локальный импорт: derived импортирует этот модуль)
    from ai_dm.rules.derived import hero_feature_ids

    if skill not in PRIMAL_SKILLS or not raging(hero, registry):
        return default
    if "primal_knowledge" not in hero_feature_ids(hero, registry):
        return default
    return "str"
