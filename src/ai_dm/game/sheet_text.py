import textwrap

from ai_dm.content.models.common import ABILITIES, SKILLS
from ai_dm.rules import wild_shape
from ai_dm.rules.boons import BOONS
from ai_dm.rules.creatures import hp_label, live_effects
from ai_dm.rules.derived import (
    REPEATABLE,
    ability_mod,
    always_prepared,
    bardic_die,
    free_cast_pool,
    hero_effects,
    hero_feature_ids,
    hero_speed,
    martial_arts_die,
    pact_slots,
    passive_perception,
    prepared_limit,
    proficiency,
    regular_slots,
    resource_maxes,
    saving_throw_bonus,
    skill_bonus,
    slot_pool_id,
    speed_bonuses,
    spell_class,
    spell_slots,
    until_text,
)
from ai_dm.rules.inventory import (
    RESIST_WORDS,
    combat_spell_lines,
    dearest_cost,
    entry_name,
    find_item,
)
from ai_dm.rules.money import format_cp
from ai_dm.rules.names import ABILITY_SHORT, SKILL_NAMES
from ai_dm.rules.patron import patron_data
from ai_dm.rules.progression import max_level, xp_for_level
from ai_dm.rules.slots import pact_id

INV_GROUPS = [
    ("quest", "Сюжетное"),
    ("weapon", "Оружие"),
    ("armor", "Доспехи и одежда"),
    ("ammo", "Боеприпасы"),
    ("consumable", "Зелья и расходники"),
    ("gear", "Снаряжение и инструменты"),
    ("valuable", "Ценности и прочее"),
]
CATEGORY_GROUP = {
    "consumable": "consumable", "clothing": "armor", "valuable": "valuable", "quest": "quest",
}
DAMAGE_SHORT = {
    "fire": "огонь", "cold": "холод", "piercing": "колющий", "slashing": "рубящий",
    "bludgeoning": "дробящий", "force": "силовое поле", "poison": "яд",
}
WEAPON_DAMAGE_WORDS = {"slashing": "руб.", "piercing": "кол.", "bludgeoning": "дроб."}
# свойства оружия в порядке показа; дальность добавляется к метательному и боеприпасу
WEAPON_PROPERTY_WORDS = (
    ("light", "лёгкое"), ("finesse", "фехтовальное"), ("thrown", "метательное"),
    ("two_handed", "двуручное"), ("versatile", "универсальное"), ("heavy", "тяжёлое"),
    ("reach", "досягаемость"), ("loading", "перезарядка"), ("ammunition", "боеприпас"),
)
RANGED_PROPERTIES = ("thrown", "ammunition")
TAG_WORDS = {"undead": "нежити", "mor": "тварей Мора"}
CASTING_WORDS = {"action": "действие", "bonus_action": "бонусное", "reaction": "реакция"}
RANGE_WORDS = {"self": "на себя", "touch": "касание"}
ACTIVATION_WORDS = {
    "passive": "пассивно", "action": "действие", "bonus_action": "бонусное действие",
    "reaction": "реакция",
}
REST_UNTIL = {"short_rest": "до короткого отдыха", "long_rest": "до долгого отдыха"}
REST_FOR = {"short_rest": "за короткий", "long_rest": "за долгий"}
TIME_UNITS = (("h", "ч"), ("m", "мин"), ("s", "с"))
SPELL_HINT = (
    "В бою — пункт меню; вне боя — скажи мастеру «читаю Лечение ран на себя»."
)
ABILITY_HINT = (
    "В бою — пункт меню; вне боя — скажи мастеру, что применяешь умение."
)


def fit(lines, width):
    # перенос по ширине с висячим отступом (UI добавит ещё два пробела слева)
    result = []
    for line in lines:
        indent = len(line) - len(line.lstrip())
        result += textwrap.wrap(line, width - 2, subsequent_indent=" " * (indent + 2)) or [""]
    return result


def rows(title, items, width, sep=" · "):
    # «Навыки: a · b · c» с переносом только между элементами
    result = []
    line = title
    for item in items:
        piece = item if line == title else sep + item
        if line != title and len(line) + len(piece) > width - 2:
            result.append(line)
            line = "  " + item
        elif line == title:
            line = f"{title} {item}" if title else item
        else:
            line += piece
    result.append(line)
    return result


def signed(number):
    return f"+{number}" if number >= 0 else f"{number}"


