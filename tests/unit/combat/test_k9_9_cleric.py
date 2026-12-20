# К9.9 (docs/plan-k9.md, «К9.9 — критерии и тестовые сценарии», решения 4, 22, 23): жрец 6–10.
#   * Благословенный целитель (Жизнь 6): заклинание с ячейкой лечит другого -- жрец сам +2 + круг;
#     лечит только себя -- нет; строка в логе;
#   * Благословенные удары (7): выбор из двух в меню 7-го уровня, лежит в feature_choices;
#   * Божественный удар: раз в свой ход попадание оружием -- +1d8 излучения, цель устойчива --
#     некротического; провоцированная атака (чужой ход) -- без бонуса;
#   * Мощное заклинательство: заговор жреца + Мдр один раз на бросок урона;
#   * Божественное вмешательство (10) в бою: пункт divine_intervention:<заклинание>:<цель>,
#     действие, без ячейки, на своём круге, один раз до длинного отдыха.
from combat_kit import ScriptedRng, creature, hp, make_engine, make_fighter, mon, option_ids, turn

from ai_dm.combat.actions import attack
from ai_dm.combat.opportunity import melee_attack_of
from ai_dm.devtools.grid_heroes import build_hero, fitting, pick
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
)
from ai_dm.state.hero import LevelChoices

STRIKES = "blessed_strikes"
DIVINE = "divine_strike"
POTENT = "potent_spellcasting"
POOL = "divine_intervention"


def cleric_at(registry, level, choice=None, hero_id="cler"):
    # жрец Домена жизни; Savage Attacker снят (бросает кубики урона дважды)
    hero = build_hero("cleric", level, registry)
    hero.id = hero_id
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    if choice is None:
        hero.sheet.feature_choices.pop(STRIKES, None)
    else:
        hero.sheet.feature_choices[STRIKES] = [choice]
    return hero


def wis_mod(hero):
    return (hero.sheet.abilities["wis"] - 10) // 2


def fight(registry, cfg, rng, hero, extra=()):
    engine = make_engine(
        registry, cfg, heroes=[(hero, "hall"), *[(h, "hall") for h in extra]], rng=rng,
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "goblin_1").hp_current = 100
    return engine


def dealt(engine):
    return 100 - hp(engine, "goblin_1")


def log(engine):
    return "\n".join(engine.state.log)


# --- Благословенный целитель ---

def healer(registry, cfg, level=6, rng=None):
    hero = cleric_at(registry, level, DIVINE if level >= 7 else None)
    ally = make_fighter(registry, "ally")
    engine = fight(registry, cfg, rng or ScriptedRng(d8=[3, 4]), hero, extra=[ally])
    creature(engine, "cler").hp_current = 1
    creature(engine, "ally").hp_current = 1
    return engine


def test_blessed_healer_heals_the_caster_two_plus_circle(registry, cfg):
    engine = healer(registry, cfg)
    engine.perform("cler", "cast:cure_wounds:1:ally")
    assert hp(engine, "cler") == 1 + 2 + 1


def test_blessed_healer_uses_the_slot_circle(registry, cfg):
    engine = healer(registry, cfg, rng=ScriptedRng(d8=[1, 1, 1, 1]))
    engine.perform("cler", "cast:cure_wounds:2:ally")
    assert hp(engine, "cler") == 1 + 2 + 2


def test_blessed_healer_is_logged(registry, cfg):
    engine = healer(registry, cfg)
    engine.perform("cler", "cast:cure_wounds:1:ally")
    assert "Благословенный целитель" in log(engine)


def test_healing_only_oneself_gives_no_blessed_healer(registry, cfg):
    engine = healer(registry, cfg)
    engine.perform("cler", "cast:cure_wounds:1:cler")
    # 2d8 (3 + 4) + мод. Мдр + Ученик жизни (2 + круг), без бонуса Благословенного целителя
    assert hp(engine, "cler") == 1 + 7 + wis_mod(engine.heroes["cler"]) + 3
    assert "Благословенный целитель" not in log(engine)


def test_cleric_five_has_no_blessed_healer(registry, cfg):
    engine = healer(registry, cfg, level=5)
    engine.perform("cler", "cast:cure_wounds:1:ally")
    assert hp(engine, "cler") == 1
    assert "Благословенный целитель" not in log(engine)


