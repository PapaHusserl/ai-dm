# Шаг К4, П2: варвар в бою (docs/plan-k4.md, критерии В3–В8; combat/actions/barbarian.py,
# rules/rage.py, rules/modifiers/barbarian.py).
#   * В3 Ярость: бонусным действием, заряд пула rage; +бонус ярости к урону атак Силой;
#     сопротивление дробящему/колющему/рубящему (CombatEngine.damage); преимущество на проверки и
#     спасброски Силы; нет заклинаний, концентрация обрывается; держится атакой или продлением
#     бонусным действием, иначе кончается в конце хода; кончается с боем, при недееспособности и
#     в тяжёлом доспехе;
#   * В4 Безрассудная атака: пункт до первой атаки хода; преимущество атакам Силой и атакам
#     по варвару;
#   * В5 Чувство опасности; В6 Первобытное знание; В7 Неистовство; В8 Доп. атака, Быстрое движение;
#   * меню TUI и авто-герой.
from combat_kit import ScriptedRng, creature, make_engine, mon, option_ids, set_hp, turn

from ai_dm.combat.actions import attack, barbarian
from ai_dm.combat.controllers import AutoHeroController
from ai_dm.combat.end import conclude
from ai_dm.rules.builder import CharacterChoices, build_character
from ai_dm.rules.checks import skill_check
from ai_dm.rules.derived import skill_parts
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_options,
    level_up,
    next_choice,
    required_choices,
    sync_resources,
)
from ai_dm.state.creature import AppliedCondition
from ai_dm.state.hero import LevelChoices
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND
from ai_dm.ui.menu_rows import RANK_BY_KIND


def barbarian_choices():
    return CharacterChoices(
        name="Торг", species_id="human", class_id="barbarian", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_bonus={"str": 2, "con": 1}, class_skills=["animal_handling", "survival"],
        weapon_masteries=["greataxe", "handaxe"],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id="hero",
    )


def barbarian_at(registry, level=1, subclass=None):
    # человек-варвар: Сил 17 (+3), Лов 13 (+1), секира 1d12 рубящий; Savage Attacker снят
    hero = build_character(barbarian_choices(), registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    hero.sheet.primary.level = level
    hero.sheet.primary.subclass_id = subclass
    sync_resources(hero, registry)
    return hero


def duel(registry, cfg, hero, rng=None):
    engine = make_engine(
        registry, cfg, heroes=[hero], rng=rng, monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "goblin_1").hp_max = 40
    set_hp(engine, "goblin_1", 40)
    return engine


def rage_on(engine):
    engine.perform("hero", "rage")


def options(engine):
    return {o.id: o for o in engine.available_actions("hero")}


# --- В3: Ярость ---

def test_rage_option_is_a_bonus_action_with_charges(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    option = options(engine)["rage"]
    assert (option.kind, option.cost, option.label) == ("rage", "bonus", "Ярость (осталось 2)")


def test_rage_spends_charge_and_bonus_action(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    hero = engine.heroes["hero"]
    assert hero.creature.resources["rage"].current == 1
    assert turn(engine, "hero").bonus is False
    assert barbarian.raging(engine, "hero")
    assert "rage" not in option_ids(engine, "hero")


def test_no_rage_without_charges(registry, cfg):
    hero = barbarian_at(registry)
    hero.creature.resources["rage"].current = 0
    engine = duel(registry, cfg, hero)
    assert "rage" not in option_ids(engine, "hero")


def test_no_rage_in_heavy_armor(registry, cfg):
    hero = barbarian_at(registry)
    hero.equipped.armor = "chain_mail"
    engine = duel(registry, cfg, hero)
    assert "rage" not in option_ids(engine, "hero")


def test_fighter_has_no_rage(registry, cfg):
    from combat_kit import make_fighter

    engine = duel(registry, cfg, make_fighter(registry))
    assert "rage" not in option_ids(engine, "hero")


def test_rage_adds_damage_to_strength_attack(registry, cfg):
    # d20 15 попадает (КД 15), d12 5: 5 + Сил 3 + Ярость 2 = 10
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[15], d12=[5]))
    rage_on(engine)
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 30
    assert any("Ярость" in line for line in engine.state.log)


def test_no_rage_bonus_without_rage(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[15], d12=[5]))
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 32


