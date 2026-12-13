# Ожидаемый API: ai_dm.rules.growth (шаг 150.2, docs/plan-150.md)
#   note_roll(hero, request) -> None
#       прибавляет 1 в hero.growth.rolls по ключу: kind="check" с навыком -> "check:<хар>:<навык>",
#       без навыка -> "check:<хар>"; kind="save" -> "save:<хар>";
#       kind="attack" с ability (шаг 150.3) -> "attack:<хар>", без ability не считается;
#       damage не считается; actor не HeroState (монстр) -- не считается.
#   roll_pipeline.roll вызывает note_roll для героя-актора; от настроек мира счёт не зависит.
from ai_dm.core.rng import Rng
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.state.creature import CreatureState
from ai_dm.state.hero import BackgroundSpec, CharacterSheet, ClassLevel, HeroState


def make_hero():
    sheet = CharacterSheet(
        species_id="human",
        classes=[ClassLevel(class_id="fighter")], level_history=["fighter"] * 1,
        background=BackgroundSpec(
            name="Солдат",
            abilities=["str", "dex", "con"],
            skills=["athletics", "intimidation"],
            tool="dice_set",
            feat="savage_attacker",
        ),
        abilities={"str": 17, "dex": 13, "con": 15, "int": 8, "wis": 10, "cha": 12},
        skill_proficiencies=["athletics", "intimidation", "perception", "survival"],
    )
    return HeroState(
        id="h1", ordinal=1, name="Арн", sheet=sheet,
        creature=CreatureState(hp_current=12, hp_max=12),
    )


def request(actor, kind, ability=None, skill=None):
    return RollRequest(
        kind=kind, actor=actor, actor_id=getattr(actor, "id", "m1"),
        ability=ability, skill=skill, dc=12,
    )


def test_check_with_skill_counts_by_ability_and_skill():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "cha", "persuasion"))
    assert hero.growth.rolls == {"check:cha:persuasion": 1}


def test_check_with_skill_accumulates():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    for _ in range(3):
        note_roll(hero, request(hero, "check", "cha", "persuasion"))
    assert hero.growth.rolls["check:cha:persuasion"] == 3


def test_check_without_skill_counts_by_ability_only():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "str"))
    assert hero.growth.rolls == {"check:str": 1}


def test_check_skills_of_same_ability_counted_separately():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "cha", "persuasion"))
    note_roll(hero, request(hero, "check", "cha", "deception"))
    assert hero.growth.rolls == {"check:cha:persuasion": 1, "check:cha:deception": 1}


def test_save_counts_by_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "save", "con"))
    assert hero.growth.rolls == {"save:con": 1}


def test_attack_with_ability_counts_by_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "str"))
    assert hero.growth.rolls == {"attack:str": 1}


def test_attack_accumulates_per_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "str"))
    note_roll(hero, request(hero, "attack", "str"))
    note_roll(hero, request(hero, "attack", "dex"))
    assert hero.growth.rolls == {"attack:str": 2, "attack:dex": 1}


def test_attack_ignores_skill_in_key():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "int", "arcana"))
    assert hero.growth.rolls == {"attack:int": 1}


def test_attack_without_ability_is_not_counted():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack"))
    assert hero.growth.rolls == {}


def test_monster_attack_is_ignored_without_error():
    from ai_dm.rules.growth import note_roll

    monster = CreatureState(hp_current=5, hp_max=5)
    note_roll(monster, request(monster, "attack", "str"))
    assert not hasattr(monster, "growth")


def test_damage_is_not_counted():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "damage", "str"))
    assert hero.growth.rolls == {}


def test_non_hero_actor_is_ignored_without_error():
    from ai_dm.rules.growth import note_roll

    monster = CreatureState(hp_current=5, hp_max=5)
    note_roll(monster, request(monster, "save", "dex"))
    assert not hasattr(monster, "growth")


# стык с конвейером

def test_pipeline_roll_counts_hero_check(registry):
    hero = make_hero()
    roll(request(hero, "check", "str", "athletics"), Rng(1), registry)
    assert hero.growth.rolls == {"check:str:athletics": 1}


def test_pipeline_roll_counts_hero_save(registry):
    hero = make_hero()
    roll(request(hero, "save", "con"), Rng(1), registry)
    assert hero.growth.rolls == {"save:con": 1}


def test_pipeline_roll_counts_each_roll(registry):
    hero = make_hero()
    for _ in range(3):
        roll(request(hero, "check", "str", "athletics"), Rng(1), registry)
    assert hero.growth.rolls == {"check:str:athletics": 3}


def test_pipeline_roll_for_monster_works_and_counts_nothing(registry):
    monster = CreatureState(hp_current=5, hp_max=5)
    result = roll(request(monster, "check", "str", "athletics"), Rng(1), registry)
    assert result.kind == "check"
    assert not hasattr(monster, "growth")


def test_pipeline_roll_counts_hero_attack_with_ability(registry):
    hero = make_hero()
    roll(request(hero, "attack", "str"), Rng(1), registry)
    assert hero.growth.rolls == {"attack:str": 1}


def test_pipeline_roll_does_not_count_hero_attack_without_ability(registry):
    hero = make_hero()
    roll(request(hero, "attack"), Rng(1), registry)
    assert hero.growth.rolls == {}
