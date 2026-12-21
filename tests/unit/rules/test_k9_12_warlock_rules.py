# К9.12 (docs/plan-k9.md, «К9.12 — критерии и тестовые сценарии», решения 5, 28, 29): колдун 6–10.
#   * Удача Тёмного (Исчадие 6, `dark_ones_own_luck`): пул = мод. Хар (не меньше 1), длинный отдых
#     возвращает; rules/dark_luck.apply: проваленная проверка/спасбросок с СЛ, где итог + 10 >= СЛ,
#     получает +1d10, заряд тратится и при неудаче (решение 28); вне боя -- checks.skill_check и
#     checks.saving_throw;
#   * Связь с покровителем (колдун 9, `contact_patron`): Связь с иным планом всегда подготовлена;
#   * Стойкость исчадия (Исчадие 10, `fiendish_resilience`, варианты fiendish_<тип>, без силового):
#     выбор в меню 10-го уровня, сопротивление типу;
#   * Воззвания 7 и 9 -- в меню колдуна (механики нет).
from types import SimpleNamespace

import pytest
from protocol_kit import ScriptedRng

from ai_dm.core.clock import GameClock
from ai_dm.devtools.grid_heroes import build_hero, fitting, pick
from ai_dm.game.sheet_text import feature_groups
from ai_dm.rules.checks import saving_throw, skill_check
from ai_dm.rules.damage import apply_damage
from ai_dm.rules.derived import (
    ability_mod,
    always_prepared,
    hero_feature_ids,
    saving_throw_bonus,
    skill_bonus,
)
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
)
from ai_dm.rules.rests import long_rest, short_rest
from ai_dm.state.hero import LevelChoices

LUCK = "dark_ones_own_luck"
CONTACT = "contact_patron"
RESILIENCE = "fiendish_resilience"
TYPES = (
    "acid", "bludgeoning", "cold", "fire", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
)
ABILITY = "wis"
SKILL = "arcana"
DC = 15


def option_of(damage_type):
    return f"fiendish_{damage_type}"


def warlock_at(registry, level, choice=None):
    hero = build_hero("warlock", level, registry)
    if choice is None:
        hero.sheet.feature_choices.pop(RESILIENCE, None)
    else:
        hero.sheet.feature_choices[RESILIENCE] = [option_of(choice)]
    return hero


def warlock_leveling_to(registry, level):
    hero = build_hero("warlock", level - 1, registry)
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def fill(hero, registry, choices, stop=None):
    # первые варианты до шага stop (не включая) или до конца; возвращает остановивший шаг
    key = next_choice(hero, registry, choices)
    while key is not None and key != stop:
        options = choice_options(hero, registry, key, choices)
        pick(choices, key, fitting(hero, key, options, registry))
        key = next_choice(hero, registry, choices)
    return key


def pool(hero):
    return hero.creature.resources[LUCK]


def all_ids(hero, registry):
    return [i for _, ids in feature_groups(hero, registry) for i in ids]


# --- Данные ---

def test_the_fiend_patron_gives_the_luck_at_six(registry):
    rows = registry.get("subclass", "fiend_patron").features
    assert [r.level for r in rows if r.feature == LUCK] == [6]


def test_the_fiend_patron_gives_the_resilience_at_ten(registry):
    rows = registry.get("subclass", "fiend_patron").features
    assert [r.level for r in rows if r.feature == RESILIENCE] == [10]


def test_the_warlock_class_gives_the_contact_at_nine(registry):
    rows = registry.get("class", "warlock").features
    assert [r.level for r in rows if r.feature == CONTACT] == [9]


def test_the_resilience_options_are_twelve_types_without_force(registry):
    options = registry.get("feature", RESILIENCE).options
    assert sorted(options) == sorted(option_of(t) for t in TYPES)
    assert option_of("force") not in options


def test_every_resilience_option_is_a_feature(registry):
    for damage_type in TYPES:
        assert registry.has("feature", option_of(damage_type))


def test_the_contact_gives_the_spell_and_a_long_rest_pool(registry):
    effects = registry.get("feature", CONTACT).effects
    assert any(e.type == "spell_access" and e.spell == "contact_other_plane" for e in effects)
    resource = next(e for e in effects if e.type == "resource")
    assert (resource.pool, resource.max) == (CONTACT, 1)


