import copy
from functools import partial
from typing import Literal

from ai_dm.content.models.common import ABILITIES, SKILLS
from ai_dm.rules import invocations
from ai_dm.rules.derived import (
    always_prepared,
    by_level,
    class_circle,
    hero_feature_ids,
    hero_training,
    hp_per_level,
    mastery_limit,
    on_class_list,
    prepared_limit,
    proficiency_extras,
    resource_maxes,
    table_value,
    weapon_proficient,
)
from ai_dm.rules.picks import (
    LIST_PICKS,
    LIST_WORDS,
    apply_list_picks,
    list_count,
    list_errors,
    list_missing,
    list_next,
    list_options,
)
from ai_dm.rules.slots import is_slot
from ai_dm.rules.spellbook import (
    PICK_KEYS,
    book_candidates,
    book_errors,
    cantrip_candidates,
    picked,
    picks_due,
    picks_missing,
    savant_candidates,
)
from ai_dm.state.creature import ResourcePool
from ai_dm.state.hero import ClassLevel, LevelChoices

# уровень, на котором выбирается подкласс (у всех классов SRD)
SUBCLASS_LEVEL = 3
ASI_FEAT = "ability_score_improvement"
# Первобытное знание (варвар 3): навык из списка класса, feature_choices["primal_skill"]
PRIMAL = "primal_skill"
# вход в класс не первым (SRD 5.2, мультикласс): навыки и музыкальные инструменты на выбор
MC_SKILL = "multiclass_skill"
MC_INSTRUMENT = "multiclass_instrument"
MC_KEYS = (MC_SKILL, MC_INSTRUMENT)
MC_WORDS = {MC_SKILL: "навык нового класса", MC_INSTRUMENT: "музыкальный инструмент"}


def max_level(registry) -> int:
    # потолок уровня = старший уровень таблицы опыта
    return max(int(key) for key in registry.get("table", "xp").rows)


def check_level(level: int, registry) -> None:
    top = max_level(registry)
    if level < 1 or level > top:
        raise ValueError(f"уровень вне 1..{top}: {level}")


def xp_for_level(level: int, registry) -> int:
    check_level(level, registry)
    return table_value(registry, "xp", level)


def level_for_xp(xp: int, registry) -> int:
    if xp < 0:
        raise ValueError("опыт не может быть отрицательным")
    result = 1
    for level in range(1, max_level(registry) + 1):
        if xp >= xp_for_level(level, registry):
            result = level
    return result


def proficiency_bonus(level: int, registry) -> int:
    check_level(level, registry)
    return table_value(registry, "proficiency", level)


def can_level_up(hero, registry) -> bool:
    level = hero.sheet.level
    if level >= max_level(registry):
        return False
    return hero.sheet.xp >= xp_for_level(level + 1, registry)


def sync_resources(hero, registry) -> None:
    # заводит недостающие пулы ресурсов; у выросшего максимума текущее растёт на разницу
    resources = hero.creature.resources
    maxes = resource_maxes(hero, registry)
    # ячейки круга, которого больше нет (договор колдуна: 1-й круг -> 2-й на 3 уровне);
    # созданные сверх таблицы (Источник магии, max 0) остаются до отдыха
    stale = [
        p for p, pool in resources.items()
        if is_slot(p) and p not in maxes and pool.max > 0
    ]
    for pool in stale:
        del resources[pool]
    for pool, new_max in maxes.items():
        if pool not in resources:
            resources[pool] = ResourcePool(current=new_max, max=new_max)
            continue
        grow = max(0, new_max - resources[pool].max)
        resources[pool].max = new_max
        resources[pool].current = min(new_max, resources[pool].current + grow)


def hp_gain(
    hero, registry, hp_method: Literal["average", "roll"], rng, class_id: str | None = None
) -> int:
    # HP по выбору игрока: average — фиксированное среднее (кость // 2 + 1), по умолчанию;
    # roll — бросок кости хитов (нужен rng). К обоим прибавляется мод. ТЕЛ, итог не меньше 1.
    if hp_method not in ("average", "roll"):
        raise ValueError(f"неизвестный метод HP: {hp_method!r}")
    if hp_method == "roll" and rng is None:
        raise ValueError("для hp_method='roll' нужен rng")
    # кость хитов -- класса, в который берётся уровень (по умолчанию стартового)
    hit_die = registry.get("class", class_id or hero.sheet.class_id).hit_die
    con_mod = (hero.sheet.abilities["con"] - 10) // 2
    base = rng.d(hit_die) if hp_method == "roll" else hit_die // 2 + 1
    return max(1, base + con_mod)