# --- Благословенные удары: выбор на 7 уровне ---

def cleric_leveling_to(registry, level):
    hero = build_hero("cleric", level - 1, registry)
    level_up(hero, registry)
    return hero, LevelChoices(level=level)


def fill(hero, registry, choices, stop=None):
    # первые варианты до шага stop (не включая) или до конца; возвращает остановивший шаг
    key = next_choice(hero, registry, choices)
    while key is not None and key != stop:
        options = choice_options(hero, registry, key, choices)
        pick(choices, key, fitting(hero, key, options, registry))
        key = next_choice(hero, registry, choices)
    return key


def test_cleric_seven_is_asked_for_blessed_strikes(registry):
    hero, choices = cleric_leveling_to(registry, 7)
    assert fill(hero, registry, choices, stop=STRIKES) == STRIKES
    assert any(STRIKES in m for m in missing_choices(hero, registry, choices))


def test_blessed_strikes_options_are_the_two_strikes(registry):
    hero, choices = cleric_leveling_to(registry, 7)
    assert sorted(choice_options(hero, registry, STRIKES, choices)) == [DIVINE, POTENT]


def test_blessed_strikes_pick_lands_in_feature_choices(registry):
    hero, choices = cleric_leveling_to(registry, 7)
    fill(hero, registry, choices, stop=STRIKES)
    choices.feature_choices[STRIKES] = [POTENT]
    fill(hero, registry, choices)
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices[STRIKES] == [POTENT]


def test_foreign_option_is_rejected_for_blessed_strikes(registry):
    hero, choices = cleric_leveling_to(registry, 7)
    fill(hero, registry, choices, stop=STRIKES)
    choices.feature_choices[STRIKES] = ["lifedrinker"]
    assert any(code == "option_invalid" for code, _ in choice_errors(hero, registry, choices))


def test_cleric_six_is_not_asked_for_blessed_strikes(registry):
    hero, choices = cleric_leveling_to(registry, 6)
    assert fill(hero, registry, choices, stop=STRIKES) is None


# --- Божественный удар ---

def mace(registry, cfg, choice, d8=(), level=7, rolls=None):
    rng = ScriptedRng(**(rolls or {"d20": [15], "d6": [3]}), d8=list(d8))
    engine = fight(registry, cfg, rng, cleric_at(registry, level, choice))
    engine.perform("cler", "attack:mace:goblin_1")
    return engine, rng


def test_divine_strike_adds_a_d8(registry, cfg):
    base, _ = mace(registry, cfg, POTENT)
    engine, _ = mace(registry, cfg, DIVINE, d8=[5])
    assert dealt(engine) == dealt(base) + 5


def test_divine_strike_needs_a_hit(registry, cfg):
    # d8 не задан: бросок на промахе упал бы на ScriptedRng
    engine, _ = mace(registry, cfg, DIVINE, rolls={"d20": [2]})
    assert dealt(engine) == 0


def test_divine_strike_once_per_turn(registry, cfg):
    rng = ScriptedRng(d20=[15, 15], d6=[3, 3], d8=[5])
    engine = fight(registry, cfg, rng, cleric_at(registry, 7, DIVINE))
    engine.perform("cler", "attack:mace:goblin_1")
    turn(engine, "cler").action = True
    engine.perform("cler", "attack:mace:goblin_1")
    assert rng.calls.count("d8") == 1


def test_potent_choice_gives_no_divine_strike(registry, cfg):
    _, rng = mace(registry, cfg, POTENT)
    assert "d8" not in rng.calls


def test_old_cleric_without_a_choice_gets_no_divine_strike(registry, cfg):
    _, rng = mace(registry, cfg, None)
    assert "d8" not in rng.calls


def test_divine_strike_does_not_work_in_a_foreign_turn(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[3])
    engine = fight(registry, cfg, rng, cleric_at(registry, 7, DIVINE))
    engine.state.turn_index = 1
    info = melee_attack_of(engine, "cler")
    attack.attack(engine, "cler", "goblin_1", info, provoked=True)
    assert dealt(engine) > 0
    assert "d8" not in rng.calls


