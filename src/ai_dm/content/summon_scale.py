import re

# Статблок призыва под круг ячейки и заклинателя (К9.6б, решение 14): id «база@круг:бонус:СЛ[:мод]»;
# мод -- модификатор заклинательной характеристики (К9.15: удар предмета), в старых id его нет.
# Реестр собирает такой блок по первому запросу, поэтому id годится и в сейв (Minion.monster_id).

SEP = "@"
DICE = re.compile(r"^(\d+)d(\d+)([+-]\d+)?$")


def scaled_id(base_id: str, circle: int, attack_bonus: int, dc: int, mod: int | None = None) -> str:
    tail = "" if mod is None else f":{mod}"
    return f"{base_id}{SEP}{circle}:{attack_bonus}:{dc}{tail}"


SUFFIX = re.compile(r"^\d+:-?\d+:\d+(:-?\d+)?$")


def is_scaled(monster_id: str) -> bool:
    return SEP in monster_id


def well_formed(monster_id: str) -> bool:
    # суффикс «круг:бонус:СЛ» из чисел
    return SUFFIX.match(monster_id.split(SEP, 1)[1]) is not None


def base_of(monster_id: str) -> str:
    return monster_id.split(SEP)[0]


def grow_dice(expr: str, dice: int, bonus: int) -> str:
    # «1d6+3» + 1 кость + 2 -> «2d6+5»
    count, sides, flat = DICE.match(expr).groups()
    total = int(flat or 0) + bonus
    tail = f"{total:+d}" if total else ""
    return f"{int(count) + dice}d{sides}{tail}"


def build(base, monster_id: str):
    # base -- Monster с блоком summon; растёт КД, HP, урон действий; бонус атаки и СЛ -- заклинателя
    circle, attack_bonus, dc, *rest = (int(x) for x in monster_id.split(SEP)[1].split(":"))
    scale = base.summon
    steps = circle - scale.base_circle
    flat = steps * scale.damage_per_circle + (rest[0] if rest and scale.caster_mod_damage else 0)
    actions = [
        action.model_copy(update={
            "attack_bonus": attack_bonus if action.attack_bonus is not None else None,
            "damage_dice": None if action.damage_dice is None else grow_dice(
                action.damage_dice, steps * scale.dice_per_circle, flat
            ),
        })
        for action in base.actions
    ]
    multiattack = [
        step.model_copy(update={"count": circle // 2}) if scale.attacks_half_circle else step
        for step in base.multiattack
    ]
    breath = None if base.breath is None else base.breath.model_copy(update={"dc": dc})
    return base.model_copy(update={
        "id": monster_id,
        "ac": base.ac + steps * scale.ac_per_circle,
        "hp": base.hp + steps * scale.hp_per_circle,
        "hp_dice": None,
        "actions": actions,
        "multiattack": multiattack,
        "breath": breath,
    })