def description_lines(text, width):
    # полное описание: абзацы по строкам, перенос по ширине с отступом в 4 пробела
    lines = []
    for part in text.strip().split("\n"):
        lines += textwrap.wrap(part, width - 2, initial_indent="    ", subsequent_indent="    ")
    return lines


def seconds_text(seconds):
    if seconds % 3600 == 0:
        return f"{seconds // 3600} ч"
    if seconds % 60 == 0:
        return f"{seconds // 60} мин"
    return f"{seconds} с"


def effect_texts(effects):
    # эффекты предмета кратко: «+1d8 холод», «замедл. 10 фт», «+2 КД, сопр. рубящему/дробящему 1 ч»
    texts = []
    resists = []
    duration = None
    for effect in effects:
        if effect.duration_s is not None:
            duration = effect.duration_s
        damage = DAMAGE_SHORT.get(effect.damage_type, effect.damage_type)
        if effect.type == "pierce_armor":
            texts.append("пробивает доспех")
        elif effect.type == "extra_damage":
            text = f"+{effect.dice} {damage}"
            if effect.vs:
                text += " против " + "/".join(TAG_WORDS.get(tag, tag) for tag in effect.vs)
            texts.append(text)
        elif effect.type == "burn":
            texts.append(f"поджог {effect.dice} {damage}")
        elif effect.type == "slow":
            texts.append(f"замедл. {effect.value} фт")
        elif effect.type == "sleep":
            texts.append(f"сон: СЛ {effect.dc} Тел")
        elif effect.type == "silvered":
            texts.append("серебро")
        elif effect.type == "ac_bonus":
            texts.append(f"+{effect.value} КД")
        elif effect.type == "resist":
            resists.append(RESIST_WORDS.get(effect.damage_type, effect.damage_type))
        elif effect.type == "heal":
            texts.append(f"лечит {effect.dice}" + (f"+{effect.value}" if effect.value else ""))
    if resists:
        texts.append("сопр. " + "/".join(resists))
    text = ", ".join(texts)
    if duration is not None and text:
        text += f" {seconds_text(duration)}"
    return text


def weapon_text(weapon, registry):
    # «1d8 руб. (двумя руками 1d10), универсальное, мастерство: Ослабление»
    damage_word = WEAPON_DAMAGE_WORDS.get(weapon.damage_type, weapon.damage_type)
    damage = f"{weapon.damage_dice} {damage_word}"
    if weapon.versatile_dice:
        damage += f" (двумя руками {weapon.versatile_dice})"
    parts = [damage]
    for prop, word in WEAPON_PROPERTY_WORDS:
        if prop not in weapon.properties:
            continue
        if prop in RANGED_PROPERTIES and weapon.range_normal_ft:
            word += f" {weapon.range_normal_ft}/{weapon.range_long_ft}"
        parts.append(word)
    if weapon.mastery is not None:
        parts.append("мастерство: " + registry.get("mastery", weapon.mastery).name)
    extra = effect_texts(weapon.effects)
    return ", ".join(parts + ([extra] if extra else []))


def armor_text(armor):
    # «КД 13 + Лов (не больше +2)»; щит — «+2 к КД»
    if armor.category == "shield":
        return f"+{armor.ac} к КД"
    if armor.dex_cap == 0:
        return f"КД {armor.ac}"
    text = f"КД {armor.ac} + Лов"
    if armor.dex_cap is not None:
        text += f" (не больше +{armor.dex_cap})"
    return text


def gear_text(kind, item, registry):
    if kind == "weapon":
        return weapon_text(item, registry)
    if kind == "armor":
        return armor_text(item)
    return effect_texts(item.effects)


def weight_text(centilb):
    # 150 -> «1,5 фнт»
    return f"{centilb / 100:g}".replace(".", ",") + " фнт"


def world_item_text(item, cost_cp):
    # сюжетный предмет: описание и в скобках вес/цена, если заданы
    parts = []
    if item.weight_centilb:
        parts.append(weight_text(item.weight_centilb))
    if cost_cp:
        parts.append(format_cp(cost_cp))
    tail = f"({', '.join(parts)})" if parts else ""
    return " ".join(x for x in (item.description, tail) if x)


def inv_group(kind, item):
    if kind == "weapon":
        return "weapon"
    if kind == "armor":
        return "armor"
    if item.ammo_for or item.category == "ammo":
        return "ammo"
    if item.effects:
        return "consumable"
    return CATEGORY_GROUP.get(item.category, "gear")


