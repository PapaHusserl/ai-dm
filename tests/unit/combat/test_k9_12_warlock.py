# К9.12 (docs/plan-k9.md, «К9.12 — критерии и тестовые сценарии», решения 5, 28, 29) в бою:
#   * Удача Тёмного (Исчадие 6): engine.save героя -- проваленный спасбросок с СЛ, где итог + 10 >=
#     СЛ, получает +1d10, заряд тратится и при неудаче, строка в логе боя; после вдохновения;
#   * Стойкость исчадия (Исчадие 10): сопротивление выбранному типу в engine.damage;
#   * Связь с покровителем (колдун 9): сотворение 1 мин -- в боевом меню заклинания нет.
import pytest
from combat_kit import ScriptedRng, creature, make_engine, mon, option_ids

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import saving_throw_bonus

LUCK = "dark_ones_own_luck"
RESILIENCE = "fiendish_resilience"
TYPES = (
    "acid", "bludgeoning", "cold", "fire", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
)
ABILITY = "wis"
DC = 15


def warlock_at(registry, level, choice=None):
    hero = build_hero("warlock", level, registry)
    if choice is None:
        hero.sheet.feature_choices.pop(RESILIENCE, None)
    else:
        hero.sheet.feature_choices[RESILIENCE] = [f"fiendish_{choice}"]
    return hero


def duel(registry, cfg, hero, rng=None):
    engine = make_engine(
        registry, cfg, heroes=[hero], rng=rng, monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "goblin_1").hp_current = 100
    return engine


def log_text(engine):
    return "\n".join(engine.state.log)


def pool(hero):
    return hero.creature.resources[LUCK]


# --- Удача Тёмного в бою (engine.save) ---

def engine_save(registry, cfg, hero, total, *more, dc=DC):
    # первая кость d20 подбирается так, чтобы итог до Удачи был total; more -- кости d10
    face = total - saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[face], d10=list(more))
    engine = duel(registry, cfg, hero, rng)
    return engine, engine.save("hero", ABILITY, dc), rng


def test_combat_failed_save_gets_a_d10(registry, cfg):
    _, result, _ = engine_save(registry, cfg, warlock_at(registry, 6), 8, 7)
    assert (result.outcome, result.total) == ("success", 15)


def test_combat_rescued_save_spends_the_charge(registry, cfg):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    engine_save(registry, cfg, hero, 8, 7)
    assert pool(hero).current == before - 1


def test_combat_rescued_save_is_logged(registry, cfg):
    engine, _, _ = engine_save(registry, cfg, warlock_at(registry, 6), 8, 7)
    assert "Удача Тёмного: +1d10 (7) = 15 → успех" in log_text(engine)


def test_combat_save_that_still_fails_is_final_and_spends_the_charge(registry, cfg):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    engine, result, _ = engine_save(registry, cfg, hero, 6, 3)
    assert (result.outcome, result.total) == ("fail", 9)
    assert pool(hero).current == before - 1
    assert "Удача Тёмного: +1d10 (3) = 9 → провал" in log_text(engine)


def test_combat_save_more_than_ten_short_does_not_use_the_luck(registry, cfg):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    _, result, rng = engine_save(registry, cfg, hero, DC - 11, 10)
    assert result.outcome == "fail"
    assert (pool(hero).current, rng.left("d10")) == (before, 1)


def test_combat_successful_save_does_not_use_the_luck(registry, cfg):
    hero = warlock_at(registry, 6)
    before = pool(hero).current
    _, result, rng = engine_save(registry, cfg, hero, 16, 10)
    assert (result.outcome, pool(hero).current, rng.left("d10")) == ("success", before, 1)


def test_combat_empty_pool_means_no_d10(registry, cfg):
    hero = warlock_at(registry, 6)
    pool(hero).current = 0
    _, result, rng = engine_save(registry, cfg, hero, 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_combat_warlock_five_has_no_luck(registry, cfg):
    _, result, rng = engine_save(registry, cfg, warlock_at(registry, 5), 8, 10)
    assert (result.outcome, rng.left("d10")) == ("fail", 1)


def test_combat_the_luck_is_rolled_once_per_save(registry, cfg):
    hero = warlock_at(registry, 6)
    pool(hero).current = 2
    _, result, rng = engine_save(registry, cfg, hero, 6, 3, 9)
    assert result.total == 9
    assert (pool(hero).current, rng.left("d10")) == (1, 1)


def test_combat_monster_save_is_not_touched(registry, cfg):
    hero = warlock_at(registry, 6)
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[1], d10=[10]))
    result = engine.save("goblin_1", "wis", 30)
    assert result.outcome == "fail"
    assert pool(hero).current == pool(hero).max


def test_combat_inspiration_goes_first_and_saves_the_luck(registry, cfg):
    hero = warlock_at(registry, 6)
    hero.heroic_inspiration = True
    before = pool(hero).current
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[8 - bonus, 20], d10=[10]))
    result = engine.save("hero", ABILITY, DC)
    assert result.outcome == "success"
    assert (hero.heroic_inspiration, pool(hero).current) == (False, before)


def test_combat_the_luck_follows_a_failed_inspiration_reroll(registry, cfg):
    hero = warlock_at(registry, 6)
    hero.heroic_inspiration = True
    before = pool(hero).current
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[8 - bonus, 6 - bonus], d10=[10])
    result = duel(registry, cfg, hero, rng).save("hero", ABILITY, DC)
    assert (result.outcome, result.total) == ("success", 16)
    assert (hero.heroic_inspiration, pool(hero).current) == (False, before - 1)


# --- Стойкость исчадия: сопротивление в бою ---

def ward(registry, cfg, level=10, choice="fire"):
    return duel(registry, cfg, warlock_at(registry, level, choice), ScriptedRng())


@pytest.mark.parametrize("damage_type", TYPES)
def test_the_chosen_type_is_halved_in_combat(registry, cfg, damage_type):
    engine = ward(registry, cfg, choice=damage_type)
    assert engine.damage("hero", 10, damage_type).final == 5


@pytest.mark.parametrize("damage_type", TYPES)
def test_another_type_is_not_resisted_in_combat(registry, cfg, damage_type):
    engine = ward(registry, cfg, choice="fire" if damage_type != "fire" else "cold")
    assert engine.damage("hero", 10, damage_type).final == 10


def test_warlock_nine_has_no_resistance_in_combat(registry, cfg):
    assert ward(registry, cfg, level=9).damage("hero", 10, "fire").final == 10


def test_old_warlock_without_a_choice_has_no_resistance_in_combat(registry, cfg):
    assert ward(registry, cfg, choice=None).damage("hero", 10, "fire").final == 10


def test_the_monster_resistance_is_not_given_to_the_hero_by_the_choice(registry, cfg):
    engine = ward(registry, cfg, choice="fire")
    assert engine.damage("goblin_1", 10, "fire").final == 10


# --- Связь с покровителем: в бою пункта нет ---

def test_contact_other_plane_is_not_in_the_combat_menu(registry, cfg):
    engine = ward(registry, cfg, level=9, choice=None)
    assert not [i for i in option_ids(engine, "hero") if "contact_other_plane" in i]
