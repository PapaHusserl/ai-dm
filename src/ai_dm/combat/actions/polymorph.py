from fractions import Fraction

from ai_dm.combat.actions import druid
from ai_dm.combat.actions.cast_support import hold_concentration
from ai_dm.core.events import DomainEvent
from ai_dm.rules import wild_shape
from ai_dm.rules.derived import spell_save_dc
from ai_dm.rules.spellcasting import effect_of
from ai_dm.state.creature import ActiveEffect, Expiry

# Превращение (К9.5, решение 7): себя или союзника-героя -- без спасброска, зверь из меню (ПО не
# выше уровня цели), облик как Дикий облик (rules/wild_shape.py, id "polymorph") + временные хиты
# = хиты зверя. Врага -- спасбросок Мдр, провал: самый слабый зверь с ПО не выше его ПО; статблок
# участника подменяется (monster_id), прежний -- в метке beast_form. Временные хиты кончились
# или концентрация снята -- облик спадает.

EFFECT = wild_shape.POLYMORPH
MONSTER_KIND = "beast_form"


def beasts(registry, cap) -> list:
    # звери с ПО не выше cap: от слабого к сильному
    found = [
        m for m in (registry.get("monster", i) for i in registry.ids("monster"))
        if m.creature_type == "beast" and m.summon is None and Fraction(m.cr) <= cap
    ]
    return sorted(found, key=lambda m: (Fraction(m.cr), m.hp, m.id))


def beast_choices(engine, target) -> list[str]:
    # меню зверей -- только для героя-цели
    if target not in engine.heroes:
        return []
    cap = Fraction(engine.heroes[target].sheet.level)
    return [m.id for m in beasts(engine.registry, cap)]


def weakest(engine, target):
    found = beasts(engine.registry, Fraction(engine.monster(target).cr))
    return found[0] if found else None


def true_form(engine, ref):
    # метка подменённого статблока врага или None
    for effect in engine.creature(ref).active_effects:
        if effect.kind == MONSTER_KIND:
            return effect
    return None


def original_id(engine, ref) -> str:
    # статблок существа до Превращения (тип существа остаётся прежним)
    effect = true_form(engine, ref)
    return engine.part(ref).monster_id if effect is None else effect.params["original"]


def targets(engine, ref, spell) -> list[str]:
    from ai_dm.combat.actions.cast import ally_refs, enemy_refs

    allies = [
        a for a in ally_refs(engine, ref, spell)
        if a in engine.heroes and not druid.in_form(engine, a)
    ]
    foes = [
        t for t in enemy_refs(engine, ref, spell)
        if engine.part(t).status == "active" and engine.monster_of(t)
        and true_form(engine, t) is None and weakest(engine, t) is not None
    ]
    return allies + foes


def cast_polymorph(engine, ref, spell, target, circle) -> list[DomainEvent]:
    hold_concentration(engine, ref, spell, circle)
    engine.log(f"{engine.name(ref)}: {spell.name} → {engine.name(target)}")
    if target in engine.heroes:
        beast_id = effect_of(spell, "polymorph").resource or beast_choices(engine, target)[0]
        shape_hero(engine, ref, target, engine.registry.get("monster", beast_id))
        return []
    dc = spell_save_dc(engine.heroes[ref], engine.registry, spell.id)
    if engine.save(target, effect_of(spell, "save_effect").ability, dc).outcome == "success":
        engine.log(f"  {engine.name(target)} сохраняет облик")
        return []
    shape_monster(engine, ref, target, weakest(engine, target))
    return []


def shape_hero(engine, caster, target, monster) -> None:
    creature = engine.creature(target)
    creature.active_effects.append(wild_shape.make_polymorph(monster, caster))
    creature.hp_temp = monster.hp
    creature.hp_temp_expires = None
    engine.log(
        f"  {engine.name(target)}: {monster.name} (КД {monster.ac}, временные хиты {monster.hp})"
    )


def shape_monster(engine, caster, target, monster) -> None:
    creature = engine.creature(target)
    part = engine.part(target)
    creature.active_effects.append(
        ActiveEffect(
            id=EFFECT, source=caster, kind=MONSTER_KIND,
            params={"original": part.monster_id, "name": monster.name},
            expires=Expiry(kind="concentration", owner=caster),
        )
    )
    part.monster_id = monster.id
    creature.hp_temp = monster.hp
    creature.hp_temp_expires = None
    engine.log(f"  {engine.name(target)} становится: {monster.name} (временные хиты {monster.hp})")


def revert(engine, ref, effect, reason) -> None:
    creature = engine.creature(ref)
    engine.part(ref).monster_id = effect.params["original"]
    creature.active_effects.remove(effect)
    creature.hp_temp = 0
    engine.log(f"  {engine.name(ref)}: Превращение ({effect.params['name']}) кончается — {reason}")


def check(engine, ref) -> None:
    # после урона: у врага кончились временные хиты -- облик спадает, концентрация кончается
    effect = true_form(engine, ref)
    if effect is None or engine.creature(ref).hp_temp > 0:
        return
    revert(engine, ref, effect, "временные хиты кончились")
    druid.polymorph_ended(engine, effect.source)


def release(engine, owner_ref) -> None:
    # концентрация заклинателя кончилась: облики его Превращения спадают
    for ref, creature in engine.all_creatures():
        for effect in list(creature.active_effects):
            if effect.id != EFFECT or effect.source != owner_ref:
                continue
            if effect.kind == MONSTER_KIND:
                revert(engine, ref, effect, "концентрация снята")
            elif effect.kind == "form":
                creature.active_effects.remove(effect)
                creature.hp_temp = 0
                engine.log(
                    f"  {engine.name(ref)}: Превращение ({effect.params['name']}) кончается"
                )
