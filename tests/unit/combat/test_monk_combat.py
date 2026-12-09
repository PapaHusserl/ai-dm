# Шаг К4, П3: монах в бою (docs/plan-k4.md, критерии М2, М4–М9, О2; combat/actions/monk.py).
#   * М2 Боевые искусства: оружие монаха и безоружный удар -- Ловкость, если больше Силы; кость
#     боевых искусств, если больше кости оружия; бонусный безоружный удар после действия Атака;
#     только без доспеха и щита;
#   * М4 фокус: Шквал ударов, Терпеливая защита, Поступь ветра; М5 Движение без доспехов,
#     Необычный метаболизм; М6 Отражение атак; М7 Открытая ладонь; М8 Медленное падение;
#     М9 Ошеломляющий удар; меню TUI и авто-герой.
# Монах: человек, Сил 10 (+0), Лов 17 (+3), Мдр 14 (+2), копьё; гоблин: КД 15, 40 HP.
from types import SimpleNamespace

from combat_kit import ScriptedRng, creature, make_engine, mon, option_ids, set_hp, turn

from ai_dm.combat import falling
from ai_dm.combat.actions import attack, monk, monk_auto, rogue
from ai_dm.combat.controllers import AutoHeroController
from ai_dm.combat.end import conclude
from ai_dm.rules.builder import CharacterChoices, build_character
from ai_dm.rules.derived import ability_part
from ai_dm.rules.inventory import add_item
from ai_dm.rules.progression import sync_resources
from ai_dm.state.combat import Zone
from ai_dm.state.creature import AppliedCondition
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND, PALM_GROUP, group_rows
from ai_dm.ui.menu_rows import RANK_BY_KIND


def monk_choices(hero_id="hero"):
    return CharacterChoices(
        name="Лин", species_id="human", class_id="monk", background="soldier",
        ability_method="standard_array",
        ability_scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
        background_bonus={"dex": 2, "con": 1}, class_skills=["acrobatics", "insight"],
        weapon_masteries=[],
        species_choices={"skill": "persuasion", "feat": "skilled"},
        feat_choices={"skilled": ["investigation", "history", "medicine"]},
        class_kit="a", hero_id=hero_id,
    )


