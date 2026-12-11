# Замена воззвания колдуна при повышении (К6 П4, решение 7): необязательный последний шаг меню,
# по умолчанию «нет»; нельзя снять воззвание, на котором держится другое. Снятое и новое -- в
# feature_choices выборов уровня (invocation_drop / invocation_new), в лист не пишутся.
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.picks import list_candidates

INVOCATIONS = "eldritch_invocations"
DROP = "invocation_drop"
NEW = "invocation_new"
KEEP = "none"
TITLES = {
    DROP: "воззвание на замену или «Нет»",
    NEW: "новое воззвание вместо снятого",
}


def dropped(choices) -> list[str]:
    return [d for d in choices.feature_choices.get(DROP, []) if d != KEEP]


def owned(hero, choices) -> list[str]:
    # прежние и новые воззвания уровня без снятого (сама замена не входит)
    result = list(hero.sheet.feature_choices.get(INVOCATIONS, []))
    result += choices.feature_choices.get(INVOCATIONS, [])
    return [i for i in result if i not in dropped(choices)]


def swap_due(hero, registry) -> bool:
    # замена -- на каждом уровне колдуна, если воззвания уже есть
    return INVOCATIONS in hero_feature_ids(hero, registry) and bool(
        hero.sheet.feature_choices.get(INVOCATIONS)
    )


def droppable(hero, registry, choices) -> list[str]:
    # прежние воззвания, на которых не держится другое (Жаждущий клинок -- на Договоре клинка)
    known = list(hero.sheet.feature_choices.get(INVOCATIONS, []))
    every = known + choices.feature_choices.get(INVOCATIONS, [])
    return [
        i for i in known
        if not any(i in registry.get("feature", o).requires for o in every if o != i)
    ]


def new_options(hero, registry, choices) -> list[str]:
    have = owned(hero, choices)
    return [
        c for c in list_candidates(hero, registry, INVOCATIONS, set(have))
        if c not in have and c not in dropped(choices)
    ]


def swap_next(hero, registry, choices) -> str | None:
    if not swap_due(hero, registry):
        return None
    picks = choices.feature_choices
    if DROP not in picks:
        return DROP
    if dropped(choices) and NEW not in picks and new_options(hero, registry, choices):
        return NEW
    return None


def options(hero, registry, key, choices) -> list[str]:
    if key == DROP:
        return [KEEP, *droppable(hero, registry, choices)]
    return new_options(hero, registry, choices)


def missing(choices) -> list[str]:
    if dropped(choices) and NEW not in choices.feature_choices:
        return ["не выбрано: новое воззвание вместо снятого"]
    return []


def errors(hero, registry, choices) -> list[tuple[str, str]]:
    result = []
    drop = choices.feature_choices.get(DROP)
    gone = dropped(choices)
    if gone and (len(drop) != 1 or gone[0] not in droppable(hero, registry, choices)):
        result.append(("option_invalid", "замена воззвания: это воззвание снять нельзя"))
    new = choices.feature_choices.get(NEW)
    bad_new = not gone or len(new or []) != 1
    if new is not None and (bad_new or new[0] not in new_options(hero, registry, choices)):
        result.append(("option_invalid", "замена воззвания: недопустимое новое воззвание"))
    return result


def apply(hero, choices, sub_picks) -> None:
    # снятое -- из листа со своими подвыборами (черта Уроков Первых -- из черт), новое -- в лист
    sheet = hero.sheet
    for drop in dropped(choices):
        sheet.feature_choices[INVOCATIONS].remove(drop)
        keys = [k for k, (invocation, _) in sub_picks.items() if invocation == drop]
        for key in keys:
            forget(sheet, key)
        sheet.feature_choices[INVOCATIONS] += choices.feature_choices.get(NEW, [])


def forget(sheet, key) -> None:
    removed = sheet.feature_choices.pop(key, [])
    if key == "first_ones_feat":
        for feat in removed:
            sheet.feats.remove(feat)
