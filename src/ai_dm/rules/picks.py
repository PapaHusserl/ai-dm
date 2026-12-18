# Выборы-списки с числом по уровню (picks_by_level умения): Метамагия чародея, формы Дикого облика
# друида, навыки Коллегии знаний, воззвания колдуна. Выбор копится: метамагия, формы и воззвания --
# в feature_choices[ключ], навыки -- в skill_proficiencies.
from fractions import Fraction

from ai_dm.content.models.common import SKILLS
from ai_dm.rules import discoveries
from ai_dm.rules.derived import DISCOVERIES, by_level, hero_feature_ids

# ключ выбора уровня -> id умения с picks_by_level
LIST_PICKS = {
    "metamagic": "metamagic",
    "wild_shape_forms": "wild_shape",
    "lore_skills": "bonus_proficiencies",
    "eldritch_invocations": "eldritch_invocations",
    DISCOVERIES: DISCOVERIES,
}
LIST_WORDS = {
    "metamagic": "вариант Метамагии",
    "wild_shape_forms": "форма Дикого облика",
    "lore_skills": "навык Коллегии знаний",
    "eldritch_invocations": "таинственное воззвание",
    DISCOVERIES: "Магическое открытие",
}
# заголовки шагов меню повышения уровня («выберите …»)
LIST_TITLES = {
    "metamagic": "вариант Метамагии",
    "wild_shape_forms": "форму Дикого облика",
    "lore_skills": "навык Коллегии знаний",
    "eldritch_invocations": "таинственное воззвание",
    DISCOVERIES: "Магическое открытие (заклинание жреца, друида или волшебника)",
}
# ключи, которые копятся в feature_choices (навыки уходят во владения)
STORED = ("metamagic", "wild_shape_forms", "eldritch_invocations", DISCOVERIES)


def damage_cantrips(hero, registry) -> list[str]:
    # известные заговоры поднимаемого класса с уроном (предусловие Мучительного взрыва и др.)
    class_id = hero.sheet.leveled.class_id
    result = []
    for spell_id in hero.sheet.spells_known.get(class_id, []):
        spell = registry.get("spell", spell_id) if registry.has("spell", spell_id) else None
        if spell is not None and spell.level == 0 and class_id in spell.classes and any(
            e.type == "damage" for e in spell.effects
        ):
            result.append(spell_id)
    return result


def has_prerequisite(feature) -> bool:
    return feature.min_level is not None or bool(feature.requires) or feature.requires_cantrip


def prerequisites_met(hero, registry, option_id, owned) -> bool:
    # предусловия варианта: уровень класса, другие варианты (owned), заговор с уроном
    feature = registry.get("feature", option_id)
    level = hero.sheet.leveled.level
    if feature.min_level is not None and level < feature.min_level:
        return False
    if any(required not in owned for required in feature.requires):
        return False
    return not feature.requires_cantrip or bool(damage_cantrips(hero, registry))


def level1_list_features(registry, char_class) -> set[str]:
    # умения-списки с ровно одним выбором на 1 уровне (первое воззвание колдуна): выбор при создании
    result = set()
    for ref in char_class.features:
        feature = registry.get("feature", ref.feature)
        if ref.level == 1 and feature.picks_by_level and by_level(feature.picks_by_level, 1) == 1:
            result.add(ref.feature)
    return result


def level1_allowed(registry, feature) -> list[str]:
    # варианты умения при создании героя; у списка -- только без предусловий
    if feature.picks_by_level is None:
        return list(feature.options)
    return [o for o in feature.options if not has_prerequisite(registry.get("feature", o))]
# с какого уровня друида форма Дикого облика может летать
WILD_SHAPE_FLY_LEVEL = 8


def pending_features(hero, registry, subclass_id=None) -> list[str]:
    # умения поднимаемого класса (и его подкласса) у героя и умения подкласса, выбираемого
    # в этих же выборах уровня; умения других классов уровень не растит (К-мульти, КМ4)
    entry = hero.sheet.leveled
    own = {r.feature for r in registry.get("class", entry.class_id).features}
    if entry.subclass_id is not None:
        own |= {r.feature for r in registry.get("subclass", entry.subclass_id).features}
    ids = [f for f in hero_feature_ids(hero, registry) if f in own]
    pending = subclass_id is not None and entry.subclass_id is None
    if pending and registry.has("subclass", subclass_id):
        subclass = registry.get("subclass", subclass_id)
        ids += [r.feature for r in subclass.features if r.level <= entry.level]
    return ids