def monk_at(registry, level=1, subclass=None, hero_id="hero"):
    hero = build_character(monk_choices(hero_id), registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    hero.sheet.primary.level = level
    hero.sheet.primary.subclass_id = subclass
    sync_resources(hero, registry)
    return hero


def duel(registry, cfg, hero, rng=None, monsters=None, **kwargs):
    monsters = monsters or [mon("goblin_1", "goblin_warrior", "hall")]
    engine = make_engine(registry, cfg, heroes=[hero], rng=rng, monsters=monsters, **kwargs)
    for spec in monsters:
        creature(engine, spec["ref"]).hp_max = 40
        set_hp(engine, spec["ref"], 40)
    return engine


def infos(engine):
    return {i.id: i for i in attack.attacks_of(engine, "hero")}


def options(engine):
    return {o.id: o for o in engine.available_actions("hero")}


def focus(engine):
    return engine.creature("hero").resources["focus"].current


# --- М2: Боевые искусства ---

def test_monk_weapon_uses_dexterity(registry, cfg):
    spear = infos(duel(registry, cfg, monk_at(registry)))["spear"]
    assert (spear.bonus, spear.damage_bonus, spear.ability) == (5, 3, "dex")
    assert spear.dice == "1d8"
    assert spear.strength is False


def test_unarmed_strike_uses_martial_arts_die(registry, cfg):
    unarmed = infos(duel(registry, cfg, monk_at(registry)))["unarmed"]
    assert (unarmed.dice, unarmed.bonus, unarmed.damage_bonus) == ("1d6", 5, 3)


def test_martial_arts_die_grows_at_level_5(registry, cfg):
    found = infos(duel(registry, cfg, monk_at(registry, level=5)))
    assert found["unarmed"].dice == "1d8"
    assert found["dagger"].dice == "1d8"


def test_small_weapon_die_is_replaced(registry, cfg):
    assert infos(duel(registry, cfg, monk_at(registry)))["dagger"].dice == "1d6"


def test_non_monk_weapon_is_unchanged(registry, cfg):
    hero = monk_at(registry)
    add_item(hero, "greataxe", 1, cost_cp=0)
    axe = infos(duel(registry, cfg, hero))["greataxe"]
    assert axe.ability is None and axe.dice == "1d12" and axe.strength


def test_no_martial_arts_with_shield(registry, cfg):
    hero = monk_at(registry)
    hero.equipped.shield = "shield"
    unarmed = infos(duel(registry, cfg, hero))["unarmed"]
    assert unarmed.dice is None and unarmed.ability is None


def test_strength_kept_when_higher(registry, cfg):
    hero = monk_at(registry)
    hero.sheet.abilities["str"] = 20
    unarmed = infos(duel(registry, cfg, hero))["unarmed"]
    assert unarmed.ability == "str" and unarmed.strength and unarmed.damage_bonus == 5


def test_bonus_unarmed_strike_without_attack_action(registry, cfg):
    # SRD 5.2.1: бонусный безоружный удар не требует действия Атака
    rng = ScriptedRng(d20=[15], d6=[4])
    engine = duel(registry, cfg, monk_at(registry), rng)
    option = options(engine)["martial_strike:goblin_1"]
    assert (option.kind, option.cost) == ("martial_strike", "bonus")
    engine.perform("hero", "martial_strike:goblin_1")
    # d6 4 + Лов 3
    assert creature(engine, "goblin_1").hp_current == 33
    assert turn(engine, "hero").bonus is False
    assert turn(engine, "hero").action is True
    assert "martial_strike:goblin_1" not in option_ids(engine, "hero")


def test_no_bonus_strike_in_armor(registry, cfg):
    hero = monk_at(registry)
    hero.equipped.armor = "leather_armor"
    engine = duel(registry, cfg, hero)
    assert "martial_strike:goblin_1" not in option_ids(engine, "hero")


# --- М4: фокус ---

def test_focus_pool_equals_level(registry):
    assert monk_at(registry, level=2).creature.resources["focus"].max == 2
    assert "focus" not in monk_at(registry).creature.resources


def test_flurry_of_blows_two_strikes_for_one_point(registry, cfg):
    rng = ScriptedRng(d20=[15, 15], d6=[2, 3])
    engine = duel(registry, cfg, monk_at(registry, level=2), rng)
    option = options(engine)["flurry:goblin_1"]
    assert (option.kind, option.cost) == ("flurry", "bonus")
    engine.perform("hero", "flurry:goblin_1")
    # (2 + 3) + (3 + 3)
    assert creature(engine, "goblin_1").hp_current == 29
    assert focus(engine) == 1
    assert turn(engine, "hero").bonus is False


def test_flurry_turns_to_next_target(registry, cfg):
    monsters = [mon(ref, "goblin_warrior", "hall") for ref in ("goblin_1", "goblin_2")]
    rng = ScriptedRng(d20=[15, 15], d6=[2, 3])
    engine = duel(registry, cfg, monk_at(registry, level=2), rng, monsters=monsters)
    set_hp(engine, "goblin_1", 1)
    engine.perform("hero", "flurry:goblin_1")
    assert creature(engine, "goblin_2").hp_current == 34


def test_no_flurry_without_focus(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.creature.resources["focus"].current = 0
    ids = option_ids(duel(registry, cfg, hero), "hero")
    assert "flurry:goblin_1" not in ids
    assert "patient_defense" in ids and "patient_defense_focus" not in ids


def test_level_1_monk_has_no_focus_actions(registry, cfg):
    ids = option_ids(duel(registry, cfg, monk_at(registry)), "hero")
    assert not {"flurry:goblin_1", "patient_defense", "step_of_wind"} & set(ids)


def test_patient_defense_free_disengage(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    engine.perform("hero", "patient_defense")
    assert turn(engine, "hero").disengaged and focus(engine) == 2
    assert not [e for e in engine.creature("hero").active_effects if e.id == "dodge"]


def test_patient_defense_with_focus_dodges(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    engine.perform("hero", "patient_defense_focus")
    assert turn(engine, "hero").disengaged and focus(engine) == 1
    assert len([e for e in engine.creature("hero").active_effects if e.id == "dodge"]) == 2
    assert turn(engine, "hero").bonus is False


def test_step_of_the_wind(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    engine.perform("hero", "step_of_wind")
    assert (turn(engine, "hero").move, turn(engine, "hero").disengaged) == (2, False)
    engine = duel(registry, cfg, monk_at(registry, level=2))
    engine.perform("hero", "step_of_wind_focus")
    assert (turn(engine, "hero").move, turn(engine, "hero").disengaged) == (2, True)
    assert focus(engine) == 1


def test_focus_save_dc(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5))
    # 8 + Мдр 2 + мастерство 3
    assert monk.focus_dc(engine, "hero") == 13


# --- М5: Движение без доспехов, Необычный метаболизм ---

def test_unarmored_movement_leaves_without_provoking(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    events = engine.perform("hero", "move:door")
    assert not [e for e in events if e.type == "attack"]
    assert any("Движение без доспехов" in line for line in engine.state.log)
    assert turn(engine, "goblin_1").reaction is True


def test_unarmored_movement_not_with_shield(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.equipped.shield = "shield"
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[1]))
    engine.perform("hero", "move:door")
    assert turn(engine, "goblin_1").reaction is False


def test_level_1_monk_provokes(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry), ScriptedRng(d20=[1]))
    engine.perform("hero", "move:door")
    assert turn(engine, "goblin_1").reaction is False


def test_uncanny_metabolism_on_initiative(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.creature.resources["focus"].current = 0
    hero.creature.hp_current = 3
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10], d6=[4]), started=False)
    engine.start()
    # к6 4 + уровень 2
    assert hero.creature.hp_current == 9
    assert focus(engine) == 2
    assert hero.creature.resources["uncanny_metabolism"].current == 0


def test_metabolism_waits_when_nothing_spent(registry, cfg):
    hero = monk_at(registry, level=2)
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10]), started=False)
    engine.start()
    assert hero.creature.resources["uncanny_metabolism"].current == 1


