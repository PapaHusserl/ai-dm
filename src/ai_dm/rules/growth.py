# Рост по отыгранному (шаг 150, docs/plan-150.md): счёт бросков героя за уровень.
from ai_dm.rules.names import ABILITY_NAMES, SKILL_NAMES
from ai_dm.state.hero import HeroState

COUNTED_KINDS = ("check", "save", "attack")


def enabled(world) -> bool:
    # ключа нет -- выключено (решение 4 plan-150.md)
    return world.settings.get("growth", False) is True


def roll_key(request) -> str | None:
    if request.kind not in COUNTED_KINDS or not request.ability:
        return None
    if request.kind == "check" and request.skill:
        return f"check:{request.ability}:{request.skill}"
    return f"{request.kind}:{request.ability}"


ASI_STEP = "asi_or_feat"
SKILL_STEPS = ("expertise", "primal_skill", "multiclass_skill")
# решение 3: все новые заклинания -- как характеристики
SPELL_STEPS = ("spells", "cantrip", "spellbook", "savant_spell")
SOURCE_WORDS = {"teacher": "учитель", "scroll": "свиток", "book": "книга", "seen": "увидено"}
UNPLAYED = "нужно обоснование мастера"


def asi_abilities(key: str) -> list[str] | None:
    # cha+2 -> [cha]; str+con -> [str, con]; id черты -> None
    if "+" not in key:
        return None
    first, second = key.split("+", 1)
    return [first] if second.isdigit() else [first, second]


def ability_rolls(hero, ability: str) -> int:
    return sum(n for k, n in hero.growth.rolls.items() if k.split(":")[1] == ability)


def skill_rolls(hero, skill: str) -> int:
    return sum(
        n for k, n in hero.growth.rolls.items()
        if k.startswith("check:") and k.count(":") == 2 and k.split(":")[2] == skill
    )


def mark_note(hero, kind, ids) -> str | None:
    # пометка по отметке мастера: «отмечено мастером: <причина>»
    for item in hero.growth.marks:
        if item.kind == kind and item.id in ids:
            return "отмечено мастером: " + item.reason
    return None


def asi_played(hero, key):
    abilities = asi_abilities(key)
    if abilities is None:
        return 0, "", mark_note(hero, "feat", (key,))
    count = sum(ability_rolls(hero, a) for a in abilities)
    name = " и ".join(ABILITY_NAMES[a] for a in abilities)
    return count, name, mark_note(hero, "ability", abilities)


def skill_played(hero, key):
    return skill_rolls(hero, key), SKILL_NAMES.get(key, key), mark_note(hero, "skill", (key,))


def spell_played(hero, key):
    sources = [SOURCE_WORDS[i.source] for i in hero.growth.learned if i.spell_id == key]
    other = "узнано: " + sources[0] if sources else mark_note(hero, "spell", (key,))
    return 0, "", other


def played(hero, step, key):
    # (бросков, название, пометка без бросков) или None для чужого шага
    if step == ASI_STEP:
        return asi_played(hero, key)
    if step in SKILL_STEPS:
        return skill_played(hero, key)
    if step in SPELL_STEPS:
        return spell_played(hero, key)
    return None


def note_for(hero, registry, step, key) -> str | None:
    state = played(hero, step, key)
    if state is None:
        return None
    count, name, other = state
    if count:
        return f"отыграно: {count} бросков {name}"
    return other or UNPLAYED


def asi_weight(hero, key) -> tuple[int, int]:
    # вес варианта ASI: броски и отметки, умноженные на прибавку (+2 весит вдвое, пара -- по +1)
    abilities = asi_abilities(key) or []
    bonus = 2 if len(abilities) == 1 else 1
    marked = {m.id for m in hero.growth.marks if m.kind == "ability"}
    rolls = sum(bonus * ability_rolls(hero, a) for a in abilities)
    return rolls, sum(bonus for a in abilities if a in marked)


def ordered(hero, registry, step, options) -> list:
    def rank(item):
        state = played(hero, step, item[1])
        if state is None:
            return (2, 0, item[0])
        count, _, other = state
        rolls, marks = asi_weight(hero, item[1]) if step == ASI_STEP else (count, 0)
        if count:
            return (0, -rolls, item[0])
        return (1 if other else 2, -marks, item[0])

    return [key for _, key in sorted(enumerate(options), key=rank)]


def note_roll(hero, request) -> None:
    # счёт копится при любом положении настройки мира growth (критерий 3)
    if not isinstance(hero, HeroState):
        return
    key = roll_key(request)
    if key is None:
        return
    rolls = hero.growth.rolls
    rolls[key] = rolls.get(key, 0) + 1
