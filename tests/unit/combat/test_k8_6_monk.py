# Шаг К8.6 (docs/plan-k8.md, «Тестовые сценарии» К8.6; решения 4, 5, 14): монах 6-10.
#   * Целостность тела (Открытая ладонь 6): бонусное, HP + max(1, кость + Мдр), заряд -1;
#   * Шквал ударов монаха 10 -- три удара (монах 9 -- два);
#   * Терпеливая защита за очко у монаха 10: hp_temp = max(старое, 2 кости боевых искусств);
#   * Поступь ветра с союзником (монах 10): пункт step_of_wind_focus:<союзник>, флаг хода
#     step_of_wind_ally, союзник уходит вместе с монахом в новую зону без провокаций.
# Монах: человек, Мдр 14 (+2), Лов 17 (+3); кость боевых искусств на 6-10 уровнях d8.
from combat_kit import (
    ScriptedRng,
    creature,
    custom_registry,
    make_engine,
    mon,
    move_to,
    option_ids,
    set_hp,
    turn,
)
from test_monk_combat import duel, focus, monk_at, options
from test_summons_aura import end_turn

from ai_dm.rules.derived import hero_feature_ids
from ai_dm.rules.progression import sync_resources
from ai_dm.rules.rests import recover_pools
from ai_dm.state.creature import AppliedCondition

WHOLENESS = "wholeness_of_body"
PATH = "open_hand"


def log_text(engine):
    return "\n".join(engine.state.log)


def hand(registry, level=6, wis=None, missing=30):
    # монах Открытой ладони: HP max 60, не хватает missing; wis -- другой Мдр (пул пересчитан)
    hero = monk_at(registry, level, PATH)
    if wis is not None:
        hero.sheet.abilities["wis"] = wis
        sync_resources(hero, registry)
    if WHOLENESS in hero.creature.resources:
        pool = hero.creature.resources[WHOLENESS]
        pool.current = pool.max
    hero.creature.hp_max = 60
    hero.creature.hp_current = 60 - missing
    return hero


def pool(hero):
    return hero.creature.resources[WHOLENESS]


# --- критерии: умения в данных ---

def test_monk_ten_open_hand_has_wholeness_and_heightened_focus(registry):
    ids = hero_feature_ids(monk_at(registry, 10, PATH), registry)
    assert WHOLENESS in ids and "heightened_focus" in ids


def test_monk_five_open_hand_has_neither(registry):
    ids = hero_feature_ids(monk_at(registry, 5, PATH), registry)
    assert WHOLENESS not in ids and "heightened_focus" not in ids


def test_monk_six_open_hand_has_wholeness_without_heightened_focus(registry):
    ids = hero_feature_ids(monk_at(registry, 6, PATH), registry)
    assert WHOLENESS in ids and "heightened_focus" not in ids


def test_monk_ten_without_path_has_heightened_focus_but_no_wholeness(registry):
    ids = hero_feature_ids(monk_at(registry, 10), registry)
    assert "heightened_focus" in ids and WHOLENESS not in ids


# --- 1: Целостность тела в бою ---

def test_wholeness_option_is_a_bonus_action(registry, cfg):
    engine = duel(registry, cfg, hand(registry))
    option = options(engine)[WHOLENESS]
    assert (option.kind, option.cost) == (WHOLENESS, "bonus")


def test_wholeness_option_label_names_the_feature(registry, cfg):
    engine = duel(registry, cfg, hand(registry))
    assert "Целостность тела" in options(engine)[WHOLENESS].label


def test_wholeness_heals_die_plus_wisdom(registry, cfg):
    # d8 = 5, Мдр +2
    engine = duel(registry, cfg, hand(registry, missing=30), ScriptedRng(d8=[5]))
    engine.perform("hero", WHOLENESS)
    assert creature(engine, "hero").hp_current == 30 + 5 + 2


def test_wholeness_does_not_exceed_max_hp(registry, cfg):
    engine = duel(registry, cfg, hand(registry, missing=3), ScriptedRng(d8=[8]))
    engine.perform("hero", WHOLENESS)
    assert creature(engine, "hero").hp_current == 60