def test_the_luck_comes_at_six(registry):
    assert LUCK in hero_feature_ids(warlock_at(registry, 6), registry)
    assert LUCK not in hero_feature_ids(warlock_at(registry, 5), registry)


def test_the_contact_comes_at_nine(registry):
    assert CONTACT in hero_feature_ids(warlock_at(registry, 9), registry)
    assert CONTACT not in hero_feature_ids(warlock_at(registry, 8), registry)


def test_the_resilience_comes_at_ten(registry):
    assert RESILIENCE in hero_feature_ids(warlock_at(registry, 10, "fire"), registry)
    assert RESILIENCE not in hero_feature_ids(warlock_at(registry, 9), registry)


# --- Удача Тёмного: пул ---

def test_the_luck_pool_equals_the_charisma_modifier(registry):
    hero = warlock_at(registry, 6)
    assert ability_mod(hero, "cha") > 1
    assert pool(hero).max == ability_mod(hero, "cha")
    assert pool(hero).current == pool(hero).max


def test_the_luck_pool_is_at_least_one(registry):
    hero = build_hero("warlock", 5, registry)
    hero.sheet.abilities["cha"] = 8
    level_up(hero, registry)
    assert ability_mod(hero, "cha") < 1
    assert pool(hero).max == 1


def test_warlock_five_has_no_luck_pool(registry):
    assert LUCK not in warlock_at(registry, 5).creature.resources


def test_long_rest_restores_the_luck(registry, cfg):
    hero = warlock_at(registry, 6)
    pool(hero).current = 0
    long_rest(hero, registry, GameClock(), cfg)
    assert pool(hero).current == pool(hero).max


def test_short_rest_does_not_restore_the_luck(registry, cfg):
    hero = warlock_at(registry, 6)
    pool(hero).current = 0
    short_rest(hero, registry, ScriptedRng(), GameClock(), cfg)
    assert pool(hero).current == 0


# --- Удача Тёмного: спасбросок вне боя ---

def save(registry, hero, total, *more, dc=DC):
    # первая кость d20 подбирается так, чтобы итог до Удачи был total; more -- кости d10
    face = total - saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[face], d10=list(more))
    return saving_throw(hero, registry, rng, ABILITY, dc=dc), rng


def test_failed_save_gets_a_d10(registry):
    hero = warlock_at(registry, 6)
    result, _ = save(registry, hero, 8, 7)
    assert (result.outcome, result.total) == ("success", 15)