def test_metabolism_once_per_long_rest(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.creature.resources["focus"].current = 0
    hero.creature.resources["uncanny_metabolism"].current = 0
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10]), started=False)
    engine.start()
    assert focus(engine) == 0


# --- М6: Отражение атак ---

def goblin_hits(engine):
    info = attack.attacks_of(engine, "goblin_1")[0]
    return attack.attack(engine, "goblin_1", "hero", info)


def test_deflect_attacks_reduces_damage(registry, cfg):
    # скимитар d6 6 + 2 = 8; к10 1 + Лов 3 + уровень 3 = 7 → 1
    rng = ScriptedRng(d20=[15], d6=[6], d10=[1])
    hero = monk_at(registry, level=3)
    engine = duel(registry, cfg, hero, rng)
    before = hero.creature.hp_current
    goblin_hits(engine)
    assert hero.creature.hp_current == before - 1
    assert turn(engine, "hero").reaction is False
    assert any("Отражение атак: 8 → 1" in line for line in engine.state.log)


def test_deflect_to_zero_redirects_into_attacker(registry, cfg):
    # 8 → 0, 1 очко: спас Лов гоблина d20 2 проваливает, 2к6 (3 + 4) + Лов 3 = 10
    rng = ScriptedRng(d20=[15, 2], d6=[6, 3, 4], d10=[5])
    hero = monk_at(registry, level=3)
    engine = duel(registry, cfg, hero, rng)
    before = hero.creature.hp_current
    goblin_hits(engine)
    assert hero.creature.hp_current == before
    assert creature(engine, "goblin_1").hp_current == 30
    assert focus(engine) == 2


def test_no_redirect_without_focus(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[6], d10=[5])
    hero = monk_at(registry, level=3)
    hero.creature.resources["focus"].current = 0
    engine = duel(registry, cfg, hero, rng)
    goblin_hits(engine)
    assert creature(engine, "goblin_1").hp_current == 40


def test_no_redirect_out_of_reach(registry, cfg):
    # снаряд из-за 60 фт: урон 0, но перенаправить некуда
    zones = [
        Zone(id="hall", name="Зал", adjacent=["a"]),
        Zone(id="a", name="A", adjacent=["hall", "b"]),
        Zone(id="b", name="B", adjacent=["a", "c"]),
        Zone(id="c", name="C", adjacent=["b"]),
    ]
    monsters = [mon("goblin_1", "goblin_warrior", "c")]
    hero = monk_at(registry, level=3)
    engine = duel(registry, cfg, hero, ScriptedRng(d6=[6], d10=[5]), monsters=monsters,
                  zones=zones)
    info = attack.attacks_of(engine, "goblin_1")[0]
    info.kind = "ranged"
    assert monk_auto.deflect(engine, "goblin_1", "hero", 8, info) == (0, [])
    assert focus(engine) == 3


def test_no_deflect_against_fire(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=3))
    info = attack.attacks_of(engine, "goblin_1")[0]
    info.damage_type = "fire"
    assert monk_auto.deflect(engine, "goblin_1", "hero", 8, info) == (8, [])
    assert turn(engine, "hero").reaction is True


