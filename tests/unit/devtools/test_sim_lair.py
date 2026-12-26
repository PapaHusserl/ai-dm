# Партия К10.5: сцена сетки «логово» (devtools/sim_lair.py, docs/plan-k10.md, п. 5).
#   LAIR_BOSSES = ("ettin", "troll", "hill_giant", "wyvern", "stone_giant") -- от дешёвых к дорогим;
#   LAIR_RETINUE = ("dire_wolf", "wolf", "goblin_warrior") -- свита, порядок жадного набора;
#   LAIR_RESERVE = 200 -- запас ПО свите.
#   lair_boss(budget, seed, registry) -> str: самый дорогой из LAIR_BOSSES с ценой <= budget - 200;
#     при нескольких одной цены (troll, hill_giant по 1800) -- по seed: чётный -- первый по порядку
#     LAIR_BOSSES, нечётный -- следующий; ни один не влез -- ValueError.
#   build_lair(registry, cfg, seed, hero, difficulty) -> Scenario: бюджет -- всегда tier "high"
#     уровня героя (герой ниже 6 ур. -- бюджет 6 ур.); difficulty состав не меняет, но пишется
#     в world.settings; свита -- fill_budget(budget - цена вожака, LAIR_RETINUE); зоны entrance
#     (герой, auto_hero), hall, den; вожак enemy_1 в den, группа "lair" (лидер enemy_1, intent
#     kill); свита enemy_2.. по зонам hall / den по очереди, начиная с hall; hero=None -- воин 1 ур.
#   sim_combat.SCENARIOS включает "lair"; build_scenario("lair", ...) = build_lair.
# Цены (cr_xp): ettin 1100, troll/hill_giant 1800, wyvern 2300, stone_giant 2900; dire_wolf 200,
# wolf/goblin_warrior 50. Бюджет high: 6 ур. 1400, 7 -- 1700, 8 -- 2100, 9 -- 2600, 10 -- 3100.
import pytest

from ai_dm.combat.setup import validate_start
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.devtools.sim_combat import SCENARIOS, build_scenario, simulate


def enemies(scenario):
    return [p.monster_id for p in scenario.state.participants if p.side == "enemies"]


def build(registry, cfg, difficulty=None, level=6, seed=1):
    from ai_dm.devtools.sim_lair import build_lair

    return build_lair(registry, cfg, seed, build_hero("fighter", level, registry), difficulty)


WOLVES = ["dire_wolf", "wolf", "wolf"]
CASTS = {
    6: ["ettin", *WOLVES],
    7: ["ettin", "dire_wolf", "dire_wolf", "dire_wolf"],
    10: ["stone_giant", "dire_wolf"],
}


def test_constants():
    from ai_dm.devtools.sim_lair import LAIR_BOSSES, LAIR_RESERVE, LAIR_RETINUE

    # К10.7: к вожакам добавлены оба молодых дракона (порядок равных по цене не фиксирован)
    assert set(LAIR_BOSSES) == {
        "ettin", "troll", "hill_giant", "wyvern", "young_white_dragon", "stone_giant",
        "young_green_dragon",
    }
    assert len(LAIR_BOSSES) == 7
    assert LAIR_RETINUE == ("dire_wolf", "wolf", "goblin_warrior")
    assert LAIR_RESERVE == 200


def test_bosses_are_ordered_from_cheap_to_expensive(registry):
    from ai_dm.devtools.sim_lair import LAIR_BOSSES
    from ai_dm.rules.encounter import enemy_cost

    costs = [enemy_cost(m, registry) for m in LAIR_BOSSES]
    assert costs == sorted(costs)


def test_boss_costs_match_the_plan(registry):
    from ai_dm.devtools.sim_lair import LAIR_BOSSES
    from ai_dm.rules.encounter import enemy_cost

    assert [enemy_cost(m, registry) for m in LAIR_BOSSES] == [
        1100, 1800, 1800, 2300, 2300, 2900, 3900,
    ]


def test_young_dragons_are_lair_bosses():
    from ai_dm.devtools.sim_lair import LAIR_BOSSES

    assert "young_white_dragon" in LAIR_BOSSES
    assert "young_green_dragon" in LAIR_BOSSES


