# К9.2 «Заклинания 5-го круга, готовые виды» (docs/plan-k9.md): Конус холода (область, спасбросок
# Тел, 8d8 холодом), Множественное лечение ран (до шести целей), Удержание чудовища (паралич любого
# существа), Смертельное облако и Нашествие насекомых (призыв со спасброском Тел на концентрации),
# Магическая длань (призыв с атакой заклинанием 5d8) сотворяются в бою ячейкой 5-го круга; без
# ячейки 5-го круга пункта нет.
from combat_kit import (
    ScriptedRng,
    creature,
    hp,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    option_ids,
    set_hp,
)

from ai_dm.state.creature import ResourcePool

GOBLIN = [mon("goblin_1", "goblin_warrior", "balcony")]
SPELLS = (
    "cone_of_cold", "mass_cure_wounds", "hold_monster", "cloudkill", "insect_plague", "arcane_hand",
)


def wizard(registry, slot5=1):
    hero = make_wizard(registry)
    hero.sheet.prepared_of().extend(SPELLS)
    hero.creature.resources["spell_slot:5"] = ResourcePool(current=slot5, max=1)
    return hero


def solo(registry, cfg, rng=None, slot5=1):
    heroes = [(wizard(registry, slot5), "hall"), (make_fighter(registry, "ally"), "hall")]
    engine = make_engine(registry, cfg, heroes=heroes, monsters=GOBLIN, rng=rng)
    creature(engine, "goblin_1").hp_max = 100
    set_hp(engine, "goblin_1", 100)
    return engine


def slot5(engine):
    return engine.heroes["wiz"].creature.resources["spell_slot:5"].current


def test_menu_offers_fifth_circle_spells(registry, cfg):
    ids = option_ids(solo(registry, cfg), "wiz")
    for one in (
        "cast:cone_of_cold:5:balcony", "cast:mass_cure_wounds:5:wiz,ally",
        "cast:hold_monster:5:goblin_1", "cast:cloudkill:5:balcony",
        "cast:insect_plague:5:balcony", "cast:arcane_hand:5:goblin_1",
    ):
        assert one in ids


def test_no_fifth_circle_slot_no_option(registry, cfg):
    ids = option_ids(solo(registry, cfg, slot5=0), "wiz")
    assert not any(i.startswith(f"cast:{s}:") for s in SPELLS for i in ids)


def test_cone_of_cold_failed_save_deals_full_damage_and_spends_the_slot(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[1], d8=[1] * 8))
    engine.perform("wiz", "cast:cone_of_cold:5:balcony")
    assert hp(engine, "goblin_1") == 92
    assert slot5(engine) == 0


def test_cone_of_cold_successful_save_halves(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[20], d8=[2] * 8))
    engine.perform("wiz", "cast:cone_of_cold:5:balcony")
    assert hp(engine, "goblin_1") == 92


def test_mass_cure_wounds_heals_each_target(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d8=[1] * 10))
    set_hp(engine, "wiz", 1)
    set_hp(engine, "ally", 1)
    engine.perform("wiz", "cast:mass_cure_wounds:5:wiz,ally")
    assert hp(engine, "wiz") > 5
    assert hp(engine, "ally") > 5
    assert slot5(engine) == 0


def test_hold_monster_paralyzes_on_failed_save(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[1]))
    engine.perform("wiz", "cast:hold_monster:5:goblin_1")
    assert "paralyzed" in {c.id for c in creature(engine, "goblin_1").conditions}
    assert creature(engine, "wiz").concentration.spell_id == "hold_monster"


def test_cloudkill_holds_concentration_and_poisons_on_failed_save(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[1], d8=[1] * 5))
    engine.perform("wiz", "cast:cloudkill:5:balcony")
    assert creature(engine, "wiz").concentration.spell_id == "cloudkill"
    engine.part("wiz").turn.bonus = True
    engine.perform("wiz", "summon_attack:cloudkill:goblin_1")
    assert hp(engine, "goblin_1") == 95


def test_insect_plague_holds_concentration(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng())
    engine.perform("wiz", "cast:insect_plague:5:balcony")
    assert creature(engine, "wiz").concentration.spell_id == "insect_plague"
    assert slot5(engine) == 0


def test_arcane_hand_strikes_on_cast(registry, cfg):
    engine = solo(registry, cfg, ScriptedRng(d20=[15], d8=[1] * 5))
    engine.perform("wiz", "cast:arcane_hand:5:goblin_1")
    assert hp(engine, "goblin_1") == 95
    assert creature(engine, "wiz").concentration.spell_id == "arcane_hand"
