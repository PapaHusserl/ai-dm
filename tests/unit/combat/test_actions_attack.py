# Атака (шаг 17, ТЗ 7): ближняя и дальняя, дальности, помеха, крит, монстры.
#   Вариант атаки героя: attack:<оружие в main_hand>:<цель>[:nonlethal]; монстра:
#   attack:<имя действия нижним регистром, пробелы -> "_">:<цель>.
#   Цели -- участники другой стороны со status "active" или "down" (лежачего можно добить),
#   но не "dead" и не "fled".
#   Ближнее оружие (melee): цель только в своей зоне. Дальнее (ranged, range_normal/long_ft):
#     полоса до цели по таблице ТЗ 7 (та же зона 10 фт, соседняя 30, через одну 60, дальше 120):
#     полоса <= range_normal -- без штрафа; <= range_long -- помеха ("дальняя дистанция");
#     дальше -- варианта нет. Помеха и при боеспособном враге в зоне стреляющего (в т.ч. не цели).
#   Бонус атаки героя: derived.attack_bonus; урон: кубики оружия + derived.damage_bonus;
#   у монстра -- attack_bonus и damage_dice действия (с бонусом "1d6+2");
#   advantage_damage_dice монстра добавляется, если бросок атаки был с преимуществом.
#   Крит (натуральная 20 или автокрит) удваивает кубики. Движок ставит запросу tags["melee"]
#   (лежащая цель: преимущество вблизи, помеха издали).
#   Событие attack {attacker, target, weapon, mode, outcome, damage}; в state.log -- строка броска.
from combat_kit import (
    ScriptedRng,
    creature,
    down_hero,
    give_weapon,
    hp,
    make_engine,
    make_fighter,
    make_line,
    mon,
    move_to,
    option_ids,
    part,
    set_hp,
)

from ai_dm.combat.actions.attack import attack_targets, attacks_of
from ai_dm.rules.inventory import add_item, equip
from ai_dm.rules.results import Rejected
from ai_dm.state.creature import ActiveEffect, AppliedCondition


def duel(registry, cfg, rng=None, hero=None, hero_zone="hall", goblin_zone="hall"):
    return make_engine(
        registry, cfg, heroes=[(hero or make_fighter(registry), hero_zone)], rng=rng,
        monsters=[mon("goblin_1", "goblin_warrior", goblin_zone)],
    )


def attack_events(events):
    return [e for e in events if e.type == "attack"]


# ближний бой героя

def test_melee_hit_deals_weapon_damage_plus_modifier(registry, cfg):
    # 10 + 5 = 15 против КД 15; урон 5 + 3
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[5]))
    engine.perform("hero", "attack:longsword:goblin_1")
    assert hp(engine, "goblin_1") == 2


def test_melee_miss_deals_nothing_and_rolls_no_damage(registry, cfg):
    rng = ScriptedRng(d20=[9], d8=[5])
    engine = duel(registry, cfg, rng)
    engine.perform("hero", "attack:longsword:goblin_1")
    assert hp(engine, "goblin_1") == 10
    assert rng.left("d8") == 1


def test_attack_event_describes_the_blow(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[5]))
    events = attack_events(engine.perform("hero", "attack:longsword:goblin_1"))
    assert [e.data for e in events] == [
        {"attacker": "hero", "target": "goblin_1", "weapon": "longsword", "mode": "melee",
         "outcome": "hit", "damage": 8}
    ]


def test_miss_event_has_zero_damage(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[3]))
    events = attack_events(engine.perform("hero", "attack:longsword:goblin_1"))
    assert events[0].data["outcome"] == "miss"
    assert events[0].data["damage"] == 0


def test_natural_20_doubles_the_dice(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[20], d8=[4, 6]))
    set_hp(engine, "goblin_1", 30)
    events = attack_events(engine.perform("hero", "attack:longsword:goblin_1"))
    assert events[0].data["outcome"] == "crit"
    assert hp(engine, "goblin_1") == 17


def test_natural_1_always_misses(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[1]))
    engine.perform("hero", "attack:longsword:goblin_1")
    assert hp(engine, "goblin_1") == 10