def inv_lines(hero, registry, money_text):
    worn = [
        hero.equipped.armor, hero.equipped.shield, hero.equipped.main_hand, hero.equipped.off_hand,
    ]
    groups = {key: [] for key, _ in INV_GROUPS}
    marked = set()
    for entry in hero.inventory:
        found = find_item(registry, entry.item_id)
        # надета вещь из самого дорогого стека этого id
        is_worn = entry.item_id in worn and entry.cost_cp == dearest_cost(hero, entry.item_id)
        is_worn = is_worn and entry.item_id not in marked
        if is_worn:
            marked.add(entry.item_id)
        name = entry_name(entry, registry)
        if found is None:
            groups["gear"].append((name, is_worn, entry.qty, ""))
            continue
        kind, item = found
        text = ""
        if item.source == "world":
            text = world_item_text(item, entry.cost_cp)
        else:
            text = gear_text(kind, item, registry)
        if item.source != "world" and entry.cost_cp > 0:
            text = ", ".join(x for x in (text, format_cp(entry.cost_cp)) if x)
        groups[inv_group(kind, item)].append((name, is_worn, entry.qty, text))
    lines = []
    for key, title in INV_GROUPS:
        if not groups[key]:
            continue
        lines.append(f"{title}:")
        for name, is_worn, qty, text in sorted(groups[key]):
            mark = "★ " if is_worn else "  "
            line = f"  {mark}{name}"
            if qty > 1:
                line += f" x{qty}"
            if text:
                line += f" — {text}"
            lines.append(line)
    lines.append(f"Деньги: {money_text}")
    return lines


def classes_text(hero, registry, subclasses=True) -> str:
    # «воин 3 (Чемпион) / плут 2» -- классы героя с уровнями (К-мульти, КМ13)
    parts = []
    for entry in hero.sheet.classes:
        text = f"{registry.get('class', entry.class_id).name.lower()} {entry.level}"
        if subclasses and entry.subclass_id is not None:
            text += f" ({registry.get('subclass', entry.subclass_id).name})"
        parts.append(text)
    return " / ".join(parts)


def title_line(hero, registry):
    sheet = hero.sheet
    species = registry.get("species", sheet.species_id).name.lower()
    if len(sheet.classes) > 1:
        text = f"{hero.name} — {species}, {classes_text(hero, registry)}, {sheet.level} ур."
    else:
        char_class = registry.get("class", sheet.class_id).name.lower()
        text = f"{hero.name} — {species}, {char_class} {sheet.level} ур."
        if sheet.subclass_id is not None:
            text += f" ({registry.get('subclass', sheet.subclass_id).name})"
    text += f", опыт {sheet.xp}"
    if sheet.level < max_level(registry):
        text += f"/{xp_for_level(sheet.level + 1, registry)}"
    return text


def hooks_lines(hero) -> list[str]:
    # предыстория (если с описанием), мотив, средства, возможности героя
    lines = []
    background = hero.sheet.background
    if background.description:
        lines.append(f"Предыстория: {background.name} — {background.description}")
    if hero.motive:
        lines.append(f"Мотив: {hero.motive}")
    if hero.means:
        lines.append("Средства: " + "; ".join(hero.means))
    if hero.opportunity:
        lines.append("Возможности: " + "; ".join(f"{t.id} — {t.then}" for t in hero.opportunity))
    return lines


def hp_text(creature) -> str:
    # «HP 40/52» или «HP 40/52 +7 врем.» с временными HP
    return f"HP {hp_label(creature)}"