def test_divine_strike_switches_to_necrotic_against_radiant_resistance(registry, cfg, monkeypatch):
    base, _ = mace(registry, cfg, POTENT)
    rng = ScriptedRng(d20=[15], d6=[3], d8=[6])
    engine = fight(registry, cfg, rng, cleric_at(registry, 7, DIVINE))
    # статблок общий с реестром сессии: правка только через monkeypatch
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_resistances", ["radiant"])
    engine.perform("cler", "attack:mace:goblin_1")
    assert dealt(engine) == dealt(base) + 6


def test_divine_strike_switches_to_necrotic_against_radiant_immunity(registry, cfg, monkeypatch):
    base, _ = mace(registry, cfg, POTENT)
    rng = ScriptedRng(d20=[15], d6=[3], d8=[6])
    engine = fight(registry, cfg, rng, cleric_at(registry, 7, DIVINE))
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_immunities", ["radiant"])
    engine.perform("cler", "attack:mace:goblin_1")
    assert dealt(engine) == dealt(base) + 6


def test_spell_attack_gets_no_divine_strike(registry, cfg):
    hero = cleric_at(registry, 7, DIVINE)
    hero.sheet.prepared_of().append("guiding_bolt")
    rng = ScriptedRng(d20=[15, 15], d6=[1, 1, 1, 1])
    engine = fight(registry, cfg, rng, hero)
    engine.perform("cler", "cast:guiding_bolt:1:goblin_1")
    assert dealt(engine) == 4
    assert "d8" not in rng.calls


# --- Мощное заклинательство ---

def flame(registry, cfg, choice, level=7):
    rng = ScriptedRng(d20=[1], d8=[5, 3])
    engine = fight(registry, cfg, rng, cleric_at(registry, level, choice))
    engine.perform("cler", "cast:sacred_flame:0:goblin_1")
    return engine


def test_potent_spellcasting_adds_wisdom_once_to_the_cantrip(registry, cfg):
    base = flame(registry, cfg, DIVINE)
    engine = flame(registry, cfg, POTENT)
    assert dealt(base) == 8
    assert dealt(engine) == 8 + wis_mod(engine.heroes["cler"])


def test_divine_strike_choice_gives_no_cantrip_bonus(registry, cfg):
    assert dealt(flame(registry, cfg, DIVINE)) == 8


def test_old_cleric_without_a_choice_gets_no_cantrip_bonus(registry, cfg):
    assert dealt(flame(registry, cfg, None)) == 8


def test_potent_spellcasting_does_not_touch_leveled_spells(registry, cfg):
    hero = cleric_at(registry, 7, POTENT)
    hero.sheet.prepared_of().append("guiding_bolt")
    rng = ScriptedRng(d20=[15, 15], d6=[1, 1, 1, 1])
    engine = fight(registry, cfg, rng, hero)
    engine.perform("cler", "cast:guiding_bolt:1:goblin_1")
    assert dealt(engine) == 4


# --- Божественное вмешательство в бою ---

def intervention(registry, cfg, level=10, rng=None, ally_hp=1):
    hero = cleric_at(registry, level, DIVINE if level >= 7 else None)
    ally = build_hero("fighter", 5, registry)
    ally.id = "ally"
    engine = fight(registry, cfg, rng or ScriptedRng(d8=[3, 4]), hero, extra=[ally])
    creature(engine, "ally").hp_current = ally_hp
    return engine


def offered(engine, spell_id, ref="cler"):
    head = f"{POOL}:{spell_id}"
    return [i for i in option_ids(engine, ref) if i == head or i.startswith(head + ":")]


def slots(engine):
    pools = creature(engine, "cler").resources
    return {k: v.current for k, v in pools.items() if k.startswith("spell_slot:")}


def test_prepared_spell_is_offered_for_intervention(registry, cfg):
    engine = intervention(registry, cfg)
    assert f"{POOL}:cure_wounds:1:ally" in option_ids(engine, "cler")


def test_intervention_has_no_upcast_item(registry, cfg):
    engine = intervention(registry, cfg)
    assert f"{POOL}:cure_wounds:2:ally" not in option_ids(engine, "cler")


