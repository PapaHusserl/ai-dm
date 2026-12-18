from types import SimpleNamespace

from ai_dm.content.models.common import SKILLS
from ai_dm.core.clock import DAY
from ai_dm.rules import paladin_aura, rage, wild_shape
from ai_dm.rules.creatures import live_effects
from ai_dm.rules.names import ABILITY_SHORT
from ai_dm.rules.slots import PACT_PREFIX, SLOT_PREFIX, pact_id, slot_id


def ability_modifier(score: int) -> int:
    return (score - 10) // 2


def ability_mod(hero, ability: str) -> int:
    # в Диком облике Сил/Лов/Тел -- зверя
    return ability_modifier(wild_shape.ability_score(hero, ability))


def table_value(registry, table_id: str, key) -> int:
    return registry.get("table", table_id).rows[str(key)]


def proficiency(hero, registry) -> int:
    return table_value(registry, "proficiency", hero.sheet.level)


def add_amount(hero, registry, add, class_id) -> int:
    # значения add / max_add: proficiency_bonus, class_level (+ class_id), spellcasting_modifier,
    # wisdom_modifier
    if add is None:
        return 0
    if add == "wisdom_modifier":
        return ability_mod(hero, "wis")
    if add == "proficiency_bonus":
        return proficiency(hero, registry)
    if add == "class_level":
        return hero.sheet.class_level(class_id)
    if add == "spellcasting_modifier":
        return ability_mod(hero, spellcasting_ability(hero, registry, class_id=class_id))
    raise ValueError(f"неизвестный вычисляемый бонус: {add!r}")


def martial_arts_die(hero, registry) -> int:
    # грани кости боевых искусств по уровню монаха (к6, к8 с 5, к10 с 11, к12 с 17)
    rows = registry.get("table", "martial_arts").rows
    table = {int(level): faces for level, faces in rows.items()}
    return by_level(table, hero.sheet.class_level("monk"))


def bardic_die(hero, registry) -> int:
    # грани кости Вдохновения барда по уровню барда (к6, к8 с 5, к10 с 10, к12 с 15)
    rows = registry.get("table", "bardic_inspiration").rows
    table = {int(level): faces for level, faces in rows.items()}
    return by_level(table, hero.sheet.class_level("bard"))


def hp_per_level(hero, registry) -> int:
    # прибавка к максимуму хитов за каждый уровень героя (Драконья устойчивость: +1)
    return sum(
        e.value or 0 for e in hero_effects(hero, registry)
        if e.type == "modifier" and e.target == "hit_points"
    )


def effect_amount(effect, hero, registry) -> int:
    # число эффекта: value + вычисляемая добавка add (КД, инициатива, лечение и пр.)
    return (effect.value or 0) + add_amount(hero, registry, effect.add, effect.class_id)


def class_features(hero, registry, entry) -> list[str]:
    # умения записи класса героя (класс и подкласс) до её уровня
    rows = list(registry.get("class", entry.class_id).features)
    if entry.subclass_id is not None and registry.has("subclass", entry.subclass_id):
        rows += registry.get("subclass", entry.subclass_id).features
    return [row.feature for row in rows if row.level <= entry.level]


def granting_class(hero, registry, spell_id: str) -> str | None:
    # класс, чьё умение даёт заклинание всегда подготовленным (spell_access); Книга теней -- колдун
    for entry in hero.sheet.classes:
        for feature_id in class_features(hero, registry, entry):
            effects = registry.get("feature", feature_id).effects
            if any(e.type == "spell_access" and e.spell == spell_id for e in effects):
                return entry.class_id
    tome = [s for key in ("tome_cantrips", "tome_rituals")
            for s in hero.sheet.feature_choices.get(key, [])]
    if spell_id in tome and hero.sheet.has_class("warlock"):
        return "warlock"
    if spell_id in hero.sheet.feature_choices.get(DISCOVERIES, []):
        return "bard"
    return None


def spell_class(hero, registry, spell_id: str) -> str | None:
    # класс заклинания героя (К-мульти, КМ11): дар с class_id, подготовленные и известные по
    # классам, умение класса; не найдено -- None
    for granted in hero.sheet.spells_always_prepared:
        if granted.spell_id == spell_id and granted.class_id is not None:
            return granted.class_id
    for table in (hero.sheet.spells_prepared, hero.sheet.spells_known):
        for class_id, spells in table.items():
            if spell_id in spells and hero.sheet.has_class(class_id):
                return class_id
    return granting_class(hero, registry, spell_id)