def test_rage_bonus_grows_at_level_9(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=9))
    rage_on(engine)
    info = [i for i in attack.attacks_of(engine, "hero") if i.id == "greataxe"][0]
    assert ("Ярость", 3) in info.damage_parts


def test_rage_bonus_not_on_dex_attack(registry, cfg):
    # метательный топор Силой -- да; безоружный -- да; оружие Ловкостью -- нет
    hero = barbarian_at(registry)
    engine = duel(registry, cfg, hero)
    rage_on(engine)
    infos = {i.id: i for i in attack.attacks_of(engine, "hero")}
    assert infos["handaxe_thrown"].strength and infos["unarmed"].strength
    hero.sheet.abilities["dex"] = 20
    from ai_dm.rules.inventory import add_item

    add_item(hero, "shortbow", 1, cost_cp=0)
    infos = {i.id: i for i in attack.attacks_of(engine, "hero")}
    assert not infos["shortbow"].strength
    assert ("Ярость", 2) not in infos["shortbow"].damage_parts


def test_rage_resists_physical_damage(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    assert engine.damage("hero", 10, "slashing").final == 5
    assert engine.damage("hero", 10, "piercing").final == 5
    assert engine.damage("hero", 10, "fire").final == 10


def test_no_resistance_without_rage(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    assert engine.damage("hero", 10, "bludgeoning").final == 10


def test_rage_gives_advantage_on_strength_save(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[2, 18]))
    rage_on(engine)
    result = engine.save("hero", "str", 15)
    assert result.advantage == "advantage"
    assert result.outcome == "success"


def test_rage_gives_advantage_on_athletics(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[2, 18]))
    rage_on(engine)
    hero = engine.heroes["hero"]
    result = skill_check(hero, engine.registry, engine.rng, "athletics", dc=10)
    assert result.advantage == "advantage"


def test_no_spells_while_raging(registry, cfg):
    from combat_kit import make_wizard

    from ai_dm.combat.available import cast_options

    engine = duel(registry, cfg, make_wizard(registry, hero_id="hero"))
    assert cast_options(engine, "hero")
    rage_on_flag(engine)
    assert cast_options(engine, "hero") == []


def rage_on_flag(engine):
    from ai_dm.state.creature import ActiveEffect

    engine.creature("hero").active_effects.append(
        ActiveEffect(id="rage", source="hero", kind="flag", params={"kept": True})
    )


def test_rage_drops_concentration(registry, cfg):
    from ai_dm.state.creature import Concentration

    hero = barbarian_at(registry)
    engine = duel(registry, cfg, hero)
    hero.creature.concentration = Concentration(spell_id="bless", circle=1)
    rage_on(engine)
    assert hero.creature.concentration is None


def test_rage_holds_after_attack_and_ends_without(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[2]))
    rage_on(engine)
    barbarian.end_turn(engine, "hero")
    assert barbarian.raging(engine, "hero")
    # следующий ход: атака (промах тоже) продлевает
    engine.perform("hero", "attack:greataxe:goblin_1")
    barbarian.end_turn(engine, "hero")
    assert barbarian.raging(engine, "hero")
    # ход без атаки -- ярость кончается
    barbarian.end_turn(engine, "hero")
    assert not barbarian.raging(engine, "hero")
    assert any("Ярость кончается" in line for line in engine.state.log)


