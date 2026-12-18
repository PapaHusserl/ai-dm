# Подвыборы воззваний колдуна (К6 П4, решение 8): заговор Мучительного взрыва / Таинственного
# копья / Отталкивающего взрыва, черта Уроков Первых, заговоры и ритуалы Книги теней. Хранятся в
# feature_choices листа под своим ключом. Замена воззвания -- invocation_swap, выборы создания --
# invocation_create. Здесь же -- замена Магического открытия барда (К9.8): тот же поздний шаг меню.
from ai_dm.rules import discoveries
from ai_dm.rules import invocation_swap as swap
from ai_dm.rules.invocation_create import PATRON, tome_candidates
from ai_dm.rules.picks import damage_cantrips
from ai_dm.rules.spellcasting import spell_kind

INVOCATIONS = "eldritch_invocations"
# ключ подвыбора -> (воззвание, сколько выбрать)
SUB_PICKS = {
    "agonizing_blast_cantrip": ("agonizing_blast", 1),
    "eldritch_spear_cantrip": ("eldritch_spear", 1),
    "repelling_blast_cantrip": ("repelling_blast", 1),
    "first_ones_feat": ("lessons_of_the_first_ones", 1),
    "tome_cantrips": ("pact_of_the_tome", 3),
    "tome_rituals": ("pact_of_the_tome", 2),
}
# заголовки шагов меню повышения («выберите …»)
SUB_TITLES = {
    "agonizing_blast_cantrip": "заговор для Мучительного взрыва",
    "eldritch_spear_cantrip": "заговор для Таинственного копья",
    "repelling_blast_cantrip": "заговор для Отталкивающего взрыва",
    "first_ones_feat": "черту происхождения (Уроки Первых)",
    "tome_cantrips": "заговор Книги теней",
    "tome_rituals": "ритуал Книги теней",
}
DROP, NEW, KEEP = swap.DROP, swap.NEW, swap.KEEP
TITLES = {**SUB_TITLES, **swap.TITLES, **discoveries.TITLES}
# ключи, которые меню копит списком (несколько выборов подряд)
MULTI_KEYS = tuple(SUB_PICKS)
ALL_KEYS = (*SUB_PICKS, DROP, NEW, *discoveries.KEYS)
__all__ = ["PATRON", "tome_candidates"]


def known(hero, choices) -> list[str]:
    # воззвания героя с выборами этого уровня: прежние + новые + замена, без снятого
    return swap.owned(hero, choices) + choices.feature_choices.get(NEW, [])


def attack_cantrip(spell) -> bool:
    # заговор с броском атаки (Отталкивающий взрыв): лучи или атака заклинанием
    return spell_kind(spell) in ("rays", "attack")


def origin_feats(registry, owned=()) -> list[str]:
    # черты происхождения без своих выборов навыков (Одарённый -- нет, его выбор вложенный)
    from ai_dm.rules.builder import feat_choice_count

    return sorted(
        f.id for f in registry.all("feat")
        if f.category == "origin" and not feat_choice_count(f)
        and (f.id not in owned or f.repeatable)
    )


def sub_candidates(hero, registry, key) -> list[str]:
    if key in ("tome_cantrips", "tome_rituals"):
        taken = set(hero.sheet.known_of())
        return [s for s in tome_candidates(registry, key) if s not in taken]
    if key == "first_ones_feat":
        return origin_feats(registry, hero.sheet.feats)
    cantrips = damage_cantrips(hero, registry)
    if key == "repelling_blast_cantrip":
        return [c for c in cantrips if attack_cantrip(registry.get("spell", c))]
    return cantrips


def sub_due(hero, registry, choices) -> list[tuple[str, int]]:
    # подвыборы воззваний героя, ещё не сделанные: (ключ, сколько)
    have = known(hero, choices)
    result = []
    for key, (invocation, count) in SUB_PICKS.items():
        if invocation not in have or hero.sheet.feature_choices.get(key):
            continue
        count = min(count, len(sub_candidates(hero, registry, key)))
        if count > 0:
            result.append((key, count))
    return result


def sub_next(hero, registry, choices) -> str | None:
    for key, count in sub_due(hero, registry, choices):
        if len(choices.feature_choices.get(key, [])) < count:
            return key
    return None


def next_key(hero, registry, choices) -> str | None:
    # подвыборы новых воззваний, затем необязательная замена (в самом конце меню)
    return (
        sub_next(hero, registry, choices) or swap.swap_next(hero, registry, choices)
        or discoveries.swap_next(hero, registry, choices)
    )


def options(hero, registry, key, choices) -> list[str]:
    if key in discoveries.KEYS:
        return discoveries.options(hero, registry, key, choices)
    if key in (DROP, NEW):
        return swap.options(hero, registry, key, choices)
    picked = choices.feature_choices.get(key, [])
    return [c for c in sub_candidates(hero, registry, key) if c not in picked]


def missing(hero, registry, choices) -> list[str]:
    result = [
        f"не выбрано: {SUB_TITLES[key]}" for key, count in sub_due(hero, registry, choices)
        if len(choices.feature_choices.get(key, [])) < count
    ]
    return result + swap.missing(choices) + discoveries.missing(choices)


def sub_bad(hero, registry, key, chosen, due) -> bool:
    allowed = sub_candidates(hero, registry, key)
    too_many = len(chosen) > due.get(key, 0) or len(set(chosen)) != len(chosen)
    return too_many or any(c not in allowed for c in chosen)


def errors(hero, registry, choices) -> list[tuple[str, str]]:
    due = dict(sub_due(hero, registry, choices))
    result = [
        ("option_invalid", f"{SUB_TITLES[key]}: недопустимый выбор") for key in SUB_PICKS
        if choices.feature_choices.get(key)
        and sub_bad(hero, registry, key, choices.feature_choices[key], due)
    ]
    result += swap.errors(hero, registry, choices)
    return result + discoveries.errors(hero, registry, choices)


def apply(hero, choices) -> None:
    # после apply_list_picks: замена воззвания, затем подвыборы -- в лист
    swap.apply(hero, choices, SUB_PICKS)
    discoveries.apply(hero, choices)
    sheet = hero.sheet
    for key in SUB_PICKS:
        picks = choices.feature_choices.get(key)
        if picks:
            sheet.feature_choices[key] = list(picks)
    sheet.feats += choices.feature_choices.get("first_ones_feat", [])
