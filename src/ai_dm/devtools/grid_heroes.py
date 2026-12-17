from ai_dm.game.starter import fighter_choices, ranger_choices, wizard_choices
from ai_dm.rules import invocations
from ai_dm.rules.builder import CharacterChoices, build_character
from ai_dm.rules.picks import LIST_PICKS
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_options,
    level_up,
    next_choice,
)
from ai_dm.rules.spellbook import PICK_KEYS
from ai_dm.state.hero import LevelChoices

CLASSES = (
    "fighter", "rogue", "cleric", "wizard", "ranger", "barbarian", "monk", "bard", "druid",
    "sorcerer", "paladin", "warlock",
)


def barbarian_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Торг", species_id="human", class_id="barbarian", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_bonus={"str": 2, "con": 1}, class_skills=["animal_handling", "survival"],
        weapon_masteries=["greataxe", "handaxe"],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def monk_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Лин", species_id="human", class_id="monk", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
        background_bonus={"dex": 2, "con": 1}, class_skills=["acrobatics", "insight"],
        weapon_masteries=[],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def rogue_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Тень", species_id="human", class_id="rogue", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 15, "con": 14, "int": 10, "wis": 12, "cha": 13},
        background_bonus={"dex": 2, "con": 1},
        class_skills=["acrobatics", "insight", "perception", "stealth"],
        weapon_masteries=["dagger", "shortsword"], expertise=["stealth", "perception"],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def cleric_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Отец Марк", species_id="human", class_id="cleric", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 10, "dex": 8, "con": 14, "int": 12, "wis": 15, "cha": 13},
        background_bonus={"str": 2, "con": 1}, class_skills=["history", "insight"],
        weapon_masteries=[],
        species_choices={"skill": "stealth", "feat": "skilled"},
        feat_choices={"skilled": ["medicine", "religion", "nature"]},
        spells=["sacred_flame", "guidance", "resistance", "bless", "cure_wounds"],
        prepared=["bless", "cure_wounds"], class_kit="a", hero_id="hero",
        feature_choices={"divine_order": ["thaumaturge"]},
    )