def test_level_2_monk_does_not_deflect(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    info = attack.attacks_of(engine, "goblin_1")[0]
    assert monk_auto.deflect(engine, "goblin_1", "hero", 8, info) == (8, [])


# --- М7: Открытая ладонь ---

def palm_engine(registry, cfg, rng):
    return duel(registry, cfg, monk_at(registry, level=3, subclass="open_hand"), rng)


def test_open_hand_options_are_free_choices(registry, cfg):
    engine = palm_engine(registry, cfg, None)
    found = [o for o in engine.available_actions("hero") if o.kind == "open_hand"]
    assert [o.label for o in found] == ["Сбить с толку", "Оттолкнуть", "Опрокинуть"]
    assert {o.cost for o in found} == {"free"}
    engine.perform("hero", "open_hand:topple")
    assert not [o for o in engine.available_actions("hero") if o.kind == "open_hand"]


def test_open_hand_topple_on_flurry_hit(registry, cfg):
    # удар 1: попал, спас Лов 2 -- сбит с ног; удар 2 по лежащему с преимуществом
    rng = ScriptedRng(d20=[15, 2, 15, 15, 2], d6=[2, 2])
    engine = palm_engine(registry, cfg, rng)
    engine.perform("hero", "open_hand:topple")
    engine.perform("hero", "flurry:goblin_1")
    assert "prone" in {c.id for c in creature(engine, "goblin_1").conditions}


def test_open_hand_addle_takes_reaction(registry, cfg):
    rng = ScriptedRng(d20=[15, 15], d6=[2, 2])
    engine = palm_engine(registry, cfg, rng)
    engine.perform("hero", "open_hand:addle")
    engine.perform("hero", "flurry:goblin_1")
    assert turn(engine, "goblin_1").reaction is False


def test_open_hand_push_moves_target(registry, cfg):
    rng = ScriptedRng(d20=[15, 2, 15], d6=[2, 2])
    engine = palm_engine(registry, cfg, rng)
    engine.perform("hero", "open_hand:push")
    engine.perform("hero", "flurry:goblin_1")
    assert engine.part("goblin_1").zone_id != "hall"


def test_open_hand_not_on_ordinary_attack(registry, cfg):
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[15], d8=[2]))
    engine.perform("hero", "open_hand:addle")
    engine.perform("hero", "attack:spear:goblin_1")
    assert turn(engine, "goblin_1").reaction is True


# --- М8: Медленное падение ---

def test_slow_fall_cuts_falling_damage(registry, cfg):
    zones = [
        Zone(id="hall", name="Зал", adjacent=["balcony"]),
        Zone(id="balcony", name="Балкон", adjacent=["hall"], elevation=1),
    ]
    hero = monk_at(registry, level=4)
    dice = int(falling.fall_dice(1, cfg).removesuffix("d6"))
    engine = duel(registry, cfg, hero, ScriptedRng(d6=[6] * dice), zones=zones)
    before = hero.creature.hp_current
    falling.fall(engine, "hero", "balcony", None)
    assert hero.creature.hp_current == before - max(0, 6 * dice - 20)
    assert turn(engine, "hero").reaction is False
    assert any("Медленное падение" in line for line in engine.state.log)


def test_level_3_monk_has_no_slow_fall(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=3))
    assert monk_auto.slow_fall(engine, "hero") == 0


# --- М9: Доп. атака, Ошеломляющий удар ---

def test_extra_attack_at_level_5(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5), ScriptedRng(d20=[2]))
    engine.perform("hero", "attack:spear:goblin_1")
    assert turn(engine, "hero").attacks_left == 1


def test_stunning_strike_stuns_on_failed_save(registry, cfg):
    rng = ScriptedRng(d20=[15, 2], d8=[3])
    engine = duel(registry, cfg, monk_at(registry, level=5), rng)
    option = options(engine)["stunning_strike"]
    assert (option.kind, option.cost) == ("stunning_strike", "free")
    engine.perform("hero", "stunning_strike")
    engine.perform("hero", "attack:spear:goblin_1")
    stunned = [c for c in creature(engine, "goblin_1").conditions if c.id == "stunned"]
    assert stunned and stunned[0].expires.kind == "start_of_turn"
    assert stunned[0].expires.owner == "hero"
    assert focus(engine) == 4
    assert "stunning_strike" not in option_ids(engine, "hero")


def test_stunning_strike_success_gives_advantage(registry, cfg):
    rng = ScriptedRng(d20=[15, 20], d8=[3])
    engine = duel(registry, cfg, monk_at(registry, level=5), rng)
    engine.perform("hero", "stunning_strike")
    engine.perform("hero", "attack:spear:goblin_1")
    marks = [e for e in creature(engine, "goblin_1").active_effects if e.id == monk.STUN_MARK]
    assert marks and marks[0].params["side"] == "target"
    assert not [c for c in creature(engine, "goblin_1").conditions if c.id == "stunned"]


def test_stunning_strike_waits_for_a_hit(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5), ScriptedRng(d20=[2]))
    engine.perform("hero", "stunning_strike")
    engine.perform("hero", "attack:spear:goblin_1")
    assert focus(engine) == 5


def test_no_stunning_strike_below_level_5(registry, cfg):
    assert "stunning_strike" not in option_ids(duel(registry, cfg, monk_at(registry, 4)), "hero")