def list_due(hero, registry, key, subclass_id=None) -> int:
    # сколько вариантов ключа даёт уровень героя (прирост picks_by_level умения)
    feature_id = LIST_PICKS[key]
    if feature_id not in pending_features(hero, registry, subclass_id):
        return 0
    table = registry.get("feature", feature_id).picks_by_level or {}
    level = hero.sheet.leveled.level
    return by_level(table, level) - by_level(table, level - 1)


def wild_shape_beasts(hero, registry) -> list[str]:
    # звери для Дикого облика по уровню друида: ПО не выше таблицы, без полёта до 8 уровня, не рои
    level = hero.sheet.class_level("druid")
    rows = registry.get("table", "wild_shape_cr").rows
    limit = Fraction(by_level({int(k): v for k, v in rows.items()}, level), 4)
    return sorted(
        m.id for m in registry.all("monster")
        if is_shape_beast(m) and Fraction(m.cr) <= limit
        and (m.fly_ft == 0 or level >= WILD_SHAPE_FLY_LEVEL)
    )


def is_shape_beast(monster) -> bool:
    # зверь для облика: не рой и не блок призыва (К9.6б)
    return monster.creature_type == "beast" and monster.summon is None \
        and "swarm" not in monster.traits


def list_candidates(hero, registry, key, owned) -> list[str]:
    # все варианты ключа, чьи предусловия выполнены при известных вариантах owned
    if key == "lore_skills":
        return [s for s in SKILLS if s not in hero.sheet.skill_proficiencies]
    if key == "wild_shape_forms":
        return wild_shape_beasts(hero, registry)
    if key == DISCOVERIES:
        return discoveries.candidates(hero, registry)
    return [
        o for o in registry.get("feature", LIST_PICKS[key]).options
        if prerequisites_met(hero, registry, o, owned)
    ]


def list_options(hero, registry, key, choices=None) -> list[str]:
    # варианты ключа без уже известных и выбранных в этих выборах
    picked = choices.feature_choices.get(key, []) if choices is not None else []
    taken = set(hero.sheet.feature_choices.get(key, [])) | set(picked)
    return [c for c in list_candidates(hero, registry, key, taken) if c not in taken]


def list_count(hero, registry, key, subclass_id=None) -> int:
    # сколько вариантов выбрать на этом уровне: прирост, но не больше доступных
    due = list_due(hero, registry, key, subclass_id)
    if due <= 0:
        return 0
    return min(due, len(list_options(hero, registry, key)))


def list_missing(hero, registry, choices, key) -> bool:
    picks = choices.feature_choices.get(key, [])
    return len(picks) < list_count(hero, registry, key, choices.subclass_id)


def list_next(hero, registry, choices, needed) -> str | None:
    # первый обязательный и недобранный ключ-список или None
    for key in LIST_PICKS:
        if key in needed and list_missing(hero, registry, choices, key):
            return key
    return None


def list_errors(hero, registry, choices) -> list[tuple[str, str]]:
    # (код, сообщение): выбор не на своём уровне, больше положенного, повтор, недоступный вариант
    errors = []
    for key, word in LIST_WORDS.items():
        picks = choices.feature_choices.get(key, [])
        if not picks:
            continue
        count = list_count(hero, registry, key, choices.subclass_id)
        if count == 0:
            errors.append(("option_invalid", f"{word}: на этом уровне не выбирается"))
            continue
        known = set(hero.sheet.feature_choices.get(key, []))
        # предусловие может выполнить другой вариант из этих же выборов (Договор клинка)
        allowed = [c for c in list_candidates(hero, registry, key, known | set(picks))
                   if c not in known]
        if len(picks) > count or len(set(picks)) != len(picks):
            errors.append(("option_invalid", f"{word}: не больше {count}, без повторов"))
        bad = [p for p in picks if p not in allowed]
        if bad:
            errors.append(("option_invalid", f"{word} недоступен: {', '.join(bad)}"))
    return errors


def apply_list_picks(hero, choices) -> None:
    sheet = hero.sheet
    for skill in choices.feature_choices.get("lore_skills", []):
        sheet.skill_proficiencies.append(skill)
    for key in STORED:
        picks = choices.feature_choices.get(key, [])
        if picks:
            sheet.feature_choices.setdefault(key, []).extend(picks)