def apply_level(hero, registry, gain: int, class_id: str | None = None) -> None:
    # уровень -- в класс class_id (по умолчанию стартовый); новый класс -- запись в конец classes
    sheet = hero.sheet
    class_id = class_id or sheet.class_id
    entry = next((c for c in sheet.classes if c.class_id == class_id), None)
    if entry is None:
        sheet.classes.append(ClassLevel(class_id=class_id, level=1))
    else:
        entry.level += 1
    sheet.level_history.append(class_id)
    if entry is None:
        add_class_tools(sheet, registry.get("class", class_id).multiclass_training.tools)
    # прибавка умений за уровень (Драконья устойчивость) -- к выпавшему приросту
    gain += hp_per_level(hero, registry)
    hero.creature.hp_max += gain
    hero.creature.hp_current += gain
    sync_resources(hero, registry)


def add_class_tools(sheet, tools) -> None:
    # инструменты класса при входе в него не первым (воровские инструменты плута)
    sheet.tool_proficiencies += [t for t in tools if t not in sheet.tool_proficiencies]


def entering_training(hero, registry):
    # урезанные владения класса, в который герой входит этим уровнем не первым; иначе None
    sheet = hero.sheet
    entry = sheet.leveled
    if entry.level != 1 or entry is sheet.classes[0]:
        return None
    return registry.get("class", entry.class_id).multiclass_training


def mc_count(hero, registry, key) -> int:
    # сколько навыков (инструментов) выбрать при входе в класс; не больше, чем есть вариантов
    training = entering_training(hero, registry)
    if training is None:
        return 0
    wanted = training.skills if key == MC_SKILL else training.instruments
    return min(wanted, len(choice_options(hero, registry, key)))


def mc_missing(hero, registry, choices, key) -> bool:
    return len(choices.feature_choices.get(key, [])) < mc_count(hero, registry, key)


def mc_errors(hero, registry, choices) -> list[tuple[str, str]]:
    # навыки и инструменты входа в класс: без повторов, из списка класса, не сверх числа
    errors = []
    for key in MC_KEYS:
        picks = choices.feature_choices.get(key, [])
        if not picks:
            continue
        allowed = choice_options(hero, registry, key)
        count = mc_count(hero, registry, key)
        if count == 0:
            errors.append(("option_invalid", f"{MC_WORDS[key]} на этом уровне не выбирается"))
        elif len(picks) > count or len(set(picks)) != len(picks):
            errors.append(("option_invalid", f"{MC_WORDS[key]}: не больше {count}, без повторов"))
        elif any(p not in allowed for p in picks):
            errors.append(("option_invalid", f"{MC_WORDS[key]} недоступен: {', '.join(picks)}"))
    return errors


def level_up(
    hero,
    registry,
    *,
    rng=None,
    class_id: str | None = None,
) -> None:
    # Поднимает уровень на 1. Хватает ли опыта — проверяет вызывающий (can_level_up);
    # здесь проверяется только максимальный уровень.
    if hero.sheet.level >= max_level(registry):
        raise ValueError("максимальный уровень уже достигнут")
    # rng есть -- HP броском кости, нет -- среднее
    gain = hp_gain(hero, registry, "roll" if rng else "average", rng, class_id)
    apply_level(hero, registry, gain, class_id)


def option_features_at(registry, feature_refs, level) -> set[str]:
    # умения с одним вариантом среди умений данного уровня (списки picks_by_level -- в picks)
    result = set()
    for ref in feature_refs:
        feature = registry.get("feature", ref.feature)
        if ref.level == level and feature.options and feature.picks_by_level is None:
            result.add(ref.feature)
    return result


def expertise_total(registry, char_class, level: int) -> int:
    # сколько навыков с экспертизой дают умения класса до уровня level (эффект экспертизы)
    total = 0
    for ref in char_class.features:
        if ref.level > level:
            continue
        for effect in registry.get("feature", ref.feature).effects:
            if effect.type == "proficiency" and effect.mode == "expertise":
                total += effect.count or 0
    return total


def leveled_class(hero, registry):
    # класс последнего (поднимаемого) уровня героя (К-мульти, КМ4)
    return registry.get("class", hero.sheet.leveled.class_id)


def expertise_all(hero, registry) -> int:
    # экспертиза по умениям всех классов героя, каждого -- до его уровня
    return sum(
        expertise_total(registry, registry.get("class", c.class_id), c.level)
        for c in hero.sheet.classes
    )


