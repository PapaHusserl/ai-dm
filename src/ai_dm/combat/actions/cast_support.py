from ai_dm.combat import downed
from ai_dm.combat.actions import metamagic
from ai_dm.combat.actions.attack import (
    attack_event,
    mark_damage,
    roll_attack,
    roll_damage,
    split_dice,
)
from ai_dm.core.events import DomainEvent
from ai_dm.rules import elemental_affinity, evasion
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import (
    ability_mod,
    hero_feature_ids,
    spell_attack_bonus,
    spell_attack_parts,
    spellcasting_ability,
)
from ai_dm.rules.spellcasting import effect_of, spell_seconds, upcast_dice, upcast_steps
from ai_dm.state.creature import Concentration, Expiry

# по кому бьют: боеспособные, лежащие и сдавшиеся (лежачего бить можно)
TARGETABLE = ("active", "down", "surrendered")


def with_variant(spell, variant):
    # выбранное значение EffectSpec.variants подставляется в эффект (тип урона или
    # характеристика): дальше заклинание читается как обычное
    effects = []
    for effect in spell.effects:
        # Превращение: зверь из меню, список не в данных, а по уровню цели (К9.5)
        if effect.variants or effect.type == "polymorph":
            fields = {
                "modifier": "ability", "size": "mode", "conjure": "resource",
                "polymorph": "resource",
            }
            field = fields.get(effect.type, "damage_type")
            effect = effect.model_copy(update={field: variant, "variants": []})
        effects.append(effect)
    return spell.model_copy(update={"effects": effects})


def scaled_dice(spell, hero, effect, circle) -> str:
    # заговоры растут с уровнем героя, заклинания -- с кругом ячейки
    dice = effect.dice
    if spell.cantrip_scaling is not None:
        for level in sorted(spell.cantrip_scaling):
            if level <= hero.sheet.level:
                dice = spell.cantrip_scaling[level]
    steps = upcast_steps(spell, circle)
    if steps > 0 and spell.upcast.per_slot_level.dice is not None:
        dice = upcast_dice(dice, spell.upcast.per_slot_level.dice, steps)
    return dice


def hold_concentration(engine, ref, spell, circle) -> None:
    # новая концентрация сбрасывает прежнюю; срок -- по часам мира
    caster = engine.creature(ref)
    if caster.concentration is not None:
        # BACKLOG 304: прежнее заклинание кончается со строкой лога
        old = caster.concentration.spell_id
        if engine.registry.has("spell", old):
            engine.log(f"  {engine.registry.get('spell', old).name} кончается")
        end_concentration(caster)
        engine.drop_concentration_effects(ref)
    until_s = None
    seconds = spell_seconds(spell, circle)
    if seconds is not None:
        until_s = engine.world.clock.now_s + seconds
    caster.concentration = Concentration(spell_id=spell.id, circle=circle, until_s=until_s)


def fits_type(engine, ref, spell) -> bool:
    # цель подходит по типу существа (BACKLOG 308): герой и спутник -- гуманоиды, монстр без
    # типа -- любой
    if not spell.target_types:
        return True
    kind = engine.monster(ref).creature_type if engine.monster_of(ref) else "humanoid"
    return not kind or kind in spell.target_types


def spell_expiry(engine, ref, spell) -> Expiry | None:
    # срок эффекта на цели: концентрация заклинателя либо часы мира
    if spell.concentration:
        return Expiry(kind="concentration", owner=ref)
    if spell.duration_s is not None:
        return Expiry(kind="seconds", value=engine.world.clock.now_s + spell.duration_s)
    return None


