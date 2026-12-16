# К5 П2 (docs/plan-k5.md, З1, З2, решение 4): заклинания барда, друида, чародея 0–3 кругов в бою.
#   Заклинатель -- волшебник 1 ур. из combat_kit (Инт +3, СЛ 13, атака заклинанием +5); гоблин
#   (КД 15, Лов +2, Мдр -1, Тел 0, HP 30 в engine_of).
#   Злая насмешка -- save + помеха следующей атаке цели (modifier consume); Огонь фей -- область,
#   спасбросок Лов, атаки по цели с преимуществом (side target); Дружба с животными -- только звери
#   (target_types); Дубинка -- utility, атака посохом Инт и кость d8; Воинственность друида --
#   боевой стиль следопыта, два заговора всегда подготовлены.
import pytest
from combat_kit import ScriptedRng, creature, hp, mon, option_ids
from test_cast_p3a import GOBLIN, cast_ids, conditions, effects, engine_of, mage
from test_cast_p3a_effects import AT_WIZ, shield_engine, slot
from test_ranger_combat import make_ranger, ranger_engine

from ai_dm.combat.actions import attack, cast, shield
from ai_dm.rules.builder import build_character
from ai_dm.rules.hero_options import fighting_styles
from ai_dm.rules.spellcasting import spell_kind

WOLF = mon("wolf_1", "wolf", "hall")


# виды и классы

@pytest.mark.parametrize("spell_id, kind", [
    ("druidcraft", "utility"), ("produce_flame", "attack"), ("shillelagh", "utility"),
    ("sorcerous_burst", "attack"), ("starry_wisp", "attack"), ("vicious_mockery", "save"),
    ("animal_friendship", "condition"), ("dissonant_whispers", "save"),
    ("faerie_fire", "condition"), ("heroism", "temp_hp"), ("animal_messenger", "utility"),
    ("enthrall", "utility"), ("flame_blade", "summon"), ("heat_metal", "summon"),
    ("locate_animals_or_plants", "utility"), ("moonbeam", "summon"),
    ("call_lightning", "summon"),
])
def test_new_spells_have_a_combat_kind(registry, spell_id, kind):
    assert spell_kind(registry.get("spell", spell_id)) == kind


@pytest.mark.parametrize("class_id, expected", [
    ("bard", {0: 10, 1: 23, 2: 23, 3: 17}),
    ("druid", {0: 11, 1: 18, 2: 21, 3: 13}),
    ("sorcerer", {0: 16, 1: 21, 2: 27, 3: 21}),
])
def test_class_lists_match_srd_by_circle(registry, class_id, expected):
    # open5e srd-2024, как в К3; круги 0–3 (4–5 — счётчики К9 в test_k3_spells.py)
    found = {}
    for spell in registry.all("spell"):
        if class_id in spell.classes and spell.level <= 3:
            found[spell.level] = found.get(spell.level, 0) + 1
    assert found == expected


@pytest.mark.parametrize("spell_id", [
    "blur", "burning_hands", "fire_bolt", "fireball", "fog_cloud", "hold_person", "ray_of_frost",
    "sleet_storm", "misty_step", "shocking_grasp", "sleep", "lightning_bolt", "acid_splash",
    "ray_of_sickness", "web", "stinking_cloud",
])
def test_circle_of_the_land_spells_exist(registry, spell_id):
    assert registry.has("spell", spell_id)


# заговоры с атакой

@pytest.mark.parametrize("spell_id, damage_type", [
    ("starry_wisp", "radiant"), ("produce_flame", "fire"),
])
def test_attack_cantrip_hits_for_1d8(registry, cfg, spell_id, damage_type):
    engine = engine_of(
        registry, cfg, mage(registry, cantrips=[spell_id]), ScriptedRng(d20=[15], d8=[6])
    )
    engine.perform("wiz", f"cast:{spell_id}:0:goblin_1")
    assert hp(engine, "goblin_1") == 24
    assert registry.get("spell", spell_id).effects[0].damage_type == damage_type


def test_sorcerous_burst_offers_damage_type_variants(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, cantrips=["sorcerous_burst"]))
    ids = cast_ids(engine, "sorcerous_burst")
    assert "cast:sorcerous_burst:0:goblin_1:v:psychic" in ids
    assert "cast:sorcerous_burst:0:goblin_1:v:thunder" in ids


def test_sorcerous_burst_hits_with_the_chosen_type(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, cantrips=["sorcerous_burst"]), ScriptedRng(d20=[15], d8=[5])
    )
    engine.perform("wiz", "cast:sorcerous_burst:0:goblin_1:v:cold")
    assert hp(engine, "goblin_1") == 25


# Злая насмешка

def test_vicious_mockery_failed_save_deals_psychic_and_disadvantage(registry, cfg):
    # Мдр гоблина -1: 5 - 1 = 4 < 13
    engine = engine_of(
        registry, cfg, mage(registry, cantrips=["vicious_mockery"]), ScriptedRng(d20=[5], d6=[4])
    )
    engine.perform("wiz", "cast:vicious_mockery:0:goblin_1")
    assert hp(engine, "goblin_1") == 26
    [rider] = effects(engine, "goblin_1", "vicious_mockery")
    assert rider.params == {"target": "attack_roll", "mode": "disadvantage", "consume": True}
    assert (rider.expires.kind, rider.expires.owner) == ("end_of_turn", "goblin_1")


