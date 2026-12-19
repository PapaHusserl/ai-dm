from ai_dm.content.models.spells import UpcastStep
from ai_dm.content.summon_scale import is_scaled
from ai_dm.core.dice import format_expr, parse_dice, roll_dice
from ai_dm.core.duration import Duration
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import (
    ability_mod,
    ability_part,
    always_prepared,
    at_will_cast,
    class_circle,
    effect_amount,
    free_cast_pool,
    hero_feature_ids,
    prepared_limit,
    spellcasting_ability,
)
from ai_dm.rules.healing import heal
from ai_dm.rules.names import ABILITY_SHORT
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.rules.slots import has_slot, spend_slot
from ai_dm.state.creature import ActiveEffect, Concentration, Expiry


def effect_of(spell, effect_type):
    for effect in spell.effects:
        if effect.type == effect_type:
            return effect
    return None


def modifier_params(effect) -> dict:
    # параметры ActiveEffect(kind="modifier") по эффекту заклинания; пустые не пишутся
    params = {"target": effect.target}
    if effect.dice:
        params["dice"] = effect.dice
    if effect.mode:
        params["mode"] = effect.mode
    if effect.value is not None:
        params["amount"] = effect.value
    if effect.ability:
        params["ability"] = effect.ability
    if effect.skill:
        params["skill"] = effect.skill
    if effect.side:
        params["side"] = effect.side
    if effect.consume:
        params["consume"] = True
    return params


def has_effect(spell, *types) -> bool:
    return any(effect.type in types for effect in spell.effects)


# Огненный щит: тип ответного урона -> сопротивление щита (тёплый щит жжёт огнём и хранит от холода)
SHIELD_RESIST = {"fire": "cold", "cold": "fire"}


def shield_resist(spell) -> str | None:
    # сопротивление без типа в данных берётся от выбранного ответного урона
    retaliate = effect_of(spell, "retaliate")
    return None if retaliate is None else SHIELD_RESIST.get(retaliate.damage_type)


# тип эффекта защиты -> (вид ActiveEffect, параметры); невидимость -- состояние, её здесь нет
DEFENSE_BUILDERS = {
    "ac_bonus": lambda e, s: (
        "ac_floor" if e.mode == "floor" else "ac",
        {"label": s.name, "amount": e.value, "magic": True},
    ),
    "resist": lambda e, s: ("resist", {"damage_type": e.damage_type or shield_resist(s)}),
    "retaliate": lambda e, s: ("retaliate", {"dice": e.dice, "damage_type": e.damage_type}),
    "free_movement": lambda e, s: ("free_movement", {"conditions": ",".join(e.conditions)}),
    # Защита от смерти (К9.5): первый раз 0 HP -- 1 HP, метка снята (rules/damage.py)
    "death_ward": lambda e, s: ("death_ward", {}),
    "blur": lambda e, s: (
        "modifier", {"target": "attack_roll", "side": "target", "mode": "disadvantage"}
    ),
}


def defense_effect(effect, spell) -> tuple[str, dict] | None:
    build = DEFENSE_BUILDERS.get(effect.type)
    return None if build is None else build(effect, spell)


# первый подходящий эффект даёт вид (после rider, mark и area)
KIND_BY_EFFECT = (
    ("conjure", "conjure"), ("revive", "revive"), ("banish", "banish"),
    ("polymorph", "polymorph"), ("death_ward", "defense"), ("sentry", "sentry"),
    ("contagion", "contagion"),
    ("compel", "compel"), ("confuse", "confuse"), ("dominate", "dominate"),
    ("telekinesis", "telekinesis"), ("sphere", "sphere"), ("barrier", "barrier"),
    ("elemental_strike", "elemental_strike"),
    ("breath", "breath"), ("true_strike", "true_strike"), ("dispel", "dispel"), ("calm", "calm"),
    ("zone", "zone"), ("sanctuary", "sanctuary"), ("bond", "bond"),
    ("see_invisible", "see_invisible"), ("tempo", "tempo"), ("mirror_image", "mirror_image"),
    ("blink", "blink"), ("feather_fall", "feather_fall"), ("flight", "flight"), ("size", "size"),
    ("heal", "heal"), ("remove_condition", "cure"), ("free_movement", "defense"),
    ("life_aura", "life_aura"),
    ("temp_hp", "temp_hp"), ("ac_bonus", "defense"), ("resist", "defense"),
    ("invisible", "defense"), ("blur", "defense"), ("summon", "summon"), ("aura", "aura"),
    ("ward", "ward"), ("teleport", "teleport"), ("hazard", "hazard"),
    ("create_item", "create_item"), ("stabilize", "stabilize"), ("fog", "fog"),
    ("action", "retreat"), ("max_hp", "max_hp"),
)