def test_wholeness_heals_at_least_one(registry, cfg):
    # Мдр 8 -> -1; кость 1 -> 0 -> 1
    engine = duel(registry, cfg, hand(registry, wis=8, missing=30), ScriptedRng(d8=[1]))
    engine.perform("hero", WHOLENESS)
    assert creature(engine, "hero").hp_current == 31


def test_wholeness_spends_one_charge(registry, cfg):
    hero = hand(registry)
    before = pool(hero).current
    engine = duel(registry, cfg, hero, ScriptedRng(d8=[5]))
    engine.perform("hero", WHOLENESS)
    assert pool(hero).current == before - 1


def test_wholeness_spends_the_bonus_action(registry, cfg):
    engine = duel(registry, cfg, hand(registry), ScriptedRng(d8=[5]))
    engine.perform("hero", WHOLENESS)
    assert turn(engine, "hero").bonus is False


def test_wholeness_is_logged_with_the_name(registry, cfg):
    engine = duel(registry, cfg, hand(registry), ScriptedRng(d8=[5]))
    engine.perform("hero", WHOLENESS)
    assert "Целостность тела" in log_text(engine)


def test_wholeness_is_one_of_the_options_of_the_monk_ten(registry, cfg):
    engine = duel(registry, cfg, hand(registry, level=10))
    assert WHOLENESS in option_ids(engine, "hero")


# --- 2: пул зарядов ---

def test_pool_max_is_wisdom_modifier(registry):
    # Мдр 14 -> +2
    assert pool(hand(registry)).max == 2


def test_pool_max_follows_wisdom(registry):
    assert pool(hand(registry, wis=18)).max == 4


def test_pool_max_is_one_at_wisdom_modifier_zero(registry):
    assert pool(hand(registry, wis=10)).max == 1


def test_pool_max_is_one_at_negative_wisdom_modifier(registry):
    assert pool(hand(registry, wis=8)).max == 1


def test_long_rest_restores_the_pool_fully(registry):
    hero = hand(registry)
    pool(hero).current = 0
    recover_pools(hero, registry, "long_rest")
    assert pool(hero).current == 2


def test_short_rest_does_not_restore_the_pool(registry):
    hero = hand(registry)
    pool(hero).current = 0
    recover_pools(hero, registry, "short_rest")
    assert pool(hero).current == 0


# --- 3: нет пункта ---

def test_no_wholeness_option_without_charges(registry, cfg):
    hero = hand(registry)
    pool(hero).current = 0
    assert WHOLENESS not in option_ids(duel(registry, cfg, hero), "hero")


def test_no_wholeness_option_without_bonus_action(registry, cfg):
    engine = duel(registry, cfg, hand(registry))
    turn(engine, "hero").bonus = False
    assert WHOLENESS not in option_ids(engine, "hero")


def test_no_wholeness_option_for_monk_five(registry, cfg):
    engine = duel(registry, cfg, hand(registry, level=5))
    assert WHOLENESS not in option_ids(engine, "hero")


def test_no_wholeness_option_for_monk_six_without_the_path(registry, cfg):
    hero = monk_at(registry, 6)
    hero.creature.hp_current = 5
    assert WHOLENESS not in option_ids(duel(registry, cfg, hero), "hero")


# --- 6: Шквал ударов монаха 10 ---

def flurried(registry, cfg, level, goblin_one_hp=40):
    # безоружный удар d8 + Лов 3; попадания (d20 15); кости 2, 3, 4
    monsters = [mon(ref, "goblin_warrior", "hall") for ref in ("goblin_1", "goblin_2")]
    rng = ScriptedRng(d20=[15, 15, 15], d8=[2, 3, 4])
    engine = duel(registry, cfg, monk_at(registry, level), rng, monsters=monsters)
    set_hp(engine, "goblin_1", goblin_one_hp)
    engine.perform("hero", "flurry:goblin_1")
    return engine


def test_flurry_of_monk_ten_makes_three_strikes(registry, cfg):
    engine = flurried(registry, cfg, 10)
    # (2 + 3) + (3 + 3) + (4 + 3)
    assert creature(engine, "goblin_1").hp_current == 40 - 18


