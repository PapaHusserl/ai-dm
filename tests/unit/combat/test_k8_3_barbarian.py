# Шаг К8.3 (docs/plan-k8.md, «Тестовые сценарии» К8.3; решения 8-10): варвар 6-10.
#   * Безумная ярость (Берсерк 6): в ярости нет очарования и испуга, вход в ярость их снимает;
#   * Дикий инстинкт (7): преимущество на инициативу, внезапность гасит его;
#   * Инстинктивный бросок (7): пункты «Ярость с броском в <зону>» (rage_pounce:<зона>, бонусное);
#   * Жестокий удар (9): бесплатные пункты brutal_strike:forceful|hamstring при Безрассудной атаке,
#     следующая атака Силой без преимущества, +1к10, толчок (и подход brutal_follow) или подсечка;
#   * Ответный удар (Берсерк 10): barbarian.retaliate(engine, attacker_ref, target_ref).
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    custom_registry,
    hp,
    make_engine,
    make_fighter,
    mon,
    option_ids,
    part,
    set_hp,
    turn,
)
from test_barbarian_combat import barbarian_at, duel, rage_on

from ai_dm.combat.actions import attack, barbarian
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import hero_feature_ids
from ai_dm.state.creature import ActiveEffect, AppliedCondition, Expiry
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND
from ai_dm.ui.menu_rows import RANK_BY_KIND

ATTACK = "attack:greataxe:goblin_1"
NEW_KINDS = ("rage_pounce", "brutal_strike", "brutal_follow")


def log_text(engine):
    return "\n".join(engine.state.log)


def option_of(engine, option_id):
    return {o.id: o for o in engine.available_actions("hero")}[option_id]


def of_kind(engine, kind):
    return [o for o in engine.available_actions("hero") if o.kind == kind]


def effects(engine, ref, effect_id):
    return [e for e in creature(engine, ref).active_effects if e.id == effect_id]


def condition(engine, condition_id):
    return AppliedCondition(id=condition_id, source="goblin_1")


def has_condition(engine, condition_id):
    return condition_id in [c.id for c in engine.creature("hero").conditions]


# --- умения в данных ---

def test_hero_ten_has_the_new_features(registry):
    ids = hero_feature_ids(build_hero("barbarian", 10, registry), registry)
    for wanted in ("mindless_rage", "feral_instinct", "instinctive_pounce", "brutal_strike",
                   "retaliation"):
        assert wanted in ids


def test_hero_five_has_none_of_the_new_features(registry):
    ids = hero_feature_ids(build_hero("barbarian", 5, registry), registry)
    for absent in ("mindless_rage", "feral_instinct", "instinctive_pounce", "brutal_strike",
                   "retaliation"):
        assert absent not in ids


def test_berserker_six_gets_mindless_rage_and_not_before(registry):
    five = hero_feature_ids(barbarian_at(registry, level=5, subclass="berserker"), registry)
    six = hero_feature_ids(barbarian_at(registry, level=6, subclass="berserker"), registry)
    assert "mindless_rage" not in five and "mindless_rage" in six


def test_class_features_come_at_their_levels(registry):
    six = hero_feature_ids(barbarian_at(registry, level=6), registry)
    seven = hero_feature_ids(barbarian_at(registry, level=7), registry)
    eight = hero_feature_ids(barbarian_at(registry, level=8), registry)
    nine = hero_feature_ids(barbarian_at(registry, level=9), registry)
    assert not {"feral_instinct", "instinctive_pounce"} & set(six)
    assert {"feral_instinct", "instinctive_pounce"} <= set(seven)
    assert "brutal_strike" not in eight and "brutal_strike" in nine


def test_retaliation_is_berserker_ten_only(registry):
    nine = hero_feature_ids(barbarian_at(registry, level=9, subclass="berserker"), registry)
    ten = hero_feature_ids(barbarian_at(registry, level=10, subclass="berserker"), registry)
    plain = hero_feature_ids(barbarian_at(registry, level=10), registry)
    assert "retaliation" not in nine and "retaliation" in ten
    assert "retaliation" not in plain


def test_new_features_exist_in_the_registry(registry):
    for feature_id in ("mindless_rage", "feral_instinct", "instinctive_pounce", "brutal_strike",
                       "retaliation"):
        assert registry.get("feature", feature_id).id == feature_id


def test_new_kinds_are_in_the_menu_tables():
    for kind in NEW_KINDS:
        assert kind in CATEGORY_BY_KIND
        assert kind in RANK_BY_KIND


# --- 1-3: Безумная ярость ---

