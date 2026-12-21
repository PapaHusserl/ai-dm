from ai_dm.rules import countercharm, dark_luck, indomitable, paladin_aura, tactical_mind
from ai_dm.rules.derived import (
    saving_throw_bonus,
    saving_throw_parts,
    skill_ability,
    skill_bonus,
    skill_parts,
)
from ai_dm.rules.roll_pipeline import RollRequest, roll


def dc_for_category(category: str, registry) -> int:
    rows = registry.get("table", "dc").rows
    if category not in rows:
        raise ValueError(f"неизвестная категория сложности: {category!r}")
    return rows[category]


def pick_dc(category, dc, registry) -> int:
    # ровно одно из двух: категория или явная СЛ
    if (category is None) == (dc is None):
        raise ValueError("нужна ровно одна из двух: category или dc")
    if category is not None:
        return dc_for_category(category, registry)
    return dc


def skill_check(
    hero, registry, rng, skill, category=None, *, dc=None, tags=None,
    modifiers=None, rerollers=None, now_s=None, base_adv="normal", base_adv_label="",
):
    dc = pick_dc(category, dc, registry)
    request = RollRequest(
        kind="check",
        actor=hero,
        actor_id=hero.id,
        ability=skill_ability(hero, registry, skill),
        skill=skill,
        tags=tags or {},
        base_adv=base_adv,
        base_adv_label=base_adv_label,
        bonus=skill_bonus(hero, registry, skill),
        bonus_parts=skill_parts(hero, registry, skill),
        dc=dc,
        now_s=now_s,
    )
    result = roll(request, rng, registry, modifiers=modifiers, rerollers=rerollers)
    result = tactical_mind.apply(hero, registry, rng, result)
    return dark_luck.apply(hero, registry, rng, result)


def saving_throw(
    hero, registry, rng, ability, category=None, *, dc=None, tags=None,
    modifiers=None, rerollers=None, now_s=None, party=None, against=(),
):
    # party -- остальные герои партии: Аура защиты паладина вне боя (решение 16 К8);
    # against -- состояния, которые накладывает провал (Контрочарование барда, К9.8)
    dc = pick_dc(category, dc, registry)
    aura = None if party is None else paladin_aura.party_bonus(hero, party, registry)
    request = RollRequest(
        kind="save",
        actor=hero,
        actor_id=hero.id,
        ability=ability,
        tags=tags or {},
        bonus=saving_throw_bonus(hero, registry, ability, aura),
        bonus_parts=saving_throw_parts(hero, registry, ability, aura),
        dc=dc,
        now_s=now_s,
    )
    result = roll(request, rng, registry, modifiers=modifiers, rerollers=rerollers)
    bard = countercharm.outside_bard(hero, party, registry, result, against)
    if bard is not None:
        again = request.model_copy(update=countercharm.ADVANTAGE)
        second = roll(again, rng, registry, modifiers=modifiers, rerollers=rerollers)
        result = countercharm.joined(result, second, bard.name)
    result = indomitable.apply(hero, registry, rng, result)
    return dark_luck.apply(hero, registry, rng, result)