def test_monk_flags_end_with_combat(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5))
    engine.perform("hero", "stunning_strike")
    conclude(engine)
    assert not [e for e in engine.heroes["hero"].creature.active_effects if e.id in monk.FLAGS]


# --- меню и авто-герой ---

def test_menu_categories():
    for kind in ("martial_strike", "flurry"):
        assert CATEGORY_BY_KIND[kind] == "target" and RANK_BY_KIND[kind] == 0
    for kind in ("patient_defense", "step_of_wind", "stunning_strike"):
        assert CATEGORY_BY_KIND[kind] == "free"


def test_open_hand_menu_group(registry, cfg):
    engine = palm_engine(registry, cfg, None)
    found = engine.available_actions("hero")
    rows = group_rows(found, "goblin_1", ["goblin_1"], PALM_GROUP)
    assert [r.label for r in rows[1:]] == ["Сбить с толку", "Оттолкнуть", "Опрокинуть"]


def test_auto_hero_picks_open_hand_then_flurry(registry, cfg):
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[2]))
    controller = AutoHeroController(engine)
    assert controller.choose_turn(engine.available_actions("hero"), "hero") == "open_hand:addle"
    engine.perform("hero", "open_hand:addle")
    engine.perform("hero", "attack:spear:goblin_1")
    assert controller.choose_turn(engine.available_actions("hero"), "hero") == "flurry:goblin_1"


def test_auto_hero_stuns_first(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5))
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("hero"), "hero")
    assert choice == "stunning_strike"


def test_auto_hero_bonus_strike_without_focus(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry), ScriptedRng(d20=[2]))
    engine.perform("hero", "attack:spear:goblin_1")
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("hero"), "hero")
    assert choice == "martial_strike:goblin_1"


# --- разбор выживших мутантов: меню ---

def test_flurry_offered_in_shield_without_martial_strike(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.equipped.shield = "shield"
    ids = option_ids(duel(registry, cfg, hero), "hero")
    assert "flurry:goblin_1" in ids
    assert "martial_strike:goblin_1" not in ids


def test_focus_options_labels_costs_params(registry, cfg):
    found = options(duel(registry, cfg, monk_at(registry, level=2)))
    assert [(o.kind, o.label, o.cost, o.params) for o in found.values() if o.id in (
        "patient_defense", "step_of_wind", "patient_defense_focus", "step_of_wind_focus",
    )] == [
        ("patient_defense", "Терпеливая защита: Отход", "bonus", {"focus": False}),
        ("step_of_wind", "Поступь ветра: Рывок", "bonus", {"focus": False}),
        ("patient_defense", "Терпеливая защита: Отход и Уклонение (1 фокус)", "bonus",
         {"focus": True}),
        ("step_of_wind", "Поступь ветра: Отход и Рывок (1 фокус)", "bonus", {"focus": True}),
    ]


def test_last_focus_point_still_offers_focus_options(registry, cfg):
    hero = monk_at(registry, level=2)
    hero.creature.resources["focus"].current = 1
    ids = set(option_ids(duel(registry, cfg, hero), "hero"))
    assert {"flurry:goblin_1", "patient_defense_focus", "step_of_wind_focus"} <= ids


def test_stunning_strike_option_label(registry, cfg):
    option = options(duel(registry, cfg, monk_at(registry, level=5)))["stunning_strike"]
    assert option.label == "Ошеломляющий удар (1 фокус при попадании)"


def test_no_stunning_strike_without_focus(registry, cfg):
    hero = monk_at(registry, level=5)
    hero.creature.resources["focus"].current = 0
    assert "stunning_strike" not in option_ids(duel(registry, cfg, hero), "hero")


def test_stunning_strike_with_last_focus_point(registry, cfg):
    hero = monk_at(registry, level=5)
    hero.creature.resources["focus"].current = 1
    assert "stunning_strike" in option_ids(duel(registry, cfg, hero), "hero")


def test_stunning_strike_not_offered_after_choosing(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=5))
    engine.perform("hero", "stunning_strike")
    assert "stunning_strike" not in option_ids(engine, "hero")


# --- разбор выживших мутантов: Боевые искусства и помощники ---

def test_focus_left_without_pool_is_zero(registry, cfg):
    assert monk.focus_left(duel(registry, cfg, monk_at(registry)), "hero") == 0


def test_drop_flag_keeps_other_flags(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry))
    rogue.turn_flag(engine, "hero", monk.FLURRY)
    rogue.turn_flag(engine, "hero", monk.OPEN_HAND)
    monk.drop_flag(engine, "hero", monk.FLURRY)
    assert monk.flag(engine, "hero", monk.FLURRY) is None
    assert monk.flag(engine, "hero", monk.OPEN_HAND) is not None