def first_caster_class(hero, registry) -> str | None:
    # первый заклинательский класс героя (стартовый, если он заклинатель)
    for entry in hero.sheet.classes:
        if registry.get("class", entry.class_id).spellcasting is not None:
            return entry.class_id
    return None


def spellcasting_ability(hero, registry, spell: str | None = None,
                         class_id: str | None = None) -> str:
    # характеристика заклинаний: класса заклинания (spell) или класса умения (class_id); без
    # них и без найденного класса -- первого заклинательского класса героя; дар со своей
    # характеристикой (GrantedSpell.ability) -- она
    if spell is not None:
        for granted in hero.sheet.spells_always_prepared:
            if granted.spell_id == spell and granted.ability is not None:
                return granted.ability
        class_id = class_id or spell_class(hero, registry, spell)
    if class_id is None or not hero.sheet.has_class(class_id):
        class_id = first_caster_class(hero, registry)
    spellcasting = None if class_id is None else registry.get("class", class_id).spellcasting
    if spellcasting is None:
        raise ValueError("класс не заклинатель")
    return spellcasting.ability


def ability_part(hero, ability: str) -> tuple[str, int]:
    # слагаемое бонуса: («Лов», +4)
    return (ABILITY_SHORT[ability], ability_mod(hero, ability))


def saving_throw_parts(hero, registry, ability: str, aura=None) -> list[tuple[str, int]]:
    # aura -- бонус Ауры защиты извне (бой: зона, вне боя: партия); None -- своя аура паладина
    parts = [ability_part(hero, ability)]
    if ability in registry.get("class", hero.sheet.class_id).saving_throws:
        parts.append(("мастерство", proficiency(hero, registry)))
    if aura is None:
        aura = paladin_aura.protection_bonus(hero, registry)
    if aura:
        parts.append(("аура", aura))
    return parts


def saving_throw_bonus(hero, registry, ability: str, aura=None) -> int:
    return sum(value for _, value in saving_throw_parts(hero, registry, ability, aura))


def skill_parts(hero, registry, skill: str) -> list[tuple[str, int]]:
    if skill not in SKILLS:
        raise ValueError(f"неизвестный навык: {skill!r}")
    parts = [ability_part(hero, skill_ability(hero, registry, skill))]
    if skill in hero.sheet.skill_proficiencies:
        parts.append(("мастерство", proficiency(hero, registry)))
        if skill in hero.sheet.skill_expertise:
            parts.append(("компетентность", proficiency(hero, registry)))
    parts += feature_skill_parts(hero, registry, skill)
    return parts


def skill_ability(hero, registry, skill: str) -> str:
    # характеристика проверки навыка; в ярости с Первобытным знанием -- Сила
    return rage.skill_ability(hero, registry, skill, SKILLS[skill])