def expertise_due(hero, registry, level: int) -> int:
    # сколько навыков для экспертизы герой выбирает на уровне level поднимаемого класса: те, что
    # умение даёт именно на этом уровне, а при недоборе (плут 1 ур. без экспертизы, решение 26) —
    # недостающие
    char_class = leveled_class(hero, registry)
    new = expertise_total(registry, char_class, level)
    new -= expertise_total(registry, char_class, level - 1)
    return max(new, expertise_all(hero, registry) - len(hero.sheet.skill_expertise))


def expertise_owed(hero, registry) -> int:
    # недобор экспертизы по умениям классов до их уровней; 0, если выбирать не из чего
    owed = expertise_all(hero, registry) - len(hero.sheet.skill_expertise)
    if owed <= 0 or not choice_options(hero, registry, "expertise"):
        return 0
    return owed


# К8.11: догон выборов 7-го уровня у героев, переросших его до К8 (решение 20 plan-k8.md)
TACTICS = "defensive_tactics"
STYLE_FEATURES = ("fighting_style", "additional_fighting_style")


def subclass_at(hero, class_id: str, subclass_id: str, level: int) -> bool:
    return any(
        c.class_id == class_id and c.subclass_id == subclass_id and c.level >= level
        for c in hero.sheet.classes
    )


def styles_due(hero, registry) -> int:
    # боевые стили по умениям классов и подклассов героя, каждого -- до его уровня
    total = 0
    for entry in hero.sheet.classes:
        refs = list(registry.get("class", entry.class_id).features)
        if entry.subclass_id is not None:
            refs += registry.get("subclass", entry.subclass_id).features
        total += sum(1 for r in refs if r.level <= entry.level and r.feature in STYLE_FEATURES)
    return total


def styles_owed(hero, registry) -> int:
    # недобор стилей у Чемпиона 7+; 0, если выбирать не из чего
    if not subclass_at(hero, "fighter", "champion", 7):
        return 0
    taken = [f for f in hero.sheet.feats if registry.get("feat", f).category == "fighting_style"]
    owed = styles_due(hero, registry) - len(taken)
    return owed if owed > 0 and catchup_options(hero, registry, "fighting_style") else 0


def tactics_owed(hero, registry) -> bool:
    return subclass_at(hero, "ranger", "hunter", 7) and TACTICS not in hero.sheet.feature_choices


def catchup_options(hero, registry, key) -> list[str]:
    # варианты догона: стили воина (не по классу последнего уровня) или варианты Тактики
    if key == "fighting_style":
        return [
            f.id for f in registry.all("feat")
            if f.category == "fighting_style" and f.id not in hero.sheet.feats
            and (not f.classes or "fighter" in f.classes)
        ]
    return list(registry.get("feature", key).options)


def expertise_skills(hero, registry, level: int) -> list[str] | None:
    # навыки, из которых экспертиза выбирается на этом уровне (Учёный); None = любые освоенные
    char_class = leveled_class(hero, registry)
    for ref in char_class.features:
        if ref.level != level:
            continue
        for effect in registry.get("feature", ref.feature).effects:
            if effect.type == "proficiency" and effect.mode == "expertise" and effect.skills:
                return list(effect.skills)
    return None


def mastery_growth(char_class, level: int) -> int:
    # на сколько на этом уровне растёт число видов оружия с мастерством (воин)
    table = char_class.weapon_mastery_by_level
    if table is None:
        return 0
    return by_level(table, level) - by_level(table, level - 1)


def extra_style_at(subclass, level: int) -> set[str]:
    # Чемпион 7: второй боевой стиль -- тот же выбор, что стиль класса
    refs = [r for r in subclass.features if r.level == level]
    found = any(r.feature == "additional_fighting_style" for r in refs)
    return {"fighting_style"} if found else set()


def required_choices(hero, registry, level: int) -> set[str]:
    # что игрок обязан выбрать при получении уровня level (после level_up):
    # fighting_style, expertise, weapon_mastery, cantrip, spellbook, savant_spell, subclass,
    # asi_or_feat и id умений с вариантами; level -- уровень поднимаемого класса
    entry = hero.sheet.leveled
    char_class = registry.get("class", entry.class_id)
    result = set()
    for ref in char_class.features:
        if ref.level != level:
            continue
        if ref.feature == "fighting_style":
            result.add("fighting_style")
        if ref.feature == "ability_score_improvement":
            result.add("asi_or_feat")
    if expertise_due(hero, registry, level) > 0:
        result.add("expertise")
    if mastery_growth(char_class, level) > 0:
        result.add("weapon_mastery")
    primal = any(r.level == level and r.feature == "primal_knowledge" for r in char_class.features)
    if primal and choice_options(hero, registry, PRIMAL):
        result.add(PRIMAL)
    result |= {key for key in MC_KEYS if mc_count(hero, registry, key) > 0}
    for key in PICK_KEYS:
        if picks_due(hero, registry, key, level) > 0:
            result.add(key)
    result |= {key for key in LIST_PICKS if list_count(hero, registry, key) > 0}
    result |= option_features_at(registry, char_class.features, level)
    if entry.subclass_id is not None:
        subclass = registry.get("subclass", entry.subclass_id)
        result |= option_features_at(registry, subclass.features, level)
        result |= extra_style_at(subclass, level)
    elif level == SUBCLASS_LEVEL and registry.subclasses_of(entry.class_id):
        result.add("subclass")
    return result