def bard_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Лира", species_id="human", class_id="bard", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_bonus={"dex": 2, "con": 1},
        class_skills=["performance", "persuasion", "insight"],
        weapon_masteries=[],
        species_choices={"skill": "deception", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def druid_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Ольха", species_id="human", class_id="druid", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 13, "con": 14, "int": 10, "wis": 15, "cha": 12},
        background_bonus={"con": 2, "dex": 1}, class_skills=["nature", "survival"],
        weapon_masteries=[],
        species_choices={"skill": "perception", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero", feature_choices={"primal_order": ["warden"]},
    )


def sorcerer_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Искра", species_id="human", class_id="sorcerer", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_bonus={"dex": 2, "con": 1}, class_skills=["arcana", "deception"],
        weapon_masteries=[],
        species_choices={"skill": "insight", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        # атакующий заговор: без него авто-чародей не берёт метамагию
        spells=[
            "fire_bolt", "ray_of_frost", "light", "prestidigitation", "magic_missile", "shield",
        ],
        prepared=["magic_missile", "shield"], class_kit="a", hero_id="hero",
    )


def paladin_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Аделина", species_id="human", class_id="paladin", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 15, "dex": 10, "con": 13, "int": 8, "wis": 12, "cha": 14},
        background_bonus={"str": 2, "con": 1}, class_skills=["insight", "persuasion"],
        weapon_masteries=["longsword", "javelin"],
        species_choices={"skill": "perception", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def warlock_choices() -> CharacterChoices:
    return CharacterChoices(
        name="Морок", species_id="human", class_id="warlock", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_bonus={"dex": 2, "con": 1}, class_skills=["arcana", "deception"],
        weapon_masteries=[],
        species_choices={"skill": "insight", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        # Мистический заряд первым: на 2 уровне Мучительный взрыв берёт его (первый вариант)
        spells=["eldritch_blast", "chill_touch", "hex", "hellish_rebuke"],
        prepared=["hex", "hellish_rebuke"], class_kit="a", hero_id="hero",
        feature_choices={"eldritch_invocations": ["armor_of_shadows"]},
    )


def level1_choices(class_id) -> CharacterChoices:
    makers = {
        "paladin": paladin_choices,
        "warlock": warlock_choices,
        "bard": bard_choices,
        "druid": druid_choices,
        "sorcerer": sorcerer_choices,
        "fighter": lambda: fighter_choices("hero"),
        "wizard": lambda: wizard_choices("hero"),
        "ranger": lambda: ranger_choices("hero"),
        "rogue": rogue_choices,
        "cleric": cleric_choices,
        "barbarian": barbarian_choices,
        "monk": monk_choices,
    }
    if class_id not in makers:
        raise ValueError(f"неизвестный класс: {class_id!r}")
    return makers[class_id]()


def pick(choices, key, options) -> None:
    # первый вариант из списка, детерминированно
    first = options[0]
    if key == "fighting_style":
        choices.fighting_style = first
    elif key == "expertise":
        choices.expertise.append(first)
    elif key in ("weapon_mastery", *PICK_KEYS, *LIST_PICKS, *invocations.MULTI_KEYS):
        choices.feature_choices.setdefault(key, []).append(first)
    elif key == "subclass":
        choices.subclass_id = first
    elif key == "spells":
        choices.spells_add.append(first)
    elif key == "asi_or_feat":
        a, _, b = first.partition("+")
        choices.asi = {a: 2} if b == "2" else {a: 1, b: 1}
    else:
        choices.feature_choices[key] = [first]


def fitting(hero, key, options, registry=None) -> list[str]:
    # ASI +2 только в характеристику, которая не превысит 20; черты и пары -- как есть
    if key in ("spells", "spellbook") and registry is not None:
        return new_circle_first(hero, options, registry)
    if key != "asi_or_feat":
        return options
    abilities = hero.sheet.abilities
    return [o for o in options if "+" not in o or fits(abilities, o)]


# с этого круга сетка берёт первым заклинание нового круга (К9.7); младшие круги -- как раньше
NEW_CIRCLE_FROM = 4


def new_circle_first(hero, options, registry) -> list[str]:
    # заклинание старшего доступного круга 4+, которого у героя ещё нет, -- в начало списка
    def circle(spell_id):
        return registry.get("spell", spell_id).level

    known = {circle(s) for spells in hero.sheet.spells_prepared.values() for s in spells}
    fresh = [o for o in options if circle(o) >= NEW_CIRCLE_FROM and circle(o) not in known]
    if not fresh:
        return options
    top = max(circle(o) for o in fresh)
    first = next(o for o in fresh if circle(o) == top)
    return [first] + [o for o in options if o != first]


def fits(abilities, option) -> bool:
    # "dex+2" или пара "str+dex": итог каждой характеристики не выше 20
    a, _, b = option.partition("+")
    if b == "2":
        return abilities.get(a, 0) + 2 <= 20
    return abilities.get(a, 0) < 20 and abilities.get(b, 0) < 20


def auto_level(hero, registry, level) -> None:
    # поднимает героя до level: средние HP, первые варианты в каждом выборе
    while hero.sheet.level < level:
        level_up(hero, registry)
        choices = LevelChoices(level=hero.sheet.level)
        key = next_choice(hero, registry, choices)
        while key is not None:
            options = choice_options(hero, registry, key, choices)
            pick(choices, key, fitting(hero, key, options, registry))
            key = next_choice(hero, registry, choices)
        errors = apply_level_choices(hero, registry, choices)
        if errors is not None:
            raise ValueError(f"{hero.sheet.class_id} {hero.sheet.level} ур.: {errors.messages}")


def build_hero(class_id, level, registry):
    hero = build_character(level1_choices(class_id), registry)
    if not hasattr(hero, "sheet"):
        raise ValueError(f"{class_id}: {hero.messages}")
    auto_level(hero, registry, level)
    if "armor_of_shadows" in hero.sheet.feature_choices.get("eldritch_invocations", []):
        # Доспехи теней (13 + Лов) лучше кожаного (11 + Лов): колдун без доспеха
        hero.equipped.armor = None
    return hero