def test_always_prepared_domain_spell_is_offered_for_intervention(registry, cfg):
    engine = intervention(registry, cfg)
    assert "death_ward" not in engine.heroes["cler"].sheet.prepared_of()
    assert offered(engine, "death_ward")


def test_unprepared_spell_is_not_offered_for_intervention(registry, cfg):
    engine = intervention(registry, cfg)
    assert not offered(engine, "guiding_bolt")


def test_spell_of_another_class_is_not_offered_for_intervention(registry, cfg):
    engine = intervention(registry, cfg)
    engine.heroes["cler"].sheet.prepared_of().append("magic_missile")
    assert not offered(engine, "magic_missile")


def test_intervention_heals_at_the_spell_circle_without_a_slot(registry, cfg):
    rng = ScriptedRng(d8=[3, 4])
    engine = intervention(registry, cfg, rng=rng)
    before = slots(engine)
    engine.perform("cler", f"{POOL}:cure_wounds:1:ally")
    # 2d8 на круге заклинания (третий d8 упал бы на ScriptedRng) + мод. Мдр
    assert hp(engine, "ally") >= 1 + 7 + wis_mod(engine.heroes["cler"])
    assert rng.left("d8") == 0
    assert slots(engine) == before


def test_intervention_takes_the_action_and_the_charge(registry, cfg):
    engine = intervention(registry, cfg)
    engine.perform("cler", f"{POOL}:cure_wounds:1:ally")
    assert turn(engine, "cler").action is False
    assert turn(engine, "cler").bonus is True
    assert creature(engine, "cler").resources[POOL].current == 0


def test_intervention_is_gone_until_the_long_rest(registry, cfg):
    engine = intervention(registry, cfg)
    engine.perform("cler", f"{POOL}:cure_wounds:1:ally")
    turn(engine, "cler").action = True
    assert not [i for i in option_ids(engine, "cler") if i.startswith(f"{POOL}:")]


def test_intervention_needs_the_action(registry, cfg):
    engine = intervention(registry, cfg)
    turn(engine, "cler").action = False
    assert not [i for i in option_ids(engine, "cler") if i.startswith(f"{POOL}:")]


def test_cleric_nine_has_no_intervention(registry, cfg):
    engine = intervention(registry, cfg, level=9)
    assert not [i for i in option_ids(engine, "cler") if i.startswith(f"{POOL}:")]


# --- Выжившие мутанты: Божественный удар, прямой вызов ---

def strike_engine(registry, cfg, rng, monsters=("goblin_warrior",)):
    hero = cleric_at(registry, 7, DIVINE)
    refs = [mon(f"{m}_{i}", m, "hall") for i, m in enumerate(monsters, start=1)]
    engine = make_engine(registry, cfg, heroes=[(hero, "hall")], rng=rng, monsters=refs)
    return engine, melee_attack_of(engine, "cler")


def test_divine_strike_event_describes_the_extra_hit(registry, cfg):
    from ai_dm.combat.actions import blessed

    engine, info = strike_engine(registry, cfg, ScriptedRng(d8=[5]))
    events = blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False)
    assert events[0].type == "attack"
    assert events[0].data == {
        "attacker": "cler", "target": "goblin_warrior_1", "weapon": DIVINE, "mode": "spell",
        "outcome": "auto", "damage": 5,
    }


def test_divine_strike_remembers_who_hit_the_target(registry, cfg):
    from ai_dm.combat.actions import blessed

    engine, info = strike_engine(registry, cfg, ScriptedRng(d8=[5]))
    creature(engine, "goblin_warrior_1").hp_current = 1
    events = blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False)
    assert engine.part("goblin_warrior_1").last_hit_by == "cler"
    assert [e.data["by"] for e in events if e.type == "monster_died"] == ["cler"]


def test_divine_strike_logs_the_roll_and_the_target_hp(registry, cfg):
    from ai_dm.combat.actions import blessed

    engine, info = strike_engine(registry, cfg, ScriptedRng(d8=[5]))
    blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False)
    from ai_dm.content.models.common import DAMAGE_TYPE_WORDS

    assert "Урон (Божественный удар)" in log(engine)
    # тип урона стоит в строке броска
    assert DAMAGE_TYPE_WORDS["radiant"] in log(engine)
    assert f"  {engine.name('goblin_warrior_1')}: HP" in log(engine)


