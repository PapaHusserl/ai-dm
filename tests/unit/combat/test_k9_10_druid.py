# К9.10 (docs/plan-k9.md, «К9.10 — критерии и тестовые сценарии», решения 24–26): друид 6–10 в бою.
#   * Естественное восстановление (Земля 6): пункт natural_recovery:<заклинание>:<круг>:<цель> --
#     заклинание местности без ячейки, действием, на своём круге, раз до длинного отдыха
#     (пул `natural_recovery`);
#   * Мощное заклинательство друида (Ярость стихий 7): + мод. Мдр к урону заговора друида;
#   * Первобытный удар (Ярость стихий 7): раз в свой ход попадание оружием или в облике зверя --
#     +1d8 выбранного типа; пункты атаки с суффиксом :primal:<тип> (cold, fire, lightning, thunder);
#   * Защита природы (Земля 10): иммунитет к отравлению, сопротивление по местности.
import pytest
from combat_kit import ScriptedRng, creature, hp, make_engine, mon, option_ids, turn

from ai_dm.combat.actions import attack
from ai_dm.combat.opportunity import melee_attack_of
from ai_dm.content.models.common import DAMAGE_TYPE_WORDS
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.state.creature import AppliedCondition

FURY = "elemental_fury"
POTENT = "potent_spellcasting"
PRIMAL = "primal_strike"
NATURAL = "natural_recovery"
LAND = "circle_of_the_land_spells"
TYPES = ("cold", "fire", "lightning", "thunder")
LAND_RESIST = {
    "land_arid": "fire", "land_polar": "cold", "land_temperate": "lightning",
    "land_tropical": "poison",
}