# ключи required_choices, которые не являются умениями с вариантами
FIXED_CHOICES = {
    "fighting_style", "expertise", "weapon_mastery", "asi_or_feat", "subclass", PRIMAL,
    *MC_KEYS, *PICK_KEYS, *LIST_PICKS,
}


def needed_choices(hero, registry, choices) -> set[str]:
    # обязательные выборы уровня с учётом подкласса, выбираемого в этих же выборах
    entry = hero.sheet.leveled
    needed = required_choices(hero, registry, entry.level)
    found = [s for s in registry.subclasses_of(entry.class_id) if s.id == choices.subclass_id]
    if "subclass" in needed and found:
        needed.discard("subclass")
        needed |= option_features_at(registry, found[0].features, entry.level)
        if picks_due(hero, registry, "savant_spell", entry.level, found[0].id) > 0:
            needed.add("savant_spell")
        needed |= {key for key in LIST_PICKS if list_count(hero, registry, key, found[0].id) > 0}
    return needed


def expertise_missing(hero, registry, choices) -> bool:
    return len(choices.expertise) < expertise_due(hero, registry, hero.sheet.leveled.level)


def mastery_missing(hero, registry, choices) -> bool:
    growth = mastery_growth(leveled_class(hero, registry), hero.sheet.leveled.level)
    return len(choices.feature_choices.get("weapon_mastery", [])) < growth


PICK_WORDS = {
    "cantrip": "заговор", "spellbook": "заклинание в книгу",
    "savant_spell": "заклинание Воплощения",
}


def early_missing(hero, registry, choices, needed) -> list[str]:
    # невыбранные пункты начала меню по порядку: стиль, экспертиза, мастерство, Первобытное знание,
    # выборы нового класса (MC_KEYS)
    checks = {
        "fighting_style": lambda: choices.fighting_style is None,
        "expertise": lambda: expertise_missing(hero, registry, choices),
        "weapon_mastery": lambda: mastery_missing(hero, registry, choices),
        PRIMAL: lambda: not choices.feature_choices.get(PRIMAL),
        **{key: partial(mc_missing, hero, registry, choices, key) for key in MC_KEYS},
    }
    return [key for key, check in checks.items() if key in needed and check()]


EARLY_WORDS = {
    "fighting_style": "не выбран боевой стиль",
    "expertise": "не выбрана экспертиза",
    "weapon_mastery": "не выбрано мастерство оружия",
    PRIMAL: "не выбран навык Первобытного знания",
}


def missing_choices(hero, registry, choices) -> list[str]:
    # сообщения о том, чего не хватает в выборах (для старта пака и меню игры)
    needed = needed_choices(hero, registry, choices)
    result = []
    if "subclass" in needed:
        result.append("не выбран подкласс")
    for key in early_missing(hero, registry, choices, needed):
        result.append(EARLY_WORDS.get(key) or f"не выбран: {MC_WORDS[key]}")
    for key in PICK_KEYS:
        if key in needed and picks_missing(hero, registry, choices, key):
            result.append(f"не выбрано: {PICK_WORDS[key]}")
    for key, word in LIST_WORDS.items():
        if key in needed and list_missing(hero, registry, choices, key):
            result.append(f"не выбрано: {word}")
    if "asi_or_feat" in needed and choices.asi is None and choices.feat is None:
        result.append("нужно выбрать повышение характеристик или черту")
    for feature_id in sorted(needed - FIXED_CHOICES):
        if feature_id not in choices.feature_choices:
            result.append(f"не выбран вариант умения {feature_id}")
    return result + invocations.missing(hero, registry, choices)