def test_extend_rage_with_bonus_action(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    assert "rage_extend" not in option_ids(engine, "hero")
    barbarian.end_turn(engine, "hero")
    turn(engine, "hero").bonus = True
    option = options(engine)["rage_extend"]
    assert (option.cost, option.label) == ("bonus", "Продлить ярость")
    engine.perform("hero", "rage_extend")
    assert turn(engine, "hero").bonus is False
    barbarian.end_turn(engine, "hero")
    assert barbarian.raging(engine, "hero")


def test_rage_ends_when_incapacitated(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    engine.creature("hero").conditions.append(AppliedCondition(id="unconscious", source="0_hp"))
    assert not barbarian.raging(engine, "hero")
    assert engine.damage("hero", 4, "slashing").final == 4
    barbarian.check(engine, "hero")
    assert barbarian.rage_flag(engine, "hero") is None


def test_rage_ends_in_heavy_armor(registry, cfg):
    hero = barbarian_at(registry)
    engine = duel(registry, cfg, hero)
    rage_on(engine)
    hero.equipped.armor = "chain_mail"
    barbarian.check(engine, "hero")
    assert barbarian.rage_flag(engine, "hero") is None
    assert "доспех" in engine.state.log[-1]


def test_rage_ends_with_combat(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    rage_on(engine)
    engine.perform("hero", "reckless_attack")
    engine.state.outcome = "ended_by_master"
    conclude(engine)
    ids = [e.id for e in engine.creature("hero").active_effects]
    assert "rage" not in ids and "reckless_attack" not in ids


def test_rage_flag_survives_start_of_turn(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    engine.start_turn("hero")
    assert barbarian.raging(engine, "hero")


# --- В4: Безрассудная атака ---

def test_reckless_option_only_from_level_2(registry, cfg):
    assert "reckless_attack" not in option_ids(duel(registry, cfg, barbarian_at(registry)), "hero")
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    option = options(engine)["reckless_attack"]
    assert (option.cost, option.label) == ("free", "Безрассудная атака")


def test_reckless_gives_advantage_to_strength_attack(registry, cfg):
    engine = duel(
        registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[2, 15], d12=[5])
    )
    engine.perform("hero", "reckless_attack")
    assert "reckless_attack" not in option_ids(engine, "hero")
    events = engine.perform("hero", "attack:greataxe:goblin_1")
    assert [e.data["outcome"] for e in events if e.type == "attack"] == ["hit"]


def test_reckless_not_offered_after_first_attack(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[2]))
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert "reckless_attack" not in option_ids(engine, "hero")


def test_attacks_against_reckless_barbarian_have_advantage(registry, cfg):
    engine = duel(
        registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[1, 19], d6=[3], d4=[2])
    )
    engine.perform("hero", "reckless_attack")
    info = attack.attacks_of(engine, "goblin_1")[0]
    events = attack.attack(engine, "goblin_1", "hero", info)
    assert [e.data["outcome"] for e in events if e.type == "attack"] == ["hit"]


def test_reckless_lasts_until_start_of_next_turn(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    engine.perform("hero", "reckless_attack")
    engine.expire("end_of_turn", "hero")
    assert any(e.id == "reckless_attack" for e in engine.creature("hero").active_effects)
    engine.start_turn("hero")
    assert not any(e.id == "reckless_attack" for e in engine.creature("hero").active_effects)


# --- В5: Чувство опасности ---

def test_danger_sense_advantage_on_dex_save(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[2, 18]))
    assert engine.save("hero", "dex", 10).advantage == "advantage"


def test_no_danger_sense_at_level_1(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry), ScriptedRng(d20=[18]))
    assert engine.save("hero", "dex", 10).advantage != "advantage"


def test_no_danger_sense_when_incapacitated(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[18]))
    engine.creature("hero").conditions.append(AppliedCondition(id="incapacitated", source="x"))
    assert engine.save("hero", "dex", 10).advantage != "advantage"


# --- В6: Первобытное знание ---

def test_primal_knowledge_uses_strength_in_rage(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=3))
    hero = engine.heroes["hero"]
    assert skill_parts(hero, engine.registry, "stealth")[0] == ("Лов", 1)
    rage_on(engine)
    assert skill_parts(hero, engine.registry, "stealth")[0] == ("Сил", 3)
    assert skill_parts(hero, engine.registry, "insight")[0][0] == "Мдр"


def test_primal_knowledge_check_is_strength_with_rage_advantage(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=3), ScriptedRng(d20=[2, 18]))
    rage_on(engine)
    hero = engine.heroes["hero"]
    result = skill_check(hero, engine.registry, engine.rng, "survival", dc=10)
    assert result.advantage == "advantage"


