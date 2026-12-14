# Шаг К8.4 (docs/plan-k8.md, «Тестовые сценарии» К8.4; решения 11-12): воин 6-10 в бою.
#   * Несгибаемость (9): engine.save героя -- переброс проваленного спасброска с прибавкой уровня
#     воина, один заряд до длинного отдыха; после вдохновения;
#   * Мастер тактики (9): бесплатные пункты tactical_master:push|sap|slow до атаки, на одну
#     следующую атаку оружием с выбранным мастерством; метка героя id tactical_master
#     (params.mastery) снимается после попадания и промаха;
#   * Героический воин (Чемпион 10): в начале хода в бою без вдохновения герой его получает.
from combat_kit import (
    ScriptedRng,
    creature,
    give_weapon,
    hp,
    make_engine,
    make_fighter,
    mon,
    part,
    set_hp,
)

from ai_dm.rules.derived import saving_throw_bonus
from ai_dm.rules.progression import sync_resources
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND
from ai_dm.ui.menu_rows import RANK_BY_KIND

ABILITY = "wis"
DC = 15
LONGSWORD = "attack:longsword:goblin_1"
GREATSWORD = "attack:greatsword:goblin_1"
MASTER_IDS = ["tactical_master:push", "tactical_master:sap", "tactical_master:slow"]


def fighter_at(registry, level, subclass=None):
    hero = make_fighter(registry)
    hero.sheet.primary.level = level
    hero.sheet.primary.subclass_id = subclass
    sync_resources(hero, registry)
    return hero


def duel(registry, cfg, hero, rng=None):
    engine = make_engine(
        registry, cfg, heroes=[hero], rng=rng, monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "goblin_1").hp_max = 40
    set_hp(engine, "goblin_1", 40)
    return engine


def log_text(engine):
    return "\n".join(engine.state.log)


def effects(engine, ref, effect_id):
    return [e for e in creature(engine, ref).active_effects if e.id == effect_id]


def of_kind(engine, kind):
    return [o for o in engine.available_actions("hero") if o.kind == kind]


def pool(hero):
    return hero.creature.resources["indomitable"]


def test_tactical_master_kind_is_in_the_menu_tables():
    assert "tactical_master" in CATEGORY_BY_KIND
    assert "tactical_master" in RANK_BY_KIND


# --- 6: Несгибаемость в бою (engine.save) ---

def engine_save(registry, cfg, hero, total, *more, dc=DC):
    # первая кость подбирается так, чтобы итог до Несгибаемости был total
    face = total - saving_throw_bonus(hero, registry, ABILITY)
    rng = ScriptedRng(d20=[face, *more])
    engine = duel(registry, cfg, hero, rng)
    return engine, engine.save("hero", ABILITY, dc), rng


def test_combat_failed_save_is_rerolled_with_the_fighter_level(registry, cfg):
    hero = fighter_at(registry, 9)
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    _, result, _ = engine_save(registry, cfg, hero, 10, 8)
    assert (result.outcome, result.total) == ("success", 8 + bonus + 9)


def test_combat_rescued_save_spends_the_charge(registry, cfg):
    hero = fighter_at(registry, 9)
    engine_save(registry, cfg, hero, 10, 8)
    assert pool(hero).current == 0


def test_combat_rescued_save_is_logged(registry, cfg):
    engine, _, _ = engine_save(registry, cfg, fighter_at(registry, 9), 10, 8)
    assert "Несгибаемость" in log_text(engine)


def test_combat_new_result_is_final_even_if_it_fails_again(registry, cfg):
    hero = fighter_at(registry, 9)
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    _, result, _ = engine_save(registry, cfg, hero, 10, 2)
    assert (result.outcome, result.total) == ("fail", 2 + bonus + 9)
    assert pool(hero).current == 0


def test_combat_hopeless_save_does_not_spend_the_charge(registry, cfg):
    hero = fighter_at(registry, 9)
    dc = 20 + saving_throw_bonus(hero, registry, ABILITY) + 9 + 1
    _, result, rng = engine_save(registry, cfg, hero, 10, 20, dc=dc)
    assert result.outcome == "fail"
    assert (pool(hero).current, rng.left("d20")) == (1, 1)