def beam_count(spell, effect, hero_level) -> int:
    # число лучей: count эффекта, у заговора с cantrip_beams -- по уровню героя (Мистический заряд)
    count = effect.count
    for level, beams in sorted((spell.cantrip_beams or {}).items()):
        if level <= hero_level:
            count = beams
    return count


def save_first(spell) -> bool:
    # спасбросок до первого урона: урон нескольких типов в области (Град, Удар пламени), а не
    # атака с взрывом (Ледяной кинжал)
    types = [e.type for e in spell.effects]
    return "save_effect" in types and types.index("save_effect") < types.index("damage")


def spell_kind(spell) -> str | None:
    # вид заклинания по его данным; неизвестный вид в бою не используется
    # кара после попадания и скакун -- не из меню заклинаний (К6 П3)
    if has_effect(spell, "smite", "steed"):
        return None
    if has_effect(spell, "rider"):
        return "rider"
    if has_effect(spell, "extra_damage"):
        return "mark"
    damages = [e for e in spell.effects if e.type == "damage"]
    damage = effect_of(spell, "damage")
    if has_effect(spell, "area") and (damages or has_effect(spell, "push")) \
            and (len(damages) <= 1 or save_first(spell)):
        return "area"
    for effect_type, kind in KIND_BY_EFFECT:
        if has_effect(spell, effect_type):
            return kind
    save = has_effect(spell, "save_effect")
    if save and damage is None and has_effect(spell, "apply_condition", "modifier", "burn"):
        return "condition"
    if save and damage is not None and not has_effect(spell, "apply_condition", "area"):
        return "save"
    if has_effect(spell, "modifier"):
        return "buff"
    if damage is not None and damage.count and damage.mode == "attack_roll":
        return "rays"
    if damage is not None and damage.count:
        return "darts"
    if damage is not None:
        return "attack"
    if has_effect(spell, "utility"):
        return "utility"
    return None


def reach_ft(spell) -> int:
    # дальность в футах; касание и «на себя» -- в пределах своей зоны
    if spell.range_ft is None:
        return 10
    return spell.range_ft


def effect_line(spell) -> str:
    # строка эффекта для лога: effect_text, иначе первая фраза описания
    if spell.effect_text:
        return spell.effect_text
    return spell.description.split(". ")[0]


def free_cast_left(hero, registry, spell) -> bool:
    # есть бесплатное использование (Избранный враг для Метки охотника, Доспехи теней)
    if at_will_cast(hero, registry, spell.id):
        return True
    pool_id = free_cast_pool(hero, registry, spell.id)
    pool = hero.creature.resources.get(pool_id)
    return pool is not None and pool.current > 0


def timed_circles(spell) -> list[int] | None:
    # круги-ключи таблицы сроков, если усиление -- только она (Метка охотника), иначе None
    upcast = spell.upcast
    if upcast is None or upcast.per_slot_level != UpcastStep():
        return None
    if upcast.duration_by_circle is None:
        return None
    return list(upcast.duration_by_circle)


def circle_allowed(spell, circle, free) -> bool:
    # круг заклинания, либо выше у заклинаний с усилением (не для бесплатного применения);
    # у усиления «только срок» -- лишь круги таблицы
    if circle == spell.level:
        return True
    if spell.upcast is None or free or circle < spell.level:
        return False
    keys = timed_circles(spell)
    return keys is None or circle in keys


def upcast_steps(spell, circle) -> int:
    # на сколько кругов выше базового (0 без усиления)
    if spell.upcast is None or circle is None or circle <= spell.level:
        return 0
    return circle - spell.level


def upcast_dice(base, step, steps) -> str:
    # «2d8» + 2 x «2d8» = «6d8»; модификатор базы сохраняется
    one = parse_dice(base)
    extra = parse_dice(step)
    if one.sides != extra.sides:
        raise ValueError(f"разные грани костей: {base!r} и {step!r}")
    one.count += extra.count * steps
    return format_expr(one)


