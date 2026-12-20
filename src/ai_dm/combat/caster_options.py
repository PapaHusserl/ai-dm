from ai_dm.combat.actions import bard, druid, metamagic, sorcerer
from ai_dm.rules.derived import table_value

# Пункты меню барда и чародея (К5, П3): Вдохновение барда, Источник вдохновения, Врождённое
# чародейство, Источник магии, Метамагия. ActionOption -- из available (локальный импорт: цикл).

# типы урона Преобразованного заклинания по-русски
DAMAGE_WORDS = {
    "acid": "кислота", "cold": "холод", "fire": "огонь", "lightning": "молния", "poison": "яд",
    "thunder": "гром",
}


def option(**fields):
    from ai_dm.combat.available import ActionOption

    return ActionOption(**fields)


def bonus_options(engine, ref) -> list:
    # бонусным действием: Вдохновение союзнику, Врождённое чародейство, очки -> ячейка
    if not engine.is_hero(ref):
        return []
    result = [
        option(
            id=f"bardic_inspiration:{target}", kind="bardic_inspiration",
            label=f"Вдохновение барда → {engine.name(target)} "
                  f"(осталось {bard.charges(engine, ref)})",
            params={"target": target}, cost="bonus",
        )
        for target in bard.inspire_targets(engine, ref)
    ]
    if sorcerer.can_innate(engine, ref):
        result.append(
            option(id="innate_sorcery", kind="innate_sorcery", label="Врождённое чародейство",
                   cost="bonus")
        )
    if sorcerer.can_incarnate(engine, ref):
        # Воплощённое чародейство (К9.11): пул пуст -- за 2 очка (решение 27)
        result.append(
            option(id="innate_sorcery:paid", kind="innate_sorcery",
                   label=f"Врождённое чародейство ({sorcerer.INCARNATE_COST} очка)",
                   params={"paid": True}, cost="bonus")
        )
    result += wild_shape_options(engine, ref)
    for circle in sorcerer.to_slot_circles(engine, ref):
        price = table_value(engine.registry, "sorcery_slots", circle)
        result.append(
            option(
                id=f"font_of_magic:slot:{circle}", kind="font_of_magic",
                label=f"Источник магии: {price} очк. → ячейка {circle} круга",
                params={"mode": "to_slot", "circle": circle}, cost="bonus",
            )
        )
    return result


def free_options(engine, ref) -> list:
    # без действия: ячейка -> очки, ячейка -> заряд вдохновения, выбор метамагии
    if not engine.is_hero(ref):
        return []
    result = [
        option(
            id=f"font_of_magic:points:{circle}", kind="font_of_magic",
            label=f"Источник магии: ячейка {circle} круга → {circle} очк.",
            params={"mode": "to_points", "circle": circle}, cost="free",
        )
        for circle in sorcerer.to_points_circles(engine, ref)
    ]
    result += [
        option(
            id=f"font_of_inspiration:{circle}", kind="font_of_inspiration",
            label=f"Источник вдохновения: ячейка {circle} круга → заряд",
            params={"circle": circle}, cost="free",
        )
        for circle in bard.slot_circles(engine, ref)[:1]
    ]
    return result + resurgence_options(engine, ref) + metamagic_options(engine, ref)


def wild_shape_options(engine, ref) -> list:
    # бонусным действием: облик из известных форм или конец облика
    if druid.in_form(engine, ref):
        return [option(id="wild_shape_end", kind="wild_shape_end", label="Вернуть свой облик",
                       cost="bonus")]
    left = druid.charges(engine, ref)
    return [
        option(
            id=f"wild_shape:{form}", kind="wild_shape",
            label=f"Дикий облик: {engine.registry.get('monster', form).name} (осталось {left})",
            params={"form": form}, cost="bonus",
        )
        for form in druid.forms(engine, ref)
    ]


def resurgence_options(engine, ref) -> list:
    # Дикое возрождение: ячейка -> заряд облика (нижняя ячейка), заряд -> ячейка 1 круга
    result = [
        option(
            id=f"wild_resurgence:charge:{circle}", kind="wild_resurgence",
            label=f"Дикое возрождение: ячейка {circle} круга → заряд облика",
            params={"mode": "to_charge", "circle": circle}, cost="free",
        )
        for circle in druid.slot_circles(engine, ref)[:1]
    ]
    if druid.can_make_slot(engine, ref):
        result.append(
            option(
                id="wild_resurgence:slot", kind="wild_resurgence",
                label="Дикое возрождение: заряд облика → ячейка 1 круга",
                params={"mode": "to_slot"}, cost="free",
            )
        )
    return result


def action_options(engine, ref) -> list:
    # действием: Помощь земли в зону с врагом
    if not engine.is_hero(ref):
        return []
    return [
        option(
            id=f"lands_aid:{zone_id}", kind="lands_aid",
            label=f"Помощь земли → {zone_name(engine, zone_id)} "
                  f"(заряд облика, осталось {druid.charges(engine, ref)})",
            params={"zone": zone_id},
        )
        for zone_id in druid.lands_aid_zones(engine, ref)
    ]


def zone_name(engine, zone_id) -> str:
    return next(z.name for z in engine.state.zones if z.id == zone_id)


def metamagic_options(engine, ref) -> list:
    turn = engine.part(ref).turn
    if not (turn.action or turn.bonus):
        return []
    result = []
    # второй вариант под Воплощённым чародейством (К9.11, решение 27)
    second = metamagic.flag(engine, ref) is not None
    head, key = ("Метамагия (вторая): ", ":second") if second else ("", "")
    for option_id, variant in metamagic.choices(engine, ref):
        name = engine.registry.get("feature", option_id).name
        price = metamagic.cost(engine, option_id)
        params = {"option": option_id, "second": True} if second else {"option": option_id}
        suffix = key
        if variant is not None:
            params["variant"] = variant
            name = f"{name} ({DAMAGE_WORDS[variant]})"
            suffix += f":{variant}"
        result.append(
            option(
                id=f"metamagic:{option_id}{suffix}", kind="metamagic",
                label=f"{head}{name} ({price} очк.)", params=params, cost="free",
            )
        )
    return result