def test_attack_roll_is_written_to_the_combat_log(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[5]))
    engine.perform("hero", "attack:longsword:goblin_1")
    expected = "Атака (длинный меч): d20 (10) + 3 Сил + 2 мастерство = 15 против КД 15"
    assert any(expected in line for line in engine.state.log)


def test_melee_targets_only_the_own_zone(registry, cfg):
    engine = duel(registry, cfg, goblin_zone="balcony")
    options = engine.available_actions("hero")
    assert not [o for o in options if o.kind == "attack" and o.params["mode"] == "melee"]


def test_melee_option_exists_for_enemy_in_the_zone(registry, cfg):
    engine = duel(registry, cfg)
    assert "attack:longsword:goblin_1" in option_ids(engine, "hero")


def test_melee_attack_on_far_enemy_is_rejected(registry, cfg):
    engine = duel(registry, cfg, goblin_zone="balcony")
    assert isinstance(engine.perform("hero", "attack:longsword:goblin_1"), Rejected)


def test_dead_enemy_is_not_a_target(registry, cfg):
    engine = duel(registry, cfg)
    part(engine, "goblin_1").status = "dead"
    assert "attack:longsword:goblin_1" not in option_ids(engine, "hero")


def test_downed_enemy_is_not_in_hero_menu(registry, cfg):
    # лежащих добивает рассказчик, в меню героя их нет
    engine = duel(registry, cfg)
    part(engine, "goblin_1").status = "down"
    set_hp(engine, "goblin_1", 0)
    ids = option_ids(engine, "hero")
    assert "attack:longsword:goblin_1" not in ids
    assert "attack:longsword:goblin_1:nonlethal" not in ids