def sheet_stat_lines(hero, registry, width):
    sheet = hero.sheet
    lines = []
    scores = [
        f"{ABILITY_SHORT[a]} {sheet.abilities[a]} ({signed(ability_mod(hero, a))})"
        for a in ABILITIES
    ]
    lines += rows("", scores, width)
    lines.append(f"Бонус мастерства {signed(proficiency(hero, registry))}")
    char_class = registry.get("class", sheet.class_id)
    saves = []
    for a in ABILITIES:
        star = "★" if a in char_class.saving_throws else ""
        saves.append(f"{star}{ABILITY_SHORT[a]} {signed(saving_throw_bonus(hero, registry, a))}")
    lines += rows("Спасброски:", saves, width)
    skills = []
    for skill in SKILLS:
        star = ""
        if skill in sheet.skill_proficiencies:
            star = "★★" if skill in sheet.skill_expertise else "★"
        skills.append(f"{star}{SKILL_NAMES[skill]} {signed(skill_bonus(hero, registry, skill))}")
    lines += rows("Навыки:", skills, width)
    feats = []
    styles = []
    for feat_id in sheet.feats:
        if not registry.has("feat", feat_id):
            feats.append(feat_id)
            continue
        feat = registry.get("feat", feat_id)
        if feat.category == "fighting_style":
            styles.append(feat.name)
        else:
            feats.append(feat.name)
    if feats:
        lines.append("Черты: " + ", ".join(feats))
    if styles:
        lines.append("Боевой стиль: " + ", ".join(styles))
    speed = hero_speed(hero, registry)
    passive = passive_perception(hero, registry)
    note = speed_note(hero, registry)
    lines.append(f"Скорость {speed} фт.{note} · Пассивная Внимательность {passive}")
    pools = class_pool_texts(hero, registry)
    if pools:
        lines.append(" · ".join(pools))
    for label, names in class_choice_texts(hero, registry):
        lines += rows(f"{label}:", names, width)
    for companion in hero.companions:
        lines.append(f"Зверь-спутник: {companion.name} ({companion.kind})")
    if hero.attuned:
        lines.append("Настроено: " + ", ".join(hero.attuned))
    return lines


# пулы классов в листе: (пул, подпись)
CLASS_POOLS = (
    ("rage", "Ярость"), ("focus", "Фокус"), ("bardic_inspiration", "Вдохновение"),
    ("wild_shape", "Дикий облик"), ("sorcery_points", "Очки чародейства"),
    ("innate_sorcery", "Врождённое чародейство"), ("lay_on_hands", "Наложение рук"),
    ("channel_divinity", "Божественный канал"), ("paladins_smite", "Кара без ячейки"),
    ("faithful_steed", "Скакун без ячейки"), ("magical_cunning", "Магическая хитрость"),
)
# выборы классов в листе: (ключ feature_choices, подпись); формы облика -- id зверей
CLASS_CHOICES = (
    ("primal_order", "Порядок"), ("circle_of_the_land_spells", "Местность"),
    ("metamagic", "Метамагия"), ("wild_shape_forms", "Формы облика"),
    ("eldritch_invocations", "Воззвания"), ("agonizing_blast_cantrip", "Мучительный взрыв"),
    ("eldritch_spear_cantrip", "Таинственное копьё"),
    ("repelling_blast_cantrip", "Отталкивающий взрыв"), ("first_ones_feat", "Уроки Первых"),
    ("tome_cantrips", "Книга теней: заговоры"), ("tome_rituals", "Книга теней: ритуалы"),
    ("magical_discoveries", "Магические открытия"),
)
# вид контента выбора, если не умение
CHOICE_KINDS = {
    "wild_shape_forms": "monster", "first_ones_feat": "feat",
    **dict.fromkeys((
        "agonizing_blast_cantrip", "eldritch_spear_cantrip", "repelling_blast_cantrip",
        "tome_cantrips", "tome_rituals", "magical_discoveries",
    ), "spell"),
}


def pact_slot_text(hero, registry) -> str | None:
    # «Ячейки договора (2 круг) 1/2» -- у колдуна; иначе None
    slots = pact_slots(hero, registry)
    if not slots:
        return None
    circle = max(slots)
    current, maximum = pool_now(hero, registry, pact_id(circle))
    return f"Ячейки договора ({circle} круг) {current}/{maximum}"


def patron_line(world, hero) -> str | None:
    # «Покровитель: Мефрис (исчадие), отношение 25» -- у колдуна с покровителем в мире
    data = patron_data(world, hero)
    if data is None:
        return None
    return f"Покровитель: {data['name']} ({data['kind']}), отношение {data['attitude']}"


def class_choice_texts(hero, registry) -> list[tuple[str, list[str]]]:
    # [(«Метамагия», [«Ускоренное заклинание», …])] -- выбранные варианты по названиям
    result = []
    for key, label in CLASS_CHOICES:
        picks = hero.sheet.feature_choices.get(key, [])
        kind = CHOICE_KINDS.get(key, "feature")
        names = [registry.get(kind, p).name if registry.has(kind, p) else p for p in picks]
        if names:
            result.append((label, names))
    return result


