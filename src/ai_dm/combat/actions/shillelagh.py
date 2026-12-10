from ai_dm.rules.derived import ability_mod, ability_part, spellcasting_ability

# Дубинка (SRD 5.2.1): дубинка или боевой посох -- заклинательная характеристика вместо Силы,
# кость урона по уровню героя (к8, к10 с 5, к12 с 11, 2к6 с 17)
WEAPONS = ("club", "quarterstaff")
DICE = {1: "1d8", 5: "1d10", 11: "1d12", 17: "2d6"}


def active(engine, ref) -> bool:
    return any(
        e.kind == "spell" and e.id == "shillelagh" for e in engine.creature(ref).active_effects
    )


def shillelagh_die(level) -> str:
    return DICE[max(k for k in DICE if k <= level)]


def apply(engine, ref, info) -> None:
    # атака ближнего боя дубинкой или посохом под Дубинкой: характеристика и кость
    if info.weapon_id not in WEAPONS or info.kind != "melee" or not active(engine, ref):
        return
    hero = engine.heroes[ref]
    ability = "str"
    if engine.registry.get("class", hero.sheet.class_id).spellcasting is not None:
        ability = spellcasting_ability(hero, engine.registry)
    if ability_mod(hero, ability) <= ability_mod(hero, "str"):
        ability = "str"
    old = info.bonus_parts[0]
    new = ability_part(hero, ability)
    info.ability = ability
    info.bonus += new[1] - old[1]
    info.bonus_parts = [new, *info.bonus_parts[1:]]
    if info.damage_parts and info.damage_parts[0] == old:
        info.damage_bonus += new[1] - old[1]
        info.damage_parts = [new, *info.damage_parts[1:]]
    info.dice = shillelagh_die(hero.sheet.level)