def next_choice(hero, registry, choices) -> str | None:
    # следующий невыбранный пункт в порядке меню: стиль, экспертиза, мастерство оружия, подкласс,
    # варианты умений, повышение характеристик; None -- все обязательные выборы сделаны
    needed = needed_choices(hero, registry, choices)
    early = early_missing(hero, registry, choices, needed)
    if early:
        return early[0]
    if "cantrip" in needed and picks_missing(hero, registry, choices, "cantrip"):
        return "cantrip"
    if "subclass" in needed:
        return "subclass"
    for feature_id in sorted(needed - FIXED_CHOICES):
        if feature_id not in choices.feature_choices:
            return feature_id
    listed = list_next(hero, registry, choices, needed)
    if listed is not None:
        return listed
    for key in ("savant_spell", "spellbook"):
        if key in needed and picks_missing(hero, registry, choices, key):
            return key
    if "asi_or_feat" in needed and choices.asi is None and choices.feat is None:
        return "asi_or_feat"
    if spell_candidates(hero, registry, choices) and spells_left(hero, registry, choices) > 0:
        return "spells"
    # подвыборы воззваний и замена воззвания -- в конце (решения 7 и 8)
    return invocations.next_key(hero, registry, choices)


def spells_left(hero, registry, choices) -> int:
    # сколько заклинаний ещё можно подготовить до лимита уровня (Метка не считается)
    # лимит и подготовленные -- поднимаемого класса (КМ12)
    class_id = hero.sheet.leveled.class_id
    limit = prepared_limit(hero, registry, class_id)
    if limit is None:
        return 0
    return limit - len(hero.sheet.prepared_of(class_id)) - len(choices.spells_add)


def spell_candidates(hero, registry, choices) -> list[str]:
    # заклинания поднимаемого класса 1+ круга, доступные по его таблице и ещё не подготовленные
    sheet = hero.sheet
    class_id = sheet.leveled.class_id
    spellcasting = registry.get("class", class_id).spellcasting
    if spellcasting is None or spellcasting.prepared_by_level is None:
        return []
    max_circle = class_circle(hero, registry, class_id)
    taken = sheet.all_prepared() + choices.spells_add + always_prepared(hero, registry)
    if spellcasting.spellbook:
        # книга волшебника: подготовить можно только заклинание из книги, в том числе внесённое
        # на этом уровне
        book = sheet.known_of(class_id) + picked(choices, "spellbook", "savant_spell")
        return [
            spell_id for spell_id in book
            if 1 <= registry.get("spell", spell_id).level <= max_circle and spell_id not in taken
        ]
    return [
        spell.id for spell in registry.all("spell")
        if on_class_list(hero, registry, class_id, spell) and 1 <= spell.level <= max_circle
        and spell.id not in taken
    ]


def mastery_candidates(hero, registry, choices) -> list[str]:
    # оружие с мастерством, которым герой владеет и которого нет среди его мастерств;
    # огнестрел (world_only) — только если лежит в инвентаре
    training = hero_training(hero, registry)
    picked = choices.feature_choices.get("weapon_mastery", []) if choices else []
    taken = hero.sheet.weapon_masteries + picked
    owned = {entry.item_id for entry in hero.inventory}
    result = []
    for weapon in registry.all("weapon"):
        if weapon.source == "world" or weapon.mastery is None or weapon.id in taken:
            continue
        if weapon.world_only and weapon.id not in owned:
            continue
        if weapon_proficient(training, weapon, proficiency_extras(hero, registry)):
            result.append(weapon.id)
    return result


def choice_options(hero, registry, key, choices=None) -> list[str]:
    # варианты для пункта выбора (id для меню); для asi_or_feat: "dex+2", "dex+wis" и id черт
    sheet = hero.sheet
    entry = sheet.leveled
    if key == "fighting_style":
        return [
            f.id for f in registry.all("feat")
            if f.category == "fighting_style" and f.id not in sheet.feats
            and (not f.classes or entry.class_id in f.classes)
        ]
    if key == "expertise":
        taken = sheet.skill_expertise + (choices.expertise if choices else [])
        allowed = expertise_skills(hero, registry, entry.level)
        return [
            s for s in SKILLS if s in sheet.skill_proficiencies and s not in taken
            and (allowed is None or s in allowed)
        ]
    if key == "weapon_mastery":
        return mastery_candidates(hero, registry, choices)
    if key == PRIMAL:
        options = registry.get("class", entry.class_id).skill_choices.options
        return [s for s in options if s not in sheet.skill_proficiencies]
    if key in MC_KEYS:
        char_class = registry.get("class", entry.class_id)
        taken = choices.feature_choices.get(key, []) if choices else []
        if key == MC_SKILL:
            pool, owned = char_class.skill_choices.options, sheet.skill_proficiencies
        else:
            pool, owned = char_class.tool_training, sheet.tool_proficiencies
        return [x for x in pool if x not in owned and x not in taken]
    if key in LIST_PICKS:
        return list_options(hero, registry, key, choices)
    if key == "cantrip":
        return cantrip_candidates(hero, registry, choices)
    if key == "spellbook":
        return book_candidates(hero, registry, choices)
    if key == "savant_spell":
        return savant_candidates(hero, registry, choices)
    if key == "subclass":
        return [s.id for s in registry.subclasses_of(entry.class_id)]
    if key == "asi_or_feat":
        result = []
        for number, first in enumerate(ABILITIES):
            if sheet.abilities[first] + 2 <= 20:
                result.append(f"{first}+2")
            for second in ABILITIES[number + 1:]:
                if sheet.abilities[first] + 1 <= 20 and sheet.abilities[second] + 1 <= 20:
                    result.append(f"{first}+{second}")
        for feat in registry.all("feat"):
            free = feat.id not in sheet.feats or feat.repeatable
            if feat.category == "general" and feat.id != ASI_FEAT and free:
                result.append(feat.id)
        return result
    if key == "spells":
        return spell_candidates(hero, registry, choices or LevelChoices(level=sheet.level))
    if key in invocations.ALL_KEYS:
        return invocations.options(hero, registry, key, choices or LevelChoices(level=sheet.level))
    return list(registry.get("feature", key).options)


