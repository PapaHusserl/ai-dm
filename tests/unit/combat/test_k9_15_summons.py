# К9.15 (docs/plan-k9.md, решение 32): сверка призывов с SRD 5.2 -- «Общие сопротивления» Драконьего
# духа заклинателю на концентрацию; удар большого и огромного оживлённого предмета + модификатор
# заклинательной характеристики; старые id без модификатора годятся.
import pytest
from combat_kit import make_engine, make_wizard, mon

from ai_dm.combat.actions import conjured
from ai_dm.content.summon_scale import scaled_id, well_formed
from ai_dm.core.rng import Rng
from ai_dm.rules.creatures import end_concentration
from ai_dm.rules.derived import ability_mod
from ai_dm.state.creature import ResourcePool

FAMILY = {"chromatic": "fire", "metallic": "lightning", "gem": "cold"}


def engine_with_wizard(registry, cfg):
    hero = make_wizard(registry)
    hero.sheet.classes[0].level = 9
    hero.sheet.prepared_of().extend(("summon_dragon", "animate_objects"))
    hero.creature.resources["spell_slot:5"] = ResourcePool(current=3, max=3)
    return make_engine(
        registry, cfg, heroes=[(hero, "hall")],
        monsters=[mon("goblin_1", "goblin_warrior", "hall")], rng=Rng(3),
    )


def resists(engine):
    return [e for e in engine.creature("wiz").active_effects if e.kind == "resist"]


@pytest.mark.parametrize(("family", "damage_type"), sorted(FAMILY.items()))
def test_dragon_family_breath_and_shared(registry, family, damage_type):
    block = registry.get("monster", f"draconic_spirit_{family}")
    assert block.damage_resistances == ["acid", "cold", "fire", "lightning", "poison"]
    assert block.breath.damage_type == damage_type
    assert block.summon.shared_resist == damage_type


@pytest.mark.parametrize(("family", "damage_type"), sorted(FAMILY.items()))
def test_summon_dragon_gives_caster_resistance(registry, cfg, family, damage_type):
    engine = engine_with_wizard(registry, cfg)
    engine.perform("wiz", f"cast:summon_dragon:5:wiz:v:draconic_spirit_{family}")
    (one,) = resists(engine)
    assert one.params == {"damage_type": damage_type} and one.id == "summon_dragon"
    assert one.expires.kind == "concentration" and one.expires.owner == "wiz"
    end_concentration(engine.creature("wiz"))
    assert resists(engine) == []


def test_insect_and_objects_give_no_resistance(registry, cfg):
    engine = engine_with_wizard(registry, cfg)
    engine.perform("wiz", "cast:animate_objects:5:wiz:v:animated_object_medium")
    assert resists(engine) == []


@pytest.mark.parametrize(("size", "dice"), [("large", "2d6"), ("huge", "2d12")])
def test_objects_slam_adds_caster_mod(registry, size, dice):
    block = registry.get("monster", scaled_id(f"animated_object_{size}", 5, 8, 16, 4))
    assert block.actions[0].damage_dice == f"{dice}+7"
    # апкаст: кость за круг и тот же модификатор
    high = registry.get("monster", scaled_id(f"animated_object_{size}", 7, 8, 16, 4))
    assert high.actions[0].damage_dice == f"{int(dice[0]) + 2}{dice[1:]}+7"


def test_medium_object_slam_without_mod(registry):
    block = registry.get("monster", scaled_id("animated_object_medium", 5, 8, 16, 4))
    assert block.actions[0].damage_dice == "1d4+3"


def test_old_id_without_mod_still_builds(registry):
    old = "animated_object_large@5:8:16"
    assert well_formed(old) and registry.has("monster", old)
    assert registry.get("monster", old).actions[0].damage_dice == "2d6+3"


def test_id_carries_spellcasting_mod(registry, cfg):
    engine = engine_with_wizard(registry, cfg)
    hero = engine.heroes["wiz"]
    spell = registry.get("spell", "animate_objects")
    monster_id = conjured.monster_for(hero, registry, spell, 5, "animated_object_large")
    assert monster_id.endswith(f":{ability_mod(hero, 'int')}")
    assert monster_id.count(":") == 3


def test_id_without_mod_for_plain_blocks(registry, cfg):
    engine = engine_with_wizard(registry, cfg)
    spell = registry.get("spell", "summon_dragon")
    monster_id = conjured.monster_for(
        engine.heroes["wiz"], registry, spell, 5, "draconic_spirit_gem"
    )
    assert monster_id.count(":") == 2


@pytest.mark.parametrize("circle", [5, 7])
def test_monster_for_carries_circle_bonus_dc_and_mod(registry, cfg, circle):
    # id несёт круг, бонус атаки, СЛ и мод самого заклинателя (у волшебника -- Инт)
    from ai_dm.rules.derived import spell_attack_bonus, spell_save_dc

    engine = engine_with_wizard(registry, cfg)
    hero = engine.heroes["wiz"]
    spell = registry.get("spell", "animate_objects")
    attack = spell_attack_bonus(hero, registry, spell.id)
    dc = spell_save_dc(hero, registry, spell.id)
    mod = ability_mod(hero, "int")
    got = conjured.monster_for(hero, registry, spell, circle, "animated_object_large")
    assert got == f"animated_object_large@{circle}:{attack}:{dc}:{mod}"