@pytest.mark.parametrize("condition_id", ["charmed", "frightened"])
def test_raging_berserker_six_cannot_get_charm_or_fear(registry, cfg, condition_id):
    engine = duel(registry, cfg, barbarian_at(registry, level=6, subclass="berserker"))
    rage_on(engine)
    assert engine.impose("hero", condition(engine, condition_id)) is False
    assert not has_condition(engine, condition_id)


def test_mindless_rage_refusal_is_logged(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=6, subclass="berserker"))
    rage_on(engine)
    engine.impose("hero", condition(engine, "frightened"))
    assert "Безумная ярость" in engine.state.log[-1]


def test_raging_berserker_still_gets_other_conditions(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=6, subclass="berserker"))
    rage_on(engine)
    assert engine.impose("hero", condition(engine, "poisoned")) is True


@pytest.mark.parametrize("condition_id", ["charmed", "frightened"])
def test_berserker_six_outside_rage_gets_charm_and_fear(registry, cfg, condition_id):
    engine = duel(registry, cfg, barbarian_at(registry, level=6, subclass="berserker"))
    assert engine.impose("hero", condition(engine, condition_id)) is True
    assert has_condition(engine, condition_id)


@pytest.mark.parametrize("condition_id", ["charmed", "frightened"])
def test_raging_berserker_five_gets_charm_and_fear(registry, cfg, condition_id):
    engine = duel(registry, cfg, barbarian_at(registry, level=5, subclass="berserker"))
    rage_on(engine)
    assert engine.impose("hero", condition(engine, condition_id)) is True


@pytest.mark.parametrize("condition_id", ["charmed", "frightened"])
def test_raging_barbarian_six_without_subclass_gets_charm_and_fear(registry, cfg, condition_id):
    engine = duel(registry, cfg, barbarian_at(registry, level=6))
    rage_on(engine)
    assert engine.impose("hero", condition(engine, condition_id)) is True


def test_entering_rage_removes_charm_and_fear_of_berserker_six(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=6, subclass="berserker"))
    for name in ("charmed", "frightened", "poisoned"):
        engine.impose("hero", condition(engine, name))
    rage_on(engine)
    assert not has_condition(engine, "charmed")
    assert not has_condition(engine, "frightened")
    assert has_condition(engine, "poisoned")


@pytest.mark.parametrize("level,subclass", [(5, "berserker"), (6, None)])
def test_entering_rage_keeps_charm_and_fear_without_mindless_rage(registry, cfg, level, subclass):
    engine = duel(registry, cfg, barbarian_at(registry, level=level, subclass=subclass))
    for name in ("charmed", "frightened"):
        engine.impose("hero", condition(engine, name))
    rage_on(engine)
    assert has_condition(engine, "charmed") and has_condition(engine, "frightened")


# --- 4: Дикий инстинкт ---

def start_engine(registry, cfg, hero, rng, surprised=False):
    engine = make_engine(
        registry, cfg, heroes=[hero], monsters=[mon("goblin_1", "goblin_warrior", "hall")],
        rng=rng, started=False,
    )
    part(engine, "hero").surprised = surprised
    engine.start()
    return engine


def test_barbarian_seven_rolls_initiative_with_advantage(registry, cfg):
    hero = barbarian_at(registry, level=7)
    engine = start_engine(registry, cfg, hero, ScriptedRng(d20=[3, 15, 10]))
    assert part(engine, "hero").initiative == 16


def test_barbarian_six_rolls_initiative_with_one_die(registry, cfg):
    rng = ScriptedRng(d20=[10, 10])
    engine = start_engine(registry, cfg, barbarian_at(registry, level=6), rng)
    assert part(engine, "hero").initiative == 11
    assert rng.left("d20") == 0


def test_surprise_cancels_feral_instinct_advantage(registry, cfg):
    rng = ScriptedRng(d20=[10, 10])
    engine = start_engine(registry, cfg, barbarian_at(registry, level=7), rng, surprised=True)
    assert part(engine, "hero").initiative == 11
    assert rng.left("d20") == 0


def test_surprised_barbarian_six_keeps_disadvantage(registry, cfg):
    engine = start_engine(
        registry, cfg, barbarian_at(registry, level=6), ScriptedRng(d20=[10, 3, 10]), surprised=True
    )
    assert part(engine, "hero").initiative == 4


# --- 5: Инстинктивный бросок ---

def pounce_ids(engine):
    return sorted(o.id for o in of_kind(engine, "rage_pounce"))