def mastery_errors(hero, registry, choices, needed) -> list[tuple[str, str]]:
    # мастерство оружия при повышении уровня (feature_choices["weapon_mastery"])
    picks = choices.feature_choices.get("weapon_mastery", [])
    if not picks:
        return []
    if "weapon_mastery" not in needed:
        return [("mastery_count_invalid", "мастерство оружия на этом уровне не выбирается")]
    limit = mastery_limit(hero, registry)
    errors = []
    if len(hero.sheet.weapon_masteries) + len(picks) > limit or len(set(picks)) != len(picks):
        text = f"мастерство оружия: всего не больше {limit}, без повторов"
        errors.append(("mastery_count_invalid", text))
    allowed = mastery_candidates(hero, registry, None)
    for weapon_id in picks:
        if weapon_id not in allowed:
            errors.append(("mastery_weapon_invalid", f"мастерство оружия недоступно: {weapon_id}"))
    return errors


def primal_errors(hero, registry, choices, needed) -> list[tuple[str, str]]:
    # навык Первобытного знания: один, из списка варвара, ещё без владения
    picks = choices.feature_choices.get(PRIMAL, [])
    if not picks:
        return []
    if PRIMAL not in needed:
        return [("option_invalid", "навык Первобытного знания на этом уровне не выбирается")]
    allowed = choice_options(hero, registry, PRIMAL)
    if len(picks) != 1 or picks[0] not in allowed:
        return [("option_invalid", f"навык Первобытного знания недоступен: {', '.join(picks)}")]
    return []


