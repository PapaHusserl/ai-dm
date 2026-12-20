from ai_dm.combat.actions import rogue, sorcerer
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, table_value
from ai_dm.rules.spellcasting import has_effect, spell_kind
from ai_dm.state.creature import ActiveEffect, Expiry

# Метамагия (К5 Ч5, решение 3): пункт меню на ход -- выбор варианта для следующего заклинания;
# очки тратятся при сотворении подходящего заклинания (неподходящее вариант не тратит).
# Флаг хода id FLAG: params option (вариант), variant (тип урона Преобразованного), applied --
# вариант применяется к сотворяемому сейчас заклинанию. Воплощённое чародейство (К9.11, решение 27):
# под Врождённым чародейством -- второй вариант на то же заклинание, флаг SECOND.
FLAG = "metamagic"
SECOND = "metamagic_second"
POINTS = "sorcery_points"
# Преобразованное заклинание: типы урона на выбор
TRANSMUTE = ("acid", "cold", "fire", "lightning", "poison", "thunder")
# Продлённое: не дольше 24 часов
DAY_S = 86400
# Дальнее: касание -- 30 фт
TOUCH_FAR_FT = 30


def known(engine, ref) -> list[str]:
    if not rogue.has(engine, ref, "metamagic"):
        return []
    return list(engine.heroes[ref].sheet.feature_choices.get("metamagic", []))


def cost(engine, option_id) -> int:
    return table_value(engine.registry, "metamagic_cost", option_id)


def flags(engine, ref) -> list:
    # флаги вариантов хода: первый, затем второй (Воплощённое чародейство)
    effects = engine.creature(ref).active_effects
    return [e for one in (FLAG, SECOND) for e in effects if e.id == one]


def flag(engine, ref):
    found = flags(engine, ref)
    return found[0] if found else None


def chosen(engine, ref, option_id) -> bool:
    # вариант выбран на ход (первым или вторым)
    return any(e.params["option"] == option_id for e in flags(engine, ref))


def uses(engine, ref, option_id) -> bool:
    # вариант применяется к сотворяемому сейчас заклинанию (первым или вторым); у монстров
    # флагов Метамагии нет
    return any(
        e.params["option"] == option_id and e.params.get("applied") for e in flags(engine, ref)
    )


def second_open(engine, ref) -> bool:
    # второй вариант: Воплощённое чародейство под Врождённым, первый выбран, второго нет
    return sorcerer.incarnate_on(engine, ref) and [e.id for e in flags(engine, ref)] == [FLAG]


def choices(engine, ref) -> list[tuple[str, str | None]]:
    # (вариант, тип урона) на выбор: известные, хватает очков, флага на ход ещё нет; второй --
    # без первого и по оставшимся очкам
    if flags(engine, ref) and not second_open(engine, ref):
        return []
    budget = points_left(engine, ref)
    turn = engine.part(ref).turn
    result = []
    for option_id in known(engine, ref):
        if cost(engine, option_id) > budget or chosen(engine, ref, option_id):
            continue
        if option_id == "quickened_spell" and (not turn.bonus or cast_leveled(engine, ref)):
            continue
        if option_id == "transmuted_spell":
            result += [(option_id, kind) for kind in TRANSMUTE]
            continue
        result.append((option_id, None))
    return result


def points_left(engine, ref) -> int:
    # очки на ещё один вариант: пул минус цена уже выбранных; пула нет -- -1
    found = engine.creature(ref).resources.get(POINTS)
    if found is None:
        return -1
    return found.current - sum(cost(engine, e.params["option"]) for e in flags(engine, ref))


# флаг и метка лога: первый вариант, второй (Воплощённое чародейство)
CHOSEN = {False: (FLAG, ""), True: (SECOND, " (вторая)")}


def choose(engine, ref, option) -> list[DomainEvent]:
    # выбор варианта на ход (бесплатно); очки -- при сотворении
    params = {"option": option.params["option"]}
    if option.params.get("variant"):
        params["variant"] = option.params["variant"]
    flag_id, word = CHOSEN[bool(option.params.get("second"))]
    rogue.turn_flag(engine, ref, flag_id, params)
    name = engine.registry.get("feature", params["option"]).name
    engine.log(f"{engine.name(ref)}: Метамагия{word} — {name}")
    return []


def cast_leveled(engine, ref) -> bool:
    return any(e.id == "cast_leveled" for e in engine.creature(ref).active_effects)