def speed_note(hero, registry) -> str:
    # « (+10 Быстрое движение)» -- прибавки скорости классовых умений (варвар, монах)
    notes = [f"+{value} {name}" for name, value in speed_bonuses(hero, registry) if value]
    return f" ({', '.join(notes)})" if notes else ""


def class_pool_texts(hero, registry) -> list[str]:
    # «Ярость 2/2», «Фокус 3/3», «Кость боевых искусств d6»
    maxes = resource_maxes(hero, registry)
    texts = []
    for pool, label in CLASS_POOLS:
        if pool in maxes:
            current, maximum = pool_now(hero, registry, pool)
            texts.append(f"{label} {current}/{maximum}")
    pact = pact_slot_text(hero, registry)
    if pact is not None:
        texts.append(pact)
    feature_ids = hero_feature_ids(hero, registry)
    if "martial_arts" in feature_ids:
        texts.append(f"Кость боевых искусств d{martial_arts_die(hero, registry)}")
    if "bardic_inspiration" in feature_ids:
        texts.append(f"Кость вдохновения d{bardic_die(hero, registry)}")
    form = wild_shape.form_effect(hero)
    if form is not None:
        texts.append(f"В облике: {form.params['name']}")
    return texts


def condition_names(hero, registry):
    # названия состояний героя строчными, без повторов, в порядке наложения
    names = []
    for applied in hero.creature.conditions:
        name = registry.get("condition", applied.id).name.lower()
        if name not in names:
            names.append(name)
    return names


def boon_effects(hero, now_s):
    # действующие бонусы услуг героя: [(название, конец в секундах мира или None)]
    result = []
    for effect in live_effects(hero.creature, now_s):
        if effect.id in BOONS and effect.expires is not None:
            result.append((BOONS[effect.id][0], effect.expires.value))
    if hero.heroic_inspiration:
        result.append((BOONS["inspired"][0], None))
    return result


def spell_lines(hero, registry, now_s):
    # действующие заклинания со сроком по часам мира: «Языки (до 14:30)», «Помощь (+5 HP, до 22:30)»
    lines = []
    for effect in live_effects(hero.creature, now_s):
        if effect.kind not in ("spell", "max_hp", "zone") or effect.expires.kind != "seconds":
            continue
        name = registry.get("spell", effect.id).name
        when = until_text(effect.expires.value, now_s)
        if effect.kind == "max_hp":
            when = f"+{effect.params['amount']} HP, {when}"
        lines.append(f"{name} ({when})")
    return lines


def effect_lines(hero, now_s, registry=None):
    # «ухожен (до 07:00, завтра)», «вдохновение», действующие заклинания (если дан registry) --
    # для строки «Эффекты:» в /sheet
    lines = []
    for name, until in boon_effects(hero, now_s):
        if until is None:
            lines.append(name)
        else:
            lines.append(f"{name} ({until_text(until, now_s)})")
    if registry is not None:
        lines += spell_lines(hero, registry, now_s)
        lines += combat_spell_lines(hero.creature, registry, now_s)
    return lines


def pool_now(hero, registry, pool):
    # (текущее, максимум) пула ресурса героя
    maximum = resource_maxes(hero, registry).get(pool, 0)
    state = hero.creature.resources.get(pool)
    if state is None:
        return maximum, maximum
    return state.current, state.max


def recover_text(registry_effects, pool):
    # «до долгого отдыха» / «1 за короткий, все за долгий отдых»
    for effect in registry_effects:
        if effect.type != "resource" or effect.pool != pool:
            continue
        rows = effect.recover
        if len(rows) == 1 and rows[0].amount == "all":
            return REST_UNTIL[rows[0].on]
        parts = []
        for row in rows:
            amount = "все" if row.amount == "all" else str(row.amount)
            parts.append(f"{amount} за {REST_FOR[row.on]}")
        return ", ".join(parts) + " отдых"
    return ""


def slots_lines(hero, registry):
    lines = []
    for circle, maximum in sorted(spell_slots(hero, registry).items()):
        current, _ = pool_now(hero, registry, slot_pool_id(hero, registry, circle))
        dots = "●" * current + "○" * (maximum - current)
        lines.append(f"{circle} круг: {dots} ({current}/{maximum})")
    # ячейки договора рядом с обычными -- своей строкой (КМ13)
    pact = pact_slot_text(hero, registry) if regular_slots(hero, registry) else None
    if pact is not None:
        lines.append(pact)
    return lines