def test_monk_weapon_rules():
    def weapon(kind, category, properties):
        return SimpleNamespace(kind=kind, category=category, properties=properties)

    assert monk.monk_weapon(weapon("melee", "simple", [])) is True
    assert monk.monk_weapon(weapon("melee", "martial", ["light"])) is True
    assert monk.monk_weapon(weapon("melee", "martial", ["heavy"])) is False
    assert monk.monk_weapon(weapon("ranged", "simple", [])) is False


def test_monk_attack_without_weapon_is_not_monk_attack(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry))
    assert monk.monk_attack(engine, SimpleNamespace(id="spell", weapon_id=None)) is False


def test_equal_dex_and_str_keeps_strength(registry, cfg):
    hero = monk_at(registry)
    hero.sheet.abilities["dex"] = hero.sheet.abilities["str"] = 14
    spear = infos(duel(registry, cfg, hero))["spear"]
    assert spear.ability == "str"


def test_dex_replaces_nonzero_strength_in_bonus_and_damage(registry, cfg):
    # Сил 12 (+1) заменяется Лов 17 (+3): к атаке 2 (мастерство) + 3, к урону 3
    hero = monk_at(registry)
    hero.sheet.abilities["str"] = 12
    engine = duel(registry, cfg, hero)
    spear = infos(engine)["spear"]
    assert (spear.bonus, spear.damage_bonus) == (5, 3)
    assert spear.bonus_parts[0] == ability_part(hero, "dex")
    assert sum(value for _, value in spear.bonus_parts) == spear.bonus
    assert spear.damage_parts[0] == ability_part(hero, "dex")
    assert sum(value for _, value in spear.damage_parts) == spear.damage_bonus


def test_unarmed_damage_parts_are_the_ability(registry, cfg):
    hero = monk_at(registry)
    unarmed = infos(duel(registry, cfg, hero))["unarmed"]
    assert unarmed.damage_parts == [ability_part(hero, "dex")]


def test_flurry_starts_at_chosen_target(registry, cfg):
    monsters = [mon(ref, "goblin_warrior", "hall") for ref in ("goblin_1", "goblin_2")]
    rng = ScriptedRng(d20=[15, 15], d6=[2, 3])
    engine = duel(registry, cfg, monk_at(registry, level=2), rng, monsters=monsters)
    engine.perform("hero", "flurry:goblin_2")
    assert creature(engine, "goblin_1").hp_current == 40
    assert creature(engine, "goblin_2").hp_current == 29


def test_flurry_returns_both_attacks_and_drops_flag(registry, cfg):
    rng = ScriptedRng(d20=[15, 15], d6=[2, 3])
    engine = duel(registry, cfg, monk_at(registry, level=2), rng)
    events = engine.perform("hero", "flurry:goblin_1")
    assert len([e for e in events if e.type == "attack"]) == 2
    assert monk.flag(engine, "hero", monk.FLURRY) is None


def test_step_of_wind_and_patient_defense_spend_bonus(registry, cfg):
    for option_id in ("step_of_wind", "patient_defense"):
        engine = duel(registry, cfg, monk_at(registry, level=2))
        engine.perform("hero", option_id)
        assert turn(engine, "hero").bonus is False


# --- разбор выживших мутантов: after_hit, Открытая ладонь, Ошеломляющий удар ---

def test_after_hit_ignores_dead_target(registry, cfg):
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[2]))
    rogue.turn_flag(engine, "hero", monk.FLURRY)
    rogue.turn_flag(engine, "hero", monk.OPEN_HAND, {"effect": "topple"})
    set_hp(engine, "goblin_1", 0)
    info = attack.attacks_of(engine, "hero")[0]
    assert monk.after_hit(engine, "hero", "goblin_1", info) == []
    assert not [c for c in creature(engine, "goblin_1").conditions if c.id == "prone"]


def test_after_hit_works_on_target_with_one_hp(registry, cfg):
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[2]))
    rogue.turn_flag(engine, "hero", monk.FLURRY)
    rogue.turn_flag(engine, "hero", monk.OPEN_HAND, {"effect": "topple"})
    set_hp(engine, "goblin_1", 1)
    info = attack.attacks_of(engine, "hero")[0]
    monk.after_hit(engine, "hero", "goblin_1", info)
    assert "prone" in {c.id for c in creature(engine, "goblin_1").conditions}


def conditions_of(engine, ref):
    return {c.id: c for c in creature(engine, ref).conditions}


def test_palm_topple_save_exactly_at_dc_succeeds(registry, cfg):
    # СЛ 8 + Мдр 2 + мастерство 2 = 12; Лов гоблина +2, d20 10 -- успех
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[10]))
    monk.palm(engine, "hero", "goblin_1", "topple")
    assert "prone" not in conditions_of(engine, "goblin_1")


