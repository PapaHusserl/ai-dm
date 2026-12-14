from ai_dm.rules import rage
from ai_dm.rules.creatures import is_hero
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.modifiers.base import Modifier


def reckless_attacker(request) -> bool:
    # атака Силой варвара с Безрассудной атакой
    actor = request.actor
    # Жестокий удар (тег brutal) отказывается от этого преимущества
    if request.tags.get("brutal"):
        return False
    return bool(request.tags.get("strength")) and is_hero(actor) \
        and rage.has_flag(actor, rage.RECKLESS)


def reckless_target(request) -> bool:
    # атака по варвару с Безрассудной атакой
    target = request.target
    return target is not None and is_hero(target) and rage.has_flag(target, rage.RECKLESS)


def danger_sense(request, registry) -> bool:
    actor = request.actor
    if request.kind != "save" or request.ability != "dex" or not is_hero(actor):
        return False
    if rage.incapacitated(actor.creature):
        return False
    return "danger_sense" in hero_feature_ids(actor, registry)


class BarbarianSource:
    # Ярость: преимущество на проверки и спасброски Силы; Безрассудная атака: преимущество атакам
    # Силой (тег strength) и атакам по варвару; Чувство опасности: спасброски Ловкости
    id = "barbarian"

    def modifiers(self, request, registry) -> list[Modifier]:
        result = []
        if request.kind == "attack" and (reckless_attacker(request) or reckless_target(request)):
            result.append(Modifier(source=rage.RECKLESS, advantage=True))
        strength = request.kind in ("save", "check") and request.ability == "str"
        if strength and rage.raging(request.actor, registry):
            result.append(Modifier(source=rage.RAGE, advantage=True))
        if danger_sense(request, registry):
            result.append(Modifier(source="danger_sense", advantage=True))
        return result
