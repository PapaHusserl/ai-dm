# Шаг К8.9 (docs/plan-k8.md, «Тестовые сценарии» К8.9, решения 17–18): паладин 9, Отвержение врагов.
#   * данные: `abjure_foes` у паладина на 9, `oath_of_devotion_spells_9` -- Луч надежды и
#     Рассеивание магии всегда подготовлены у Преданности 9;
#   * пункт меню `abjure_foes` (kind abjure_foes, цена action, метка «Отвержение врагов»): нужен
#     паладин 9, заряд канала, действие;
#   * paladin_channel.abjure_foes: заряд -1, действие потрачено; цели выбирает движок
#     (abjure_targets): враги в 60 фт., не больше max(1, мод. Хар), сильнейшие первыми (CR, затем
#     HP); спасбросок Мдр против СЛ заклинаний паладина; провал -- frightened, source abjure_foes,
#     10 раундов; урон снимает испуг (downed.UNTIL_DAMAGE);
#   * paladin_channel.abjure_turn (из engine.start_turn): испуганный Отвержением -- без бонусного;
#     в зоне паладина -- без действия, вне зоны -- без движения (решение 18).
# Паладин "pal" 9 ур.: Хар 16 (+3), мастерство +4, СЛ 15; Мдр гоблина 8 (-1): d20 = 2 -- провал,
# 20 -- успех.
from combat_kit import (
    ScriptedRng,
    creature,
    make_engine,
    make_line,
    mon,
    move_to,
    option_ids,
    part,
    set_hp,
    turn,
)

from ai_dm.combat import downed
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import always_prepared, hero_feature_ids, spell_save_dc

FAIL = 2
PASS = 20
ABJURE = "abjure_foes"


def paladin_at(registry, level=9, cha=16):
    hero = build_hero("paladin", level, registry)
    hero.id = "pal"
    hero.sheet.abilities["cha"] = cha
    return hero


def fight(registry, cfg, monsters, hero=None, rng=None, **kwargs):
    engine = make_engine(
        registry, cfg, heroes=[hero or paladin_at(registry)], monsters=monsters,
        rng=rng or ScriptedRng(), **kwargs,
    )
    for spec in monsters:
        if spec["side"] == "enemies":
            set_hp(engine, spec["ref"], 30)
    return engine


def goblins(*refs):
    return [mon(ref, "goblin_warrior", "hall") for ref in refs]


def conds(engine, ref):
    return creature(engine, ref).conditions


def abjured(engine, ref):
    return [c for c in conds(engine, ref) if c.id == "frightened" and c.source == ABJURE]


def refs(found):
    return [getattr(t, "ref", t) for t in found]


def log_text(engine):
    return "\n".join(engine.state.log)


def abjure_option(engine):
    return [o for o in engine.available_actions("pal") if o.id == ABJURE]


def channel_charges(engine):
    return engine.heroes["pal"].creature.resources["channel_divinity"].current


def frightened_goblin(registry, cfg, goblin_zone="hall"):
    # паладин в зале; goblin_1 провалил спасбросок Отвержения и стоит в goblin_zone
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[FAIL]))
    engine.perform("pal", ABJURE)
    move_to(engine, "goblin_1", goblin_zone)
    return engine


# --- 7: данные ---

def test_abjure_foes_comes_at_level_9(registry):
    assert ABJURE in hero_feature_ids(paladin_at(registry, level=9), registry)


def test_abjure_foes_is_not_there_at_level_8(registry):
    assert ABJURE not in hero_feature_ids(paladin_at(registry, level=8), registry)


def test_devotion_9_always_prepares_beacon_of_hope_and_dispel_magic(registry):
    hero = build_hero("paladin", 10, registry)
    assert {"beacon_of_hope", "dispel_magic"} <= set(always_prepared(hero, registry))


def test_devotion_8_does_not_prepare_the_ninth_level_spells(registry):
    hero = build_hero("paladin", 8, registry)
    prepared = set(always_prepared(hero, registry))
    assert not {"beacon_of_hope", "dispel_magic"} & prepared


def test_abjure_foes_breaks_on_damage(registry):
    assert ABJURE in downed.UNTIL_DAMAGE


# --- 1: пункт меню ---