def druid_at(registry, level, choice=None, land="land_arid"):
    # Savage Attacker снят (бросает кубики урона дважды)
    hero = build_hero("druid", level, registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    if choice is None:
        hero.sheet.feature_choices.pop(FURY, None)
    else:
        hero.sheet.feature_choices[FURY] = [choice]
    hero.sheet.feature_choices[LAND] = [land]
    return hero


def wis_mod(hero):
    return (hero.sheet.abilities["wis"] - 10) // 2


def fight(registry, cfg, rng, hero):
    engine = make_engine(
        registry, cfg, heroes=[(hero, "hall")], rng=rng,
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "goblin_1").hp_current = 100
    return engine


def dealt(engine):
    return 100 - hp(engine, "goblin_1")


def log(engine):
    return "\n".join(engine.state.log)


def slots(engine):
    pools = creature(engine, "hero").resources
    return {k: v.current for k, v in pools.items() if k.startswith("spell_slot:")}


def natural(engine, spell_id=None):
    head = f"{NATURAL}:{spell_id}" if spell_id else f"{NATURAL}:"
    return [i for i in option_ids(engine, "hero") if i.startswith(head)]


# --- Естественное восстановление: каст ---

def land_fight(registry, cfg, level=6, land="land_arid", rng=None):
    return fight(registry, cfg, rng or ScriptedRng(), druid_at(registry, level, land=land))


def test_land_spell_is_offered_without_a_slot(registry, cfg):
    engine = land_fight(registry, cfg)
    assert f"{NATURAL}:burning_hands:1:hall" in option_ids(engine, "hero")


def test_natural_recovery_has_no_upcast_item(registry, cfg):
    engine = land_fight(registry, cfg)
    assert f"{NATURAL}:burning_hands:2:hall" not in option_ids(engine, "hero")


def test_a_higher_land_spell_is_offered_at_its_circle(registry, cfg):
    engine = land_fight(registry, cfg)
    assert f"{NATURAL}:fireball:3:hall" in option_ids(engine, "hero")


def test_land_spell_of_a_later_level_is_not_offered(registry, cfg):
    # Увядание Пустыни приходит на 7 уровне
    assert not natural(land_fight(registry, cfg, level=6), "blight")
    assert natural(land_fight(registry, cfg, level=7), "blight")


def test_ordinary_prepared_spell_is_not_offered(registry, cfg):
    engine = land_fight(registry, cfg)
    assert "cure_wounds" in engine.heroes["hero"].sheet.prepared_of()
    assert not natural(engine, "cure_wounds")


def test_land_cantrip_is_not_offered(registry, cfg):
    assert not natural(land_fight(registry, cfg), "fire_bolt")


def test_spell_of_another_land_is_not_offered(registry, cfg):
    engine = land_fight(registry, cfg)
    assert not natural(engine, "sleet_storm")
    assert not natural(engine, "hold_person")


def test_the_offered_spells_follow_the_chosen_land(registry, cfg):
    engine = land_fight(registry, cfg, land="land_polar")
    # гоблин в SRD 2024 -- фея: Удержание личности на него не ложится, берём Ледяной шторм
    assert natural(engine, "sleet_storm")
    assert not natural(engine, "burning_hands")


def test_the_offered_spells_follow_a_land_changed_at_rest(registry, cfg):
    hero = druid_at(registry, 6, land="land_arid")
    hero.sheet.feature_choices[LAND] = ["land_tropical"]
    engine = fight(registry, cfg, ScriptedRng(), hero)
    assert natural(engine, "web")
    assert not natural(engine, "burning_hands")


def test_druid_five_has_no_natural_recovery_item(registry, cfg):
    assert not natural(land_fight(registry, cfg, level=5))


def test_natural_recovery_option_has_its_own_kind(registry, cfg):
    engine = land_fight(registry, cfg)
    options = [o for o in engine.available_actions("hero") if o.id.startswith(f"{NATURAL}:")]
    assert options
    assert {o.kind for o in options} == {NATURAL}


def test_natural_recovery_casts_without_a_slot(registry, cfg):
    engine = land_fight(registry, cfg)
    before = slots(engine)
    engine.perform("hero", f"{NATURAL}:blur:2:hero")
    assert "читает" in log(engine)
    assert slots(engine) == before


def test_natural_recovery_takes_the_action_and_the_charge(registry, cfg):
    engine = land_fight(registry, cfg)
    engine.perform("hero", f"{NATURAL}:blur:2:hero")
    assert turn(engine, "hero").action is False
    assert creature(engine, "hero").resources[NATURAL].current == 0


def test_natural_recovery_is_logged(registry, cfg):
    engine = land_fight(registry, cfg)
    engine.perform("hero", f"{NATURAL}:blur:2:hero")
    assert "Естественное восстановление" in log(engine)


def test_natural_recovery_is_gone_until_the_long_rest(registry, cfg):
    engine = land_fight(registry, cfg)
    assert natural(engine)
    engine.perform("hero", f"{NATURAL}:blur:2:hero")
    turn(engine, "hero").action = True
    assert not natural(engine)


def test_natural_recovery_needs_the_action(registry, cfg):
    engine = land_fight(registry, cfg)
    assert natural(engine)
    turn(engine, "hero").action = False
    assert not natural(engine)


def test_ordinary_cast_of_a_land_spell_keeps_the_charge(registry, cfg):
    engine = land_fight(registry, cfg)
    before = slots(engine)
    engine.perform("hero", "cast:blur:2:hero")
    assert creature(engine, "hero").resources[NATURAL].current == 1
    assert slots(engine) != before


def test_natural_recovery_does_not_spend_the_slot_recovery(registry, cfg):
    engine = land_fight(registry, cfg)
    engine.perform("hero", f"{NATURAL}:blur:2:hero")
    assert creature(engine, "hero").resources["natural_recovery_slots"].current == 1


def test_natural_recovery_damages_at_the_spell_circle(registry, cfg):
    # Огненные ладони 3d6 на своём круге: четвёртый d6 упал бы на ScriptedRng
    rng = ScriptedRng(d20=[1], d6=[3, 3, 3])
    engine = land_fight(registry, cfg, rng=rng)
    engine.perform("hero", f"{NATURAL}:burning_hands:1:hall")
    assert dealt(engine) == 9
    assert rng.left("d6") == 0


# --- Мощное заклинательство друида ---

def poison_spray(registry, cfg, choice, level=7):
    hero = druid_at(registry, level, choice)
    hero.sheet.known_of().append("poison_spray")
    rng = ScriptedRng(d20=[1], d12=[5, 3])
    engine = fight(registry, cfg, rng, hero)
    engine.perform("hero", "cast:poison_spray:0:goblin_1")
    return engine


def test_potent_spellcasting_adds_wisdom_once_to_the_druid_cantrip(registry, cfg):
    base = poison_spray(registry, cfg, PRIMAL)
    engine = poison_spray(registry, cfg, POTENT)
    assert dealt(base) == 8
    assert dealt(engine) == 8 + wis_mod(engine.heroes["hero"])


def test_primal_strike_choice_gives_no_cantrip_bonus(registry, cfg):
    assert dealt(poison_spray(registry, cfg, PRIMAL)) == 8


def test_old_druid_without_a_choice_gets_no_cantrip_bonus(registry, cfg):
    assert dealt(poison_spray(registry, cfg, None)) == 8


def test_potent_spellcasting_of_a_druid_names_the_bonus(registry, cfg):
    assert "Мощное заклинательство" in log(poison_spray(registry, cfg, POTENT))


def test_potent_spellcasting_does_not_touch_leveled_druid_spells(registry, cfg):
    hero = druid_at(registry, 7, POTENT)
    rng = ScriptedRng(d20=[1], d6=[3, 3, 3])
    engine = fight(registry, cfg, rng, hero)
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert dealt(engine) == 9


# --- Первобытный удар ---

def strike(registry, cfg, choice, pick="fire", d8=(), rolls=None, level=7, monkey=None):
    rng = ScriptedRng(**(rolls or {"d20": [15], "d4": [3]}), d8=list(d8))
    engine = fight(registry, cfg, rng, druid_at(registry, level, choice))
    if monkey is not None:
        monkey(engine)
    suffix = f":primal:{pick}" if pick else ""
    engine.perform("hero", f"attack:sickle:goblin_1{suffix}")
    return engine, rng


def primal_options(engine):
    return [i for i in option_ids(engine, "hero") if ":primal:" in i]


def test_primal_strike_offers_the_four_damage_types(registry, cfg):
    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, PRIMAL))
    # удар есть на каждом оружии (у друида ещё копьё); здесь -- четыре типа на серпе
    sickle = [i for i in primal_options(engine) if i.startswith("attack:sickle:")]
    assert sorted(sickle) == [f"attack:sickle:goblin_1:primal:{t}" for t in TYPES]


