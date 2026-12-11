from dataclasses import dataclass, field

from ai_dm.combat.zone_effects import silenced
from ai_dm.combat.zones import distance, range_band_ft
from ai_dm.core.events import DomainEvent
from ai_dm.rules.derived import always_prepared, spell_save_dc
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.rules.slots import spend_slot
from ai_dm.rules.spellcasting import effect_of, usable_circles
from ai_dm.state.creature import ActiveEffect

SPELL_ID = "hellish_rebuke"


@dataclass(frozen=True)
class ReactionPoint:
    # вопрос о реакции в чужой ход; не сохраняется в сейв (схема v24 без вида reaction)
    actor: str
    options: list[str] = field(default_factory=list)
    attacker: str | None = None
    kind: str = "reaction"
# флаг на герое-игроке: на удары отвечать Адским возмездием (решение 9: по умолчанию -- нет)
ACCEPT = "rebuke_ready"


def ready(engine, hero_ref, attacker_ref) -> bool:
    # реакция свободна, герой дееспособен и не в Тишине, заклинание подготовлено, обидчик в 60 фт.
    hero = engine.heroes.get(hero_ref)
    if hero is None or attacker_ref == hero_ref or not engine.part(hero_ref).turn.reaction:
        return False
    conditions = {c.id for c in with_implied(engine.creature(hero_ref))}
    if not engine.is_capable(hero_ref) or "incapacitated" in conditions:
        return False
    if silenced(engine, hero_ref) or engine.part(attacker_ref).status in ("dead", "fled"):
        return False
    if SPELL_ID not in list(hero.sheet.prepared_of()) + always_prepared(hero, engine.registry):
        return False
    spell = engine.registry.get("spell", SPELL_ID)
    zones = engine.state.zones
    steps = distance(zones, engine.part(hero_ref).zone_id, engine.part(attacker_ref).zone_id)
    return range_band_ft(steps) <= spell.range_ft


def accepts(engine, hero_ref) -> bool:
    return any(e.id == ACCEPT for e in engine.creature(hero_ref).active_effects)


def wants(engine, hero_ref, attacker_ref, circle) -> bool:
    # вопрос контроллеру героя (решение 6): «Возмездие? ячейка N / нет». Спрашивается контроллер
    # с react (сценарий тестов); авто-герой и герой без контроллера решают сами -- да; игрок
    # отвечает заранее переключателем, по умолчанию -- не отвечать (решение 9)
    from ai_dm.combat.controllers import EngineTactics

    controller = engine.controllers.get(hero_ref)
    react = getattr(controller, "react", None)
    if react is None:
        return controller is None or isinstance(controller, EngineTactics) or accepts(
            engine, hero_ref
        )
    point = ReactionPoint(
        actor=hero_ref, options=[f"{SPELL_ID}:{circle}", "keep"],
        attacker=attacker_ref,
    )
    return react(point) != "keep"


def toggle_options(engine, hero_ref) -> list:
    # ответ игрока заранее: ход врага идёт без игрока, поэтому вопрос -- переключатель в меню
    from ai_dm.combat.available import ActionOption

    hero = engine.heroes[hero_ref]
    if SPELL_ID not in list(hero.sheet.prepared_of()) + always_prepared(hero, engine.registry):
        return []
    word = "не отвечать" if accepts(engine, hero_ref) else "отвечать"
    return [
        ActionOption(
            id="rebuke_toggle", kind="rebuke_toggle", label=f"Адское возмездие: {word}",
            cost="free",
        )
    ]


def toggle(engine, hero_ref, option) -> list[DomainEvent]:
    creature = engine.creature(hero_ref)
    if accepts(engine, hero_ref):
        creature.active_effects = [e for e in creature.active_effects if e.id != ACCEPT]
        engine.log(f"{engine.name(hero_ref)}: Адское возмездие — не отвечать")
    else:
        creature.active_effects.append(ActiveEffect(id=ACCEPT, source=hero_ref, kind="flag"))
        engine.log(f"{engine.name(hero_ref)}: Адское возмездие — отвечать на удары")
    return []


def react(engine, hero_ref, attacker_ref, dealt) -> list[DomainEvent]:
    # Адское возмездие: герою нанесли урон атакой -- вопрос контроллеру (решение 6), низшей ячейкой;
    # спасбросок Лов обидчика, 2d10 огнём (+1d10 за круг выше), половина при успехе
    from ai_dm.combat.actions.attack import roll_damage, split_dice
    from ai_dm.combat.actions.cast_support import damage_on_save, scaled_dice

    if dealt.final <= 0 or not ready(engine, hero_ref, attacker_ref):
        return []
    hero = engine.heroes[hero_ref]
    spell = engine.registry.get("spell", SPELL_ID)
    circles = usable_circles(hero, spell)
    if not circles:
        return []
    circle = circles[0]
    if not wants(engine, hero_ref, attacker_ref, circle):
        return []
    spend_slot(hero.creature.resources, circle)
    engine.part(hero_ref).turn.reaction = False
    engine.log(f"  {engine.name(hero_ref)}: {spell.name} ({circle} круг) — "
               f"{engine.name(attacker_ref)} в зелёном пламени")
    effect = effect_of(spell, "damage")
    dice, bonus = split_dice(scaled_dice(spell, hero, effect, circle))
    rolled = roll_damage(
        engine, hero_ref, dice, bonus, False, label=f"Урон ({spell.name})",
        parts=[(spell.name, bonus)], damage_type=effect.damage_type,
    )
    dc = spell_save_dc(hero, engine.registry, SPELL_ID)
    saved = engine.save(attacker_ref, effect_of(spell, "save_effect").ability, dc).outcome
    pair = (hero_ref, attacker_ref)
    return damage_on_save(engine, pair, spell, rolled.total, saved == "success")