def test_white_dragon_alternates_with_the_wyvern_by_seed(registry):
    from ai_dm.devtools.sim_lair import lair_boss

    picks = [lair_boss(2600, seed, registry) for seed in range(6)]
    assert set(picks) == {"wyvern", "young_white_dragon"}
    assert picks[0] == picks[2] == picks[4] != picks[1] == picks[3] == picks[5]


def test_green_dragon_is_picked_only_by_a_huge_budget(registry):
    from ai_dm.devtools.sim_lair import lair_boss

    assert lair_boss(4100, 0, registry) == "young_green_dragon"
    assert lair_boss(4099, 0, registry) != "young_green_dragon"


def test_lair_never_picks_the_green_dragon_at_level_10(registry, cfg):
    assert enemies(build(registry, cfg, level=10))[0] == "stone_giant"


# lair_boss

@pytest.mark.parametrize(
    "budget, seed, expected",
    [
        (1300, 0, "ettin"),
        (1400, 1, "ettin"),
        (1700, 2, "ettin"),
        (1999, 3, "ettin"),
        (2000, 0, "troll"),
        (2100, 2, "troll"),
        (2100, 1, "hill_giant"),
        (2499, 5, "hill_giant"),
        (3100, 1, "stone_giant"),
        (3100, 2, "stone_giant"),
        (4099, 7, "stone_giant"),
        (10000, 7, "young_green_dragon"),
    ],
)
def test_lair_boss_table(registry, budget, seed, expected):
    from ai_dm.devtools.sim_lair import lair_boss

    assert lair_boss(budget, seed, registry) == expected


@pytest.mark.parametrize("budget", [0, 100, 1000, 1299])
def test_lair_boss_raises_when_nothing_fits(registry, budget):
    from ai_dm.devtools.sim_lair import lair_boss

    with pytest.raises(ValueError):
        lair_boss(budget, 1, registry)


def test_lair_boss_error_names_the_budget(registry):
    from ai_dm.devtools.sim_lair import lair_boss

    with pytest.raises(ValueError, match="бюджет 1000 мал для вожака логова"):
        lair_boss(1000, 1, registry)


def test_lair_boss_equal_price_alternates_by_seed_parity(registry):
    from ai_dm.devtools.sim_lair import lair_boss

    picks = [lair_boss(2100, seed, registry) for seed in range(6)]
    assert picks == ["troll", "hill_giant"] * 3


def test_lair_boss_is_deterministic(registry):
    from ai_dm.devtools.sim_lair import lair_boss

    assert lair_boss(2100, 4, registry) == lair_boss(2100, 4, registry)


# build_lair: состав по уровням

@pytest.mark.parametrize("level", [6, 7, 10])
def test_cast_by_level(registry, cfg, level):
    assert enemies(build(registry, cfg, level=level)) == CASTS[level]


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_level_9_boss_is_wyvern_or_white_dragon(registry, cfg, seed):
    boss, *retinue = enemies(build(registry, cfg, level=9, seed=seed))
    assert boss in ("wyvern", "young_white_dragon")
    assert retinue == WOLVES


@pytest.mark.parametrize(
    "seed, boss", [(0, "troll"), (1, "hill_giant"), (2, "troll"), (3, "hill_giant")]
)
def test_level_8_boss_alternates_by_seed(registry, cfg, seed, boss):
    assert enemies(build(registry, cfg, level=8, seed=seed)) == [boss, *WOLVES]


@pytest.mark.parametrize("level", [1, 3, 5])
def test_hero_below_six_gets_the_level_6_budget(registry, cfg, level):
    assert enemies(build(registry, cfg, level=level)) == CASTS[6]


@pytest.mark.parametrize("level", [6, 7, 8, 9, 10])
@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
def test_difficulty_does_not_change_the_cast(registry, cfg, level, difficulty):
    assert enemies(build(registry, cfg, difficulty, level=level)) == enemies(
        build(registry, cfg, None, level=level)
    )


def test_difficulty_lands_in_the_world_settings(registry, cfg):
    assert build(registry, cfg, "easy").world.settings["difficulty"] == "easy"


def test_no_difficulty_leaves_the_settings_empty(registry, cfg):
    assert "difficulty" not in build(registry, cfg).world.settings