def test_no_primal_strength_before_level_3(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    rage_on(engine)
    assert skill_parts(engine.heroes["hero"], engine.registry, "stealth")[0] == ("Лов", 1)


def test_primal_skill_choice_at_level_3(registry):
    hero = barbarian_at(registry, level=2)
    hero.sheet.xp = 10**6
    level_up(hero, registry)
    assert "primal_skill" in required_choices(hero, registry, 3)
    allowed = choice_options(hero, registry, "primal_skill")
    # солдат даёт Атлетику и Запугивание, класс -- Уход за животными и Выживание
    assert allowed == ["nature", "perception"]
    choices = LevelChoices(level=3, subclass_id="berserker")
    assert next_choice(hero, registry, choices) == "primal_skill"
    choices.feature_choices["primal_skill"] = ["nature"]
    assert next_choice(hero, registry, choices) != "primal_skill"
    assert apply_level_choices(hero, registry, choices) is None
    assert "nature" in hero.sheet.skill_proficiencies
    assert "primal_skill" not in hero.sheet.feature_choices


def test_primal_skill_rejects_foreign_skill(registry):
    hero = barbarian_at(registry, level=2)
    level_up(hero, registry)
    choices = LevelChoices(level=3, subclass_id="berserker")
    choices.feature_choices["primal_skill"] = ["arcana"]
    errors = apply_level_choices(hero, registry, choices)
    assert errors is not None and "option_invalid" in errors.codes


# --- В7: Неистовство ---

def test_frenzy_adds_dice_on_first_hit(registry, cfg):
    # d20 2/15 (преимущество) попадает, d12 5 + 3 + 2 = 10, Неистовство 2d6 (3+4) = 7
    rng = ScriptedRng(d20=[2, 15, 2, 15], d12=[5, 5], d6=[3, 4])
    engine = duel(registry, cfg, barbarian_at(registry, level=5, subclass="berserker"), rng)
    rage_on(engine)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 23
    # вторая атака того же хода (Доп. атака) -- без Неистовства
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 13
    assert rng.left("d6") == 0


def test_no_frenzy_without_reckless(registry, cfg):
    rng = ScriptedRng(d20=[15], d12=[5])
    engine = duel(registry, cfg, barbarian_at(registry, level=3, subclass="berserker"), rng)
    rage_on(engine)
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 30


# --- В8: Доп. атака, Быстрое движение ---

def test_extra_attack_at_level_5(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=5), ScriptedRng(d20=[2]))
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert turn(engine, "hero").attacks_left == 1


def test_fast_movement_leaves_without_provoking(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=5))
    events = engine.perform("hero", "move:door")
    assert not [e for e in events if e.type == "attack"]
    assert any("Быстрое движение" in line for line in engine.state.log)
    assert turn(engine, "goblin_1").reaction is True


def test_fast_movement_not_in_heavy_armor(registry, cfg):
    hero = barbarian_at(registry, level=5)
    hero.equipped.armor = "chain_mail"
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[1]))
    engine.perform("hero", "move:door")
    assert turn(engine, "goblin_1").reaction is False


def test_level_4_barbarian_provokes(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=4), ScriptedRng(d20=[1]))
    engine.perform("hero", "move:door")
    assert turn(engine, "goblin_1").reaction is False


# --- меню и авто-герой ---

def test_menu_categories():
    for kind in ("rage", "rage_extend", "reckless_attack"):
        assert CATEGORY_BY_KIND[kind] == "free"
        assert RANK_BY_KIND[kind] == 2


def test_auto_hero_rages_first(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("hero"), "hero")
    assert choice == "rage"


def test_auto_hero_does_not_rage_twice(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    turn(engine, "hero").bonus = True
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("hero"), "hero")
    assert choice not in ("rage", "rage_extend")


# --- разбор выживших мутантов ---