def usable_circles(hero, spell) -> list[int]:
    # круги, которыми герой может сотворить заклинание сейчас: [0] для заговора,
    # иначе круги с ячейкой
    if spell.level == 0:
        return [0]
    result = []
    # круги ячеек -- до 9
    for circle in range(spell.level, 10):
        if has_slot(hero.creature.resources, circle):
            result.append(circle)
    if spell.upcast is None:
        return [c for c in result if c == spell.level]
    keys = timed_circles(spell)
    if keys is not None:
        return [c for c in result if c == spell.level or c in keys]
    return result


def ritual_problem(hero, spell, circle, registry, cast_checks):
    # ритуал без ячейки: с пометкой «ритуал», подготовленное либо (Адепт ритуалов) из книги
    if not spell.ritual:
        return ("not_ritual", f"{spell.name} нельзя сотворить как ритуал")
    prepared = hero.sheet.all_prepared() + always_prepared(hero, registry)
    adept = "ritual_adept" in hero_feature_ids(hero, registry)
    if spell.id not in prepared and not (adept and spell.id in hero.sheet.known_of("wizard")):
        return ("not_prepared", f"заклинание {spell.name} не подготовлено и не в книге")
    if circle != spell.level:
        return ("bad_circle", f"ритуал {spell.name} — только базовым кругом {spell.level}")
    for check in cast_checks.check(hero, spell.id, registry):
        if check.kind == "forbidden":
            return ("forbidden", f"{spell.name} недоступно: {check.reason}")
    return None


def cast_problem(hero, spell, circle, free, registry, cast_checks, ritual=False):
    # почему герой не может сотворить заклинание: (код, сообщение) или None
    if ritual:
        return ritual_problem(hero, spell, circle, registry, cast_checks)
    if spell.level == 0:
        # заговоры умений (Воинственность друида) -- всегда подготовлены
        if spell.id not in hero.sheet.all_known() + always_prepared(hero, registry):
            return ("not_known", f"заговор {spell.name} герой не знает")
    else:
        prepared = hero.sheet.all_prepared() + always_prepared(hero, registry)
        if spell.id not in prepared:
            return ("not_prepared", f"заклинание {spell.name} не подготовлено")
    if not circle_allowed(spell, circle, free):
        return (
            "bad_circle",
            f"{spell.name}: круг {spell.level}, запрошен {circle}; повышение — только у "
            "заклинаний с усилением и не для бесплатного применения (0 для заговоров)",
        )
    for check in cast_checks.check(hero, spell.id, registry):
        if check.kind == "forbidden":
            return ("forbidden", f"{spell.name} недоступно: {check.reason}")
    if spell.level == 0:
        return None
    if free:
        if not free_cast_left(hero, registry, spell):
            return ("no_free_cast", f"нет бесплатных применений для {spell.name}")
        return None
    if not has_slot(hero.creature.resources, circle):
        return ("no_slot", f"нет ячейки {circle} круга для {spell.name}")
    return None


def spend_cast(hero, registry, spell, free, circle) -> None:
    # бесплатное использование тратится первым, ячейка остаётся
    if spell.level == 0:
        return
    if free:
        pool_id = free_cast_pool(hero, registry, spell.id)
        if pool_id is not None:
            hero.creature.resources[pool_id].current -= 1
    else:
        spend_slot(hero.creature.resources, circle)


def roll_cast_checks(hero, spell, cast_checks, registry, rng, modifiers, now_s):
    # проверки перед сотворением (жрец и бог, ТЗ 4.2): (провалена ли, строки лога)
    lines = []
    for check in cast_checks.check(hero, spell.id, registry):
        if check.kind != "ability_check":
            continue
        request = RollRequest(
            kind="check", actor=hero, actor_id=hero.id, ability=check.ability,
            bonus=ability_mod(hero, check.ability), dc=check.dc, now_s=now_s,
            bonus_parts=[ability_part(hero, check.ability)],
        )
        result = roll(request, rng, registry, modifiers=modifiers)
        lines.append(f"  проверка {check.reason}: {result.log.text}")
        if result.outcome == "fail":
            return True, lines
    return False, lines


class MaxRng:
    # «кубики» на максимум: лечение цели под Маяком надежды (roll_heal с этим rng)
    def d(self, sides):
        return sides