def test_vicious_mockery_passed_save_deals_nothing_and_no_rider(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, cantrips=["vicious_mockery"]), ScriptedRng(d20=[18], d6=[4])
    )
    engine.perform("wiz", "cast:vicious_mockery:0:goblin_1")
    assert hp(engine, "goblin_1") == 30
    assert effects(engine, "goblin_1", "vicious_mockery") == []


# Диссонирующий шёпот

def test_dissonant_whispers_failed_save_deals_3d6(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, "dissonant_whispers"), ScriptedRng(d20=[5], d6=[3, 3, 3])
    )
    engine.perform("wiz", "cast:dissonant_whispers:1:goblin_1")
    assert hp(engine, "goblin_1") == 21


def test_dissonant_whispers_passed_save_deals_half(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, "dissonant_whispers"), ScriptedRng(d20=[18], d6=[3, 3, 3])
    )
    engine.perform("wiz", "cast:dissonant_whispers:1:goblin_1")
    assert hp(engine, "goblin_1") == 26


def test_dissonant_whispers_second_circle_adds_1d6(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, "dissonant_whispers"), ScriptedRng(d20=[5], d6=[1] * 4)
    )
    engine.perform("wiz", "cast:dissonant_whispers:2:goblin_1")
    assert hp(engine, "goblin_1") == 26


# Огонь фей

def test_faerie_fire_failed_save_gives_advantage_against_the_target(registry, cfg):
    # Лов гоблина +2: 5 + 2 = 7 < 13
    engine = engine_of(registry, cfg, mage(registry, "faerie_fire"), ScriptedRng(d20=[5]))
    engine.perform("wiz", "cast:faerie_fire:1:hall")
    [lit] = effects(engine, "goblin_1", "faerie_fire")
    assert lit.params == {"target": "attack_roll", "mode": "advantage", "side": "target"}
    assert lit.expires.kind == "concentration"
    assert creature(engine, "wiz").concentration.spell_id == "faerie_fire"


def test_faerie_fire_passed_save_leaves_no_mark(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "faerie_fire"), ScriptedRng(d20=[18]))
    engine.perform("wiz", "cast:faerie_fire:1:hall")
    assert effects(engine, "goblin_1", "faerie_fire") == []


# Дружба с животными (target_types)

def test_animal_friendship_targets_only_beasts(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "animal_friendship"), monsters=[*GOBLIN, WOLF])
    ids = cast_ids(engine, "animal_friendship")
    assert "cast:animal_friendship:1:wolf_1" in ids
    assert not [i for i in ids if "goblin_1" in i]


def test_animal_friendship_failed_save_charms_the_beast(registry, cfg):
    engine = engine_of(
        registry, cfg, mage(registry, "animal_friendship"), ScriptedRng(d20=[2]), monsters=[WOLF]
    )
    engine.perform("wiz", "cast:animal_friendship:1:wolf_1")
    assert "charmed" in conditions(engine, "wolf_1")


def test_monster_without_type_fits_any_target_types(registry, cfg):
    from ai_dm.combat.actions.cast_support import fits_type

    engine = engine_of(registry, cfg, mage(registry, "animal_friendship"))
    spell = registry.get("spell", "animal_friendship")
    assert fits_type(engine, "goblin_1", spell) is False
    assert fits_type(engine, "wiz", spell) is False
    assert fits_type(engine, "wiz", registry.get("spell", "hold_person")) is True


# Героизм

def test_heroism_gives_temp_hp_equal_to_the_casting_modifier(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, "heroism"))
    engine.perform("wiz", "cast:heroism:1:")
    assert creature(engine, "wiz").hp_temp == 3
    assert creature(engine, "wiz").concentration.spell_id == "heroism"


# призывы: Лунный луч, Призыв молнии, Огненный клинок, Раскалённый металл

@pytest.mark.parametrize("spell_id, circle, dice", [
    ("moonbeam", 2, "2d10"), ("moonbeam", 3, "3d10"), ("call_lightning", 3, "3d10"),
    ("heat_metal", 2, "2d8"),
])
def test_save_summons_take_a_zone_and_scale_with_the_circle(registry, cfg, spell_id, circle, dice):
    engine = engine_of(registry, cfg, mage(registry, spell_id))
    engine.perform("wiz", f"cast:{spell_id}:{circle}:hall")
    [summon] = effects(engine, "wiz", spell_id)
    assert (summon.kind, summon.params["dice"], summon.params["zone"]) == ("summon", dice, "hall")


def test_moonbeam_bonus_strike_con_save_half(registry, cfg):
    # 2d10 = 8; Тел гоблина 0: 18 >= 13 -- половина
    engine = engine_of(registry, cfg, mage(registry, "moonbeam"), ScriptedRng(d10=[4, 4], d20=[18]))
    engine.perform("wiz", "cast:moonbeam:2:hall")
    engine.perform("wiz", "summon_attack:moonbeam:goblin_1")
    assert hp(engine, "goblin_1") == 26