def test_allies_are_not_targets(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[make_fighter(registry), make_fighter(registry, "ally")],
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    assert "attack:longsword:ally" not in option_ids(engine, "hero")


def test_melee_attack_on_prone_target_has_advantage(registry, cfg):
    # 3 и 18: берётся 18; без преимущества 3 + 5 = 8 -- промах
    engine = duel(registry, cfg, ScriptedRng(d20=[3, 18], d8=[4]))
    creature(engine, "goblin_1").conditions.append(AppliedCondition(id="prone"))
    engine.perform("hero", "attack:longsword:goblin_1")
    assert hp(engine, "goblin_1") == 3


# дальний бой героя

def archer(registry):
    hero = make_fighter(registry)
    give_weapon(hero, registry, "shortbow")
    return hero


def test_ranged_attack_on_neighbour_zone_has_no_penalty(registry, cfg):
    # шортбоу: +3 (ЛОВ 1 + мастерство 2); 30 фт < 80 фт -- обычная дистанция
    rng = ScriptedRng(d20=[12], d6=[4])
    engine = duel(registry, cfg, rng, hero=archer(registry), goblin_zone="balcony")
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert rng.left("d20") == 0
    assert hp(engine, "goblin_1") == 10 - (4 + 1)


def test_ranged_attack_beyond_normal_range_has_disadvantage(registry, cfg):
    # через две зоны (3 шага): 120 фт > 80 фт, но < 320 фт -- дальняя дистанция, помеха: берётся 2
    engine = make_engine(
        registry, cfg, heroes=[(archer(registry), "z0")], rng=ScriptedRng(d20=[18, 2]),
        monsters=[mon("goblin_1", "goblin_warrior", "z3")], zones=make_line(4),
    )
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert hp(engine, "goblin_1") == 10


def test_ranged_attack_across_one_zone_has_no_disadvantage(registry, cfg):
    # через одну зону (2 шага): 60 фт < 80 фт -- обычная дистанция, второй d20 не бросается
    rng = ScriptedRng(d20=[18], d6=[4])
    engine = duel(
        registry, cfg, rng, hero=archer(registry), hero_zone="door", goblin_zone="balcony",
    )
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert rng.left("d20") == 0
    assert hp(engine, "goblin_1") == 10 - (4 + 1)


def test_ranged_attack_in_range_hits_with_the_same_roll_that_missed_at_long_range(registry, cfg):
    engine = duel(
        registry, cfg, ScriptedRng(d20=[18], d6=[4]), hero=archer(registry),
        hero_zone="hall", goblin_zone="balcony",
    )
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert hp(engine, "goblin_1") < 10


def test_ranged_attack_with_enemy_in_own_zone_has_disadvantage(registry, cfg):
    hero = archer(registry)
    engine = make_engine(
        registry, cfg, heroes=[(hero, "hall")], rng=ScriptedRng(d20=[18, 2]),
        monsters=[mon("goblin_1", "goblin_warrior", "hall"),
                  mon("goblin_2", "goblin_warrior", "balcony")],
    )
    engine.perform("hero", "attack:shortbow:goblin_2")
    assert hp(engine, "goblin_2") == 10


def test_downed_enemy_in_own_zone_does_not_give_disadvantage(registry, cfg):
    hero = archer(registry)
    rng = ScriptedRng(d20=[18], d6=[4])
    engine = make_engine(
        registry, cfg, heroes=[(hero, "hall")], rng=rng,
        monsters=[mon("goblin_1", "goblin_warrior", "hall"),
                  mon("goblin_2", "goblin_warrior", "balcony")],
    )
    part(engine, "goblin_1").status = "down"
    set_hp(engine, "goblin_1", 0)
    engine.perform("hero", "attack:shortbow:goblin_2")
    assert rng.left("d20") == 0


def test_no_ranged_attack_on_a_downed_enemy(registry, cfg):
    engine = duel(registry, cfg, hero=archer(registry))
    part(engine, "goblin_1").status = "down"
    assert "attack:shortbow:goblin_1" not in option_ids(engine, "hero")


def test_ranged_attack_on_enemy_in_own_zone_is_allowed(registry, cfg):
    engine = duel(registry, cfg, hero=archer(registry))
    assert "attack:shortbow:goblin_1" in option_ids(engine, "hero")


def test_ranged_attack_on_prone_target_has_disadvantage(registry, cfg):
    engine = duel(
        registry, cfg, ScriptedRng(d20=[18, 2]), hero=archer(registry), goblin_zone="balcony"
    )
    creature(engine, "goblin_1").conditions.append(AppliedCondition(id="prone"))
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert hp(engine, "goblin_1") == 10


def test_hero_without_weapon_has_only_unarmed_and_improvised_attacks(registry, cfg):
    hero = make_fighter(registry)
    hero.equipped.main_hand = None
    hero.inventory = [e for e in hero.inventory if not registry.has("weapon", e.item_id)]
    engine = duel(registry, cfg, hero=hero)
    weapons = {"unarmed", "improvised", "improvised_thrown"}
    attacks = [i for i in option_ids(engine, "hero") if i.startswith("attack:")]
    assert attacks
    assert {i.split(":")[1] for i in attacks} <= weapons


def test_hero_attacks_with_inventory_weapon_and_it_becomes_main_hand(registry, cfg):
    hero = make_fighter(registry)
    hero.equipped.main_hand = None
    engine = duel(registry, cfg, ScriptedRng(d20=[15], d6=[3], d8=[3]), hero=hero)
    weapon = "longsword"
    assert any(i.startswith("attack:") for i in option_ids(engine, "hero"))
    engine.perform("hero", f"attack:{weapon}:goblin_1")
    assert hero.equipped.main_hand == weapon


# монстры

def test_monster_melee_hit(registry, cfg):
    # +4 против КД 19: 15 + 4 = 19; урон 1d6 + 2
    engine = duel(registry, cfg, ScriptedRng(d20=[15], d6=[3]))
    engine.perform("goblin_1", "attack:скимитар:hero")
    assert hp(engine, "hero") == 7


def test_monster_melee_miss(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[14]))
    engine.perform("goblin_1", "attack:скимитар:hero")
    assert hp(engine, "hero") == 12


def test_monster_ranged_attack_uses_its_own_ranges(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[15], d6=[3]), goblin_zone="balcony")
    engine.perform("goblin_1", "attack:короткий_лук:hero")
    assert hp(engine, "hero") == 7


def test_monster_melee_action_needs_the_same_zone(registry, cfg):
    engine = duel(registry, cfg, goblin_zone="balcony")
    ids = option_ids(engine, "goblin_1")
    assert "attack:скимитар:hero" not in ids
    assert "attack:короткий_лук:hero" in ids


