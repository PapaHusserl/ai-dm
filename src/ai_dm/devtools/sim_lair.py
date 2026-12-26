from ai_dm.core.rng import Rng
from ai_dm.devtools.sim_cellar import cellar_monster, fill_budget
from ai_dm.game.starter import fighter_choices
from ai_dm.rules.builder import build_character
from ai_dm.rules.encounter import enemy_cost, party_budget
from ai_dm.state.combat import CombatState, Group, Participant, Zone
from ai_dm.state.world import WorldState

# вожаки логова, от дешёвых к дорогим; равные по цене чередуются по seed
LAIR_BOSSES = (
    "ettin", "troll", "hill_giant", "wyvern", "young_white_dragon", "stone_giant",
    "young_green_dragon",
)
# свита вожака, порядок жадного набора
LAIR_RETINUE = ("dire_wolf", "wolf", "goblin_warrior")
# ПО, оставляемые свите сверх цены вожака
LAIR_RESERVE = 200
# сцена рассчитана на 6-10; герой ниже получает бюджет 6-го уровня
LAIR_MIN_LEVEL = 6


def lair_boss(budget, seed, registry) -> str:
    # самый дорогой вожак, влезающий в бюджет минус запас свите
    fits = [m for m in LAIR_BOSSES if enemy_cost(m, registry) <= budget - LAIR_RESERVE]
    if not fits:
        raise ValueError(f"бюджет {budget} мал для вожака логова")
    top = max(enemy_cost(m, registry) for m in fits)
    equal = [m for m in fits if enemy_cost(m, registry) == top]
    return equal[seed % len(equal)]


def build_lair(registry, cfg, seed, hero, difficulty):
    # локальный импорт: цикл импортов с sim_combat
    from ai_dm.devtools.sim_combat import Scenario

    if hero is None:
        hero = build_character(fighter_choices(), registry)
    rng = Rng(seed)
    world = WorldState(world_id="sim", rng=rng.state)
    if difficulty is not None:
        world.settings["difficulty"] = difficulty
    level = max(hero.sheet.level, LAIR_MIN_LEVEL)
    budget = party_budget([level], registry, "high")
    boss = lair_boss(budget, seed, registry)
    retinue = fill_budget(budget - enemy_cost(boss, registry), LAIR_RETINUE, registry)
    zones = [
        Zone(id="entrance", name="Вход", adjacent=["hall"]),
        Zone(id="hall", name="Зал", adjacent=["entrance", "den"]),
        Zone(id="den", name="Логово", adjacent=["hall"]),
    ]
    participants = [
        Participant(
            ref="hero", side="heroes", group_id="party", zone_id="entrance", controller="auto_hero"
        ),
        lair_monster(registry, "enemy_1", boss, "den"),
    ]
    for index, monster_id in enumerate(retinue):
        zone_id = ("hall", "den")[index % 2]
        participants.append(lair_monster(registry, f"enemy_{index + 2}", monster_id, zone_id))
    groups = {"party": Group(leader_id="hero"), "lair": Group(leader_id="enemy_1", intent="kill")}
    state = CombatState(id="fight_1", zones=zones, participants=participants, groups=groups)
    return Scenario(state, world, {hero.id: hero}, registry, cfg, rng)


def lair_monster(registry, ref, monster_id, zone_id) -> Participant:
    participant = cellar_monster(registry, ref, monster_id, zone_id)
    participant.group_id = "lair"
    return participant