def test_combat_successful_save_does_not_use_indomitable(registry, cfg):
    hero = fighter_at(registry, 9)
    _, result, rng = engine_save(registry, cfg, hero, 16, 20)
    assert (result.outcome, pool(hero).current, rng.left("d20")) == ("success", 1, 1)


def test_combat_empty_pool_means_no_reroll(registry, cfg):
    hero = fighter_at(registry, 9)
    pool(hero).current = 0
    _, result, rng = engine_save(registry, cfg, hero, 10, 20)
    assert (result.outcome, rng.left("d20")) == ("fail", 1)


def test_combat_fighter_eight_has_no_reroll(registry, cfg):
    _, result, rng = engine_save(registry, cfg, fighter_at(registry, 8), 10, 20)
    assert (result.outcome, rng.left("d20")) == ("fail", 1)


def test_combat_monster_save_is_not_touched(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9), ScriptedRng(d20=[1]))
    result = engine.save("goblin_1", "wis", 30)
    assert result.outcome == "fail"
    assert pool(engine.heroes["hero"]).current == 1


# --- 7: порядок с вдохновением ---

def test_combat_inspiration_goes_first_and_saves_indomitable(registry, cfg):
    hero = fighter_at(registry, 9)
    hero.heroic_inspiration = True
    _, result, rng = engine_save(registry, cfg, hero, 10, 20, 20)
    assert result.outcome == "success"
    assert (hero.heroic_inspiration, pool(hero).current, rng.left("d20")) == (False, 1, 1)


def test_combat_indomitable_follows_a_failed_inspiration_reroll(registry, cfg):
    hero = fighter_at(registry, 9)
    hero.heroic_inspiration = True
    bonus = saving_throw_bonus(hero, registry, ABILITY)
    _, result, rng = engine_save(registry, cfg, hero, 10, 5, 12)
    assert (result.outcome, result.total) == ("success", 12 + bonus + 9)
    assert (hero.heroic_inspiration, pool(hero).current, rng.left("d20")) == (False, 0, 0)


# --- 8: меню Мастера тактики ---

def master_ids(engine):
    return sorted(o.id for o in of_kind(engine, "tactical_master"))


def test_fighter_nine_sees_the_three_free_options(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9))
    assert master_ids(engine) == MASTER_IDS


def test_master_option_shape(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9))
    option = {o.id: o for o in engine.available_actions("hero")}["tactical_master:slow"]
    assert (option.kind, option.cost) == ("tactical_master", "free")
    assert "Мастер тактики" in option.label


def test_fighter_eight_has_no_master_options(registry, cfg):
    assert master_ids(duel(registry, cfg, fighter_at(registry, 8))) == []


def test_no_master_options_without_a_mastery_weapon(registry, cfg):
    hero = fighter_at(registry, 9)
    hero.sheet.weapon_masteries = []
    assert master_ids(duel(registry, cfg, hero)) == []


def test_no_master_options_after_the_choice(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9))
    engine.perform("hero", "tactical_master:push")
    assert master_ids(engine) == []


def test_choice_puts_a_mark_with_the_mastery_on_the_hero(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9))
    engine.perform("hero", "tactical_master:sap")
    (mark,) = effects(engine, "hero", "tactical_master")
    assert mark.params["mastery"] == "sap"


def test_choice_costs_no_action(registry, cfg):
    engine = duel(registry, cfg, fighter_at(registry, 9))
    engine.perform("hero", "tactical_master:sap")
    assert engine.state.participants[0].turn.action is True


# --- 9: следующая атака ---

def master_attack(registry, cfg, mastery, weapon="longsword", d20=(15,)):
    hero = fighter_at(registry, 9)
    give_weapon(hero, registry, weapon)
    rng = ScriptedRng(d20=list(d20), d8=[5], d6=[4, 3])
    engine = duel(registry, cfg, hero, rng)
    engine.perform("hero", f"tactical_master:{mastery}")
    engine.perform("hero", f"attack:{weapon}:goblin_1")
    return engine


def test_push_hit_moves_the_target_to_an_adjacent_zone(registry, cfg):
    engine = master_attack(registry, cfg, "push")
    assert part(engine, "goblin_1").zone_id in ("door", "balcony")