def test_potent_choice_has_no_primal_items(registry, cfg):
    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, POTENT))
    assert not primal_options(engine)


def test_old_druid_without_a_choice_has_no_primal_items(registry, cfg):
    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, None))
    assert not primal_options(engine)


def test_primal_strike_adds_a_d8(registry, cfg):
    base, _ = strike(registry, cfg, POTENT, pick=None)
    engine, _ = strike(registry, cfg, PRIMAL, d8=[5])
    assert dealt(engine) == dealt(base) + 5


@pytest.mark.parametrize("damage_type", TYPES)
def test_primal_strike_uses_the_chosen_type(registry, cfg, damage_type):
    engine, _ = strike(registry, cfg, PRIMAL, pick=damage_type, d8=[5])
    assert DAMAGE_TYPE_WORDS[damage_type] in log(engine)


def test_primal_strike_type_meets_the_resistance_of_the_chosen_type(registry, cfg, monkeypatch):
    base, _ = strike(registry, cfg, POTENT, pick=None)

    def resist_fire(engine):
        monkeypatch.setattr(engine.monster("goblin_1"), "damage_resistances", ["fire"])

    fire, _ = strike(registry, cfg, PRIMAL, "fire", d8=[6], monkey=resist_fire)
    cold, _ = strike(registry, cfg, PRIMAL, "cold", d8=[6], monkey=resist_fire)
    assert dealt(fire) == dealt(base) + 3
    assert dealt(cold) == dealt(base) + 6