def casting_text(spell):
    time = CASTING_WORDS.get(spell.casting_time)
    if time is None:
        digits = "".join(c for c in spell.casting_time if c.isdigit())
        unit = dict(TIME_UNITS).get(spell.casting_time[len(digits):], "")
        time = f"{digits} {unit}"
    if spell.range_kind == "ranged":
        range_text = f"{spell.range_ft} фт."
    else:
        range_text = RANGE_WORDS[spell.range_kind]
    parts = [time]
    if spell.concentration:
        parts.append("К")
    parts.append(range_text)
    return ", ".join(parts)


def spell_names(hero, registry):
    names = []
    for spell_id in spell_ids(hero, registry):
        if registry.has("spell", spell_id):
            names.append(registry.get("spell", spell_id).name)
        else:
            names.append(spell_id)
    return sorted(names)


def caster_ids(hero, registry) -> list[str]:
    # заклинательские классы героя по порядку классов
    return [
        c.class_id for c in hero.sheet.classes
        if registry.get("class", c.class_id).spellcasting is not None
    ]


def own_always(hero, registry, class_id) -> list[str]:
    # всегда подготовленные заклинания класса; без своего заклинательского класса -- первого
    casters = caster_ids(hero, registry)
    result = []
    for spell_id in always_prepared(hero, registry):
        owner = spell_class(hero, registry, spell_id)
        if (owner if owner in casters else casters[0]) == class_id:
            result.append(spell_id)
    return result


def spell_ids(hero, registry, class_id=None):
    # заклинания героя; с class_id -- только этого класса (КМ13)
    sheet = hero.sheet
    if class_id is None:
        source = always_prepared(hero, registry) + sheet.all_prepared() + sheet.all_known()
    else:
        source = own_always(hero, registry, class_id) + sheet.prepared_of(class_id)
        source += sheet.known_of(class_id)
    ids = []
    for spell_id in source:
        if spell_id not in ids:
            ids.append(spell_id)
    return ids


def listed_spell_ids(hero, registry, book, class_id=None):
    # что /spells показывает по кругам: у волшебника с книгой — заговоры и подготовленные
    ids = spell_ids(hero, registry, class_id)
    if not book:
        return ids
    prepared = set(always_prepared(hero, registry)) | set(hero.sheet.prepared_of(class_id))
    return [
        s for s in ids
        if s in prepared or not registry.has("spell", s) or registry.get("spell", s).level == 0
    ]


def prepared_header(hero, registry, class_id=None):
    count = len(hero.sheet.prepared_of(class_id))
    return f"Подготовлено ({count}/{prepared_limit(hero, registry, class_id)}):"


def book_lines(hero, registry, width, class_id=None):
    # книга волшебника: заклинания 1+ круга по кругам
    by_circle = {}
    for spell_id in hero.sheet.known_of(class_id):
        if registry.has("spell", spell_id) and registry.get("spell", spell_id).level >= 1:
            spell = registry.get("spell", spell_id)
            by_circle.setdefault(spell.level, []).append(spell.name)
    total = sum(len(names) for names in by_circle.values())
    lines = [f"Книга заклинаний ({total}):"]
    for circle in sorted(by_circle):
        lines += rows(f"  {circle} круг:", sorted(by_circle[circle]), width)
    return lines


def spells_lines(hero, registry, width, with_description=True):
    # ячейки, заклинания блоком на класс (у двух и более заклинательских -- с заголовком класса),
    # бесплатные применения
    casters = caster_ids(hero, registry)
    if not casters:
        return ["Заклинаний нет."]
    lines = ["Ячейки:"]
    lines += ["  " + text for text in slots_lines(hero, registry)]
    for class_id in casters:
        if len(casters) > 1:
            lines.append(f"{registry.get('class', class_id).name}:")
        lines += class_spells_lines(hero, registry, class_id, width, with_description)
    return lines + free_cast_lines(hero, registry)


def spells_by_level(hero, registry, spellbook, class_id) -> dict:
    # {круг: [(имя, заклинание или None)]}; неизвестное реестру -- в заговорах под своим id
    by_level = {}
    for spell_id in listed_spell_ids(hero, registry, spellbook, class_id):
        if not registry.has("spell", spell_id):
            by_level.setdefault(0, []).append((spell_id, None))
            continue
        spell = registry.get("spell", spell_id)
        by_level.setdefault(spell.level, []).append((spell.name, spell))
    return by_level