def test_barbarian_seven_sees_pounce_into_adjacent_zones(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=7))
    assert pounce_ids(engine) == ["rage_pounce:balcony", "rage_pounce:door"]


def test_pounce_option_shape(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=7))
    option = option_of(engine, "rage_pounce:door")
    assert (option.kind, option.cost, option.params) == ("rage_pounce", "bonus", {"zone": "door"})
    assert "Ярость с броском" in option.label


def test_barbarian_six_has_no_pounce(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=6))
    assert pounce_ids(engine) == []


def test_no_pounce_without_rage_charges(registry, cfg):
    hero = barbarian_at(registry, level=7)
    hero.creature.resources["rage"].current = 0
    assert pounce_ids(duel(registry, cfg, hero)) == []


def test_no_pounce_while_already_raging(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=7))
    rage_on(engine)
    turn(engine, "hero").bonus = True
    assert pounce_ids(engine) == []


def test_pounce_rages_and_moves_without_spending_movement(registry, cfg):
    hero = barbarian_at(registry, level=7)
    engine = duel(registry, cfg, hero)
    engine.perform("hero", "rage_pounce:door")
    assert barbarian.raging(engine, "hero")
    pool = hero.creature.resources["rage"]
    assert pool.current == pool.max - 1
    assert turn(engine, "hero").bonus is False
    assert part(engine, "hero").zone_id == "door"
    assert turn(engine, "hero").move == 1


def test_pounce_out_of_enemy_zone_follows_general_exit_rules(registry, cfg):
    # Быстрое движение варвара 7 в ярости снимает провокацию
    engine = duel(registry, cfg, barbarian_at(registry, level=7))
    engine.perform("hero", "rage_pounce:door")
    assert turn(engine, "goblin_1").reaction is True
    assert any("Быстрое движение" in line for line in engine.state.log)


# --- 6: меню Жестокого удара ---

def brutal_ids(engine):
    return sorted(o.id for o in of_kind(engine, "brutal_strike"))


def reckless_engine(registry, cfg, level=9, rng=None, hero=None):
    hero = hero or barbarian_at(registry, level=level, subclass="berserker")
    engine = duel(registry, cfg, hero, rng)
    engine.perform("hero", "reckless_attack")
    return engine


def test_brutal_options_with_active_reckless_attack(registry, cfg):
    engine = reckless_engine(registry, cfg)
    assert brutal_ids(engine) == ["brutal_strike:forceful", "brutal_strike:hamstring"]


def test_brutal_option_shape(registry, cfg):
    engine = reckless_engine(registry, cfg)
    option = option_of(engine, "brutal_strike:hamstring")
    assert (option.kind, option.cost, option.params) == (
        "brutal_strike", "free", {"effect": "hamstring"},
    )


def test_no_brutal_options_without_reckless_attack(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=9))
    assert brutal_ids(engine) == []


def test_barbarian_eight_has_no_brutal_options(registry, cfg):
    assert brutal_ids(reckless_engine(registry, cfg, level=8)) == []


def test_no_brutal_options_after_choice(registry, cfg):
    engine = reckless_engine(registry, cfg)
    engine.perform("hero", "brutal_strike:forceful")
    assert brutal_ids(engine) == []


# --- 7: следующая атака ---