def test_paladin_nine_is_offered_abjure_foes_for_the_action(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"))
    found = abjure_option(engine)
    assert [(o.kind, o.cost) for o in found] == [(ABJURE, "action")]


def test_abjure_foes_label_names_the_channel_charges(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"))
    label = abjure_option(engine)[0].label
    assert "Отвержение врагов" in label and str(channel_charges(engine)) in label


def test_no_abjure_foes_without_a_channel_charge(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"))
    engine.heroes["pal"].creature.resources["channel_divinity"].current = 0
    assert ABJURE not in option_ids(engine, "pal")


def test_no_abjure_foes_without_the_action(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"))
    turn(engine, "pal").action = False
    assert ABJURE not in option_ids(engine, "pal")


def test_paladin_eight_has_no_abjure_foes(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"), hero=paladin_at(registry, level=8))
    assert ABJURE not in option_ids(engine, "pal")


# --- 2: применение и выбор целей ---

def test_abjure_foes_spends_a_charge_and_the_action(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[PASS]))
    before = channel_charges(engine)
    engine.perform("pal", ABJURE)
    assert (channel_charges(engine), turn(engine, "pal").action) == (before - 1, False)


def test_targets_are_limited_by_the_charisma_modifier(registry, cfg):
    # Хар 16 (+3): из четырёх врагов трое
    engine = fight(registry, cfg, goblins("g1", "g2", "g3", "g4"))
    assert len(engine_targets(engine)) == 3


def test_charisma_eight_still_gives_one_target(registry, cfg):
    engine = fight(registry, cfg, goblins("g1", "g2"), hero=paladin_at(registry, cha=8))
    assert len(engine_targets(engine)) == 1


def test_all_enemies_are_targets_when_fewer_than_the_limit(registry, cfg):
    engine = fight(registry, cfg, goblins("g1", "g2"))
    assert sorted(engine_targets(engine)) == ["g1", "g2"]


def test_the_strongest_by_challenge_rating_go_first(registry, cfg):
    # Хар 8 -- одна цель: босс (CR 1) раньше воина (CR 1/4) и стражника (CR 1/8)
    monsters = [
        mon("guard", "guard", "hall"),
        mon("g1", "goblin_warrior", "hall"),
        mon("boss", "goblin_boss", "hall"),
    ]
    engine = fight(registry, cfg, monsters, hero=paladin_at(registry, cha=8))
    assert engine_targets(engine) == ["boss"]


def test_equal_challenge_rating_goes_by_current_hp(registry, cfg):
    engine = fight(registry, cfg, goblins("weak", "strong"), hero=paladin_at(registry, cha=8))
    set_hp(engine, "weak", 5)
    set_hp(engine, "strong", 30)
    assert engine_targets(engine) == ["strong"]


def test_order_is_challenge_rating_then_hp(registry, cfg):
    monsters = [
        mon("guard", "guard", "hall"),
        mon("weak", "goblin_warrior", "hall"),
        mon("boss", "goblin_boss", "hall"),
        mon("strong", "goblin_warrior", "hall"),
    ]
    engine = fight(registry, cfg, monsters)
    set_hp(engine, "weak", 5)
    assert refs(engine_found(engine)) == ["boss", "strong", "weak"]


def test_allies_are_not_targets(registry, cfg):
    monsters = [*goblins("goblin_1"), mon("ally", "goblin_warrior", "hall", "heroes", "allies")]
    engine = fight(registry, cfg, monsters)
    assert engine_targets(engine) == ["goblin_1"]


def test_downed_enemy_is_not_a_target(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1", "g2"))
    part(engine, "g2").status = "down"
    assert engine_targets(engine) == ["goblin_1"]


def test_fled_enemy_is_not_a_target(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1", "g2"))
    part(engine, "g2").status = "fled"
    assert engine_targets(engine) == ["goblin_1"]


def test_enemy_sixty_feet_away_is_a_target(registry, cfg):
    monsters = [mon("far", "goblin_warrior", "z2")]
    engine = fight(registry, cfg, monsters, zones=make_line(4), hero_zone="z0")
    assert engine_targets(engine) == ["far"]


def test_enemy_beyond_sixty_feet_is_not_a_target(registry, cfg):
    monsters = [mon("far", "goblin_warrior", "z3"), mon("near", "goblin_warrior", "z1")]
    engine = fight(registry, cfg, monsters, zones=make_line(4), hero_zone="z0")
    assert engine_targets(engine) == ["near"]


def engine_found(engine):
    from ai_dm.combat.actions import paladin_channel

    return paladin_channel.abjure_targets(engine, "pal")


def engine_targets(engine):
    return refs(engine_found(engine))


# --- 3: спасбросок и испуг ---

def test_each_target_rolls_a_wisdom_save_against_the_paladin_spell_dc(registry, cfg):
    # d20 = 14: 14 - 1 = 13 < СЛ 15 -- провал; при СЛ меньше 14 был бы успех
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[14]))
    assert spell_save_dc(engine.heroes["pal"], registry, class_id="paladin") == 15
    engine.perform("pal", ABJURE)
    assert len(abjured(engine, "goblin_1")) == 1


def test_save_exactly_on_the_dc_passes(registry, cfg):
    # 16 - 1 = 15 = СЛ -- успех
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[16]))
    engine.perform("pal", ABJURE)
    assert abjured(engine, "goblin_1") == []


def test_failed_save_frightens_from_abjure_foes_for_ten_rounds(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[FAIL]))
    engine.perform("pal", ABJURE)
    found = {(c.source, c.expires.kind, c.expires.value) for c in abjured(engine, "goblin_1")}
    assert found == {(ABJURE, "rounds", 10)}


def test_passed_save_gives_no_fear_and_a_log_line(registry, cfg):
    engine = fight(registry, cfg, goblins("goblin_1"), rng=ScriptedRng(d20=[PASS]))
    engine.perform("pal", ABJURE)
    assert conds(engine, "goblin_1") == [] and "Отвержение врагов" in log_text(engine)


def test_every_target_saves_on_its_own_roll(registry, cfg):
    engine = fight(registry, cfg, goblins("g1", "g2"), rng=ScriptedRng(d20=[FAIL, PASS]))
    engine.perform("pal", ABJURE)
    assert sorted(len(abjured(engine, r)) for r in ("g1", "g2")) == [0, 1]


def test_only_targets_chosen_by_the_engine_save(registry, cfg):
    # Хар 8: один бросок на двоих врагов (лишний бросок -- «неожиданный бросок d20»)
    engine = fight(
        registry, cfg, goblins("g1", "g2"), hero=paladin_at(registry, cha=8),
        rng=ScriptedRng(d20=[FAIL]),
    )
    engine.perform("pal", ABJURE)
    assert sum(len(abjured(engine, r)) for r in ("g1", "g2")) == 1


# --- 4: урон снимает испуг, без урона держится ---

def test_damage_removes_the_abjure_fear_and_logs_pain(registry, cfg):
    engine = frightened_goblin(registry, cfg)
    dealt = engine.damage("goblin_1", 3, "bludgeoning")
    downed.after_damage(engine, "goblin_1", dealt, "pal")
    assert conds(engine, "goblin_1") == [] and "боль" in log_text(engine)


def test_without_damage_fear_holds_nine_rounds(registry, cfg):
    engine = frightened_goblin(registry, cfg)
    for _ in range(9):
        engine.tick_rounds()
    assert len(abjured(engine, "goblin_1")) == 1


def test_without_damage_fear_ends_after_ten_rounds(registry, cfg):
    engine = frightened_goblin(registry, cfg)
    for _ in range(10):
        engine.tick_rounds()
    assert abjured(engine, "goblin_1") == []


# --- 5: ход испуганной цели ---

def test_frightened_in_the_paladin_zone_has_only_the_move(registry, cfg):
    engine = frightened_goblin(registry, cfg, goblin_zone="hall")
    engine.start_turn("goblin_1")
    t = turn(engine, "goblin_1")
    assert (t.action, t.bonus, t.move > 0) == (False, False, True)


def test_frightened_in_another_zone_has_only_the_action(registry, cfg):
    engine = frightened_goblin(registry, cfg, goblin_zone="balcony")
    engine.start_turn("goblin_1")
    t = turn(engine, "goblin_1")
    assert (t.action, t.bonus, t.move) == (True, False, 0)


def test_after_the_fear_is_gone_the_turn_is_ordinary(registry, cfg):
    engine = frightened_goblin(registry, cfg)
    creature(engine, "goblin_1").conditions.clear()
    engine.start_turn("goblin_1")
    t = turn(engine, "goblin_1")
    assert (t.action, t.bonus, t.move > 0) == (True, True, True)


def test_fear_from_another_source_does_not_limit_the_turn(registry, cfg):
    from ai_dm.state.creature import AppliedCondition

    engine = fight(registry, cfg, goblins("goblin_1"))
    creature(engine, "goblin_1").conditions.append(
        AppliedCondition(id="frightened", source="goblin_2")
    )
    engine.start_turn("goblin_1")
    t = turn(engine, "goblin_1")
    assert (t.action, t.bonus, t.move > 0) == (True, True, True)


def test_abjure_turn_is_called_directly_by_the_engine_start(registry, cfg):
    from ai_dm.combat.actions import paladin_channel

    engine = frightened_goblin(registry, cfg, goblin_zone="balcony")
    turn(engine, "goblin_1").bonus = True
    paladin_channel.abjure_turn(engine, "goblin_1")
    assert turn(engine, "goblin_1").bonus is False


# --- 6: иммунитет ---

def test_creature_immune_to_fright_is_not_frightened(registry, cfg):
    monsters = [mon("armor", "animated_armor", "hall")]
    engine = fight(registry, cfg, monsters, rng=ScriptedRng(d20=[1]))
    engine.perform("pal", ABJURE)
    assert conds(engine, "armor") == []


def test_enemy_paladin_ten_aura_of_courage_blocks_the_fear(registry, cfg):
    enemy = build_hero("paladin", 10, registry)
    enemy.id = "epal"
    engine = make_engine(
        registry, cfg, heroes=[paladin_at(registry), enemy], monsters=[],
        rng=ScriptedRng(d20=[1]),
    )
    part(engine, "epal").side = "enemies"
    part(engine, "epal").group_id = "foes"
    engine.perform("pal", ABJURE)
    assert conds(engine, "epal") == []


def test_enemy_paladin_nine_without_courage_aura_is_frightened(registry, cfg):
    enemy = build_hero("paladin", 9, registry)
    enemy.id = "epal"
    engine = make_engine(
        registry, cfg, heroes=[paladin_at(registry), enemy], monsters=[],
        rng=ScriptedRng(d20=[1]),
    )
    part(engine, "epal").side = "enemies"
    part(engine, "epal").group_id = "foes"
    engine.perform("pal", ABJURE)
    assert len(abjured(engine, "epal")) == 1