def test_primal_strike_needs_a_hit(registry, cfg):
    # d8 не задан: бросок на промахе упал бы на ScriptedRng
    engine, _ = strike(registry, cfg, PRIMAL, rolls={"d20": [2]})
    assert dealt(engine) == 0


def test_primal_strike_stays_offered_after_a_miss(registry, cfg):
    engine, _ = strike(registry, cfg, PRIMAL, rolls={"d20": [2]})
    turn(engine, "hero").action = True
    assert primal_options(engine)


def test_primal_strike_once_per_turn(registry, cfg):
    rng = ScriptedRng(d20=[15, 15], d4=[3, 3], d8=[5])
    engine = fight(registry, cfg, rng, druid_at(registry, 7, PRIMAL))
    engine.perform("hero", "attack:sickle:goblin_1:primal:fire")
    turn(engine, "hero").action = True
    assert not primal_options(engine)
    engine.perform("hero", "attack:sickle:goblin_1")
    assert rng.calls.count("d8") == 1


def test_primal_strike_returns_on_the_next_own_turn(registry, cfg):
    rng = ScriptedRng(d20=[15], d4=[3], d8=[5])
    engine = fight(registry, cfg, rng, druid_at(registry, 7, PRIMAL))
    engine.perform("hero", "attack:sickle:goblin_1:primal:fire")
    engine.expire("end_of_turn", "hero")
    turn(engine, "hero").action = True
    assert primal_options(engine)


def test_primal_strike_does_not_work_in_a_foreign_turn(registry, cfg):
    rng = ScriptedRng(d20=[15], d4=[3])
    engine = fight(registry, cfg, rng, druid_at(registry, 7, PRIMAL))
    engine.state.turn_index = 1
    info = melee_attack_of(engine, "hero")
    attack.attack(engine, "hero", "goblin_1", info, provoked=True)
    assert dealt(engine) > 0
    assert "d8" not in rng.calls


def test_primal_strike_works_in_a_beast_form(registry, cfg):
    hero = druid_at(registry, 7, PRIMAL)
    hero.sheet.feature_choices["wild_shape_forms"] = ["wolf"]
    rng = ScriptedRng(d20=[15, 15], d6=[3, 3], d8=[5])
    engine = fight(registry, cfg, rng, hero)
    engine.perform("hero", "wild_shape:wolf")
    assert "attack:укус:goblin_1:primal:fire" in option_ids(engine, "hero")
    engine.perform("hero", "attack:укус:goblin_1:primal:fire")
    assert rng.calls.count("d8") == 1
    assert "Первобытный удар" in log(engine)


# --- Защита природы ---

def ward_engine(registry, cfg, level=10, land="land_arid"):
    return fight(registry, cfg, ScriptedRng(), druid_at(registry, level, land=land))


def poisoned():
    return AppliedCondition(id="poisoned", source="goblin_1")


def test_natures_ward_blocks_the_poisoned_condition(registry, cfg):
    engine = ward_engine(registry, cfg)
    assert engine.impose("hero", poisoned()) is False
    assert not any(c.id == "poisoned" for c in creature(engine, "hero").conditions)


def test_druid_nine_can_be_poisoned(registry, cfg):
    engine = ward_engine(registry, cfg, level=9)
    assert engine.impose("hero", poisoned()) is True


@pytest.mark.parametrize("land", sorted(LAND_RESIST))
def test_natures_ward_halves_the_damage_of_the_land(registry, cfg, land):
    engine = ward_engine(registry, cfg, land=land)
    assert engine.damage("hero", 10, LAND_RESIST[land]).final == 5


@pytest.mark.parametrize("land", sorted(LAND_RESIST))
def test_natures_ward_resists_only_the_type_of_the_land(registry, cfg, land):
    engine = ward_engine(registry, cfg, land=land)
    other = next(t for t in ("fire", "cold", "lightning", "poison") if t != LAND_RESIST[land])
    assert engine.damage("hero", 10, other).final == 10