def choice_errors(hero, registry, choices) -> list[tuple[str, str]]:
    # (код, сообщение) по всем выборам; hero не меняет
    errors = []
    sheet = hero.sheet
    if choices.level != sheet.level:
        text = f"выборы для уровня {choices.level}, у героя {sheet.level}"
        errors.append(("level_mismatch", text))
        return errors
    entry = sheet.leveled
    if choices.class_id is not None and choices.class_id != entry.class_id:
        text = f"выборы для класса {choices.class_id}, уровень взят в {entry.class_id}"
        errors.append(("class_mismatch", text))
        return errors
    needed = needed_choices(hero, registry, choices)
    if choices.subclass_id is not None:
        found = [s for s in registry.subclasses_of(entry.class_id) if s.id == choices.subclass_id]
        if "subclass" not in required_choices(hero, registry, entry.level):
            errors.append(("subclass_invalid", "подкласс на этом уровне не выбирается"))
        elif not found:
            errors.append(("subclass_invalid", f"нет подкласса у класса: {choices.subclass_id}"))
    # боевой стиль
    style = choices.fighting_style
    if style is not None:
        feat = registry.get("feat", style) if registry.has("feat", style) else None
        if "fighting_style" not in needed:
            errors.append(("fighting_style_invalid", "боевой стиль на этом уровне не выбирается"))
        elif feat is None or feat.category != "fighting_style":
            errors.append(("fighting_style_invalid", f"не боевой стиль: {style}"))
        elif style in sheet.feats:
            errors.append(("fighting_style_invalid", f"стиль уже есть: {style}"))
        elif feat.classes and entry.class_id not in feat.classes:
            errors.append(("fighting_style_invalid", f"стиль не для этого класса: {style}"))
    # экспертиза
    picks = choices.expertise
    if picks and "expertise" not in needed:
        errors.append(("expertise_invalid", "экспертиза на этом уровне не выбирается"))
    elif picks:
        due = expertise_due(hero, registry, entry.level)
        if len(picks) > due or len(set(picks)) != len(picks):
            text = f"экспертиза: не больше {due} навыков, без повторов"
            errors.append(("expertise_invalid", text))
        allowed = expertise_skills(hero, registry, entry.level)
        for skill in picks:
            if skill not in SKILLS or skill not in sheet.skill_proficiencies:
                errors.append(("expertise_invalid", f"экспертиза: нет владения навыком {skill}"))
            elif allowed is not None and skill not in allowed:
                errors.append(("expertise_invalid", f"экспертиза: навык не из списка: {skill}"))
            elif skill in sheet.skill_expertise:
                errors.append(("expertise_invalid", f"экспертиза уже есть: {skill}"))
    # варианты умений
    errors += mastery_errors(hero, registry, choices, needed)
    errors += primal_errors(hero, registry, choices, needed)
    errors += mc_errors(hero, registry, choices)
    errors += book_errors(hero, registry, choices, needed)
    errors += list_errors(hero, registry, choices)
    errors += invocations.errors(hero, registry, choices)
    for feature_id, picks in choices.feature_choices.items():
        if feature_id in ("weapon_mastery", PRIMAL, *MC_KEYS, *LIST_PICKS, *invocations.ALL_KEYS):
            continue
        if feature_id in PICK_KEYS:
            continue
        if feature_id not in needed - FIXED_CHOICES:
            errors.append(("option_invalid", f"умение {feature_id} на этом уровне не выбирается"))
            continue
        for option in picks:
            if option not in registry.get("feature", feature_id).options:
                errors.append(("option_invalid", f"нет такого варианта: {feature_id} -> {option}"))
    # повышение характеристик или черта
    if "asi_or_feat" not in needed and (choices.asi is not None or choices.feat is not None):
        errors.append(("asi_invalid", "повышение характеристик на этом уровне не выбирается"))
    if choices.asi is not None and choices.feat is not None:
        errors.append(("asi_invalid", "нужно одно из двух: повышение характеристик или черта"))
    if choices.asi is not None and "asi_or_feat" in needed:
        errors += asi_errors(hero, choices.asi)
    if choices.feat is not None and "asi_or_feat" in needed:
        feat = registry.get("feat", choices.feat) if registry.has("feat", choices.feat) else None
        if feat is None or feat.category != "general" or choices.feat == ASI_FEAT:
            errors.append(("feat_invalid", f"нужна общая черта, не повышение: {choices.feat}"))
        elif choices.feat in sheet.feats and not feat.repeatable:
            errors.append(("feat_invalid", f"черта уже есть: {choices.feat}"))
    errors += spell_errors(hero, registry, choices)
    return errors


def asi_errors(hero, asi) -> list[tuple[str, str]]:
    values = sorted(asi.values())
    if values not in ([2], [1, 1]):
        return [("asi_invalid", "повышение: +2 к одной или +1 к двум характеристикам")]
    errors = []
    for ability, value in asi.items():
        if ability not in ABILITIES:
            errors.append(("asi_invalid", f"нет такой характеристики: {ability}"))
        elif hero.sheet.abilities[ability] + value > 20:
            errors.append(("asi_invalid", f"характеристика выше 20: {ability}"))
    return errors


def spell_errors(hero, registry, choices) -> list[tuple[str, str]]:
    always = always_prepared(hero, registry)
    adds = [s for s in choices.spells_add if s not in always]
    if not adds:
        return []
    # подготовка -- в поднимаемый класс: его список, его таблица, его лимит (КМ12)
    sheet = hero.sheet
    class_id = sheet.leveled.class_id
    spellcasting = registry.get("class", class_id).spellcasting
    if spellcasting is None:
        return [("spells_invalid", "класс не владеет заклинаниями")]
    errors = []
    if len(set(adds)) != len(adds):
        errors.append(("spells_invalid", "заклинания: есть повторы"))
    max_circle = class_circle(hero, registry, class_id)
    for spell_id in adds:
        if not registry.has("spell", spell_id):
            errors.append(("spells_invalid", f"неизвестное заклинание: {spell_id}"))
            continue
        spell = registry.get("spell", spell_id)
        book = sheet.known_of(class_id) + picked(choices, "spellbook", "savant_spell")
        if spellcasting.spellbook and spell_id not in book:
            errors.append(("spells_invalid", f"заклинания нет в книге: {spell_id}"))
        elif not on_class_list(hero, registry, class_id, spell):
            errors.append(("spells_invalid", f"заклинание не из списка класса: {spell_id}"))
        elif spell.level < 1:
            errors.append(("spells_invalid", f"заговоры здесь не выбираются: {spell_id}"))
        elif spell.level > max_circle:
            errors.append(("spells_invalid", f"круг заклинания недоступен: {spell_id}"))
        elif spell_id in sheet.all_prepared():
            errors.append(("spells_invalid", f"заклинание уже подготовлено: {spell_id}"))
    limit = prepared_limit(hero, registry, class_id)
    if limit is not None and len(sheet.prepared_of(class_id)) + len(adds) > limit:
        errors.append(("spells_invalid", f"подготовленных заклинаний больше {limit}"))
    return errors