def spell_entry_lines(name, spell, width, with_description) -> list[str]:
    if spell is None:
        return [f"  {name}"]
    lines = [f"  {name} ({casting_text(spell)})"]
    if with_description and spell.description:
        lines += description_lines(spell.description, width)
    return lines


def class_spells_lines(hero, registry, class_id, width, with_description):
    # заклинания класса по кругам; у класса с книгой -- подготовленные с лимитом и книга
    spellcasting = registry.get("class", class_id).spellcasting
    lines = []
    by_level = spells_by_level(hero, registry, spellcasting.spellbook, class_id)
    shown = not spellcasting.spellbook
    for level in sorted(by_level):
        if level > 0 and not shown:
            lines.append(prepared_header(hero, registry, class_id))
            shown = True
        lines.append("Заговоры:" if level == 0 else f"Заклинания, {level} круг:")
        for name, spell in sorted(by_level[level], key=lambda pair: pair[0]):
            lines += spell_entry_lines(name, spell, width, with_description)
    if spellcasting.spellbook:
        if not shown:
            lines.append(prepared_header(hero, registry, class_id))
        lines += book_lines(hero, registry, width, class_id)
    return lines


def free_cast_lines(hero, registry):
    # «Бесплатные применения:» -- заклинания без ячейки из пулов умений
    lines = []
    free = []
    effects = hero_effects(hero, registry)
    for spell_id in always_prepared(hero, registry):
        pool = free_cast_pool(hero, registry, spell_id)
        if pool is None or not registry.has("spell", spell_id):
            continue
        current, maximum = pool_now(hero, registry, pool)
        text = f"{registry.get('spell', spell_id).name} без ячейки: {current}/{maximum}"
        recover = recover_text(effects, pool)
        if recover:
            text += f" {recover}"
        free.append(text)
    if free:
        lines.append("Бесплатные применения:")
        lines += ["  " + text for text in free]
    return lines


def feature_groups(hero, registry):
    # [(заголовок, [id умений])]: классы с подклассами по порядку (по уровню своего класса, умение,
    # данное прежним классом, не повторяется -- КМ13), вид; выбранные варианты идут за своим умением
    sheet = hero.sheet
    options = sheet.feature_choices
    seen: set[str] = set()

    def by_level(rows, level):
        return [r.feature for r in rows if r.level <= level]

    def with_options(feature_ids):
        result = []
        for feature_id in feature_ids:
            if feature_id in seen and feature_id not in REPEATABLE:
                continue
            result.append(feature_id)
            if feature_id in options:
                result += options[feature_id]
        return result

    groups = []
    for entry in sheet.classes:
        char_class = registry.get("class", entry.class_id)
        own = [(char_class.name, with_options(by_level(char_class.features, entry.level)))]
        if entry.subclass_id is not None and registry.has("subclass", entry.subclass_id):
            subclass = registry.get("subclass", entry.subclass_id)
            own.append((subclass.name, with_options(by_level(subclass.features, entry.level))))
        for _title, ids in own:
            seen.update(ids)
        groups += own
    if registry.has("species", sheet.species_id):
        species = registry.get("species", sheet.species_id)
        groups.append((species.name, with_options(species.traits)))
    return groups


def ability_line(hero, registry, feature_id, width):
    # «Имя — когда работает; остаток», вторая строка — суть
    feature = registry.get("feature", feature_id)
    text = f"  {feature.name} — {ACTIVATION_WORDS[feature.activation]}"
    for effect in feature.effects:
        if effect.type == "resource" and effect.pool is not None:
            current, maximum = pool_now(hero, registry, effect.pool)
            text += f"; {current}/{maximum}"
            recover = recover_text(feature.effects, effect.pool)
            if recover:
                text += f" {recover}"
    lines = [text]
    if feature.description:
        lines += description_lines(feature.description, width)
    return lines


def abilities_lines(hero, registry, width):
    lines = []
    for title, feature_ids in feature_groups(hero, registry):
        if not feature_ids:
            continue
        lines.append(f"{title}:")
        for feature_id in feature_ids:
            lines += ability_line(hero, registry, feature_id, width)
    if hero.sheet.feats:
        lines.append("Черты:")
    for feat_id in hero.sheet.feats:
        if not registry.has("feat", feat_id):
            lines.append(f"  {feat_id}")
            continue
        feat = registry.get("feat", feat_id)
        lines.append(f"  {feat.name} — пассивно")
        if feat.description:
            lines += description_lines(feat.description, width)
    return lines
