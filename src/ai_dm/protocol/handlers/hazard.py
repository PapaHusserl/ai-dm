from ai_dm.core.events import DomainEvent
from ai_dm.rules import divine
from ai_dm.rules.auto_flags import apply_events
from ai_dm.rules.checks import saving_throw
from ai_dm.rules.damage import HAZARD_BANDS, hazard_band, roll_hazard
from ai_dm.rules.death_saves import after_damage, is_stable, resolve_out_of_combat
from ai_dm.rules.hidden import TRAP_SOURCE
from ai_dm.state.creature import AppliedCondition, Expiry
from ai_dm.state.memory import add_entry


def hazard_aftermath(ctx, hazard):
    # хвост урона вне боя: без сознания, спасброски от смерти, вмешательство бога, смерть;
    # (строки ленты, hero_status, исход спасбросков от смерти)
    hero = ctx.hero
    now_s = ctx.bundle.world.clock.now_s
    log = []

    def intervene(target):
        # божественное вмешательство (+9) вместо смерти героя
        chapter = ctx.bundle.session.current_chapter
        chapter_id = "" if chapter is None else chapter.id
        scene = ctx.scene
        scene_id = "" if scene is None else scene.id
        return divine.try_intervention(
            target, ctx.bundle.world, ctx.rng, ctx.cfg, chapter_id, scene_id
        )

    after = after_damage(hero, hazard.damage, cause="hazard", now_s=now_s, intervene=intervene)
    if after in ("down", "failure"):
        if after == "down":
            log.append(f"{hero.name} падает без сознания")
        else:
            log.append(f"{hero.name} получает урон лёжа: провал спасброска от смерти")
        after, save_logs = resolve_out_of_combat(
            hero, ctx.registry, ctx.rng, now_s=now_s, cause="hazard", intervene=intervene
        )
        log += save_logs
        log.append(f"Спасброски от смерти вне боя: {after}")
    if after == "saved":
        god = ctx.bundle.world.pantheon[hero.divine.intervention_god]
        log.append(f"{god.name} вмешивается и спасает {hero.name}: 1 HP, бог ждёт услугу")
        add_entry(
            ctx.bundle, "favor", f"{god.name} спас {hero.name} от смерти", [hero.id, god.id]
        )
    if hero.status == "dead":
        event = DomainEvent(type="hero_died", data={"id": hero.id, "cause": "hazard", "by": None})
        apply_events(ctx.bundle.world, [event])
        ctx.events.append(event)
        log.append(f"{hero.name} погиб")
        return log, "dead", after
    return log, "stable" if is_stable(hero.creature) else "alive", after


def band_dc(dcs, band) -> int:
    # СЛ полосы уровня: один элемент -- на все полосы, четыре -- по HAZARD_BANDS
    return dcs[HAZARD_BANDS.index(band)] if len(dcs) > 1 else dcs[0]


def add_trap_condition(ctx, trap, band) -> None:
    # состояние из данных ловушки: с освобождением -- СЛ по полосе, иначе срок condition_s
    conditions = ctx.hero.creature.conditions
    source = f"{TRAP_SOURCE}{trap.id}"
    if any(c.id == trap.condition and c.source == source for c in conditions):
        return
    dc = None if trap.escape is None else band_dc(trap.escape.dc, band)
    expires = None
    if trap.condition_s is not None:
        expires = Expiry(kind="seconds", value=ctx.bundle.world.clock.now_s + trap.condition_s)
    conditions.append(AppliedCondition(id=trap.condition, source=source, expires=expires, dc=dc))


def spring(ctx, location, placed):
    # срабатывание ловушки по тяжести и СЛ полосы Hidden.level: (строки ленты, данные результата);
    # ловушка со сбросом -- found, иначе sprung
    hero = ctx.hero
    now_s = ctx.bundle.world.clock.now_s
    trap = ctx.registry.get("trap", placed.trap_id)
    level = location.hidden.level
    band = hazard_band(level)
    log = [f"Сработала ловушка: {trap.name}"]
    failed = trap.save is None
    if trap.save is not None:
        save = saving_throw(
            hero, ctx.registry, ctx.rng, trap.save.ability, dc=band_dc(trap.save.dc, band),
            now_s=now_s, party=ctx.bundle.heroes,
        )
        ctx.add_roll(save, hero.id, engine=True)
        log.append(save.log.text)
        failed = save.outcome == "fail"
    placed.state = "found" if trap.resets else "sprung"
    data = {"trap_id": placed.id, "failed_save": failed, "damage": 0}
    if failed and trap.condition is not None:
        add_trap_condition(ctx, trap, band)
    if trap.damage_type is not None and (failed or trap.save.half):
        hazard = roll_hazard(
            hero, trap.severity_by_level.get(band, trap.severity), trap.damage_type, ctx.registry,
            ctx.rng, failed_save=failed, half=not failed, now_s=now_s, level=level,
            ability=trap.save.ability if trap.save is not None else None,
        )
        log += [hazard.log.text, *hazard.damage.notes]
        tail, data["hero_status"], _ = hazard_aftermath(ctx, hazard)
        log += tail
        data["damage"] = hazard.damage.final
    return log, data