def test_divine_strike_flag_lasts_until_the_end_of_the_own_turn(registry, cfg):
    from ai_dm.combat.actions import blessed

    rng = ScriptedRng(d8=[5, 5])
    engine, info = strike_engine(registry, cfg, rng)
    blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False)
    flags = [e for e in creature(engine, "cler").active_effects if e.id == "divine_strike_used"]
    assert [(e.kind, e.expires.kind, e.expires.owner) for e in flags] == [
        ("flag", "end_of_turn", "cler"),
    ]
    engine.expire("end_of_turn", "cler")
    blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False)
    assert rng.calls.count("d8") == 2


def test_divine_strike_is_not_added_to_an_unarmed_hit(registry, cfg):
    from ai_dm.combat.actions import blessed
    from ai_dm.combat.actions.attack import AttackInfo

    rng = ScriptedRng()
    engine, _ = strike_engine(registry, cfg, rng)
    unarmed = AttackInfo("unarmed", "melee", 5, None, 1, "bludgeoning")
    assert blessed.divine_strike(engine, "cler", "goblin_warrior_1", unarmed, False) == []
    assert "d8" not in rng.calls


def test_divine_strike_crit_does_not_let_undead_fortitude_save(registry, cfg, monkeypatch):
    from ai_dm.combat.actions import blessed

    # d20 нужен только лишнему спасброску Стойкости нежити: при крите его быть не должно
    rng = ScriptedRng(d8=[5, 5], d20=[20])
    engine, info = strike_engine(registry, cfg, rng, monsters=("zombie",))
    # излучение запрещено: удар некротический, Стойкость нежити его не отменяет
    monkeypatch.setattr(engine.monster("zombie_1"), "damage_resistances", ["radiant"])
    creature(engine, "zombie_1").hp_current = 3
    blessed.divine_strike(engine, "cler", "zombie_1", info, True)
    assert hp(engine, "zombie_1") == 0


def test_divine_strike_does_not_hit_a_target_that_is_not_standing(registry, cfg):
    from ai_dm.combat.actions import blessed

    rng = ScriptedRng()
    engine, info = strike_engine(registry, cfg, rng)
    engine.part("goblin_warrior_1").status = "down"
    assert blessed.divine_strike(engine, "cler", "goblin_warrior_1", info, False) == []
    assert "d8" not in rng.calls


def test_strike_type_is_radiant_against_a_hero(registry, cfg):
    from ai_dm.combat.actions import blessed

    ally = make_fighter(registry, "ally")
    engine = fight(registry, cfg, ScriptedRng(), cleric_at(registry, 7, DIVINE), extra=[ally])
    assert blessed.strike_type(engine, "ally") == "radiant"


def test_strike_type_is_radiant_when_both_types_are_blocked(registry, cfg, monkeypatch):
    from ai_dm.combat.actions import blessed

    engine = fight(registry, cfg, ScriptedRng(), cleric_at(registry, 7, DIVINE))
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_resistances", ["radiant"])
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_immunities", ["necrotic"])
    assert blessed.strike_type(engine, "goblin_1") == "radiant"


def test_strike_type_is_necrotic_against_radiant_resistance(registry, cfg, monkeypatch):
    from ai_dm.combat.actions import blessed

    engine = fight(registry, cfg, ScriptedRng(), cleric_at(registry, 7, DIVINE))
    monkeypatch.setattr(engine.monster("goblin_1"), "damage_resistances", ["radiant"])
    assert blessed.strike_type(engine, "goblin_1") == "necrotic"


# --- Мощное заклинательство: строка бонуса ---

def test_potent_spellcasting_names_the_bonus_in_the_roll(registry, cfg):
    assert "Мощное заклинательство" in log(flame(registry, cfg, POTENT))


# --- Лечение, прямой вызов ---

def heal_engine(registry, cfg, rng=None, level=6):
    ally = build_hero("fighter", 5, registry)
    ally.id = "ally"
    hero = cleric_at(registry, level, DIVINE if level >= 7 else None)
    engine = fight(registry, cfg, rng or ScriptedRng(d8=[1, 1, 1, 1]), hero, extra=[ally])
    creature(engine, "ally").hp_current = 1
    return engine


