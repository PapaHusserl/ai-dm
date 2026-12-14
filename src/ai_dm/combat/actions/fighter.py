from ai_dm.combat import mastery
from ai_dm.combat.actions import attack, rogue
from ai_dm.core.events import DomainEvent

# Мастер тактики (воин 9, решение 12 К8): свойство мастерства следующей атаки заменяется выбранным
TACTICS = {
    "push": "Мастер тактики — толчок", "sap": "Мастер тактики — ослабление",
    "slow": "Мастер тактики — замедление",
}


def action_surge(engine, ref, option) -> list[DomainEvent]:
    # Всплеск действий: заряд тратится, действие возвращается
    engine.creature(ref).resources["action_surge"].current -= 1
    engine.part(ref).turn.action = True
    engine.log(f"{engine.name(ref)}: Всплеск действий")
    return []


def cleave(engine, ref, option) -> list[DomainEvent]:
    # Рассечение: вторая атака тем же оружием по другой цели в зоне первой, без модификатора урона
    # (кроме отрицательного)
    flag = [e for e in engine.creature(ref).active_effects if e.id == "cleave_ready"][0]
    flag.params["used"] = True
    infos = [i for i in attack.attacks_of(engine, ref) if i.id == option.params["weapon"]]
    if not infos:
        return []
    info = infos[0]
    # неотрицательный модификатор обнуляется, отрицательный вычитается (SRD); бонус ярости остаётся
    rage = [part for part in info.damage_parts if part[0] == "Ярость"]
    rage_bonus = sum(value for _, value in rage)
    if info.damage_bonus - rage_bonus >= 0:
        info.damage_bonus = rage_bonus
        info.damage_parts = rage
    return attack.attack(engine, ref, option.params["target"], info)


def can_tactic(engine, ref) -> bool:
    # есть умение, метка не выбрана, есть атака оружием с мастерством
    if not rogue.has(engine, ref, "tactical_master"):
        return False
    if any(e.id == mastery.TACTIC for e in engine.creature(ref).active_effects):
        return False
    return any(mastery.mastery_of(engine, ref, i) for i in attack.attacks_of(engine, ref))


def tactic(engine, ref, option) -> list[DomainEvent]:
    chosen = option.params["mastery"]
    rogue.turn_flag(engine, ref, mastery.TACTIC, {"mastery": chosen})
    engine.log(f"{engine.name(ref)}: {TACTICS[chosen]} — следующая атака")
    return []


def heroic_warrior(engine, ref) -> None:
    # Героический воин (Чемпион 10): в начале хода в бою без вдохновения -- получить его
    if not rogue.has(engine, ref, "heroic_warrior"):
        return
    hero = engine.heroes[ref]
    if hero.heroic_inspiration:
        return
    hero.heroic_inspiration = True
    engine.log(f"{engine.name(ref)}: Героический воин — героическое вдохновение")