def test_own_turn_follows_initiative_order(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    engine.state.initiative_order = ["goblin_1", "hero"]
    engine.state.turn_index = 0
    assert barbarian.own_turn(engine, "hero") is False
    engine.state.turn_index = 1
    assert barbarian.own_turn(engine, "hero") is True


def test_own_turn_before_combat_start_is_true(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    engine.state.initiative_order = []
    assert barbarian.own_turn(engine, "hero") is True


def test_rage_with_last_charge(registry, cfg):
    hero = barbarian_at(registry)
    hero.creature.resources["rage"].current = 1
    engine = duel(registry, cfg, hero)
    assert "rage" in option_ids(engine, "hero")
    rage_on(engine)
    assert hero.creature.resources["rage"].current == 0


def test_rage_flag_and_log_line(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    flag = barbarian.rage_flag(engine, "hero")
    assert flag.kind == "flag" and flag.params == {"kept": True}
    assert engine.state.log[-1].startswith("Торг: Ярость (+2 к урону Силой")


def test_rage_drops_concentration_effects_of_the_barbarian(registry, cfg):
    from ai_dm.state.creature import ActiveEffect, Concentration, Expiry

    hero = barbarian_at(registry)
    engine = duel(registry, cfg, hero)
    hero.creature.concentration = Concentration(spell_id="bless", circle=1)
    creature(engine, "goblin_1").active_effects.append(
        ActiveEffect(
            id="bless", source="hero", kind="modifier",
            expires=Expiry(kind="concentration", value=0, owner="hero"),
        )
    )
    rage_on(engine)
    assert not creature(engine, "goblin_1").active_effects


def test_kept_rage_cannot_be_extended(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    assert barbarian.can_extend(engine, "hero") is False
    barbarian.end_turn(engine, "hero")
    assert barbarian.can_extend(engine, "hero") is True


def test_rage_ends_when_incapacitated_with_reason(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    engine.creature("hero").conditions.append(AppliedCondition(id="incapacitated", source="x"))
    barbarian.check(engine, "hero")
    assert engine.state.log[-1].endswith("Ярость кончается (недееспособен)")


def test_rage_ends_in_heavy_armor_with_reason(registry, cfg):
    hero = barbarian_at(registry)
    engine = duel(registry, cfg, hero)
    rage_on(engine)
    hero.equipped.armor = "chain_mail"
    barbarian.check(engine, "hero")
    assert engine.state.log[-1].endswith("Ярость кончается (доспех)")


def test_rage_ends_without_attack_with_reason(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry))
    rage_on(engine)
    barbarian.end_turn(engine, "hero")
    barbarian.end_turn(engine, "hero")
    assert engine.state.log[-1].endswith("Ярость кончается (не атаковал)")


def test_reckless_flag_kind_and_owner(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    engine.perform("hero", "reckless_attack")
    flag = [e for e in engine.creature("hero").active_effects if e.id == "reckless_attack"][0]
    assert flag.kind == "flag"
    assert (flag.expires.kind, flag.expires.owner) == ("start_of_turn", "hero")


def test_reckless_survives_start_of_enemy_turn(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2))
    engine.perform("hero", "reckless_attack")
    engine.start_turn("goblin_1")
    assert any(e.id == "reckless_attack" for e in engine.creature("hero").active_effects)


def test_no_frenzy_without_rage(registry, cfg):
    rng = ScriptedRng(d20=[2, 15], d12=[5])
    engine = duel(registry, cfg, barbarian_at(registry, level=3, subclass="berserker"), rng)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert creature(engine, "goblin_1").hp_current == 32


def test_no_frenzy_dice_for_non_strength_attack(registry, cfg):
    from types import SimpleNamespace

    engine = duel(registry, cfg, barbarian_at(registry, level=3, subclass="berserker"))
    rage_on(engine)
    engine.perform("hero", "reckless_attack")
    info = SimpleNamespace(strength=False)
    assert barbarian.frenzy_dice(engine, "hero", info) is None


def test_frenzy_damage_is_logged_as_frenzy(registry, cfg):
    rng = ScriptedRng(d20=[2, 15], d12=[5], d6=[3, 4])
    engine = duel(registry, cfg, barbarian_at(registry, level=3, subclass="berserker"), rng)
    rage_on(engine)
    engine.perform("hero", "reckless_attack")
    engine.perform("hero", "attack:greataxe:goblin_1")
    assert "  Неистовство: 2d6 (3, 4) = 7 рубящий" in engine.state.log


def barbarian_zone_engine(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=5))
    engine.part("goblin_1").zone_id = "door"
    return engine


def test_fast_movement_silent_without_enemy_in_zone(registry, cfg):
    engine = barbarian_zone_engine(registry, cfg)
    assert barbarian.slips(engine, "hero", "hall") is True
    assert not any("Быстрое движение" in line for line in engine.state.log)


def test_danger_sense_only_on_dex_saves(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[10]))
    assert engine.save("hero", "str", 10).advantage != "advantage"


def test_danger_sense_not_on_dex_checks(registry, cfg):
    engine = duel(registry, cfg, barbarian_at(registry, level=2), ScriptedRng(d20=[10]))
    hero = engine.heroes["hero"]
    result = skill_check(hero, engine.registry, engine.rng, "acrobatics", dc=10)
    assert result.advantage != "advantage"