def heal_directly(engine, target):
    from ai_dm.combat.actions import cast

    spell = engine.registry.get("spell", "cure_wounds")
    cast.cast_heal(engine, "cler", spell, target, 1)


def test_healing_a_group_heals_every_target(registry, cfg):
    engine = heal_engine(registry, cfg, ScriptedRng(d8=[1] * 10), level=10)
    creature(engine, "cler").hp_current = 1
    engine.perform("cler", "cast:mass_cure_wounds:5:cler,ally")
    assert hp(engine, "cler") > 1
    assert hp(engine, "ally") > 1


def test_beacon_of_hope_makes_the_heal_use_maximum_dice(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    # ScriptedRng без d8: с Маяком надежды кости не бросаются
    engine = heal_engine(registry, cfg, ScriptedRng())
    creature(engine, "ally").active_effects.append(
        ActiveEffect(id="beacon_of_hope", source="cler", kind="heal_max")
    )
    engine.perform("cler", "cast:cure_wounds:1:ally")
    assert hp(engine, "ally") >= 1 + 16 + wis_mod(engine.heroes["cler"])


def test_heal_rolls_the_dice_of_the_slot_circle(registry, cfg):
    rng = ScriptedRng(d8=[1, 1, 1, 1])
    engine = heal_engine(registry, cfg, rng)
    engine.perform("cler", "cast:cure_wounds:2:ally")
    assert rng.left("d8") == 0


def test_heal_raises_a_downed_target(registry, cfg):
    engine = heal_engine(registry, cfg)
    creature(engine, "ally").hp_current = 0
    engine.part("ally").status = "down"
    heal_directly(engine, "ally")
    assert engine.part("ally").status == "active"


def test_heal_does_not_raise_a_fled_target(registry, cfg):
    engine = heal_engine(registry, cfg)
    engine.part("ally").status = "fled"
    heal_directly(engine, "ally")
    assert engine.part("ally").status == "fled"


def test_heal_to_one_hp_raises_a_downed_target(registry, cfg, monkeypatch):
    from ai_dm.combat.actions import cast

    engine = heal_engine(registry, cfg)
    creature(engine, "ally").hp_current = 0
    engine.part("ally").status = "down"
    monkeypatch.setattr(cast, "roll_heal", lambda *args, **kwargs: (1, ""))
    heal_directly(engine, "ally")
    assert engine.part("ally").status == "active"


def test_heal_for_nothing_leaves_a_downed_target_down(registry, cfg, monkeypatch):
    from ai_dm.combat.actions import cast

    engine = heal_engine(registry, cfg)
    creature(engine, "ally").hp_current = 0
    engine.part("ally").status = "down"
    monkeypatch.setattr(cast, "roll_heal", lambda *args, **kwargs: (0, ""))
    heal_directly(engine, "ally")
    assert engine.part("ally").status == "down"


# --- Божественное вмешательство: подменю ---

def test_intervention_skips_a_downed_target_of_a_hostile_spell(registry, cfg):
    hero = cleric_at(registry, 10, DIVINE)
    hero.sheet.prepared_of().append("guiding_bolt")
    engine = make_engine(
        registry, cfg, heroes=[(hero, "hall")], rng=ScriptedRng(),
        monsters=[mon("goblin_1", "goblin_warrior", "hall"),
                  mon("goblin_2", "goblin_warrior", "hall")],
    )
    engine.part("goblin_1").status = "down"
    creature(engine, "goblin_1").hp_current = 0
    assert offered(engine, "guiding_bolt") == [f"{POOL}:guiding_bolt:1:goblin_2"]


def test_intervention_offers_a_healing_spell_to_a_downed_ally(registry, cfg):
    engine = intervention(registry, cfg)
    engine.part("ally").status = "down"
    creature(engine, "ally").hp_current = 0
    assert f"{POOL}:cure_wounds:1:ally" in option_ids(engine, "cler")


def test_intervention_option_has_its_own_kind(registry, cfg):
    engine = intervention(registry, cfg)
    options = [o for o in engine.available_actions("cler") if o.id.startswith(f"{POOL}:")]
    assert options
    assert {o.kind for o in options} == {POOL}
