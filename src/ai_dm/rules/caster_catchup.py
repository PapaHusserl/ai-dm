# К9.14: догон выборов заклинателей 6-10 у героев, переросших уровень выбора до К9 (Р3, решения 5
# и 21 plan-k9.md): умения с одним вариантом (Благословенные удары, Стихийная ярость, Стихийное
# родство, Стойкость исчадия), списки с недобором (Открытия, воззвания, Метамагия) и подвыборы
# воззваний. Порядок -- по уровню умения, при равном -- по порядку классов героя.
from ai_dm.rules.derived import DISCOVERIES, by_level
from ai_dm.rules.invocations import SUB_PICKS, SUB_TITLES, sub_candidates
from ai_dm.rules.picks import list_options

FIRST_LEVEL = 6
TACTICS = "defensive_tactics"
LISTS = ("metamagic", "eldritch_invocations", DISCOVERIES)
INVOCATIONS = "eldritch_invocations"


def class_refs(registry, entry) -> list:
    refs = list(registry.get("class", entry.class_id).features)
    if entry.subclass_id is not None and registry.has("subclass", entry.subclass_id):
        refs += registry.get("subclass", entry.subclass_id).features
    return [
        r for r in refs
        if r.level <= entry.level and (r.level >= FIRST_LEVEL or r.feature in LISTS)
    ]


def option_due(hero, registry, feature) -> bool:
    if feature.id == TACTICS or feature.id in hero.sheet.feature_choices:
        return False
    return bool(feature.options) and feature.picks_by_level is None


def list_owed(hero, registry, feature, level) -> tuple[int, int]:
    # (уровень шага таблицы, недобор); недобор 0 -- догонять нечего
    table = feature.picks_by_level or {}
    step = max((k for k in table if k <= level), default=0)
    if step < FIRST_LEVEL:
        return step, 0
    owed = by_level(table, level) - len(hero.sheet.feature_choices.get(feature.id, []))
    return step, max(0, min(owed, len(list_options(hero, registry, feature.id))))


def debts(hero, registry) -> list[tuple[str, int]]:
    # (ключ, сколько) по порядку: подвыборы воззваний, затем умения по уровню и порядку классов
    found = []
    for order, entry in enumerate(hero.sheet.classes):
        for ref in class_refs(registry, entry):
            feature = registry.get("feature", ref.feature)
            if feature.id in LISTS:
                step, owed = list_owed(hero, registry, feature, entry.level)
                if owed:
                    found.append((step, order, feature.id, owed))
            elif option_due(hero, registry, feature):
                found.append((ref.level, order, feature.id, 1))
    found.sort()
    return sub_debts(hero, registry) + [(key, owed) for _, _, key, owed in found]


def sub_owed(hero, registry, key) -> int:
    invocation, count = SUB_PICKS[key]
    if invocation not in hero.sheet.feature_choices.get(INVOCATIONS, []):
        return 0
    have = hero.sheet.feature_choices.get(key, [])
    left = [c for c in sub_candidates(hero, registry, key) if c not in have]
    return max(0, min(count - len(have), len(left)))


def sub_debts(hero, registry) -> list[tuple[str, int]]:
    return [(key, n) for key in SUB_PICKS if (n := sub_owed(hero, registry, key))]


def next_debt(hero, registry) -> tuple[str, int] | None:
    found = debts(hero, registry)
    return found[0] if found else None


def options(hero, registry, key) -> list[str]:
    if key in SUB_PICKS:
        have = hero.sheet.feature_choices.get(key, [])
        return [c for c in sub_candidates(hero, registry, key) if c not in have]
    if key in LISTS:
        return list_options(hero, registry, key)
    return list(registry.get("feature", key).options)


def title(registry, key) -> str:
    if key in SUB_TITLES:
        return SUB_TITLES[key][0].upper() + SUB_TITLES[key][1:]
    return registry.get("feature", key).name


def invite(registry, key, owed) -> str:
    if key in LISTS or key in SUB_PICKS:
        return f"{title(registry, key)}: выберите ещё {owed}."
    return f"{title(registry, key)}: выберите вариант."


def apply(hero, key, option) -> None:
    chosen = hero.sheet.feature_choices
    if key in LISTS or key in SUB_PICKS:
        chosen.setdefault(key, []).append(option)
    else:
        chosen[key] = [option]