def test_default_hero_is_a_level_one_fighter_facing_the_level_6_cast(registry, cfg):
    from ai_dm.devtools.sim_lair import build_lair

    scenario = build_lair(registry, cfg, 1, None, None)
    hero = scenario.heroes["hero"]
    assert (hero.sheet.level, hero.sheet.classes[0].class_id) == (1, "fighter")
    assert enemies(scenario) == CASTS[6]


def test_retinue_fits_the_leftover_budget_exactly(registry, cfg):
    from ai_dm.rules.encounter import enemy_cost

    scenario = build(registry, cfg, level=7)
    costs = [enemy_cost(m, registry) for m in enemies(scenario)]
    assert sum(costs) == 1700


# build_lair: сцена

def test_zones_and_hero(registry, cfg):
    state = build(registry, cfg).state
    assert [z.id for z in state.zones] == ["entrance", "hall", "den"]
    hero = state.participants[0]
    assert (hero.ref, hero.side, hero.zone_id, hero.controller, hero.group_id) == (
        "hero", "heroes", "entrance", "auto_hero", "party",
    )


def test_zone_names_and_state_id(registry, cfg):
    state = build(registry, cfg).state
    assert [z.name for z in state.zones] == ["Вход", "Зал", "Логово"]
    assert state.id == "fight_1"


def test_boss_stands_in_the_den_and_is_enemy_1(registry, cfg):
    boss = build(registry, cfg).state.participants[1]
    assert (boss.ref, boss.zone_id, boss.side, boss.group_id) == (
        "enemy_1", "den", "enemies", "lair",
    )


def test_retinue_alternates_between_hall_and_den_starting_with_hall(registry, cfg):
    scenario = build(registry, cfg, level=7)
    rows = [(p.ref, p.zone_id) for p in scenario.state.participants[2:]]
    assert rows == [("enemy_2", "hall"), ("enemy_3", "den"), ("enemy_4", "hall")]


def test_groups_and_leader(registry, cfg):
    groups = build(registry, cfg).state.groups
    assert (groups["party"].leader_id, groups["lair"].leader_id) == ("hero", "enemy_1")
    assert groups["lair"].intent == "kill"
    assert set(groups) == {"party", "lair"}


def test_enemies_are_full_hp_named_monsters(registry, cfg):
    boss = build(registry, cfg).state.participants[1]
    ettin = registry.get("monster", "ettin")
    assert (boss.monster_id, boss.name, boss.creature.hp_current, boss.creature.hp_max) == (
        "ettin", ettin.name, ettin.hp, ettin.hp,
    )


def test_scenario_has_the_seed_rng_and_registry(registry, cfg):
    scenario = build(registry, cfg, seed=5)
    assert scenario.rng.state.seed == 5
    assert (scenario.registry, scenario.cfg) == (registry, cfg)
    assert scenario.world.world_id == "sim"


@pytest.mark.parametrize("level", [6, 7, 8, 9, 10])
def test_start_is_valid(registry, cfg, level):
    assert validate_start(build(registry, cfg, level=level).state) == []


# сцена в sim_combat

def test_lair_is_a_known_scenario():
    assert "lair" in SCENARIOS and "cellar" in SCENARIOS and "goblins3" in SCENARIOS


def test_build_scenario_routes_lair(registry, cfg):
    hero = build_hero("fighter", 10, registry)
    scenario = build_scenario("lair", registry, cfg, 3, hero=hero, difficulty="hard")
    assert enemies(scenario) == CASTS[10]


def test_build_scenario_lair_without_hero_uses_the_default_fighter(registry, cfg):
    assert enemies(build_scenario("lair", registry, cfg, 3)) == CASTS[6]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_simulate_finishes_on_three_seeds(registry, cfg, seed):
    hero = build_hero("fighter", 6, registry)
    result = simulate(build_scenario("lair", registry, cfg, seed, hero=hero))
    assert result.outcome is not None and result.rounds > 0


def test_simulate_is_deterministic(registry, cfg):
    def run():
        hero = build_hero("fighter", 6, registry)
        return simulate(build_scenario("lair", registry, cfg, 2, hero=hero)).log

    assert run() == run()


def test_sim_combat_cli_runs_the_lair(capsys):
    from ai_dm.devtools.sim_combat import main

    code = main(["--scenario", "lair", "--seed", "1"])
    assert code == 0
    assert "outcome:" in capsys.readouterr().out