def roll_heal(spell, hero, registry, rng, circle=None) -> tuple[int, str]:
    # лечение заклинания: (сколько восстановить, «2d8 (6+5) + 2 Мдр = 13»)
    effect = effect_of(spell, "heal")
    dice = effect.dice
    steps = upcast_steps(spell, circle)
    if steps > 0:
        dice = upcast_dice(dice, spell.upcast.per_slot_level.dice, steps)
    rolled = roll_dice(dice, rng)
    bonus = effect_amount(effect, hero, registry)
    total = rolled.total + bonus
    text = f"{rolled.expr} ({'+'.join(str(n) for n in rolled.rolls)})"
    if effect.add == "spellcasting_modifier":
        label = ABILITY_SHORT[spellcasting_ability(hero, registry, spell.id)]
        text += f" {'+' if bonus >= 0 else '-'} {abs(bonus)} {label}"
    elif bonus:
        text += f" {'+' if bonus > 0 else '-'} {abs(bonus)}"
    if spell.level >= 1 and "disciple_of_life" in hero_feature_ids(hero, registry):
        disciple = 2 + (circle or spell.level)
        total += disciple
        text += f" + {disciple} Ученик жизни"
    return total, f"{text} = {total}"


def blessed_healer(hero, registry, spell, circle, others) -> str | None:
    # Благословенный целитель (Жизнь 6, К9.9): лечение заклинанием 1+ круга кого-то, кроме
    # себя (others), -- жрец сам восстанавливает 2 + круг ячейки; строка лога или None
    if spell.level < 1 or not others or hero.status == "dead":
        return None
    if "blessed_healer" not in hero_feature_ids(hero, registry):
        return None
    amount = heal(hero, 2 + (circle or spell.level))
    creature = hero.creature
    return (
        f"  {hero.name}: Благословенный целитель +{amount} HP "
        f"({creature.hp_current}/{creature.hp_max})"
    )


def drop_concentration(hero, world) -> None:
    # прежняя концентрация героя кончилась: снимаем её эффекты у героя и у NPC мира;
    # заряд weapon_rider на самом герое снимает end_concentration (expires -- concentration)
    old = hero.creature.concentration.spell_id
    end_concentration(hero.creature)
    # призванные со статблоком (К9.6б) держатся концентрацией -- уходят с ней; блок с ростом
    # узнаётся по id «база@круг…»
    hero.minions = [m for m in hero.minions if not (m.spell_id == old and is_scaled(m.monster_id))]
    hero.creature.active_effects = [
        e for e in hero.creature.active_effects if not (e.kind == "spell" and e.id == old)
    ]
    # эффекты и состояния от своей концентрации (Невидимость героя вне боя) снимаем и у героя
    for creature in [hero.creature] + [n.creature for n in world.npcs.values() if n.creature]:
        creature.active_effects = [
            e for e in creature.active_effects
            if not (e.expires is not None and e.expires.kind == "concentration"
                    and e.expires.owner == hero.id)
        ]
        creature.conditions = [
            c for c in creature.conditions
            if not (c.expires is not None and c.expires.kind == "concentration"
                    and c.expires.owner == hero.id)
        ]


def start_concentration(hero, world, spell, circle, now_s=None) -> None:
    # новое заклинание с концентрацией сбрасывает прежнее; until_s -- конец по часам мира
    if hero.creature.concentration is not None:
        drop_concentration(hero, world)
    until_s = None
    seconds = spell_seconds(spell, circle)
    if now_s is not None and seconds is not None:
        until_s = now_s + seconds
    hero.creature.concentration = Concentration(spell_id=spell.id, circle=circle, until_s=until_s)


def expire_concentration(hero, world) -> str | None:
    # срок концентрации вышел по часам мира (ровно в срок -- кончилась): снять, вернуть id
    concentration = hero.creature.concentration
    if concentration is None or concentration.until_s is None:
        return None
    if concentration.until_s > world.clock.now_s:
        return None
    drop_concentration(hero, world)
    return concentration.spell_id


def spell_seconds(spell, circle) -> int | None:
    # срок по кругу ячейки: ближайший ключ таблицы не выше круга, иначе свой duration_s
    table = spell.upcast.duration_by_circle if spell.upcast is not None else None
    keys = [k for k in table or {} if circle is not None and k <= circle]
    if keys:
        return Duration.parse(table[max(keys)]).seconds
    return spell.duration_s