def test_chosen_brutal_strike_removes_reckless_advantage(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    assert rng.left("d20") == 0


def test_reckless_without_choice_still_has_advantage(registry, cfg):
    rng = ScriptedRng(d20=[2, 15], d12=[5])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", ATTACK)
    assert rng.left("d20") == 0
    assert hp(engine, "goblin_1") == 32


@pytest.mark.parametrize("effect", ["forceful", "hamstring"])
def test_brutal_hit_adds_one_d10(registry, cfg, effect):
    # d12 5 + Сил 3 + 1к10 (4) = 12
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", f"brutal_strike:{effect}")
    engine.perform("hero", ATTACK)
    assert hp(engine, "goblin_1") == 28
    assert rng.left("d10") == 0


def test_brutal_mark_is_removed_after_a_hit(registry, cfg):
    # вторая атака (Доп. атака) -- снова с преимуществом и без 1к10;
    # подсечка, а не толчок: толчок уводит цель из досягаемости
    rng = ScriptedRng(d20=[15, 2, 15], d12=[5, 5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    engine.perform("hero", ATTACK)
    assert hp(engine, "goblin_1") == 40 - 12 - 8


def test_brutal_mark_is_removed_after_a_miss(registry, cfg):
    # промах (3 + 7 < 15) снимает метку: вторая атака с преимуществом и без 1к10
    rng = ScriptedRng(d20=[3, 2, 15], d12=[5])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    engine.perform("hero", ATTACK)
    assert hp(engine, "goblin_1") == 32
    assert rng.left("d20") == 0


def test_brutal_mark_is_kept_when_the_attack_has_disadvantage(registry, cfg):
    # помеха гасит преимущество Безрассудной: пункт не действует, метка не тратится --
    # она срабатывает на второй атаке (одна кость d20, +1к10)
    sap = ActiveEffect(
        id="sap", source="hero", kind="modifier",
        params={"target": "attack_roll", "mode": "disadvantage", "consume": True},
        expires=Expiry(kind="end_of_turn", value=0, owner="hero"),
    )
    rng = ScriptedRng(d20=[15, 15], d12=[5, 5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    creature(engine, "hero").active_effects.append(sap)
    engine.perform("hero", ATTACK)
    assert hp(engine, "goblin_1") == 32
    engine.perform("hero", ATTACK)
    assert hp(engine, "goblin_1") == 32 - 12
    assert rng.left("d20") == 0 and rng.left("d10") == 0


# --- 8: толчок ---

def test_forceful_hit_pushes_the_target_to_an_adjacent_zone(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    assert part(engine, "goblin_1").zone_id in ("door", "balcony")


def test_forceful_miss_does_not_push(registry, cfg):
    rng = ScriptedRng(d20=[3], d12=[5])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    assert part(engine, "goblin_1").zone_id == "hall"


def test_hamstring_hit_does_not_push(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    assert part(engine, "goblin_1").zone_id == "hall"


def test_target_larger_than_large_is_not_pushed(registry, cfg):
    reg = custom_registry(registry, big_goblin={"size": "huge"})
    engine = make_engine(
        reg, cfg, heroes=[barbarian_at(reg, level=9, subclass="berserker")],
        monsters=[mon("goblin_1", "big_goblin", "hall")],
        rng=ScriptedRng(d20=[15], d12=[5], d10=[4]),
    )
    set_hp(engine, "goblin_1", 40)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    assert part(engine, "goblin_1").zone_id == "hall"
    assert hp(engine, "goblin_1") == 28
    assert of_kind(engine, "brutal_follow") == []


def pushed_engine(registry, cfg, hero=None, extra=()):
    hero = hero or barbarian_at(registry, level=9, subclass="berserker")
    engine = make_engine(
        registry, cfg, heroes=[hero],
        monsters=[mon("goblin_1", "goblin_warrior", "hall"), *extra],
        rng=ScriptedRng(d20=[15], d12=[5], d10=[4]),
    )
    creature(engine, "goblin_1").hp_max = 40
    set_hp(engine, "goblin_1", 40)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    return engine


def test_follow_option_after_a_push(registry, cfg):
    engine = pushed_engine(registry, cfg)
    (follow,) = of_kind(engine, "brutal_follow")
    assert follow.cost == "free"


def test_no_follow_option_without_a_push(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5])
    engine = duel(registry, cfg, barbarian_at(registry, level=9), rng)
    engine.perform("hero", ATTACK)
    assert of_kind(engine, "brutal_follow") == []


def test_follow_moves_the_barbarian_into_the_target_zone(registry, cfg):
    engine = pushed_engine(registry, cfg)
    (follow,) = of_kind(engine, "brutal_follow")
    engine.perform("hero", follow.id)
    assert part(engine, "hero").zone_id == part(engine, "goblin_1").zone_id
    assert of_kind(engine, "brutal_follow") == []


def test_follow_does_not_provoke_other_enemies(registry, cfg):
    # тяжёлый доспех снимает Быстрое движение: провокацию снимает только подход
    hero = barbarian_at(registry, level=9, subclass="berserker")
    hero.equipped.armor = "chain_mail"
    second = mon("goblin_2", "goblin_warrior", "hall")
    engine = pushed_engine(registry, cfg, hero=hero, extra=[second])
    (follow,) = of_kind(engine, "brutal_follow")
    events = engine.perform("hero", follow.id)
    assert turn(engine, "goblin_2").reaction is True
    assert not [e for e in events if e.type == "attack"]


# --- 9: подсечка ---

def hamstring_engine(registry, cfg, preset=None):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    if preset is not None:
        creature(engine, "goblin_1").active_effects.append(preset)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    return engine


def test_hamstring_slows_the_target_until_barbarian_turn_starts(registry, cfg):
    engine = hamstring_engine(registry, cfg)
    (effect,) = effects(engine, "goblin_1", "hamstring")
    assert (effect.kind, effect.params) == ("speed", {"amount": -15})
    assert (effect.expires.kind, effect.expires.owner) == ("start_of_turn", "hero")


def test_forceful_leaves_no_hamstring(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5], d10=[4])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:forceful")
    engine.perform("hero", ATTACK)
    assert effects(engine, "goblin_1", "hamstring") == []


def test_hamstring_miss_leaves_no_effect(registry, cfg):
    rng = ScriptedRng(d20=[3], d12=[5])
    engine = reckless_engine(registry, cfg, rng=rng)
    engine.perform("hero", "brutal_strike:hamstring")
    engine.perform("hero", ATTACK)
    assert effects(engine, "goblin_1", "hamstring") == []


def test_second_hamstring_replaces_the_first(registry, cfg):
    old = ActiveEffect(
        id="hamstring", source="ally", kind="speed", params={"amount": -15},
        expires=Expiry(kind="start_of_turn", owner="ally"),
    )
    engine = hamstring_engine(registry, cfg, preset=old)
    (effect,) = effects(engine, "goblin_1", "hamstring")
    assert effect.expires.owner == "hero"


# --- 10: Ответный удар ---

def retaliation_engine(registry, cfg, level=10, rng=None, goblin_zone="hall"):
    hero = barbarian_at(registry, level=level, subclass="berserker")
    engine = duel(registry, cfg, hero, rng)
    part(engine, "goblin_1").zone_id = goblin_zone
    return engine


def test_retaliation_attacks_the_attacker_in_the_same_zone(registry, cfg):
    engine = retaliation_engine(registry, cfg, rng=ScriptedRng(d20=[15], d12=[5]))
    events = barbarian.retaliate(engine, "goblin_1", "hero")
    assert [e.data["attacker"] for e in events if e.type == "attack"] == ["hero"]
    assert hp(engine, "goblin_1") == 32


def test_retaliation_spends_the_reaction_and_logs(registry, cfg):
    engine = retaliation_engine(registry, cfg, rng=ScriptedRng(d20=[15], d12=[5]))
    barbarian.retaliate(engine, "goblin_1", "hero")
    assert turn(engine, "hero").reaction is False
    assert "Ответный удар" in log_text(engine)


def test_retaliation_without_weapon_is_unarmed(registry, cfg):
    hero = barbarian_at(registry, level=10, subclass="berserker")
    hero.equipped.main_hand = None
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[15]))
    barbarian.retaliate(engine, "goblin_1", "hero")
    assert hp(engine, "goblin_1") == 36


def test_retaliation_fires_by_itself_after_a_hit_on_the_berserker(registry, cfg):
    engine = retaliation_engine(
        registry, cfg, rng=ScriptedRng(d20=[19, 15], d6=[3], d12=[5]),
    )
    info = attack.attacks_of(engine, "goblin_1")[0]
    attack.attack(engine, "goblin_1", "hero", info)
    assert hp(engine, "goblin_1") == 32
    assert turn(engine, "hero").reaction is False


def test_no_retaliation_from_another_zone(registry, cfg):
    engine = retaliation_engine(registry, cfg, goblin_zone="door")
    assert barbarian.retaliate(engine, "goblin_1", "hero") == []
    assert turn(engine, "hero").reaction is True


def test_no_retaliation_without_reaction(registry, cfg):
    engine = retaliation_engine(registry, cfg)
    turn(engine, "hero").reaction = False
    assert barbarian.retaliate(engine, "goblin_1", "hero") == []
    assert hp(engine, "goblin_1") == 40


def test_no_retaliation_for_berserker_nine(registry, cfg):
    engine = retaliation_engine(registry, cfg, level=9)
    assert barbarian.retaliate(engine, "goblin_1", "hero") == []
    assert turn(engine, "hero").reaction is True


def test_no_retaliation_for_barbarian_without_subclass(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=10))
    assert barbarian.retaliate(engine, "goblin_1", "hero") == []


def test_no_retaliation_when_incapacitated(registry, cfg):
    engine = retaliation_engine(registry, cfg)
    engine.creature("hero").conditions.append(AppliedCondition(id="incapacitated", source="x"))
    assert barbarian.retaliate(engine, "goblin_1", "hero") == []
    assert hp(engine, "goblin_1") == 40


# --- 11: К4 не сломан ---

def test_fighter_gets_none_of_the_new_options(registry, cfg):
    engine = duel(registry, cfg, make_fighter(registry))
    ids = option_ids(engine, "hero")
    assert not [i for i in ids if i.startswith(("rage_pounce", "brutal_strike"))]