def test_advantage_damage_dice_are_added_with_advantage(registry, cfg):
    # лежащий герой: у гоблина вблизи преимущество; 1d6 + 2 и ещё 1d4
    engine = duel(registry, cfg, ScriptedRng(d20=[3, 16], d6=[2], d4=[3]))
    engine.heroes["hero"].creature.conditions.append(AppliedCondition(id="prone"))
    engine.perform("goblin_1", "attack:скимитар:hero")
    assert hp(engine, "hero") == 12 - (2 + 2 + 3)


def test_advantage_damage_dice_are_not_added_without_advantage(registry, cfg):
    rng = ScriptedRng(d20=[16], d6=[2], d4=[3])
    engine = duel(registry, cfg, rng)
    engine.perform("goblin_1", "attack:скимитар:hero")
    assert rng.left("d4") == 1
    assert hp(engine, "hero") == 12 - 4


def test_guard_has_only_melee_options(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[make_fighter(registry)],
        monsters=[mon("guard_1", "guard", "hall")],
    )
    ids = [i for i in option_ids(engine, "guard_1") if i.startswith("attack:")]
    assert ids == ["attack:копьё:hero"]


def test_moved_enemy_is_targetable_in_its_new_zone(registry, cfg):
    engine = duel(registry, cfg, goblin_zone="balcony")
    move_to(engine, "goblin_1", "hall")
    assert "attack:longsword:goblin_1" in option_ids(engine, "hero")


# --- шаг 19: поссорившийся бьёт союзников (метка quarreling) ---

def pair(registry, cfg, other_group="goblins"):
    return make_engine(
        registry, cfg, heroes=[make_fighter(registry)],
        monsters=[mon("goblin_1", "goblin_warrior", "hall"),
                  mon("goblin_2", "goblin_warrior", "hall", group=other_group)],
    )


def quarrel_flag(engine, ref="goblin_1"):
    creature(engine, ref).active_effects.append(
        ActiveEffect(id="quarreling", source="hero", kind="flag")
    )


def test_attack_targets_of_a_monster_are_the_heroes(registry, cfg):
    assert attack_targets(pair(registry, cfg), "goblin_1") == ["hero"]


def test_attack_targets_of_a_quarreling_monster_are_its_mates(registry, cfg):
    engine = pair(registry, cfg)
    quarrel_flag(engine)
    assert attack_targets(engine, "goblin_1") == ["goblin_2"]


def test_attack_targets_of_a_quarreling_monster_take_another_group_without_mates(registry, cfg):
    engine = pair(registry, cfg, other_group="raiders")
    quarrel_flag(engine)
    assert attack_targets(engine, "goblin_1") == ["goblin_2"]


