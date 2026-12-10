# Выборы-списки с числом по уровню (picks_by_level умения): Метамагия чародея, формы Дикого облика
# друида, навыки Коллегии знаний. Выбор копится: метамагия и формы -- в feature_choices[ключ],
# навыки -- в skill_proficiencies.
from fractions import Fraction

from ai_dm.content.models.common import SKILLS
from ai_dm.rules.derived import by_level, hero_feature_ids

# ключ выбора уровня -> id умения с picks_by_level
LIST_PICKS = {
    "metamagic": "metamagic",
    "wild_shape_forms": "wild_shape",
    "lore_skills": "bonus_proficiencies",
}
LIST_WORDS = {
    "metamagic": "вариант Метамагии",
    "wild_shape_forms": "форма Дикого облика",
    "lore_skills": "навык Коллегии знаний",
}
# заголовки шагов меню повышения уровня («выберите …»)
LIST_TITLES = {
    "metamagic": "вариант Метамагии",
    "wild_shape_forms": "форму Дикого облика",
    "lore_skills": "навык Коллегии знаний",
}
# ключи, которые копятся в feature_choices (навыки уходят во владения)
STORED = ("metamagic", "wild_shape_forms")
# с какого уровня друида форма Дикого облика может летать
WILD_SHAPE_FLY_LEVEL = 8


def pending_features(hero, registry, subclass_id=None) -> list[str]:
    # умения героя и умения подкласса, выбираемого в этих же выборах уровня
    ids = hero_feature_ids(hero, registry)
    pending = subclass_id is not None and hero.sheet.subclass_id is None
    if pending and registry.has("subclass", subclass_id):
        subclass = registry.get("subclass", subclass_id)
        ids += [r.feature for r in subclass.features if r.level <= hero.sheet.level]
    return ids


def list_due(hero, registry, key, subclass_id=None) -> int:
    # сколько вариантов ключа даёт уровень героя (прирост picks_by_level умения)
    feature_id = LIST_PICKS[key]
    if feature_id not in pending_features(hero, registry, subclass_id):
        return 0
    table = registry.get("feature", feature_id).picks_by_level or {}
    level = hero.sheet.level
    return by_level(table, level) - by_level(table, level - 1)


def wild_shape_beasts(hero, registry) -> list[str]:
    # звери для Дикого облика по уровню друида: ПО не выше таблицы, без полёта до 8 уровня, не рои
    level = hero.sheet.class_level("druid")
    rows = registry.get("table", "wild_shape_cr").rows
    limit = Fraction(by_level({int(k): v for k, v in rows.items()}, level), 4)
    return sorted(
        m.id for m in registry.all("monster")
        if m.creature_type == "beast" and "swarm" not in m.traits and Fraction(m.cr) <= limit
        and (m.fly_ft == 0 or level >= WILD_SHAPE_FLY_LEVEL)
    )


def list_options(hero, registry, key, choices=None) -> list[str]:
    # варианты ключа без уже известных и выбранных в этих выборах
    picked = choices.feature_choices.get(key, []) if choices is not None else []
    taken = set(hero.sheet.feature_choices.get(key, [])) | set(picked)
    if key == "lore_skills":
        candidates = [s for s in SKILLS if s not in hero.sheet.skill_proficiencies]
    elif key == "wild_shape_forms":
        candidates = wild_shape_beasts(hero, registry)
    else:
        candidates = list(registry.get("feature", LIST_PICKS[key]).options)
    return [c for c in candidates if c not in taken]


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
        allowed = list_options(hero, registry, key)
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
