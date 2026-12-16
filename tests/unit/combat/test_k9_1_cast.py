# К9.1 «Заклинания 4-го круга, готовые виды» (docs/plan-k9.md): Увядание (спасбросок Тел, 8d8
# некротического, половина при успехе), Очарование чудовища (спасбросок Мдр, очарован, любой тип
# существа), Призыв лесных существ (аура 5d8 силовым полем), Переносящая дверь (телепорт на 500 фт.)
# сотворяются в бою ячейкой 4-го круга; без ячейки 4-го круга пункта нет.
from combat_kit import ScriptedRng, creature, hp, make_engine, make_wizard, mon, option_ids, set_hp

from ai_dm.state.creature import ResourcePool

GOBLIN = [mon("goblin_1", "goblin_warrior", "balcony")]
SPELLS = ("blight", "charm_monster", "conjure_woodland_beings", "dimension_door")


def wizard(registry, slot4=1):
    hero = make_wizard(registry)
    hero.sheet.prepared_of().extend(SPELLS)
    hero.creature.resources["spell_slot:4"] = ResourcePool(current=slot4, max=1)
    return hero


def solo(registry, cfg, rng=None, slot4=1):
    return make_engine(
        registry, cfg, heroes=[(wizard(registry, slot4), "hall")], monsters=GOBLIN, rng=rng,
    )


def slot4(engine):
    return engine.heroes["wiz"].creature.resources["spell_slot:4"].current


def test_menu_offers_fourth_circle_spells(registry, cfg):
    ids = option_ids(solo(registry, cfg), "wiz")
    assert "cast:blight:4:goblin_1" in ids
    assert "cast:charm_monster:4:goblin_1" in ids
    assert any(i.startswith("cast:dimension_door:4:") for i in ids)
    assert any(i.startswith("cast:conjure_woodland_beings:4") for i in ids)


def test_no_fourth_circle_slot_no_option(registry, cfg):
    ids = option_ids(solo(registry, cfg, slot4=0), "wiz")
    assert not any(i.startswith("cast:blight:") for i in ids)


def test_blight_failed_save_deals_full_damage_and_spends_the_slot(registry, cfg):
    rng = ScriptedRng(d20=[1], d8=[1] * 8)
    engine = solo(registry, cfg, rng)
    creature(engine, "goblin_1").hp_max = 100
    set_hp(engine, "goblin_1", 100)
    engine.perform("wiz", "cast:blight:4:goblin_1")
    assert hp(engine, "goblin_1") == 92
    assert slot4(engine) == 0


def test_blight_successful_save_halves(registry, cfg):
    rng = ScriptedRng(d20=[20], d8=[2] * 8)
    engine = solo(registry, cfg, rng)
    creature(engine, "goblin_1").hp_max = 100
    set_hp(engine, "goblin_1", 100)
    engine.perform("wiz", "cast:blight:4:goblin_1")
    assert hp(engine, "goblin_1") == 92


def test_charm_monster_charms_on_failed_save(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[1]))
    engine.perform("wiz", "cast:charm_monster:4:goblin_1")
    assert "charmed" in {c.id for c in creature(engine, "goblin_1").conditions}


def test_dimension_door_moves_the_caster(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng())
    engine.perform("wiz", "cast:dimension_door:4:door")
    assert engine.part("wiz").zone_id == "door"
    assert slot4(engine) == 0


def test_conjure_woodland_beings_holds_concentration(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng())
    option = [o for o in engine.available_actions("wiz")
              if o.id.startswith("cast:conjure_woodland_beings:4")][0]
    engine.perform("wiz", option.id)
    assert creature(engine, "wiz").concentration.spell_id == "conjure_woodland_beings"