def test_attack_targets_of_a_quarreling_monster_skip_a_downed_hero(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[make_fighter(registry)],
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    down_hero(engine, "hero")
    quarrel_flag(engine)
    assert attack_targets(engine, "goblin_1") == []


def test_attack_targets_of_a_calm_monster_still_include_a_downed_hero(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[make_fighter(registry)],
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    down_hero(engine, "hero")
    assert attack_targets(engine, "goblin_1") == ["hero"]


def test_the_flag_changes_only_the_targets_of_its_owner(registry, cfg):
    engine = pair(registry, cfg)
    quarrel_flag(engine)
    assert attack_targets(engine, "goblin_2") == ["hero"]


def test_the_flag_does_not_change_the_hero_targets(registry, cfg):
    engine = pair(registry, cfg)
    quarrel_flag(engine)
    assert attack_targets(engine, "hero") == ["goblin_1", "goblin_2"]


def test_quarreling_monster_gets_attack_options_against_mates_only(registry, cfg):
    engine = pair(registry, cfg)
    quarrel_flag(engine)
    ids = [i for i in option_ids(engine, "goblin_1") if i.startswith("attack:")]
    assert ids and all(i.endswith(":goblin_2") for i in ids)


# К2 П2: универсальное оружие двумя руками (решение 12) и «Бой двуручным оружием» (решение 9)

def hero_info(engine, weapon_id):
    return [i for i in attacks_of(engine, "hero") if i.id == weapon_id][0]


def versatile_duel(
    registry, cfg, rng=None, shield=True, style=None, savage=False, weapon="longsword"
):
    hero = make_fighter(registry)
    if weapon != "longsword":
        give_weapon(hero, registry, weapon)
    if not shield:
        hero.equipped.shield = None
    hero.sheet.feats += [f for f in (style, "savage_attacker" if savage else None) if f]
    return duel(registry, cfg, rng, hero=hero)


def log_text(engine):
    return "\n".join(engine.state.log)


def test_versatile_weapon_with_a_shield_hits_with_the_one_hand_die(registry, cfg):
    engine = versatile_duel(registry, cfg)
    assert hero_info(engine, "longsword").dice == "1d8"


def test_versatile_weapon_with_a_free_hand_hits_with_the_two_hand_die(registry, cfg):
    engine = versatile_duel(registry, cfg, shield=False)
    info = hero_info(engine, "longsword")
    assert (info.dice, info.grip) == ("1d10", "two_handed")


def test_versatile_weapon_with_a_weapon_in_the_left_hand_uses_the_one_hand_die(registry, cfg):
    engine = versatile_duel(registry, cfg, shield=False)
    hero = engine.heroes["hero"]
    add_item(hero, "dagger", cost_cp=0)
    equip(hero, "dagger", registry, "off_hand")
    assert hero_info(engine, "longsword").dice == "1d8"


def test_versatile_two_hand_die_is_rolled_in_damage(registry, cfg):
    engine = versatile_duel(registry, cfg, ScriptedRng(d20=[15], d10=[9]), shield=False)
    engine.perform("hero", "attack:longsword:goblin_1")
    # 1d10 (9) + Сил 3 = 12 из 10 HP: гоблин убит
    assert hp(engine, "goblin_1") == 0


def test_thrown_versatile_weapon_rolls_the_plain_die(registry, cfg):
    hero = make_fighter(registry)
    give_weapon(hero, registry, "spear")
    hero.equipped.shield = None
    engine = duel(registry, cfg, hero=hero, hero_zone="door", goblin_zone="hall")
    assert hero_info(engine, "spear_thrown").dice == "1d6"


def test_two_handed_melee_weapon_has_the_two_handed_grip(registry, cfg):
    engine = versatile_duel(registry, cfg, weapon="greatsword")
    assert hero_info(engine, "greatsword").grip == "two_handed"


def test_great_weapon_fighting_raises_low_dice_of_a_two_handed_sword(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[1, 2])
    engine = versatile_duel(registry, cfg, rng, style="great_weapon_fighting", weapon="greatsword")
    engine.perform("hero", "attack:greatsword:goblin_1")
    # 2d6: 1→3, 2→3 = 6, + Сил 3 = 9
    assert "2d6 (1→3, 2→3) + 3 Сил = 9" in log_text(engine)
    assert hp(engine, "goblin_1") == 1


def test_great_weapon_fighting_does_not_touch_dice_of_three_and_more(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[3, 6])
    engine = versatile_duel(registry, cfg, rng, style="great_weapon_fighting", weapon="greatsword")
    engine.perform("hero", "attack:greatsword:goblin_1")
    # 2d6 (3, 6) + 3 Сил = 12 -- без «→»; гоблин (10 HP) убит
    assert "2d6 (3, 6) + 3 Сил = 12" in log_text(engine)
    assert hp(engine, "goblin_1") == 0


def test_great_weapon_fighting_works_for_a_versatile_weapon_in_two_hands(registry, cfg):
    rng = ScriptedRng(d20=[15], d10=[1])
    engine = versatile_duel(registry, cfg, rng, shield=False, style="great_weapon_fighting")
    engine.perform("hero", "attack:longsword:goblin_1")
    assert "1d10 (1→3) + 3 Сил = 6" in log_text(engine)


def test_great_weapon_fighting_does_not_work_with_a_shield(registry, cfg):
    rng = ScriptedRng(d20=[15], d8=[1])
    engine = versatile_duel(registry, cfg, rng, style="great_weapon_fighting")
    engine.perform("hero", "attack:longsword:goblin_1")
    assert hp(engine, "goblin_1") == 10 - (1 + 3)
    assert "→3" not in log_text(engine)


def test_great_weapon_fighting_does_not_work_for_a_one_handed_weapon(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[1])
    hero = make_fighter(registry)
    hero.sheet.feats.append("great_weapon_fighting")
    give_weapon(hero, registry, "scimitar")
    engine = duel(registry, cfg, rng, hero=hero)
    engine.perform("hero", "attack:scimitar:goblin_1")
    assert hp(engine, "goblin_1") == 10 - (1 + 3)


def test_great_weapon_fighting_does_not_work_for_a_bow(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[1])
    hero = make_fighter(registry)
    hero.sheet.feats.append("great_weapon_fighting")
    give_weapon(hero, registry, "shortbow")
    engine = duel(registry, cfg, rng, hero=hero, hero_zone="door", goblin_zone="hall")
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert "→3" not in log_text(engine)


def test_great_weapon_fighting_applies_to_the_crit_dice_too(registry, cfg):
    rng = ScriptedRng(d20=[20], d6=[1, 1, 5, 5])
    engine = versatile_duel(registry, cfg, rng, style="great_weapon_fighting", weapon="greatsword")
    set_hp(engine, "goblin_1", 100)
    engine.perform("hero", "attack:greatsword:goblin_1")
    # 4d6: 1→3, 1→3, 5, 5 = 16, + 3
    assert hp(engine, "goblin_1") == 100 - 19


def test_savage_attacker_and_great_weapon_fighting_work_together(registry, cfg):
    rng = ScriptedRng(d20=[15], d6=[1, 1, 5, 1])
    engine = versatile_duel(
        registry, cfg, rng, style="great_weapon_fighting", savage=True, weapon="greatsword"
    )
    set_hp(engine, "goblin_1", 100)
    engine.perform("hero", "attack:greatsword:goblin_1")
    # первый бросок 1→3, 1→3 = 6; второй 5, 1→3 = 8; берётся лучший: 8 + 3 = 11
    assert hp(engine, "goblin_1") == 100 - 11
    assert rng.left("d6") == 0


# счёт атак для роста (шаг 150.3): attack:<характеристика оружия>

def growth_rolls(engine, ref="hero"):
    return engine.heroes[ref].growth.rolls


def test_melee_attack_counts_strength(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[5]))
    engine.perform("hero", "attack:longsword:goblin_1")
    assert growth_rolls(engine) == {"attack:str": 1}


def test_missed_attack_is_counted_too(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[2]))
    engine.perform("hero", "attack:longsword:goblin_1")
    assert growth_rolls(engine) == {"attack:str": 1}