def fits(engine, ref, spell, option_id) -> bool:
    # подходит ли заклинание варианту
    checks = {
        "careful_spell": lambda: has_effect(spell, "save_effect") and has_effect(spell, "area"),
        "distant_spell": lambda: spell.range_kind != "self",
        "empowered_spell": lambda: has_effect(spell, "damage"),
        "extended_spell": lambda: (spell.duration_s or 0) >= 60,
        "heightened_spell": lambda: has_effect(spell, "save_effect"),
        "quickened_spell": lambda: spell.casting_time == "action",
        "seeking_spell": lambda: spell_kind(spell) in ("attack", "rays"),
        "subtle_spell": lambda: True,
        "transmuted_spell": lambda: any(
            e.damage_type in TRANSMUTE for e in spell.effects if e.type == "damage"
        ),
        "twinned_spell": lambda: twinned_fits(spell),
    }
    return checks[option_id]()


def twinned_fits(spell) -> bool:
    upcast = spell.upcast
    return upcast is not None and bool(upcast.per_slot_level.targets)


def shape(engine, ref, spell):
    # заклинание с учётом выбранных вариантов: дальность, срок, тип урона
    for found in flags(engine, ref):
        if fits(engine, ref, spell, found.params["option"]):
            spell = shape_one(spell, found)
    return spell


def shape_one(spell, found):
    option_id = found.params["option"]
    if option_id == "distant_spell":
        far = TOUCH_FAR_FT if spell.range_ft is None else spell.range_ft * 2
        return spell.model_copy(update={"range_ft": far})
    if option_id == "extended_spell":
        return spell.model_copy(update={"duration_s": min(DAY_S, spell.duration_s * 2)})
    if option_id == "transmuted_spell":
        effects = [
            e.model_copy(update={"damage_type": found.params["variant"]})
            if e.type == "damage" and e.damage_type in TRANSMUTE else e
            for e in spell.effects
        ]
        return spell.model_copy(update={"effects": effects})
    return spell


def quick(engine, ref, spell) -> bool:
    return chosen(engine, ref, "quickened_spell") and fits(engine, ref, spell, "quickened_spell")


def mark(entries, key, value) -> list:
    # пометка пунктов меню заклинания вариантом (quickened, power); пустое value -- без пометки
    for entry in entries if value else []:
        entry.params[key] = value
    return entries


def twin_circle(engine, ref, spell, circle) -> int:
    # Сдвоенное: заклинание действует как на круг выше (ещё одна цель)
    if chosen(engine, ref, "twinned_spell") and twinned_fits(spell):
        return circle + 1
    return circle


def begin(engine, ref, spell, target) -> None:
    # сотворение: подходящие варианты применяются, очки тратятся
    if spell.level > 0:
        rogue.turn_flag(engine, ref, "cast_leveled")
    for found in flags(engine, ref):
        if fits(engine, ref, spell, found.params["option"]):
            apply(engine, ref, (spell, target), found)


def apply(engine, ref, cast, found) -> None:
    # cast = (заклинание, цель)
    spell, target = cast
    option_id = found.params["option"]
    engine.creature(ref).resources[POINTS].current -= cost(engine, option_id)
    found.params["applied"] = True
    name = engine.registry.get("feature", option_id).name
    engine.log(f"  Метамагия: {name} (−{cost(engine, option_id)} очк.)")
    if option_id == "heightened_spell":
        heighten(engine, ref, target)
    if option_id == "extended_spell" and spell.concentration:
        # Продлённое: преимущество на спасброски Телосложения, пока держится концентрация
        engine.creature(ref).active_effects.append(
            ActiveEffect(
                id=option_id, source=ref, kind="modifier",
                params={"target": "saving_throw", "ability": "con", "mode": "advantage"},
                expires=Expiry(kind="concentration", owner=ref),
            )
        )


def finish(engine, ref) -> None:
    # после сотворения применённые варианты снимаются
    effects = engine.creature(ref).active_effects
    for found in flags(engine, ref):
        if found.params.get("applied"):
            effects.remove(found)


def heighten(engine, ref, target) -> None:
    # Повышенное: помеха на первый спасбросок от заклинания -- цели или первому врагу в зоне
    refs = {p.ref: p for p in engine.state.participants}
    side = engine.part(ref).side
    chosen = [one for one in target.split(",") if one in refs]
    if not chosen:
        chosen = [
            p.ref for p in engine.state.participants
            if p.zone_id == target and p.side != side and engine.is_capable(p.ref)
        ][:1]
    for one in chosen[:1]:
        engine.creature(one).active_effects.append(
            ActiveEffect(
                id="heightened_spell", source=ref, kind="modifier",
                params={"target": "saving_throw", "mode": "disadvantage", "consume": True},
                expires=Expiry(kind="end_of_turn", value=0, owner=ref),
            )
        )


def spared(engine, ref, covered_refs) -> list[str]:
    # Осторожное: союзники в области (до модификатора Харизмы, минимум 1) не задеты
    if not uses(engine, ref, "careful_spell"):
        return []
    side = engine.part(ref).side
    limit = max(1, ability_mod(engine.heroes[ref], "cha"))
    return [one for one in covered_refs if engine.part(one).side == side][:limit]


def subtle(engine, ref) -> bool:
    return chosen(engine, ref, "subtle_spell")