def condition_expiry(engine, ref, spell) -> Expiry:
    # состояние от заклинания: концентрация; мгновенное -- до конца следующего хода заклинателя;
    # иначе раунды боя
    if spell.concentration:
        return Expiry(kind="concentration", owner=ref)
    if spell.duration_s is None:
        return Expiry(kind="end_of_turn", value=1, owner=ref)
    return Expiry(kind="rounds", value=spell.duration_s // engine.cfg.time.round_s)


def affinity_parts(engine, ref, damage_type) -> list[tuple[str, int]]:
    # Родство со стихией (К9.11): + мод. Хар к броску урона заклинания выбранного типа
    if not engine.is_hero(ref):
        return []
    return elemental_affinity.bonus(engine.heroes[ref], engine.registry, damage_type)


def is_evoker(engine, ref, spell, feature) -> bool:
    # заклинание воплощения у героя с умением Воплотителя (К9.13)
    return (
        engine.is_hero(ref) and spell.school == "evocation"
        and feature in hero_feature_ids(engine.heroes[ref], engine.registry)
    )


def evocation_parts(engine, ref, spell) -> list[tuple[str, int]]:
    # Усиленное воплощение (Воплотитель 10): + мод. Инт к одному броску урона заклинания
    # воплощения волшебника
    if "wizard" not in spell.classes or not is_evoker(engine, ref, spell, "empowered_evocation"):
        return []
    bonus = ability_mod(engine.heroes[ref], "int")
    return [("Усиленное воплощение", bonus)] if bonus > 0 else []


def sculpted(engine, ref, spell, circle, covered_refs) -> list[str]:
    # Лепка заклинаний (Воплотитель 6): союзники в области (до 1 + круг) не задеты
    if not is_evoker(engine, ref, spell, "sculpt_spells"):
        return []
    side = engine.part(ref).side
    return [one for one in covered_refs if engine.part(one).side == side][:1 + circle]


def is_potent(engine, hero, spell) -> bool:
    # Мощный заговор Воплотителя: половина урона заговора при успешном спасброске или промахе
    return spell.level == 0 and "potent_cantrip" in hero_feature_ids(hero, engine.registry)


def roll_spell_attack(engine, ref, spell, target_ref):
    # бросок атаки заклинанием; дальнобойная при враге рядом -- с помехой
    hero = engine.heroes[ref]
    base_adv = "normal"
    base_note = ""
    near = spell.range_kind == "ranged" and engine.enemy_nearby(ref)
    innate = any(e.id == "innate_sorcery" for e in hero.creature.active_effects)
    if near and not innate:
        base_adv = "disadvantage"
        base_note = "враг рядом"
    elif innate and not near:
        # Врождённое чародейство (К5 Ч3): атаки заклинаниями с преимуществом
        base_adv = "advantage"
        base_note = "врождённое чародейство"
    result = roll_attack(
        engine, ref, target_ref, spell_attack_bonus(hero, engine.registry, spell.id), base_adv,
        spell.name, spell_attack_parts(hero, engine.registry, spell.id), base_note=base_note,
        ability=spellcasting_ability(hero, engine.registry, spell.id),
    )
    if result.outcome == "miss" and metamagic.uses(engine, ref, "seeking_spell"):
        # Ищущее заклинание: промах -- бросок атаки заново, берётся новый
        engine.log("  Ищущее заклинание: бросок заново")
        result = roll_attack(
            engine, ref, target_ref, spell_attack_bonus(hero, engine.registry, spell.id), base_adv,
            spell.name, spell_attack_parts(hero, engine.registry, spell.id), base_note=base_note,
        ability=spellcasting_ability(hero, engine.registry, spell.id),
        )
    return result


def hit_damage(engine, pair, spell, damage, crit):
    # урон атаки заклинанием; pair = (заклинатель, цель); damage = (кости, тип урона, половина:
    # Мощный заговор при промахе)
    # локальный импорт: warlock -> cast_effects -> этот модуль
    from ai_dm.combat.actions import blessed, warlock

    ref, target_ref = pair
    dice, bonus = split_dice(damage[0])
    parts = [(spell.name, bonus)] + warlock.cantrip_bonus(engine, ref, spell)
    parts += blessed.potent_bonus(engine, ref, spell) + affinity_parts(engine, ref, damage[1])
    parts += evocation_parts(engine, ref, spell)
    bonus = sum(value for _, value in parts)
    rolled = roll_damage(
        engine, ref, dice, bonus, crit, label=f"Урон ({spell.name})",
        parts=parts, damage_type=damage[1],
        empowered=metamagic.uses(engine, ref, "empowered_spell"),
    )
    total = rolled.total
    if damage[2]:
        total //= 2
    dealt = engine.damage(target_ref, total, damage[1])
    dealt = mark_damage(engine, ref, target_ref, crit, dealt)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    return dealt


def damage_on_save(engine, pair, spell, total, saved) -> list[DomainEvent]:
    # урон заклинания со спасброском: успех -- половина (mode half, Мощный заговор) или ничего
    ref, target_ref = pair
    save = effect_of(spell, "save_effect")
    damage_type = effect_of(spell, "damage").damage_type
    half = save.mode == "half" or is_potent(engine, engine.heroes[ref], spell)
    amount = evasion.in_combat(engine, target_ref, save.ability, total, saved, half)
    dealt = engine.damage(target_ref, amount, damage_type)
    engine.log_notes(dealt)
    engine.log(f"  {engine.name(target_ref)}: {engine.hp_text(target_ref)}")
    events = [attack_event(ref, target_ref, spell.id, "spell", "auto", dealt.final)]
    return events + downed.after_damage(engine, target_ref, dealt, ref)