def test_flame_blade_strikes_at_once_with_the_casting_modifier(registry, cfg):
    # бросок атаки 15 + 5 = 20 >= КД 15; 3d6 = 6 + Инт 3
    engine = engine_of(
        registry, cfg, mage(registry, "flame_blade"), ScriptedRng(d20=[15], d6=[2, 2, 2])
    )
    engine.perform("wiz", "cast:flame_blade:2:goblin_1")
    assert hp(engine, "goblin_1") == 21


# Дубинка

def staff_info(engine):
    return [i for i in attack.attacks_of(engine, "wiz") if i.weapon_id == "quarterstaff"][0]


def test_shillelagh_turns_the_staff_to_the_casting_ability_and_d8(registry, cfg):
    engine = engine_of(registry, cfg, mage(registry, cantrips=["shillelagh"]))
    before = staff_info(engine)
    assert before.ability != "int"
    engine.perform("wiz", "cast:shillelagh:0:")
    info = staff_info(engine)
    assert (info.ability, info.dice, info.bonus_parts[0]) == ("int", "1d8", ("Инт", 3))
    assert info.damage_parts[0] == ("Инт", 3)


def test_shillelagh_die_grows_with_level():
    from ai_dm.combat.actions.shillelagh import shillelagh_die

    assert [shillelagh_die(n) for n in (1, 4, 5, 11, 17)] == ["1d8", "1d8", "1d10", "1d12", "2d6"]


def test_shillelagh_for_a_class_without_spellcasting_uses_strength(registry, cfg):
    from combat_kit import make_engine, make_fighter

    from ai_dm.combat.actions.shillelagh import apply
    from ai_dm.state.creature import ActiveEffect

    hero = make_fighter(registry)
    hero.creature.active_effects.append(ActiveEffect(id="shillelagh", source="hero", kind="spell"))
    engine = make_engine(registry, cfg, heroes=[hero], monsters=GOBLIN)
    info = attack.weapon_info(engine, hero, "quarterstaff")
    apply(engine, "hero", info)
    assert (info.ability, info.dice) == ("str", "1d8")


# Воинственность друида (BACKLOG 11)

def test_druidic_warrior_is_a_ranger_only_style(registry):
    assert "druidic_warrior" in [f.id for f in fighting_styles(registry, "ranger")]
    assert "druidic_warrior" not in [f.id for f in fighting_styles(registry, "fighter")]


def test_druidic_warrior_gives_two_druid_cantrips_in_combat(registry, cfg):
    hero = make_ranger(registry, feats=["druidic_warrior"])
    engine = ranger_engine(registry, cfg, ScriptedRng(d20=[15], d8=[6]), hero=hero)
    castable = {s.id for s in cast.castable_spells(engine, "hero")}
    assert {"guidance", "starry_wisp"} <= castable
    before = hp(engine, "goblin_1")
    engine.perform("hero", "cast:starry_wisp:0:goblin_1")
    assert hp(engine, "goblin_1") == max(0, before - 6)


def test_druidic_warrior_cantrip_passes_the_out_of_combat_cast_check(registry):
    from ai_dm.rules.spellcasting import cast_problem

    class NoChecks:
        def check(self, *args):
            return []

    spell = registry.get("spell", "guidance")
    plain = make_ranger(registry)
    warrior = make_ranger(registry, feats=["druidic_warrior"])
    assert cast_problem(plain, spell, 0, False, registry, NoChecks())[0] == "not_known"
    assert cast_problem(warrior, spell, 0, False, registry, NoChecks()) is None


def test_builder_rejects_druidic_warrior_for_a_fighter(registry):
    from combat_kit import fighter_choices

    choices = fighter_choices("hero").model_copy(update={"fighting_style": "druidic_warrior"})
    result = build_character(choices, registry)
    assert "fighting_style_invalid" in result.codes
    assert any("не для этого класса" in m for m in result.messages)


# хвосты: BACKLOG 304, 306

def test_new_concentration_logs_the_end_of_the_old_spell(registry, cfg):
    hero = mage(registry, "heroism", "faerie_fire")
    engine = engine_of(registry, cfg, hero, ScriptedRng(d20=[18]))
    engine.perform("wiz", "cast:heroism:1:")
    engine.state.log.clear()
    engine.part("wiz").turn.action = True
    engine.perform("wiz", "cast:faerie_fire:1:hall")
    assert "  Героизм кончается" in engine.state.log


def test_shield_is_not_read_in_silence(registry, cfg, monkeypatch):
    monkeypatch.setattr(shield, "silenced", lambda engine, ref: True)
    engine = shield_engine(registry, cfg, ScriptedRng(d20=[8], d6=[4]), "shield")
    engine.perform("goblin_1", AT_WIZ)
    assert slot(engine, 1) == 4
    assert "cast:" not in " ".join(option_ids(engine, "goblin_1"))
