from ai_dm.combat.actions import rogue
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import ability_mod, table_value
from ai_dm.rules.spellcasting import has_effect, spell_kind
from ai_dm.state.creature import ActiveEffect, Expiry

# Метамагия (К5 Ч5, решение 3): пункт меню на ход -- выбор варианта для следующего заклинания;
# очки тратятся при сотворении подходящего заклинания (неподходящее вариант не тратит).
# Флаг хода id FLAG: params option (вариант), variant (тип урона Преобразованного), applied --
# вариант применяется к сотворяемому сейчас заклинанию.
FLAG = "metamagic"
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


def flag(engine, ref):
    found = [e for e in engine.creature(ref).active_effects if e.id == FLAG]
    return found[0] if found else None


def pending(engine, ref) -> str | None:
    found = flag(engine, ref)
    return None if found is None else found.params["option"]


def active(engine, ref) -> str | None:
    # вариант, применяемый к заклинанию, которое творится прямо сейчас
    found = flag(engine, ref) if engine.is_hero(ref) else None
    if found is None or not found.params.get("applied"):
        return None
    return found.params["option"]


def choices(engine, ref) -> list[tuple[str, str | None]]:
    # (вариант, тип урона) на выбор: известные, хватает очков, флага на ход ещё нет
    if flag(engine, ref) is not None:
        return []
    left = engine.creature(ref).resources.get(POINTS)
    turn = engine.part(ref).turn
    result = []
    for option_id in known(engine, ref):
        if left is None or cost(engine, option_id) > left.current:
            continue
        if option_id == "quickened_spell" and (not turn.bonus or cast_leveled(engine, ref)):
            continue
        if option_id == "transmuted_spell":
            result += [(option_id, kind) for kind in TRANSMUTE]
            continue
        result.append((option_id, None))
    return result


def choose(engine, ref, option) -> list[DomainEvent]:
    # выбор варианта на ход (бесплатно); очки -- при сотворении
    params = {"option": option.params["option"]}
    if option.params.get("variant"):
        params["variant"] = option.params["variant"]
    rogue.turn_flag(engine, ref, FLAG, params)
    name = engine.registry.get("feature", params["option"]).name
    engine.log(f"{engine.name(ref)}: Метамагия — {name}")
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
    # заклинание с учётом выбранного варианта: дальность, срок, тип урона
    found = flag(engine, ref) if engine.is_hero(ref) else None
    if found is None or not fits(engine, ref, spell, found.params["option"]):
        return spell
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
    return pending(engine, ref) == "quickened_spell" and fits(engine, ref, spell, "quickened_spell")


def mark(entries, key, value) -> list:
    # пометка пунктов меню заклинания вариантом (quickened, power); пустое value -- без пометки
    for entry in entries if value else []:
        entry.params[key] = value
    return entries


def twin_circle(engine, ref, spell, circle) -> int:
    # Сдвоенное: заклинание действует как на круг выше (ещё одна цель)
    if pending(engine, ref) == "twinned_spell" and twinned_fits(spell):
        return circle + 1
    return circle


def begin(engine, ref, spell, target) -> None:
    # сотворение: подходящий вариант применяется, очки тратятся
    found = flag(engine, ref)
    if spell.level > 0:
        rogue.turn_flag(engine, ref, "cast_leveled")
    if found is None or not fits(engine, ref, spell, found.params["option"]):
        return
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
    # после сотворения применённый вариант снимается
    found = flag(engine, ref)
    if found is not None and found.params.get("applied"):
        engine.creature(ref).active_effects.remove(found)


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
    if active(engine, ref) != "careful_spell":
        return []
    side = engine.part(ref).side
    limit = max(1, ability_mod(engine.heroes[ref], "cha"))
    return [one for one in covered_refs if engine.part(one).side == side][:limit]


def subtle(engine, ref) -> bool:
    return pending(engine, ref) == "subtle_spell"