def test_ranged_attack_counts_dexterity(registry, cfg):
    # гоблин рядом -- помеха, два к20
    hero = make_fighter(registry)
    give_weapon(hero, registry, "shortbow")
    engine = duel(registry, cfg, ScriptedRng(d20=[10, 10], d6=[3]), hero=hero)
    engine.perform("hero", "attack:shortbow:goblin_1")
    assert growth_rolls(engine) == {"attack:dex": 1}


def test_finesse_weapon_counts_dexterity_when_dex_is_higher(registry, cfg):
    hero = make_fighter(registry)
    hero.sheet.abilities["dex"] = 20
    give_weapon(hero, registry, "rapier")
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[4]), hero=hero)
    engine.perform("hero", "attack:rapier:goblin_1")
    assert growth_rolls(engine) == {"attack:dex": 1}


def test_finesse_weapon_counts_strength_when_strength_is_higher(registry, cfg):
    hero = make_fighter(registry)
    hero.sheet.abilities["dex"] = 8
    give_weapon(hero, registry, "rapier")
    engine = duel(registry, cfg, ScriptedRng(d20=[10], d8=[4]), hero=hero)
    engine.perform("hero", "attack:rapier:goblin_1")
    assert growth_rolls(engine) == {"attack:str": 1}


def test_monster_attack_does_not_count_for_the_hero_target(registry, cfg):
    engine = duel(registry, cfg, ScriptedRng(d20=[15], d6=[3]))
    engine.perform("goblin_1", "attack:скимитар:hero")
    assert growth_rolls(engine) == {}