def test_push_replaces_the_own_property_of_the_weapon(registry, cfg):
    # у длинного меча свой Ослабление: выбранный толчок его заменяет
    engine = master_attack(registry, cfg, "push")
    assert effects(engine, "goblin_1", "sap") == []


def test_sap_hit_gives_the_target_disadvantage_on_its_next_attack(registry, cfg):
    # двуручный меч -- Царапина; Ослабление действует вместо неё
    engine = master_attack(registry, cfg, "sap", weapon="greatsword")
    (effect,) = effects(engine, "goblin_1", "sap")
    assert effect.params["mode"] == "disadvantage"


def test_slow_hit_cuts_the_target_speed_by_ten(registry, cfg):
    engine = master_attack(registry, cfg, "slow")
    (effect,) = effects(engine, "goblin_1", "slow")
    assert (effect.kind, effect.params) == ("speed", {"amount": -10})


def test_slow_replaces_the_own_property_of_the_weapon(registry, cfg):
    engine = master_attack(registry, cfg, "slow")
    assert effects(engine, "goblin_1", "sap") == []


def test_chosen_mastery_replaces_graze_on_a_miss(registry, cfg):
    engine = master_attack(registry, cfg, "slow", weapon="greatsword", d20=(2,))
    assert hp(engine, "goblin_1") == 40


def test_mark_is_removed_after_a_hit(registry, cfg):
    engine = master_attack(registry, cfg, "slow")
    assert effects(engine, "hero", "tactical_master") == []


def test_mark_is_removed_after_a_miss(registry, cfg):
    engine = master_attack(registry, cfg, "slow", d20=(2,))
    assert effects(engine, "hero", "tactical_master") == []


def test_miss_applies_no_chosen_property(registry, cfg):
    engine = master_attack(registry, cfg, "slow", d20=(2,))
    assert effects(engine, "goblin_1", "slow") == []


def test_next_attack_uses_the_own_property_again(registry, cfg):
    # вторая атака (Дополнительная атака): метки нет -- работает Ослабление длинного меча
    hero = fighter_at(registry, 9)
    rng = ScriptedRng(d20=[15, 15], d8=[5, 5])
    engine = duel(registry, cfg, hero, rng)
    engine.perform("hero", "tactical_master:slow")
    engine.perform("hero", LONGSWORD)
    engine.perform("hero", LONGSWORD)
    assert len(effects(engine, "goblin_1", "sap")) == 1


# --- 10: Героический воин ---

def start_hero_turn(registry, cfg, hero):
    engine = duel(registry, cfg, hero)
    engine.start_turn("hero")
    return engine


def test_champion_ten_gets_inspiration_at_turn_start(registry, cfg):
    hero = fighter_at(registry, 10, "champion")
    hero.heroic_inspiration = False
    start_hero_turn(registry, cfg, hero)
    assert hero.heroic_inspiration is True


def test_heroic_warrior_turn_start_is_logged(registry, cfg):
    hero = fighter_at(registry, 10, "champion")
    hero.heroic_inspiration = False
    engine = start_hero_turn(registry, cfg, hero)
    assert "Героический воин" in log_text(engine)


def test_champion_ten_with_inspiration_gets_no_log_line(registry, cfg):
    hero = fighter_at(registry, 10, "champion")
    hero.heroic_inspiration = True
    engine = start_hero_turn(registry, cfg, hero)
    assert hero.heroic_inspiration is True
    assert "Героический воин" not in log_text(engine)


def test_champion_nine_gets_no_inspiration(registry, cfg):
    hero = fighter_at(registry, 9, "champion")
    hero.heroic_inspiration = False
    start_hero_turn(registry, cfg, hero)
    assert hero.heroic_inspiration is False


def test_plain_fighter_ten_gets_no_inspiration(registry, cfg):
    hero = fighter_at(registry, 10)
    hero.heroic_inspiration = False
    start_hero_turn(registry, cfg, hero)
    assert hero.heroic_inspiration is False


def test_monster_turn_start_gives_the_hero_nothing(registry, cfg):
    hero = fighter_at(registry, 10, "champion")
    hero.heroic_inspiration = False
    engine = duel(registry, cfg, hero)
    engine.start_turn("goblin_1")
    assert hero.heroic_inspiration is False
