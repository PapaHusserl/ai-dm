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


def draft_picks(draft) -> list[tuple[str, str]]:
    # выборы черновика повышения как (шаг, ключ варианта) -- в порядке шагов окна
    picks = []
    if draft.asi:
        names = list(draft.asi)
        picks.append((ASI_STEP, f"{names[0]}+2" if len(names) == 1 else "+".join(names)))
    if draft.feat:
        picks.append((ASI_STEP, draft.feat))
    picks += [("expertise", key) for key in draft.expertise]
    for step, keys in draft.feature_choices.items():
        if step in SKILL_STEPS or step in SPELL_STEPS:
            picks += [(step, key) for key in keys]
    picks += [("spells", key) for key in draft.spells_add]
    return picks


def pick_label(registry, step, key) -> str:
    # подпись выбора как в меню окна повышения
    abilities = asi_abilities(key) if step == ASI_STEP else None
    if abilities is not None:
        if len(abilities) == 1:
            return f"{ABILITY_NAMES[abilities[0]]} +2"
        return ", ".join(f"{ABILITY_NAMES[a]} +1" for a in abilities)
    if step in SKILL_STEPS:
        return SKILL_NAMES.get(key, key)
    kind = "feat" if step == ASI_STEP else "spell"
    return registry.get(kind, key).name if registry.has(kind, key) else key


def owed_of(hero, registry) -> list[str]:
    # неотыгранные выборы черновика: «<шаг>: <подпись>» -- мастер обоснует их в сюжете
    return [
        f"{step}: {pick_label(registry, step, key)}"
        for step, key in draft_picks(hero.pending_level.draft)
        if note_for(hero, registry, step, key) == UNPLAYED
    ]


def played_summary(hero) -> list[str]:
    # характеристики и навыки с числом бросков, по убыванию
    counts = {}
    for key, number in hero.growth.rolls.items():
        parts = key.split(":")
        name = ABILITY_NAMES[parts[1]]
        counts[name] = counts.get(name, 0) + number
        if len(parts) == 3:
            skill = SKILL_NAMES.get(parts[2], parts[2])
            counts[skill] = counts.get(skill, 0) + number
    ranked = sorted(counts.items(), key=lambda item: -item[1])
    return [f"{name} {number}" for name, number in ranked]


def scene_of(hero, registry) -> str:
    # сводка для сцены повышения: класс, уровень, выбранное, отыгранное, отметки мастера
    pending = hero.pending_level
    chosen = [pick_label(registry, step, key) for step, key in draft_picks(pending.draft)]
    parts = [f"{registry.get('class', pending.class_id).name}, уровень {pending.draft.level}."]
    if chosen:
        parts.append("Выбрано: " + "; ".join(chosen) + ".")
    played = played_summary(hero)
    if played:
        parts.append("Отыграно: " + ", ".join(played) + ".")
    if hero.growth.marks:
        parts.append("Отметки мастера: " + "; ".join(m.reason for m in hero.growth.marks) + ".")
    return " ".join(parts)


def close_level(hero, registry, enabled_now: bool) -> None:
    # до применения выборов: долг и сцена (при вкл. режиме); счёт уровня -- всегда заново
    if enabled_now:
        hero.growth.owed = owed_of(hero, registry)
        hero.growth.scene = scene_of(hero, registry)
    chosen = {key for step, key in draft_picks(hero.pending_level.draft) if step in SPELL_STEPS}
    hero.growth.rolls = {}
    hero.growth.marks = []
    hero.growth.learned = [item for item in hero.growth.learned if item.spell_id not in chosen]


PROMPT_RULE = (
    "Рост по отыгранному. Сюжетный поступок героя без броска, развивший характеристику или навык, "
    "-- growth_mark. По ходу уровня сам подкидывай герою возможности освоить черту или заклинание "
    "(учитель, свиток, книга, увиденное у другого): проверка Сл 20, при успехе -- growth_mark с "
    "roll_ref этой проверки. Герой узнал заклинание в сюжете -- spell_learned. justify -- выборы "
    "повышения, которые обоснуй в сюжете; scene -- опиши перемену в герое, внешность можно "
    "дописать hero_appearance."
)


def prompt_block(hero, registry) -> dict:
    # блок контекста мастера при вкл. росте (шаг 150.10); justify/scene -- только непустые
    block = {
        "rule": PROMPT_RULE,
        "learned": [
            registry.get("spell", i.spell_id).name if registry.has("spell", i.spell_id)
            else i.spell_id
            for i in hero.growth.learned
        ],
    }
    if hero.growth.owed:
        block["justify"] = list(hero.growth.owed)
    if hero.growth.scene:
        block["scene"] = hero.growth.scene
    return block


def note_roll(hero, request) -> None:
    # счёт копится при любом положении настройки мира growth (критерий 3)
    if not isinstance(hero, HeroState):
        return
    key = roll_key(request)
    if key is None:
        return
    rolls = hero.growth.rolls
    rolls[key] = rolls.get(key, 0) + 1