def apply_spell_choices(hero, registry, choices) -> None:
    # заговоры, книга, Знаток воплощения -- в известные; выбранные на подготовку -- в подготовленные
    # всё -- в списки поднимаемого класса (КМ12)
    sheet = hero.sheet
    class_id = sheet.leveled.class_id
    if picked(choices, *PICK_KEYS):
        sheet.known_of(class_id).extend(picked(choices, *PICK_KEYS))
    for spell_id in choices.spells_add:
        if spell_id in always_prepared(hero, registry):
            continue
        if spell_id not in sheet.known_of(class_id):
            sheet.known_of(class_id).append(spell_id)
        sheet.prepared_of(class_id).append(spell_id)


def apply_level_choices(hero, registry, choices):
    # применяет выборы уровня после level_up; при ошибке героя не меняет (ValidationErrors).
    # Обязательность выбора здесь не проверяется: это missing_choices / next_choice
    # (импорт здесь: builder импортирует этот модуль)
    from ai_dm.rules.builder import ValidationErrors

    errors = choice_errors(hero, registry, choices)
    if errors:
        return ValidationErrors([e[0] for e in errors], [e[1] for e in errors])
    sheet = hero.sheet
    hp_before = hp_per_level(hero, registry)
    if choices.subclass_id is not None:
        sheet.leveled.subclass_id = choices.subclass_id
    if choices.fighting_style is not None:
        sheet.feats.append(choices.fighting_style)
    sheet.skill_expertise += choices.expertise
    sheet.weapon_masteries += choices.feature_choices.get("weapon_mastery", [])
    sheet.skill_proficiencies += choices.feature_choices.get(PRIMAL, [])
    sheet.skill_proficiencies += choices.feature_choices.get(MC_SKILL, [])
    sheet.tool_proficiencies += choices.feature_choices.get(MC_INSTRUMENT, [])
    options = {
        k: v for k, v in choices.feature_choices.items()
        if k not in ("weapon_mastery", PRIMAL, *MC_KEYS, *LIST_PICKS, *invocations.ALL_KEYS)
        and k not in PICK_KEYS
    }
    sheet.feature_choices.update(copy.deepcopy(options))
    apply_list_picks(hero, choices)
    invocations.apply(hero, choices)
    if choices.asi is not None:
        for ability, value in choices.asi.items():
            sheet.abilities[ability] += value
        sheet.feats.append(ASI_FEAT)
    if choices.feat is not None:
        sheet.feats.append(choices.feat)
    apply_spell_choices(hero, registry, choices)
    for language in choices.languages:
        if language not in sheet.languages:
            sheet.languages.append(language)
    # подкласс с прибавкой хитов за уровень (Драконья устойчивость: +3 на 3 уровне)
    hp_more = (hp_per_level(hero, registry) - hp_before) * sheet.level
    hero.creature.hp_max += hp_more
    hero.creature.hp_current += hp_more
    sync_resources(hero, registry)
    return None


def feature_swap_problem(hero, registry, feature_id, option):
    # смена варианта умения после отдыха (Добыча охотника): (код, сообщение) или None
    if feature_id not in hero_feature_ids(hero, registry):
        return ("no_feature", f"у героя нет умения {feature_id}")
    options = registry.get("feature", feature_id).options
    if not options:
        return ("no_feature", f"у умения {feature_id} нет вариантов")
    if option not in options:
        allowed = ", ".join(options)
        return ("unknown_option", f"нет такого варианта: {option}; допустимые: {allowed}")
    if not hero.sheet.feature_choices.get(feature_id):
        return ("no_choice", f"у умения {feature_id} не выбран вариант")
    if hero.sheet.feature_choices.get(feature_id) == [option]:
        return ("same_option", f"вариант уже выбран: {option}")
    return None


def swap_feature_choice(hero, registry, feature_id, option) -> None:
    hero.sheet.feature_choices[feature_id] = [option]