def test_palm_topple_failed_save_knocks_prone_by_monk(registry, cfg):
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[2]))
    monk.palm(engine, "hero", "goblin_1", "topple")
    assert conditions_of(engine, "goblin_1")["prone"].source == "hero"


def test_palm_push_uses_strength_save(registry, cfg):
    # Сил гоблина -1: d20 10 даёт 9 < 12 -- толчок удался (по Ловкости было бы 12)
    engine = palm_engine(registry, cfg, ScriptedRng(d20=[10]))
    monk.palm(engine, "hero", "goblin_1", "push")
    assert engine.part("goblin_1").zone_id != "hall"


def test_palm_push_kill_by_fall_credits_the_monk(registry, cfg):
    zones = [
        Zone(id="hall", name="Зал", adjacent=["balcony"]),
        Zone(id="balcony", name="Балкон", adjacent=["hall"], elevation=1),
    ]
    monsters = [mon("goblin_1", "goblin_warrior", "balcony")]
    hero = monk_at(registry, level=3, subclass="open_hand")
    dice = int(falling.fall_dice(1, cfg).removesuffix("d6"))
    rng = ScriptedRng(d20=[2], d6=[6] * dice)
    engine = duel(registry, cfg, hero, rng, monsters=monsters, zones=zones)
    set_hp(engine, "goblin_1", 1)
    monk.palm(engine, "hero", "goblin_1", "push")
    assert engine.part("goblin_1").status == "dead"
    assert engine.part("goblin_1").last_hit_by == "hero"


def stun_engine(registry, cfg, rng):
    return duel(registry, cfg, monk_at(registry, level=5), rng)


def test_stun_failed_save_stuns_by_monk_until_his_turn(registry, cfg):
    engine = stun_engine(registry, cfg, ScriptedRng(d20=[15, 2], d8=[3]))
    engine.perform("hero", "stunning_strike")
    engine.perform("hero", "attack:spear:goblin_1")
    stunned = conditions_of(engine, "goblin_1")["stunned"]
    assert stunned.source == "hero"
    assert monk.flag(engine, "hero", monk.STUN) is None
    assert monk.flag(engine, "hero", monk.STUN_USED) is not None


def test_stun_success_marks_next_attack_with_advantage_once(registry, cfg):
    # атака 15 попала, спас Тел 20 -- метка; вторая атака: два d20 [2, 15] -- попадание с
    # преимуществом, метка снята
    rng = ScriptedRng(d20=[15, 20, 2, 15], d8=[3, 3])
    engine = stun_engine(registry, cfg, rng)
    engine.perform("hero", "stunning_strike")
    engine.perform("hero", "attack:spear:goblin_1")
    mark = [e for e in creature(engine, "goblin_1").active_effects if e.id == monk.STUN_MARK][0]
    assert mark.kind == "modifier" and mark.expires.owner == "hero"
    events = engine.perform("hero", "attack:spear:goblin_1")
    assert [e.data["outcome"] for e in events if e.type == "attack"] == ["hit"]
    assert not [e for e in creature(engine, "goblin_1").active_effects if e.id == monk.STUN_MARK]


# --- разбор выживших мутантов: Движение без доспехов ---

def test_unarmored_movement_silent_without_enemy_in_zone(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=2))
    engine.part("goblin_1").zone_id = "door"
    assert monk.slips(engine, "hero", "hall") is True
    assert not any("Движение без доспехов" in line for line in engine.state.log)


# --- разбор выживших мутантов: monk_auto ---

def test_incapacitated_monk_cannot_react(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=3))
    assert monk_auto.can_react(engine, "hero", "deflect_attacks") is True
    engine.creature("hero").conditions.append(AppliedCondition(id="incapacitated", source="x"))
    assert monk_auto.can_react(engine, "hero", "deflect_attacks") is False


def test_deflect_zero_damage_keeps_reaction(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=3))
    info = attack.attacks_of(engine, "goblin_1")[0]
    assert monk_auto.deflect(engine, "goblin_1", "hero", 0, info) == (0, [])
    assert turn(engine, "hero").reaction is True


def test_deflect_one_damage_spends_reaction(registry, cfg):
    hero = monk_at(registry, level=3)
    hero.creature.resources["focus"].current = 0
    engine = duel(registry, cfg, hero, ScriptedRng(d10=[5]))
    info = attack.attacks_of(engine, "goblin_1")[0]
    assert monk_auto.deflect(engine, "goblin_1", "hero", 1, info) == (0, [])
    assert turn(engine, "hero").reaction is False