def test_a_land_changed_at_rest_changes_the_resistance(registry, cfg):
    hero = druid_at(registry, 10, land="land_arid")
    hero.sheet.feature_choices[LAND] = ["land_polar"]
    engine = fight(registry, cfg, ScriptedRng(), hero)
    assert engine.damage("hero", 10, "fire").final == 10
    assert engine.damage("hero", 10, "cold").final == 5


def test_druid_nine_has_no_land_resistance(registry, cfg):
    engine = ward_engine(registry, cfg, level=9)
    assert engine.damage("hero", 10, "fire").final == 10


def test_druid_without_a_land_has_no_resistance(registry, cfg):
    hero = druid_at(registry, 10)
    hero.sheet.feature_choices.pop(LAND)
    engine = fight(registry, cfg, ScriptedRng(), hero)
    assert engine.damage("hero", 10, "fire").final == 10


# --- Выжившие мутанты: прямые вызовы ---

def ready_info(engine, primal="fire"):
    info = melee_attack_of(engine, "hero")
    info.primal = primal
    return info


def test_both_free_casts_are_offered_together(registry, cfg, monkeypatch):
    from ai_dm.rules import intervention

    engine = land_fight(registry, cfg)
    monkeypatch.setattr(intervention, "has", lambda hero, reg: True)
    monkeypatch.setattr(intervention, "left", lambda hero: True)
    monkeypatch.setattr(intervention, "prepared", lambda hero, reg: ["burning_hands"])
    monkeypatch.setattr(intervention, "fits", lambda spell: True)
    ids = option_ids(engine, "hero")
    assert "divine_intervention:burning_hands:1:hall" in ids
    assert f"{NATURAL}:burning_hands:1:hall" in ids


def test_primal_is_not_ready_for_an_unarmed_hit_outside_a_form(registry, cfg):
    from ai_dm.combat.actions import blessed
    from ai_dm.combat.actions.attack import AttackInfo

    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, PRIMAL))
    unarmed = AttackInfo("unarmed", "melee", 5, None, 1, "bludgeoning")
    assert blessed.primal_ready(engine, "hero", unarmed) is False


def test_primal_is_not_ready_for_an_action_attack_outside_a_form(registry, cfg):
    from ai_dm.combat.actions import blessed
    from ai_dm.combat.actions.attack import AttackInfo

    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, PRIMAL))
    info = AttackInfo("bite", "melee", 5, None, 1, "piercing", weapon_id="sickle", action="bite")
    assert blessed.primal_ready(engine, "hero", info) is False


def test_primal_strike_without_a_chosen_type_adds_nothing(registry, cfg):
    from ai_dm.combat.actions import blessed

    rng = ScriptedRng()
    engine = fight(registry, cfg, rng, druid_at(registry, 7, PRIMAL))
    info = ready_info(engine, primal=None)
    assert blessed.primal_strike(engine, "hero", "goblin_1", info, False) == []
    assert "d8" not in rng.calls


def test_primal_strike_logs_its_name_in_the_roll(registry, cfg):
    from ai_dm.combat.actions import blessed

    engine = fight(registry, cfg, ScriptedRng(d8=[5]), druid_at(registry, 7, PRIMAL))
    blessed.primal_strike(engine, "hero", "goblin_1", ready_info(engine), False)
    assert "Урон (Первобытный удар)" in log(engine)


def test_strike_is_closed_for_a_monster(registry, cfg):
    from ai_dm.combat.actions import blessed

    engine = fight(registry, cfg, ScriptedRng(), druid_at(registry, 7, PRIMAL))
    assert blessed.strike_open(engine, "goblin_1", None, PRIMAL) is False


def test_potent_bonus_is_named_and_is_the_wisdom_modifier(registry, cfg):
    from ai_dm.combat.actions import blessed

    hero = druid_at(registry, 7, POTENT)
    hero.sheet.known_of().append("poison_spray")
    engine = fight(registry, cfg, ScriptedRng(), hero)
    spell = registry.get("spell", "poison_spray")
    bonus = blessed.potent_bonus(engine, "hero", spell)
    assert bonus == [("Мощное заклинательство", wis_mod(hero))]