def add_spell_duration(hero, spell, now_s, circle=None) -> None:
    # длительность заклинания по часам мира: метка на герое до now_s + срок круга
    seconds = spell_seconds(spell, circle)
    if seconds is None:
        return
    hero.creature.active_effects.append(
        ActiveEffect(
            id=spell.id, source=hero.id, kind="spell",
            expires=Expiry(kind="seconds", value=now_s + seconds),
        )
    )


def swap_class(hero, registry, drop, take) -> str:
    # класс смены подготовленных (КМ12): класс снимаемого заклинания, иначе первый класс героя
    # со сменой, в списке которого берущееся; иначе стартовый
    sheet = hero.sheet
    for spell_id in drop:
        for entry in sheet.classes:
            if spell_id in sheet.spells_prepared.get(entry.class_id, []):
                return entry.class_id
    for entry in sheet.classes:
        casting = registry.get("class", entry.class_id).spellcasting
        if casting is None or casting.prepared_swap is None:
            continue
        if any(registry.has("spell", s) and entry.class_id in registry.get("spell", s).classes
               for s in take):
            return entry.class_id
    return sheet.class_id


def swap_problem(hero, registry, drop, take, cap=None):
    # почему нельзя сменить подготовленные после отдыха: (код, сообщение) или None;
    # cap -- предел замен короткого отдыха (Запоминание заклинания), иначе prepared_swap класса;
    # круг, список, книга и лимит -- класса смены на его уровне (КМ12)
    sheet = hero.sheet
    class_id = swap_class(hero, registry, drop, take)
    spellcasting = registry.get("class", class_id).spellcasting
    if spellcasting is None or spellcasting.prepared_swap is None:
        return ("no_spellcasting", "у класса героя нет смены подготовленных заклинаний")
    swap = spellcasting.prepared_swap if cap is None else cap
    if swap != "all" and (len(drop) > swap or len(take) > swap):
        if cap is not None:
            return ("swap_limit", f"за короткий отдых можно сменить не больше {swap}")
        return ("swap_limit", f"за длинный отдых можно сменить не больше {swap} (следопыт — одно)")
    if len(set(drop)) != len(drop) or len(set(take)) != len(take):
        return ("bad_swap", "в списках drop и take есть повторы")
    max_circle = class_circle(hero, registry, class_id)
    class_ids = [
        s.id for s in registry.all("spell")
        if class_id in s.classes and 1 <= s.level <= max_circle
    ]
    if spellcasting.spellbook:
        # книга волшебника: брать можно только заклинания из книги
        class_ids = [s for s in class_ids if s in sheet.known_of(class_id)]
    for spell_id in take:
        if not registry.has("spell", spell_id):
            ids = ", ".join(sorted(class_ids)[:20])
            return ("unknown_spell", f"нет заклинания {spell_id!r}; допустимые id: {ids}")
    always = always_prepared(hero, registry)
    for spell_id in drop:
        if spell_id not in sheet.prepared_of(class_id) or spell_id in always:
            return ("not_prepared", f"заклинание {spell_id} не подготовлено или снимать нельзя")
    for spell_id in take:
        spell = registry.get("spell", spell_id)
        if spell_id in sheet.all_prepared() or spell_id in always:
            return ("already_prepared", f"заклинание {spell.name} уже подготовлено")
        if class_id not in spell.classes or spell.level < 1 or spell.level > max_circle:
            return ("bad_spell", f"{spell.name}: не из списка класса, заговор или круг недоступен")
        if spellcasting.spellbook and spell_id not in sheet.known_of(class_id):
            return ("not_in_book", f"{spell.name}: нет в книге заклинаний")
    limit = prepared_limit(hero, registry, class_id)
    if limit is not None and len(sheet.prepared_of(class_id)) - len(drop) + len(take) > limit:
        return ("prepared_limit", f"подготовленных заклинаний больше {limit}")
    return None


def swap_prepared(hero, registry, drop, take) -> None:
    # смена подготовленных (проверена swap_problem): источник -- список класса смены (КМ12)
    class_id = swap_class(hero, registry, drop, take)
    prepared = hero.sheet.prepared_of(class_id)
    prepared[:] = [s for s in prepared if s not in drop]
    for spell_id in take:
        prepared.append(spell_id)
        if spell_id not in hero.sheet.known_of(class_id):
            hero.sheet.known_of(class_id).append(spell_id)