def test_redirect_with_last_focus_point(registry, cfg):
    rng = ScriptedRng(d20=[15, 2], d6=[6, 3, 4], d10=[5])
    hero = monk_at(registry, level=3)
    hero.creature.resources["focus"].current = 1
    engine = duel(registry, cfg, hero, rng)
    goblin_hits(engine)
    assert creature(engine, "goblin_1").hp_current == 30
    assert focus(engine) == 0


def test_redirect_saved_by_attacker_deals_nothing(registry, cfg):
    rng = ScriptedRng(d20=[15, 20], d6=[6], d10=[5])
    engine = duel(registry, cfg, monk_at(registry, level=3), rng)
    goblin_hits(engine)
    assert creature(engine, "goblin_1").hp_current == 40
    assert focus(engine) == 2


def test_redirect_damage_not_below_zero(registry, cfg):
    hero = monk_at(registry, level=3)
    hero.sheet.abilities["dex"] = 3
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[2], d6=[1, 1]))
    info = attack.attacks_of(engine, "goblin_1")[0]
    monk_auto.redirect(engine, "hero", "goblin_1", info)
    assert creature(engine, "goblin_1").hp_current == 40


def test_redirect_kill_credits_the_monk(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=3), ScriptedRng(d20=[2], d6=[3, 4]))
    set_hp(engine, "goblin_1", 1)
    info = attack.attacks_of(engine, "goblin_1")[0]
    events = monk_auto.redirect(engine, "hero", "goblin_1", info)
    assert engine.part("goblin_1").last_hit_by == "hero"
    assert [e.data["by"] for e in events if e.type == "monster_died"] == ["hero"]


def reach_engine(registry, cfg, zone_id):
    zones = [
        Zone(id="hall", name="Зал", adjacent=["a"]),
        Zone(id="a", name="A", adjacent=["hall", "b"]),
        Zone(id="b", name="B", adjacent=["a"]),
    ]
    monsters = [mon("goblin_1", "goblin_warrior", zone_id)]
    return duel(registry, cfg, monk_at(registry, level=3), monsters=monsters, zones=zones)


def test_in_reach_ranged_up_to_sixty_feet(registry, cfg):
    engine = reach_engine(registry, cfg, "b")
    assert monk_auto.in_reach(engine, "hero", "goblin_1", SimpleNamespace(kind="ranged")) is True


def test_in_reach_melee_only_same_zone(registry, cfg):
    engine = reach_engine(registry, cfg, "a")
    assert monk_auto.in_reach(engine, "hero", "goblin_1", SimpleNamespace(kind="melee")) is False


def two_monks(registry, cfg, first, second, rng):
    monsters = [mon("goblin_1", "goblin_warrior", "hall")]
    engine = make_engine(
        registry, cfg, heroes=[first, second], monsters=monsters, rng=rng, started=False,
    )
    return engine


def drained(registry, hero_id):
    hero = monk_at(registry, level=2, hero_id=hero_id)
    hero.creature.resources["focus"].current = 0
    return hero


def test_metabolism_skips_dead_hero(registry, cfg):
    hero = drained(registry, "hero")
    hero.creature.hp_current = 0
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10]), started=False)
    engine.start()
    assert hero.creature.resources["uncanny_metabolism"].current == 1


def test_metabolism_works_at_one_hp(registry, cfg):
    hero = drained(registry, "hero")
    hero.creature.hp_current = 1
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10], d6=[4]), started=False)
    engine.start()
    assert hero.creature.resources["uncanny_metabolism"].current == 0


def test_metabolism_restores_focus_at_full_hp(registry, cfg):
    hero = drained(registry, "hero")
    engine = duel(registry, cfg, hero, ScriptedRng(d20=[10, 10], d6=[4]), started=False)
    engine.start()
    assert focus(engine) == 2


def test_metabolism_goes_on_after_hero_without_charge(registry, cfg):
    first = drained(registry, "hero")
    first.creature.resources["uncanny_metabolism"].current = 0
    second = drained(registry, "hero2")
    engine = two_monks(registry, cfg, first, second, ScriptedRng(d20=[10] * 3, d6=[4]))
    engine.start()
    assert second.creature.resources["focus"].current == 2


def test_metabolism_goes_on_after_hero_with_nothing_to_restore(registry, cfg):
    first = monk_at(registry, level=2)
    second = drained(registry, "hero2")
    engine = two_monks(registry, cfg, first, second, ScriptedRng(d20=[10] * 3, d6=[4]))
    engine.start()
    assert second.creature.resources["focus"].current == 2


def test_slow_fall_cuts_five_per_level(registry, cfg):
    engine = duel(registry, cfg, monk_at(registry, level=4))
    assert monk_auto.slow_fall(engine, "hero") == 20