def feature_skill_parts(hero, registry, skill: str) -> list[tuple[str, int]]:
    # прибавки умений к проверкам навыка (Чудотворец: модификатор Мудрости, не меньше +1;
    # Мастер на все руки: половина мастерства к навыкам без владения)
    parts = []
    for feature_id in hero_feature_ids(hero, registry):
        feature = registry.get("feature", feature_id)
        for effect in feature.effects:
            if half_skill_effect(effect) and skill not in hero.sheet.skill_proficiencies:
                parts.append((feature.name, effect_amount(effect, hero, registry) // 2))
            elif (
                effect.type == "modifier" and effect.target == "skill"
                and effect.skill == skill and effect.add is not None
            ):
                parts.append((feature.name, max(1, effect_amount(effect, hero, registry))))
    return parts


def half_skill_effect(effect) -> bool:
    # эффект «половина бонуса к навыкам без владения» (Мастер на все руки)
    return effect.type == "modifier" and effect.target == "skill" and effect.mode == "half"


def skill_bonus(hero, registry, skill: str) -> int:
    return sum(value for _, value in skill_parts(hero, registry, skill))


def passive_perception(hero, registry) -> int:
    return 10 + skill_bonus(hero, registry, "perception")


def feat_effects(hero, registry, target: str):
    # эффекты-модификаторы черт героя для данной цели
    result = []
    for feat_id in hero.sheet.feats:
        if not registry.has("feat", feat_id):
            continue
        for effect in registry.get("feat", feat_id).effects:
            if effect.type == "modifier" and effect.target == target:
                result.append(effect)
    return result


def initiative_bonus(hero, registry) -> int:
    bonus = ability_mod(hero, "dex")
    for effect in feat_effects(hero, registry, "initiative"):
        bonus += effect_amount(effect, hero, registry)
    return bonus


DEX_CAP_WORDS = {"light": "лёгкого", "medium": "средн.", "heavy": "тяжёлого"}


def clock_text(seconds: int) -> str:
    # время суток: 14:05
    return f"{seconds % DAY // 3600:02d}:{seconds % 3600 // 60:02d}"


def until_text(until, now_s):
    # «до 07:00», «до 07:00, завтра», «до 07:00, через 3 дн.»
    when = f"до {clock_text(until)}"
    days = until // DAY - now_s // DAY
    if days == 1:
        when += ", завтра"
    elif days > 1:
        when += f", через {days} дн."
    return when


def ac_summary(hero, registry, now_s=None) -> str:
    # «КД 17 (Каменная Кожа до 03:12)»; в скобках только эффекты со сроком
    parts = armor_class_parts(hero, registry, now_s)
    text = f"КД {sum(value for _, value, _ in parts)}"
    timed = [f"{label} {note}" for label, _, note in parts if note.startswith("до ")]
    if timed:
        text += f" ({', '.join(timed)})"
    return text


def armor_dex(armor, dex) -> int:
    # Лов в КД с учётом предела доспеха (dex_cap 0 -- без Лов)
    if armor.dex_cap == 0:
        return 0
    if armor.dex_cap is not None and dex > armor.dex_cap:
        return armor.dex_cap
    return dex


def gear_ac(registry, armor_id, shield_id, dex) -> int:
    # КД по доспеху и щиту (id или None) и Лов: без доспеха 10 + Лов
    if armor_id is None:
        total = 10 + dex
    else:
        armor = registry.get("armor", armor_id)
        total = armor.ac + armor_dex(armor, dex)
    if shield_id is not None:
        total += registry.get("armor", shield_id).ac
    return total


def base_armor_parts(hero, registry, dex) -> list[tuple[str, int, str]]:
    armor_id = hero.equipped.armor
    parts = []
    if armor_id is None:
        parts.append(("Без доспеха", 10, ""))
        parts.append(("Лов", dex, ""))
    else:
        armor = registry.get("armor", armor_id)
        capped = armor_dex(armor, dex)
        note = ""
        if capped != dex:
            note = f"предел {DEX_CAP_WORDS[armor.category]} доспеха {armor.dex_cap}"
        parts.append((armor.name, armor.ac, ""))
        parts.append(("Лов", capped, note))
    if hero.equipped.shield is not None:
        shield = registry.get("armor", hero.equipped.shield)
        parts.append((shield.name, shield.ac, ""))
    return parts + unarmored_parts(hero, registry)


def gear_fits(hero, when) -> bool:
    # условие эффекта по снаряжению: no_armor -- без доспеха, unarmored -- без доспеха и щита
    if when == "no_armor":
        return hero.equipped.armor is None
    if when == "unarmored":
        return hero.equipped.armor is None and hero.equipped.shield is None
    return True


def unarmored_parts(hero, registry) -> list[tuple[str, int, str]]:
    # Защита без доспехов (варвар: + Тел, монах: + Мдр) -- слагаемое к 10 + Лов
    parts = []
    for feature_id in hero_feature_ids(hero, registry):
        feature = registry.get("feature", feature_id)
        for effect in feature.effects:
            if effect.type != "modifier" or effect.target != "ac" or effect.ability is None:
                continue
            if effect.when in ("no_armor", "unarmored") and gear_fits(hero, effect.when):
                value = ability_mod(hero, effect.ability)
                parts.append((ABILITY_SHORT[effect.ability], value, feature.name))
    return parts


def feat_ac_parts(hero, registry) -> list[tuple[str, int, str]]:
    parts = []
    for feat_id in hero.sheet.feats:
        if not registry.has("feat", feat_id):
            continue
        feat = registry.get("feat", feat_id)
        for effect in feat.effects:
            if effect.type != "modifier" or effect.target != "ac":
                continue
            if effect.when == "wearing_armor" and hero.equipped.armor is None:
                continue
            parts.append((feat.name, effect_amount(effect, hero, registry), ""))
    return parts


def effect_ac_parts(hero, now_s, ignore_magic) -> list[tuple[str, int, str]]:
    parts = []
    for effect in live_effects(hero.creature, now_s):
        if effect.kind != "ac":
            continue
        if ignore_magic and effect.params.get("magic"):
            continue
        note = ""
        if effect.expires is not None and effect.expires.kind == "seconds":
            note = f"до {clock_text(effect.expires.value)}"
        parts.append((effect.params["label"], effect.params["amount"], note))
    return parts


def floor_parts(hero, now_s, ignore_magic, parts) -> list[tuple[str, int, str]]:
    # КД не ниже значения (Дубовая кора): добавка до пола, если сумма слагаемых меньше
    total = sum(value for _, value, _ in parts)
    result = []
    for effect in live_effects(hero.creature, now_s):
        if effect.kind != "ac_floor" or (ignore_magic and effect.params.get("magic")):
            continue
        floor = effect.params["amount"]
        if total < floor:
            result.append((effect.params["label"], floor - total, f"не ниже {floor}"))
            total = floor
    return result


def pierce_parts(hero, registry, parts) -> list[tuple[str, int, str]]:
    # бронебойная стрела: без щита, доспех не выше 12 (если КД больше 12)
    if sum(value for _, value, _ in parts) > 12:
        if hero.equipped.shield is not None:
            shield = registry.get("armor", hero.equipped.shield)
        parts = [p for p in parts if hero.equipped.shield is None or p[0] != shield.name]
        parts[0] = (parts[0][0], min(parts[0][1], 12), parts[0][2])
    return parts


def armor_class_parts(
    hero, registry, now_s=None, pierce=False, ignore_magic=False
) -> list[tuple[str, int, str]]:
    # слагаемые КД: (подпись, значение, пояснение); сумма = КД.
    # pierce: бронебойная стрела -- без щита, доспех не выше 12 (если КД больше 12)
    # ignore_magic: Клинок Северного Ветра -- без магических бонусов КД цели
    form = wild_shape.form_effect(hero)
    if form is not None:
        # Дикий облик: КД зверя и магические прибавки
        parts = [(f"Облик: {form.params['name']}", int(form.params["ac"]), "")]
        return parts + effect_ac_parts(hero, now_s, ignore_magic)
    parts = base_armor_parts(hero, registry, ability_mod(hero, "dex"))
    parts += feat_ac_parts(hero, registry)
    parts += effect_ac_parts(hero, now_s, ignore_magic)
    parts += floor_parts(hero, now_s, ignore_magic, parts)
    if pierce:
        parts = pierce_parts(hero, registry, parts)
    return parts


def armor_class(hero, registry, now_s=None, pierce=False, ignore_magic=False) -> int:
    parts = armor_class_parts(hero, registry, now_s, pierce, ignore_magic)
    return sum(value for _, value, _ in parts)


def weapon_ability_mod(hero, weapon) -> int:
    return ability_mod(hero, weapon_ability(hero, weapon))


def pact_blade(hero, weapon) -> bool:
    # Договор клинка (К6 К4): оружие ближнего боя колдуна -- оружие договора
    invocations = hero.sheet.feature_choices.get("eldritch_invocations", [])
    return weapon.kind == "melee" and "pact_of_the_blade" in invocations


def hero_training(hero, registry) -> SimpleNamespace:
    # владения доспехом и оружием героя (SRD 5.2, мультикласс): полный набор стартового класса
    # и урезанные наборы остальных; поля -- как у класса, чтобы weapon_proficient принял любой
    classes = hero.sheet.classes or []
    first = registry.get("class", hero.sheet.class_id)
    armor = list(first.armor_training)
    weapons = list(first.weapon_training)
    for entry in classes[1:]:
        if not registry.has("class", entry.class_id):
            continue
        extra = registry.get("class", entry.class_id).multiclass_training
        armor += [a for a in extra.armor if a not in armor]
        weapons += [w for w in extra.weapons if w not in weapons]
    return SimpleNamespace(
        armor_training=armor,
        weapon_training=weapons,
        weapon_training_properties=list(first.weapon_training_properties),
    )


def weapon_proficient(char_class, weapon, extra=()) -> bool:
    # extra: владения от умений героя (proficiency_extras): martial_weapons у Защитника
    if weapon.category in char_class.weapon_training:
        return True
    if weapon.category == "martial" and "martial_weapons" in extra:
        return True
    # воинское оружие с любым из свойств (плут)
    return weapon.category == "martial" and any(
        p in weapon.properties for p in char_class.weapon_training_properties
    )


def weapon_ability(hero, weapon) -> str:
    # характеристика оружия: та, чей модификатор берёт weapon_ability_mod; оружие договора --
    # Харизма, если она выше
    ability = "str"
    if "finesse" in weapon.properties:
        if ability_mod(hero, "str") < ability_mod(hero, "dex"):
            ability = "dex"
    elif weapon.kind == "ranged":
        ability = "dex"
    if pact_blade(hero, weapon) and ability_mod(hero, "cha") > ability_mod(hero, ability):
        return "cha"
    return ability


def attack_parts(hero, registry, weapon_id: str) -> list[tuple[str, int]]:
    weapon = registry.get("weapon", weapon_id)
    parts = [ability_part(hero, weapon_ability(hero, weapon))]
    if weapon_proficient(hero_training(hero, registry), weapon, proficiency_extras(hero, registry)):
        parts.append(("мастерство", proficiency(hero, registry)))
    for feat_id in hero.sheet.feats:
        if not registry.has("feat", feat_id):
            continue
        feat = registry.get("feat", feat_id)
        for effect in feat.effects:
            if effect.type != "modifier" or effect.target != "attack_roll":
                continue
            if effect.when == "ranged_weapon" and weapon.kind != "ranged":
                continue
            parts.append((feat.name, effect_amount(effect, hero, registry)))
    return parts


def attack_bonus(hero, registry, weapon_id: str) -> int:
    return sum(value for _, value in attack_parts(hero, registry, weapon_id))


def bare_off_hand(hero, registry, modifier: int) -> bool:
    # удар второй рукой: модификатор характеристики не прибавляется, если он не отрицательный и
    # нет стиля «Бой двумя оружиями»
    styled = any(e.when == "off_hand" for e in feat_effects(hero, registry, "weapon_damage"))
    return modifier >= 0 and not styled


def damage_parts(hero, registry, weapon_id: str, off_hand=False) -> list[tuple[str, int]]:
    weapon = registry.get("weapon", weapon_id)
    part = ability_part(hero, weapon_ability(hero, weapon))
    if off_hand and bare_off_hand(hero, registry, part[1]):
        return []
    return [part]


def damage_bonus(hero, registry, weapon_id: str, off_hand=False) -> int:
    bonus = weapon_ability_mod(hero, registry.get("weapon", weapon_id))
    if off_hand and bare_off_hand(hero, registry, bonus):
        return 0
    return bonus


def unarmed_attack(hero, registry) -> tuple[int, list, int, list]:
    # безоружный удар: (бонус атаки, слагаемые бонуса, урон, слагаемые урона); урон фиксированный,
    # 1 + Сила, не ниже 0; мастерство всегда
    parts = [ability_part(hero, "str"), ("мастерство", proficiency(hero, registry))]
    damage_parts = [("", 1), ability_part(hero, "str")]
    return sum(v for _, v in parts), parts, max(0, 1 + ability_mod(hero, "str")), damage_parts


def improvised_attack(hero) -> tuple[int, list]:
    # импровизированное оружие: Сила без мастерства; (бонус атаки и урона, слагаемые)
    part = ability_part(hero, "str")
    return part[1], [part]


def spell_save_dc(hero, registry, spell: str | None = None, class_id: str | None = None) -> int:
    ability = spellcasting_ability(hero, registry, spell, class_id)
    # Врождённое чародейство (К5 Ч3): Сл +1, пока действует
    innate = any(e.id == "innate_sorcery" for e in hero.creature.active_effects)
    return 8 + proficiency(hero, registry) + ability_mod(hero, ability) + int(innate)


def spell_attack_parts(hero, registry, spell: str | None = None) -> list[tuple[str, int]]:
    ability = spellcasting_ability(hero, registry, spell)
    return [ability_part(hero, ability), ("мастерство", proficiency(hero, registry))]


def spell_attack_bonus(hero, registry, spell: str | None = None) -> int:
    ability = spellcasting_ability(hero, registry, spell)
    return proficiency(hero, registry) + ability_mod(hero, ability)


def spell_slots_for(registry, progression: str, level: int) -> dict[int, int]:
    # таблицы spell_slots_full / spell_slots_half: ключ "уровень:круг" -> ячейки;
    # pact (колдун): pact_slots "уровень:count" и "уровень:circle" -> {круг: ячейки}
    if progression == "pact":
        rows = registry.get("table", "pact_slots").rows
        if f"{level}:count" not in rows:
            return {}
        return {rows[f"{level}:circle"]: rows[f"{level}:count"]}
    rows = registry.get("table", f"spell_slots_{progression}").rows
    result = {}
    for key, count in rows.items():
        row_level, circle = key.split(":")
        if int(row_level) == level:
            result[int(circle)] = count
    return result


def is_caster(hero, registry) -> bool:
    # хоть один класс героя -- заклинатель (К-мульти, КМ7)
    classes = hero.sheet.classes
    return any(registry.get("class", c.class_id).spellcasting is not None for c in classes)


def caster_classes(hero, registry, pact: bool) -> list[tuple[str, int]]:
    # (вид таблицы, уровень класса) заклинательских классов героя: договор или обычные
    result = []
    for entry in hero.sheet.classes:
        spellcasting = registry.get("class", entry.class_id).spellcasting
        if spellcasting is not None and (spellcasting.progression == "pact") == pact:
            result.append((spellcasting.progression, entry.level))
    return result


def regular_slots(hero, registry) -> dict[int, int]:
    # обычные ячейки (КМ10): один заклинательский класс -- его таблица на уровне класса; два и
    # больше -- общая таблица spell_slots_full на уровне заклинателя: полные уровни + половина
    # уровней половинного класса с округлением вверх (SRD 5.2, Multiclassing: Spell Slots)
    casters = caster_classes(hero, registry, pact=False)
    if len(casters) == 1:
        return spell_slots_for(registry, *casters[0])
    if not casters:
        return {}
    level = sum(lv if kind == "full" else -(-lv // 2) for kind, lv in casters)
    return spell_slots_for(registry, "full", level)


def pact_slots(hero, registry) -> dict[int, int]:
    # ячейки договора колдуна -- по уровню класса колдуна, отдельно от обычных (КМ2, КМ10)
    result = {}
    for kind, level in caster_classes(hero, registry, pact=True):
        result.update(spell_slots_for(registry, kind, level))
    return result


def is_pact_caster(hero, registry) -> bool:
    # основные ячейки героя -- ячейки договора: колдун без обычных ячеек (КМ2, КМ10)
    return not regular_slots(hero, registry) and bool(pact_slots(hero, registry))


def slot_pool_id(hero, registry, circle: int) -> str:
    # имя пула ячеек круга из основных ячеек героя: договор или обычный
    return pact_id(circle) if is_pact_caster(hero, registry) else slot_id(circle)


def spell_slots(hero, registry) -> dict[int, int]:
    # основные ячейки героя: обычные, а без них -- договора
    return regular_slots(hero, registry) or pact_slots(hero, registry)


def companion_due(hero, registry) -> bool:
    # герой с умением Зверь-спутник, у которого зверя нет
    return "beast_companion" in hero_feature_ids(hero, registry) and not hero.companions


# Защита без доспехов: второй раз от другого класса не даётся (SRD 5.2, мультикласс)
UNARMORED_DEFENSE = ("unarmored_defense", "monk_unarmored_defense")
# умения, которые каждый класс даёт заново (SRD 5.2): ПХ и экспертиза по строкам каждого класса
REPEATABLE = ("ability_score_improvement", "expertise")


def class_entry_features(entry, registry) -> list[str]:
    # умения класса и его подкласса до уровня этого класса
    tables = [registry.get("class", entry.class_id).features]
    if entry.subclass_id is not None and registry.has("subclass", entry.subclass_id):
        tables.append(registry.get("subclass", entry.subclass_id).features)
    return [row.feature for rows in tables for row in rows if row.level <= entry.level]


def species_traits(hero, registry) -> list[str]:
    if not registry.has("species", hero.sheet.species_id):
        return []
    return list(registry.get("species", hero.sheet.species_id).traits)


def hero_feature_levels(hero, registry) -> list[tuple[str, int]]:
    # умения героя с уровнем источника: класса/подкласса -- уровень этого класса (К-мульти, КМ6),
    # вида -- уровень персонажа; умение второго класса, уже данное первым, не повторяется (кроме
    # REPEATABLE)
    result: list[tuple[str, int]] = []
    seen: set[str] = set()  # умения прежних классов
    mine: set[str] = set()  # умения текущего класса: повтор строк внутри класса законен

    def add(feature_id: str, level: int) -> None:
        if feature_id in seen and feature_id not in REPEATABLE:
            return
        if feature_id in UNARMORED_DEFENSE and seen.intersection(UNARMORED_DEFENSE) - {feature_id}:
            return
        mine.add(feature_id)
        result.append((feature_id, level))

    sources = [(class_entry_features(e, registry), e.level) for e in hero.sheet.classes]
    sources.append((species_traits(hero, registry), hero.sheet.level))
    for feature_ids, level in sources:
        seen |= mine
        mine = set()
        for feature_id in feature_ids:
            add(feature_id, level)
    # вариант умения -- уровень умения-родителя (ключ feature_choices), иначе персонажа
    levels = dict(result)
    for key, options in hero.sheet.feature_choices.items():
        for option_id in options:
            if registry.has("feature", option_id):
                add(option_id, levels.get(key, hero.sheet.level))
    return result


def hero_feature_ids(hero, registry) -> list[str]:
    # умения класса/подкласса/вида по уровню их источника и выбранные варианты умений
    return [feature_id for feature_id, _ in hero_feature_levels(hero, registry)]


def hero_effect_levels(hero, registry) -> list[tuple[object, int]]:
    # эффекты умений с уровнем источника и эффекты черт (уровень персонажа)
    result = []
    for feature_id, level in hero_feature_levels(hero, registry):
        result += [(e, level) for e in registry.get("feature", feature_id).effects]
    for feat_id in hero.sheet.feats:
        if registry.has("feat", feat_id):
            result += [(e, hero.sheet.level) for e in registry.get("feat", feat_id).effects]
    return result


def hero_speed(hero, registry) -> int:
    # скорость вида + эффекты modifier/speed (Странствие); прибавка не действует в тяжёлом доспехе
    # (Быстрое движение); Движение без доспехов монаха -- только без доспеха и щита
    form = wild_shape.form_effect(hero)
    if form is not None:
        # Дикий облик: скорость зверя
        return int(form.params["speed"])
    speed = registry.get("species", hero.sheet.species_id).speed_ft
    for _, value in speed_bonuses(hero, registry):
        speed += value
    return speed


def speed_bonuses(hero, registry) -> list[tuple[str, int]]:
    # прибавки скорости от умений и черт: [(название, фт)]; в тяжёлом доспехе -- нет
    armor_id = hero.equipped.armor
    if armor_id is not None and registry.get("armor", armor_id).category == "heavy":
        return []
    result = []
    for source in hero_sources(hero, registry):
        for effect in source.effects:
            if effect.type != "modifier" or effect.target != "speed":
                continue
            if gear_fits(hero, effect.when):
                result.append((source.name, effect_value(hero, registry, source, effect)))
    return result


def effect_value(hero, registry, source, effect) -> int:
    # value_by_level (Движение без доспехов: 10 / 15 / 20) -- по уровню источника умения
    table = getattr(effect, "value_by_level", None)
    if table is None:
        return effect.value or 0
    level = dict(hero_feature_levels(hero, registry)).get(source.id, hero.sheet.level)
    return by_level(table, level)


def proficiency_extras(hero, registry) -> set[str]:
    # владения оружием и доспехами от умений героя (Защитник, Страж): martial_weapons,
    # medium_armor, heavy_armor
    targets = ("martial_weapons", "medium_armor", "heavy_armor")
    return {
        e.target for e in hero_effects(hero, registry)
        if e.type == "proficiency" and e.target in targets
    }


def armor_allowed(hero, registry, armor) -> bool:
    # доспех (не щит) по владению класса и умений героя
    if armor.category in hero_training(hero, registry).armor_training:
        return True
    return f"{armor.category}_armor" in proficiency_extras(hero, registry)


def hero_effects(hero, registry) -> list:
    # эффекты умений класса/подкласса/вида и черт героя
    effects = []
    for source in hero_sources(hero, registry):
        effects += source.effects
    return effects


def hero_sources(hero, registry) -> list:
    # умения класса/подкласса/вида и черты героя (модели с effects и name)
    sources = [registry.get("feature", f) for f in hero_feature_ids(hero, registry)]
    sources += [registry.get("feat", f) for f in hero.sheet.feats if registry.has("feat", f)]
    return sources


def by_level(table: dict[int, int], level: int) -> int:
    # значение по уровню героя: ближайший ключ не выше уровня (0, если такого нет)
    keys = [k for k in table if k <= level]
    if not keys:
        return 0
    return table[max(keys)]


def mastery_limit(hero, registry) -> int:
    # сколько видов оружия с мастерством у героя на его уровне
    char_class = registry.get("class", hero.sheet.class_id)
    if char_class.weapon_mastery_by_level is not None:
        return by_level(char_class.weapon_mastery_by_level, hero.sheet.level)
    return char_class.weapon_mastery_count


def class_circle(hero, registry, class_id: str | None = None) -> int:
    # высший круг заклинаний класса к подготовке и в книгу -- по таблице класса на уровне класса,
    # не по общим ячейкам (К-мульти, КМ12); class_id None -- стартовый класс
    class_id = class_id or hero.sheet.class_id
    spellcasting = registry.get("class", class_id).spellcasting
    if spellcasting is None:
        return 0
    slots = spell_slots_for(registry, spellcasting.progression, hero.sheet.class_level(class_id))
    return max(slots, default=0)


def prepared_limit(hero, registry, class_id: str | None = None) -> int | None:
    # сколько заклинаний класса можно подготовить на уровне класса (КМ12); None = без ограничения;
    # class_id None -- стартовый класс
    class_id = class_id or hero.sheet.class_id
    spellcasting = registry.get("class", class_id).spellcasting
    if spellcasting is None:
        return None
    if spellcasting.prepared_by_level is not None:
        return by_level(spellcasting.prepared_by_level, hero.sheet.class_level(class_id))
    return spellcasting.prepared


def class_cantrips(spellcasting, level: int) -> int:
    # заговоры класса на уровне героя: по таблице cantrips_by_level, иначе cantrips (None = 0)
    if spellcasting is None:
        return 0
    if spellcasting.cantrips_by_level is not None:
        return by_level(spellcasting.cantrips_by_level, level)
    return spellcasting.cantrips or 0


def cantrip_bonus(registry, feature_ids) -> int:
    # дополнительные заговоры от умений (Чудотворец: +1)
    total = 0
    for feature_id in feature_ids:
        for effect in registry.get("feature", feature_id).effects:
            if effect.type == "modifier" and effect.target == "cantrips":
                total += effect.value or 0
    return total


def cantrip_limit(hero, registry, class_id: str | None = None) -> int:
    # сколько заговоров класса знает герой на уровне класса (КМ12); class_id None -- стартовый
    class_id = class_id or hero.sheet.class_id
    spellcasting = registry.get("class", class_id).spellcasting
    base = class_cantrips(spellcasting, hero.sheet.class_level(class_id))
    return base + cantrip_bonus(registry, hero_feature_ids(hero, registry))


def spell_access_effects(hero, registry) -> list:
    # spell_access героя; с level -- только с этого уровня (Круг земли, 5 уровень)
    return [
        e for e, level in hero_effect_levels(hero, registry)
        if e.type == "spell_access" and (e.level is None or level >= e.level)
    ]


def always_prepared(hero, registry) -> list[str]:
    # заклинания, подготовленные всегда (Метка охотника у следопыта); в лимит не входят
    result = [e.spell for e in spell_access_effects(hero, registry) if e.spell is not None]
    # Книга теней (Договор тома, К6 П4): 3 заговора и 2 ритуала выбора колдуна
    # Магические открытия барда Знаний (К9.8) -- тоже выбор, всегда подготовлены
    for key in ("tome_cantrips", "tome_rituals", DISCOVERIES):
        result += hero.sheet.feature_choices.get(key, [])
    return result + [g.spell_id for g in hero.sheet.spells_always_prepared]


# Магические открытия (бард Знаний 6) и Магические тайны (бард 10): чужие списки (К9.8)
DISCOVERIES = "magical_discoveries"
SECRETS = "magical_secrets"
SECRET_LISTS = ("cleric", "druid", "wizard")


def on_class_list(hero, registry, class_id: str, spell) -> bool:
    # заклинание из списка класса; барду с Магическими тайнами -- и из списков жреца, друида,
    # волшебника
    if class_id in spell.classes:
        return True
    secrets = class_id == "bard" and SECRETS in hero_feature_ids(hero, registry)
    return secrets and any(c in spell.classes for c in SECRET_LISTS)


def free_cast_pool(hero, registry, spell_id: str) -> str | None:
    # пул бесплатных использований заклинания (favored_enemy для Метки охотника)
    for effect in spell_access_effects(hero, registry):
        if effect.spell == spell_id and effect.pool is not None:
            return effect.pool
    return None


def at_will_cast(hero, registry, spell_id: str) -> bool:
    # заклинание на себя без ячейки сколько угодно (Доспехи теней -> Доспехи мага)
    return any(
        effect.spell == spell_id and effect.at_will
        for effect in spell_access_effects(hero, registry)
    )


# пулы длинного отдыха, восстанавливаемые полностью (по имени или префиксу)
LONG_REST_FULL = ("hit_dice:", SLOT_PREFIX, PACT_PREFIX)


def resource_maxes(hero, registry) -> dict[str, int]:
    # максимумы пулов ресурсов героя: кости хитов, умения класса/вида/черт и ячейки заклинаний
    result = {}
    for entry in hero.sheet.classes:
        key = f"hit_dice:d{registry.get('class', entry.class_id).hit_die}"
        result[key] = result.get(key, 0) + entry.level
    for effect, level in hero_effect_levels(hero, registry):
        if effect.type == "resource" and effect.pool is not None:
            value = (effect.max or 0) + add_amount(hero, registry, effect.max_add, effect.class_id)
            if effect.max_add is not None:
                value = max(1, value)
            if effect.max_by_level is not None:
                value = by_level(effect.max_by_level, level)
            # общий пул двух классов (Канал божественности) -- наибольший максимум, не сумма
            result[effect.pool] = max(value, result.get(effect.pool, 0))
    for circle, count in regular_slots(hero, registry).items():
        result[slot_id(circle)] = count
    for circle, count in pact_slots(hero, registry).items():
        result[pact_id(circle)] = count
    return result