def test_rescued_save_spends_the_charge(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    save(registry, hero, 8, 7)
    assert pool(hero).current == before - 1


def test_rescued_save_log_names_the_luck(registry):
    result, _ = save(registry, warlock_at(registry, 6), 8, 7)
    assert "Удача Тёмного: +1d10 (7) = 15 → успех" in result.log.text


def test_save_that_still_fails_is_final_and_spends_the_charge(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, _ = save(registry, hero, 6, 3)
    assert (result.outcome, result.total) == ("fail", 9)
    assert pool(hero).current == before - 1
    assert "Удача Тёмного: +1d10 (3) = 9 → провал" in result.log.text


def test_save_exactly_ten_short_is_rescued_by_a_ten(registry):
    result, _ = save(registry, warlock_at(registry, 6), DC - 10, 10)
    assert (result.outcome, result.total) == ("success", DC)


def test_save_more_than_ten_short_does_not_use_the_luck(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, rng = save(registry, hero, DC - 11, 10)
    assert result.outcome == "fail"
    assert (pool(hero).current, rng.left("d10")) == (before, 1)


def test_successful_save_does_not_use_the_luck(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, rng = save(registry, hero, 16, 10)
    assert (result.outcome, pool(hero).current, rng.left("d10")) == ("success", before, 1)


def test_empty_pool_means_no_d10(registry):
    hero = warlock_at(registry, 6)
    pool(hero).current = 0
    result, rng = save(registry, hero, 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_warlock_five_has_no_luck(registry):
    result, rng = save(registry, warlock_at(registry, 5), 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_the_luck_is_rolled_once_per_roll(registry):
    hero = warlock_at(registry, 6)
    pool(hero).current = 2
    result, rng = save(registry, hero, 6, 3, 9)
    assert result.total == 9
    assert (pool(hero).current, rng.left("d10")) == (1, 1)


def test_the_last_charge_is_spent(registry):
    hero = warlock_at(registry, 6)
    pool(hero).current = 1
    result, _ = save(registry, hero, 8, 7)
    assert (result.outcome, pool(hero).current) == ("success", 0)


def test_the_luck_takes_exactly_one_charge(registry):
    hero = warlock_at(registry, 6)
    pool(hero).max = 3
    pool(hero).current = 3
    save(registry, hero, 8, 7)
    assert pool(hero).current == 2


def test_inspiration_goes_first_and_saves_the_luck(registry):
    hero = warlock_at(registry, 6)
    hero.heroic_inspiration = True
    before = pool(hero).current
    face = 8 - saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[face, 20], d10=[10])
    result = saving_throw(hero, registry, rng, ABILITY, dc=DC)
    assert result.outcome == "success"
    assert (hero.heroic_inspiration, pool(hero).current, rng.left("d10")) == (False, before, 1)


def test_the_luck_follows_a_failed_inspiration_reroll(registry):
    hero = warlock_at(registry, 6)
    hero.heroic_inspiration = True
    before = pool(hero).current
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[8 - bonus, 6 - bonus], d10=[10])
    result = saving_throw(hero, registry, rng, ABILITY, dc=DC)
    assert (result.outcome, result.total) == ("success", 16)
    assert (hero.heroic_inspiration, pool(hero).current) == (False, before - 1)


# --- Удача Тёмного: проверка характеристики вне боя ---

def check(registry, hero, total, *more, dc=DC):
    face = total - skill_bonus(hero, registry, SKILL)
    rng = ScriptedRng(d20=[face], d10=list(more))
    return skill_check(hero, registry, rng, SKILL, dc=dc), rng


def test_failed_check_gets_a_d10(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, _ = check(registry, hero, 8, 7)
    assert (result.outcome, result.total) == ("success", 15)
    assert pool(hero).current == before - 1
    assert "Удача Тёмного: +1d10 (7) = 15 → успех" in result.log.text


def test_check_that_still_fails_spends_the_charge(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, _ = check(registry, hero, 6, 3)
    assert (result.outcome, result.total) == ("fail", 9)
    assert pool(hero).current == before - 1


def test_check_more_than_ten_short_does_not_use_the_luck(registry):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    result, rng = check(registry, hero, DC - 11, 10)
    assert (result.outcome, pool(hero).current, rng.left("d10")) == ("fail", before, 1)


def test_successful_check_does_not_use_the_luck(registry):
    hero = warlock_at(registry, 6)
    result, rng = check(registry, hero, 16, 10)
    assert (result.outcome, rng.left("d10")) == ("success", 1)


def test_check_with_an_empty_pool_has_no_d10(registry):
    hero = warlock_at(registry, 6)
    pool(hero).current = 0
    result, rng = check(registry, hero, 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_warlock_five_check_has_no_luck(registry):
    result, rng = check(registry, warlock_at(registry, 5), 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_result_without_dc_is_returned_untouched(registry):
    from ai_dm.rules.dark_luck import apply

    hero = warlock_at(registry, 6)
    result = SimpleNamespace(outcome="fail", dc=None, natural=5, total=5)
    assert apply(hero, registry, ScriptedRng(d10=[10]), result) is result
    assert pool(hero).current == pool(hero).max


def test_the_luck_is_named_by_the_module_constants(registry):
    from ai_dm.rules import dark_luck

    assert (dark_luck.FEATURE, dark_luck.POOL) == (LUCK, LUCK)


# --- Связь с покровителем: заклинание подготовлено вне лимита ---

def test_contact_other_plane_is_always_prepared_at_nine(registry):
    hero = warlock_at(registry, 9)
    assert "contact_other_plane" in always_prepared(hero, registry)
    assert "contact_other_plane" not in hero.sheet.all_prepared()


def test_contact_other_plane_is_not_prepared_at_eight(registry):
    assert "contact_other_plane" not in always_prepared(warlock_at(registry, 8), registry)


def test_contact_other_plane_comes_with_any_patron(registry):
    hero = warlock_at(registry, 9)
    hero.sheet.primary.subclass_id = None
    assert CONTACT in hero_feature_ids(hero, registry)
    assert "contact_other_plane" in always_prepared(hero, registry)


def test_contact_pool_is_one_at_nine_and_absent_at_eight(registry):
    assert warlock_at(registry, 9).creature.resources[CONTACT].max == 1
    assert CONTACT not in warlock_at(registry, 8).creature.resources


def test_the_contact_module_names_the_feature_and_pool():
    from ai_dm.rules import contact_patron

    assert (contact_patron.FEATURE, contact_patron.POOL) == (CONTACT, CONTACT)


def test_contact_problem_is_empty_for_a_fresh_warlock_nine(registry):
    from ai_dm.rules import contact_patron

    spell = registry.get("spell", "contact_other_plane")
    assert contact_patron.problem(warlock_at(registry, 9), spell, 5, registry) is None


def test_contact_problem_without_the_feature(registry):
    from ai_dm.rules import contact_patron

    spell = registry.get("spell", "contact_other_plane")
    problem = contact_patron.problem(warlock_at(registry, 8), spell, 5, registry)
    assert problem[0] == "no_feature"


def test_contact_problem_with_an_empty_pool(registry):
    from ai_dm.rules import contact_patron

    hero = warlock_at(registry, 9)
    spell = registry.get("spell", "contact_other_plane")
    contact_patron.spend(hero)
    assert hero.creature.resources[CONTACT].current == 0
    assert contact_patron.problem(hero, spell, 5, registry)[0] == "no_contact_patron"


def test_contact_problem_for_another_spell(registry):
    from ai_dm.rules import contact_patron

    spell = registry.get("spell", "hex")
    problem = contact_patron.problem(warlock_at(registry, 9), spell, 1, registry)
    assert problem[0] == "bad_spell"


def test_long_rest_restores_the_contact(registry, cfg):
    hero = warlock_at(registry, 9)
    hero.creature.resources[CONTACT].current = 0
    long_rest(hero, registry, GameClock(), cfg)
    assert hero.creature.resources[CONTACT].current == 1


def test_short_rest_does_not_restore_the_contact(registry, cfg):
    hero = warlock_at(registry, 9)
    hero.creature.resources[CONTACT].current = 0
    short_rest(hero, registry, ScriptedRng(), GameClock(), cfg)
    assert hero.creature.resources[CONTACT].current == 0


# --- /sheet ---

def test_the_sheet_shows_the_luck_and_the_contact(registry):
    ids = all_ids(warlock_at(registry, 9, None), registry)
    assert CONTACT in ids
    assert LUCK in all_ids(warlock_at(registry, 6), registry)


def test_the_sheet_shows_the_chosen_type_under_the_resilience(registry):
    ids = all_ids(warlock_at(registry, 10, "radiant"), registry)
    assert ids[ids.index(RESILIENCE) + 1] == option_of("radiant")


# --- Стойкость исчадия: выбор на 10 уровне ---

def test_warlock_ten_is_asked_for_the_resilience(registry):
    hero, choices = warlock_leveling_to(registry, 10)
    assert fill(hero, registry, choices, stop=RESILIENCE) == RESILIENCE
    assert any(RESILIENCE in m for m in missing_choices(hero, registry, choices))


def test_the_resilience_menu_offers_twelve_types_without_force(registry):
    hero, choices = warlock_leveling_to(registry, 10)
    options = choice_options(hero, registry, RESILIENCE, choices)
    assert sorted(options) == sorted(option_of(t) for t in TYPES)


def test_the_resilience_pick_lands_in_feature_choices(registry):
    hero, choices = warlock_leveling_to(registry, 10)
    fill(hero, registry, choices, stop=RESILIENCE)
    choices.feature_choices[RESILIENCE] = [option_of("cold")]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices[RESILIENCE] == [option_of("cold")]


def test_force_is_rejected_for_the_resilience(registry):
    hero, choices = warlock_leveling_to(registry, 10)
    fill(hero, registry, choices, stop=RESILIENCE)
    choices.feature_choices[RESILIENCE] = [option_of("force")]
    assert any(code == "option_invalid" for code, _ in choice_errors(hero, registry, choices))


def test_warlock_nine_is_not_asked_for_the_resilience(registry):
    hero, choices = warlock_leveling_to(registry, 9)
    assert fill(hero, registry, choices, stop=RESILIENCE) is None


def test_warlock_eleven_is_not_asked_for_the_resilience_again(registry):
    hero, choices = warlock_leveling_to(registry, 11)
    assert fill(hero, registry, choices, stop=RESILIENCE) is None


# --- Стойкость исчадия: сопротивление (вне боя) ---

@pytest.mark.parametrize("damage_type", TYPES)
def test_the_chosen_type_is_halved(registry, damage_type):
    hero = warlock_at(registry, 10, damage_type)
    assert apply_damage(hero, 10, damage_type, registry).final == 5


@pytest.mark.parametrize("damage_type", TYPES)
def test_another_type_is_not_resisted(registry, damage_type):
    hero = warlock_at(registry, 10, "fire" if damage_type != "fire" else "cold")
    assert apply_damage(hero, 10, damage_type, registry).final == 10


def test_force_is_never_resisted(registry):
    assert apply_damage(warlock_at(registry, 10, "fire"), 10, "force", registry).final == 10


def test_the_resistance_follows_the_choice(registry):
    hero = warlock_at(registry, 10, "fire")
    hero.sheet.feature_choices[RESILIENCE] = [option_of("cold")]
    assert apply_damage(hero, 10, "fire", registry).final == 10
    assert apply_damage(hero, 10, "cold", registry).final == 5


def test_warlock_without_a_choice_has_no_resistance(registry):
    assert apply_damage(warlock_at(registry, 10), 10, "fire", registry).final == 10


def test_warlock_nine_has_no_resistance_even_with_a_choice(registry):
    assert apply_damage(warlock_at(registry, 9, "fire"), 10, "fire", registry).final == 10


def test_the_resistance_note_names_the_resilience(registry):
    notes = apply_damage(warlock_at(registry, 10, "fire"), 10, "fire", registry).notes
    assert any("Стойкость исчадия" in n for n in notes)


def test_resist_type_and_resistances_follow_the_choice(registry):
    from ai_dm.rules import fiendish_resilience

    hero = warlock_at(registry, 10, "thunder")
    assert fiendish_resilience.resist_type(hero, registry) == "thunder"
    assert fiendish_resilience.resistances(hero, registry) == ["thunder"]


def test_warlock_without_a_choice_has_an_empty_resistance_list(registry):
    from ai_dm.rules import fiendish_resilience

    hero = warlock_at(registry, 10)
    assert fiendish_resilience.resist_type(hero, registry) is None
    assert fiendish_resilience.resistances(hero, registry) == []


def test_a_creature_without_a_sheet_has_an_empty_resistance_list(registry):
    from ai_dm.rules import fiendish_resilience

    assert fiendish_resilience.resistances(SimpleNamespace(), registry) == []


def test_the_resilience_module_names_the_feature_and_prefix():
    from ai_dm.rules import fiendish_resilience

    assert (fiendish_resilience.FEATURE, fiendish_resilience.PREFIX) == (RESILIENCE, "fiendish_")


# --- Воззвания 7 и 9 в меню колдуна ---

@pytest.mark.parametrize("level", [7, 9])
def test_warlock_is_asked_for_an_invocation_at(registry, level):
    hero, choices = warlock_leveling_to(registry, level)
    assert fill(hero, registry, choices, stop="eldritch_invocations") == "eldritch_invocations"
    options = choice_options(hero, registry, "eldritch_invocations", choices)
    assert options
    assert not set(options) & set(hero.sheet.feature_choices["eldritch_invocations"])


@pytest.mark.parametrize("level", [7, 9])
def test_warlock_knows_one_more_invocation_at(registry, level):
    before = len(build_hero("warlock", level - 1, registry).sheet.feature_choices[
        "eldritch_invocations"])
    after = len(build_hero("warlock", level, registry).sheet.feature_choices[
        "eldritch_invocations"])
    assert after == before + 1
