import copy

PACT_CLASSES = frozenset({"warlock"})


def migrate_hero(hero: dict, pact_classes) -> None:
    # колдун (класс договора первым, как sheet.class_id): ячейки spell_slot:N -> pact_slot:N
    classes = hero.get("sheet", {}).get("classes") or []
    if not classes or classes[0].get("class_id") not in pact_classes:
        return
    creature = hero.get("creature") or {}
    resources = creature.get("resources")
    if not resources:
        return
    creature["resources"] = {
        (name.replace("spell_slot:", "pact_slot:", 1) if name.startswith("spell_slot:") else name):
        pool
        for name, pool in resources.items()
    }


def migrate_v24_to_v25(data: dict, context=None) -> dict:
    # схема v25 (К-мульти, КМ2): ячейки договора колдуна -- свой пул pact_slot:N;
    # LevelChoices.class_id -- поле с default
    data = copy.deepcopy(data)
    pact_classes = context.pact_classes if context is not None else PACT_CLASSES
    for hero in data.get("heroes", []):
        migrate_hero(hero, pact_classes)
    return data
