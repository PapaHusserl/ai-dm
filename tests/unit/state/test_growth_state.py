# Шаг 150.1 (docs/plan-150.md): GrowthState, HeroState.growth, HeroState.appearance --
# умолчания и круговой dump/load.
from ai_dm.state.creature import CreatureState
from ai_dm.state.hero import BackgroundSpec, CharacterSheet, ClassLevel, HeroState


def make_hero(**fields):
    sheet = CharacterSheet(
        species_id="human", classes=[ClassLevel(class_id="fighter")], level_history=["fighter"],
        background=BackgroundSpec(
            name="Солдат", abilities=["str", "dex", "con"], skills=["athletics"],
            tool="dice_set", feat="savage_attacker",
        ),
        abilities={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 10, "cha": 12},
    )
    return HeroState(
        id="h1", ordinal=1, name="Грей", sheet=sheet,
        creature=CreatureState(hp_current=10, hp_max=10), **fields,
    )


def test_growth_state_defaults_are_empty():
    from ai_dm.state.hero import GrowthState

    growth = GrowthState()
    assert growth.rolls == {}
    assert growth.marks == []
    assert growth.learned == []
    assert growth.owed == []
    assert growth.scene == ""


def test_hero_growth_defaults_to_empty_growth_state():
    from ai_dm.state.hero import GrowthState

    assert make_hero().growth == GrowthState()


def test_hero_appearance_defaults_to_empty_string():
    assert make_hero().appearance == ""


def test_hero_growth_default_is_not_shared_between_heroes():
    first, second = make_hero(), make_hero()
    first.growth.rolls["save:con"] = 1
    assert second.growth.rolls == {}


def test_growth_state_round_trips_through_dump_and_load():
    from ai_dm.state.hero import GrowthState

    growth = GrowthState(
        rolls={"check:cha:persuasion": 3, "save:con": 1, "attack:str": 2},
        owed=["asi:str"],
        scene="отыграно: 3 проверки Убеждения",
    )
    assert GrowthState.model_validate(growth.model_dump(mode="json")) == growth


def test_hero_round_trips_growth_and_appearance():
    from ai_dm.state.hero import GrowthState

    hero = make_hero(
        growth=GrowthState(rolls={"attack:str": 2}, owed=["asi:str"], scene="сводка"),
        appearance="седая прядь",
    )
    loaded = HeroState.model_validate_json(hero.model_dump_json())
    assert loaded.growth == hero.growth
    assert loaded.appearance == "седая прядь"