def test_flurry_of_monk_nine_makes_two_strikes(registry, cfg):
    engine = duel(
        registry, cfg, monk_at(registry, 9), ScriptedRng(d20=[15, 15], d8=[2, 3]),
    )
    engine.perform("hero", "flurry:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 40 - 11


def test_flurry_of_monk_ten_costs_one_point(registry, cfg):
    assert focus(flurried(registry, cfg, 10)) == 9


def test_flurry_of_monk_ten_spends_the_bonus_action(registry, cfg):
    assert turn(flurried(registry, cfg, 10), "hero").bonus is False


def test_flurry_of_monk_ten_turns_to_the_next_target_after_the_kill(registry, cfg):
    engine = flurried(registry, cfg, 10, goblin_one_hp=1)
    # первый удар добивает goblin_1, второй и третий -- по goblin_2
    assert creature(engine, "goblin_2").hp_current == 40 - 6 - 7


def test_flurry_of_monk_ten_stops_when_nobody_is_left(registry, cfg):
    # единственная цель пала с первого удара: вторая и третья кости не брошены
    rng = ScriptedRng(d20=[15, 15, 15], d8=[2, 3, 4])
    engine = duel(registry, cfg, monk_at(registry, 10), rng)
    set_hp(engine, "goblin_1", 1)
    engine.perform("hero", "flurry:goblin_1")
    assert (rng.left("d20"), rng.left("d8")) == (2, 2)


# --- 7: Терпеливая защита за очко у монаха 10 ---

def defended(registry, cfg, level, option="patient_defense_focus", rolls=(3, 4), temp=0):
    hero = monk_at(registry, level)
    hero.creature.hp_temp = temp
    engine = duel(registry, cfg, hero, ScriptedRng(d8=list(rolls)))
    engine.perform("hero", option)
    return engine


def temp_hp(engine):
    return creature(engine, "hero").hp_temp


def test_patient_defense_focus_of_monk_ten_gives_two_dice_temp_hp(registry, cfg):
    assert temp_hp(defended(registry, cfg, 10)) == 3 + 4


def test_patient_defense_focus_of_monk_ten_keeps_bigger_temp_hp(registry, cfg):
    assert temp_hp(defended(registry, cfg, 10, temp=12)) == 12


def test_patient_defense_focus_of_monk_ten_replaces_smaller_temp_hp(registry, cfg):
    assert temp_hp(defended(registry, cfg, 10, temp=5)) == 7


def test_patient_defense_focus_of_monk_ten_still_dodges_and_spends_a_point(registry, cfg):
    engine = defended(registry, cfg, 10)
    assert focus(engine) == 9 and turn(engine, "hero").disengaged
    assert [e.id for e in creature(engine, "hero").active_effects].count("dodge") == 2


def test_patient_defense_free_of_monk_ten_gives_no_temp_hp(registry, cfg):
    # даром: кости не бросаются (в очереди ScriptedRng их нет)
    assert temp_hp(defended(registry, cfg, 10, option="patient_defense", rolls=())) == 0


def test_patient_defense_focus_of_monk_nine_gives_no_temp_hp(registry, cfg):
    assert temp_hp(defended(registry, cfg, 9, rolls=())) == 0


# --- 8: Поступь ветра с союзником ---

ALLY = "ally_1"
ALLY_OPTION = f"step_of_wind_focus:{ALLY}"


def party(registry, cfg, level=10, ally_zone="hall", ally_size=None, rng=None):
    # монах и союзник (сторона героев) в зале, враг goblin_1 там же; zone door -- рядом
    reg = registry
    ally_monster = "goblin_warrior"
    if ally_size:
        reg = custom_registry(registry, sized_ally={"size": ally_size})
        ally_monster = "sized_ally"
    monsters = [
        mon(ALLY, ally_monster, ally_zone, side="heroes", group="allies"),
        mon("goblin_1", "goblin_warrior", "hall"),
    ]
    return make_engine(
        reg, cfg, heroes=[monk_at(registry, level)], monsters=monsters, rng=rng or ScriptedRng(),
    )


def flags(engine):
    return [e for e in creature(engine, "hero").active_effects if e.id == "step_of_wind_ally"]


def wind_lines(engine):
    return [line for line in engine.state.log if "Поступь ветра" in line and "Воин-гоблин" in line]


def test_wind_ally_option_is_offered_for_an_ally_in_the_zone(registry, cfg):
    option = options(party(registry, cfg))[ALLY_OPTION]
    assert (option.kind, option.cost) == ("step_of_wind", "bonus")
    assert option.params == {"focus": True, "ally": ALLY}


def test_wind_ally_option_label_names_the_ally(registry, cfg):
    label = options(party(registry, cfg))[ALLY_OPTION].label
    assert "Поступь ветра" in label and "Воин-гоблин" in label


def test_wind_ally_option_is_not_offered_for_the_enemy(registry, cfg):
    assert "step_of_wind_focus:goblin_1" not in option_ids(party(registry, cfg), "hero")


def test_wind_ally_option_is_not_offered_to_monk_nine(registry, cfg):
    ids = option_ids(party(registry, cfg, level=9), "hero")
    assert not [i for i in ids if i.startswith("step_of_wind_focus:")]


def test_wind_ally_option_is_not_offered_for_an_ally_in_another_zone(registry, cfg):
    assert ALLY_OPTION not in option_ids(party(registry, cfg, ally_zone="balcony"), "hero")


def test_wind_ally_option_is_not_offered_for_an_incapacitated_ally(registry, cfg):
    engine = party(registry, cfg)
    creature(engine, ALLY).conditions.append(AppliedCondition(id="incapacitated", source="test"))
    assert ALLY_OPTION not in option_ids(engine, "hero")


def test_wind_ally_option_is_not_offered_for_a_downed_ally(registry, cfg):
    engine = party(registry, cfg)
    set_hp(engine, ALLY, 0)
    engine.part(ALLY).status = "down"
    assert ALLY_OPTION not in option_ids(engine, "hero")


def test_wind_ally_option_is_offered_for_a_large_ally(registry, cfg):
    assert ALLY_OPTION in option_ids(party(registry, cfg, ally_size="large"), "hero")


def test_wind_ally_option_is_not_offered_for_a_huge_ally(registry, cfg):
    assert ALLY_OPTION not in option_ids(party(registry, cfg, ally_size="huge"), "hero")


def test_wind_ally_option_needs_a_focus_point(registry, cfg):
    engine = party(registry, cfg)
    engine.heroes["hero"].creature.resources["focus"].current = 0
    assert ALLY_OPTION not in option_ids(engine, "hero")


def test_wind_ally_choice_sets_the_turn_flag(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    (flag,) = flags(engine)
    assert flag.params["ally"] == ALLY


def test_wind_ally_choice_acts_as_step_of_the_wind_with_focus(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    assert (turn(engine, "hero").move, turn(engine, "hero").disengaged) == (2, True)
    assert focus(engine) == 9 and turn(engine, "hero").bonus is False


def test_wind_ally_moves_with_the_monk(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    engine.perform("hero", "move:door")
    assert (engine.part("hero").zone_id, engine.part(ALLY).zone_id) == ("door", "door")


def test_wind_ally_move_does_not_provoke(registry, cfg):
    # любой бросок d20 (атака по возможности) в пустой очереди упал бы
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    events = engine.perform("hero", "move:door")
    assert not [e for e in events if e.type == "attack"]
    assert turn(engine, "goblin_1").reaction is True


def test_wind_ally_move_is_logged(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    before = len(wind_lines(engine))
    engine.perform("hero", "move:door")
    assert len(wind_lines(engine)) == before + 1


def test_ordinary_move_leaves_the_ally_behind(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", "step_of_wind_focus")
    engine.perform("hero", "move:door")
    assert engine.part(ALLY).zone_id == "hall"


def test_ally_that_left_the_zone_stays(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    move_to(engine, ALLY, "balcony")
    engine.perform("hero", "move:door")
    assert engine.part(ALLY).zone_id == "balcony"


def test_incapacitated_ally_stays(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    creature(engine, ALLY).conditions.append(AppliedCondition(id="incapacitated", source="test"))
    engine.perform("hero", "move:door")
    assert engine.part(ALLY).zone_id == "hall"


def test_wind_ally_flag_ends_with_the_turn(registry, cfg):
    engine = party(registry, cfg)
    engine.perform("hero", ALLY_OPTION)
    end_turn(engine, "hero")
    assert flags(engine) == []
