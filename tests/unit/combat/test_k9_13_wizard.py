# К9.13 (docs/plan-k9.md, «К9.13 — критерии и тестовые сценарии», решение 30): волшебник 6–10.
#   * Лепка заклинаний (Воплотитель 6, `sculpt_spells`): союзники в области заклинания воплощения
#     (до 1 + круг) не задеты -- спасбросок успешен сам, урона нет; только при сотворении;
#   * Усиленное воплощение (Воплотитель 10, `empowered_evocation`): + мод. Инт к одному броску
#     урона заклинания воплощения волшебника.
from combat_kit import ScriptedRng, creature, hp, make_engine, mon

from ai_dm.combat.actions.cast_support import evocation_parts, sculpted
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import ability_mod, hero_feature_ids

SCULPT = "Лепка заклинаний — не задет"


def wizard_at(registry, level, spells=("fireball",)):
    hero = build_hero("wizard", level, registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    for spell_id in spells:
        for book in (hero.sheet.known_of(), hero.sheet.prepared_of()):
            if spell_id not in book:
                book.append(spell_id)
    return hero


def fight(registry, cfg, hero, rng, allies=1, goblins=1, zone="door"):
    monsters = [mon(f"goblin_{n}", "goblin_warrior", zone) for n in range(1, goblins + 1)]
    monsters += [
        mon(f"ally_{n}", "goblin_warrior", zone, side="heroes", group="friends")
        for n in range(1, allies + 1)
    ]
    engine = make_engine(registry, cfg, heroes=[hero], rng=rng, monsters=monsters)
    for one in monsters:
        creature(engine, one["ref"]).hp_current = 100
    return engine


def dealt(engine, ref):
    return 100 - hp(engine, ref)


def log(engine):
    return "\n".join(engine.state.log)


def fireball(registry, cfg, level=6, allies=1, goblins=1, circle=3):
    hero = wizard_at(registry, level)
    count = allies + goblins
    engine = fight(registry, cfg, hero, ScriptedRng(d20=[1] * count, d6=[3] * 20), allies, goblins)
    engine.perform("hero", f"cast:fireball:{circle}:door")
    return engine


# --- данные ---

def test_evoker_gets_sculpt_at_six_and_empowered_at_ten(registry):
    six = hero_feature_ids(build_hero("wizard", 6, registry), registry)
    five = hero_feature_ids(build_hero("wizard", 5, registry), registry)
    ten = hero_feature_ids(build_hero("wizard", 10, registry), registry)
    assert "sculpt_spells" in six and "sculpt_spells" not in five
    assert "empowered_evocation" in ten and "empowered_evocation" not in six


# --- Лепка заклинаний ---

def test_sculpt_spares_an_ally_in_a_fireball(registry, cfg):
    engine = fireball(registry, cfg)
    assert dealt(engine, "ally_1") == 0
    assert dealt(engine, "goblin_1") == 24
    assert SCULPT in log(engine)


def test_wizard_five_burns_the_ally(registry, cfg):
    engine = fireball(registry, cfg, level=5)
    assert dealt(engine, "ally_1") == 24
    assert SCULPT not in log(engine)


def test_sculpt_limit_is_one_plus_circle(registry, cfg):
    # круг 3: защищены 4 союзника, пятый горит
    engine = fireball(registry, cfg, allies=5)
    spared = [n for n in range(1, 6) if dealt(engine, f"ally_{n}") == 0]
    assert spared == [1, 2, 3, 4]
    assert dealt(engine, "ally_5") == 24


def test_sculpt_limit_grows_with_the_slot(registry, cfg):
    engine = fireball(registry, cfg, allies=5, circle=4)
    assert all(dealt(engine, f"ally_{n}") == 0 for n in range(1, 6))


def test_sculpt_skips_enemies_and_not_evocation(registry, cfg):
    hero = wizard_at(registry, 6)
    engine = fight(registry, cfg, hero, ScriptedRng())
    fire = registry.get("spell", "fireball")
    cloud = registry.get("spell", "cloudkill")
    assert sculpted(engine, "hero", fire, 3, ["goblin_1", "ally_1"]) == ["ally_1"]
    assert sculpted(engine, "hero", cloud, 5, ["ally_1"]) == []
    assert sculpted(engine, "goblin_1", fire, 3, ["ally_1"]) == []


def test_cantrip_sculpts_one_creature(registry, cfg):
    hero = wizard_at(registry, 6)
    engine = fight(registry, cfg, hero, ScriptedRng(), allies=2)
    spell = registry.get("spell", "fireball").model_copy(update={"level": 0})
    assert sculpted(engine, "hero", spell, 0, ["ally_1", "ally_2"]) == ["ally_1"]


# --- Усиленное воплощение ---

def test_empowered_adds_intelligence_to_fireball(registry, cfg):
    engine = fireball(registry, cfg, level=10, allies=0)
    bonus = ability_mod(engine.heroes["hero"], "int")
    assert bonus > 0
    assert dealt(engine, "goblin_1") == 24 + bonus
    assert "Усиленное воплощение" in log(engine)


def test_wizard_nine_gets_no_empowered_bonus(registry, cfg):
    engine = fireball(registry, cfg, level=9, allies=0)
    assert dealt(engine, "goblin_1") == 24


def test_empowered_adds_to_a_cantrip_attack(registry, cfg):
    hero = wizard_at(registry, 10, spells=("fire_bolt",))
    engine = fight(registry, cfg, hero, ScriptedRng(d20=[18], d10=[5, 5]), allies=0)
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    bonus = ability_mod(hero, "int")
    # Огненный снаряд на 10 уровне -- 2d10
    assert dealt(engine, "goblin_1") == 10 + bonus


def test_empowered_only_for_wizard_evocation(registry, cfg):
    hero = wizard_at(registry, 10)
    engine = fight(registry, cfg, hero, ScriptedRng())
    fire = registry.get("spell", "fireball")
    assert evocation_parts(engine, "hero", fire) == [
        ("Усиленное воплощение", ability_mod(hero, "int"))
    ]
    assert evocation_parts(engine, "hero", registry.get("spell", "cloudkill")) == []
    not_wizard = fire.model_copy(update={"classes": ["sorcerer"]})
    assert evocation_parts(engine, "hero", not_wizard) == []
    assert evocation_parts(engine, "goblin_1", fire) == []


def test_empowered_skips_a_weak_intelligence(registry, cfg):
    hero = wizard_at(registry, 10)
    hero.sheet.abilities["int"] = 10
    engine = fight(registry, cfg, hero, ScriptedRng())
    assert evocation_parts(engine, "hero", registry.get("spell", "fireball")) == []


def test_empowered_adds_a_plus_one_intelligence(registry, cfg):
    hero = wizard_at(registry, 10)
    hero.sheet.abilities["int"] = 12
    engine = fight(registry, cfg, hero, ScriptedRng())
    assert evocation_parts(engine, "hero", registry.get("spell", "fireball")) == [
        ("Усиленное воплощение", 1)
    ]


def test_empowered_adds_to_a_single_target_save_spell(registry, cfg):
    from ai_dm.combat.actions import cast_effects

    hero = wizard_at(registry, 10)
    engine = fight(registry, cfg, hero, ScriptedRng(d20=[1], d6=[3, 3]), allies=0)
    acid = registry.get("spell", "acid_splash")
    single = acid.model_copy(update={"effects": [e for e in acid.effects if e.type != "area"]})
    cast_effects.cast_save(engine, "hero", single, "goblin_1", 0)
    assert dealt(engine, "goblin_1") == 6 + ability_mod(hero, "int")


def careful_area(registry, cfg, level, allies):
    # Осторожное заклинание уже применено к сотворяемому шару (очки Метамагии не тратим)
    from ai_dm.combat.actions import metamagic
    from ai_dm.combat.actions.cast import cast_area
    from ai_dm.state.creature import ActiveEffect

    hero = wizard_at(registry, level)
    engine = fight(registry, cfg, hero, ScriptedRng(d20=[1] * 4, d6=[3] * 20), allies=allies)
    engine.creature("hero").active_effects.append(
        ActiveEffect(id=metamagic.FLAG, source="hero", kind="flag",
                     params={"option": "careful_spell", "applied": True})
    )
    cast_area(engine, "hero", registry.get("spell", "fireball"), "door", 3)
    return engine


def test_careful_spell_is_logged_by_its_own_name(registry, cfg):
    engine = careful_area(registry, cfg, level=5, allies=1)
    assert dealt(engine, "ally_1") == 0
    assert "Осторожное заклинание — не задет" in log(engine)
    assert SCULPT not in log(engine)


def test_careful_and_sculpt_spare_different_allies(registry, cfg):
    # Осторожное берёт первого (Хар волшебника не выше 1), Лепка -- следующего из оставшихся
    engine = careful_area(registry, cfg, level=6, allies=2)
    assert dealt(engine, "ally_1") == 0 and dealt(engine, "ally_2") == 0
    assert log(engine).count("Осторожное заклинание — не задет") == 1
    assert log(engine).count(SCULPT) == 1


def test_empowered_goes_to_the_first_damage_type_only(registry, cfg):
    # Град: 2d10 дробящего + 4d6 холода; бонус один раз
    hero = wizard_at(registry, 10, spells=("ice_storm",))
    rng = ScriptedRng(d20=[1], d10=[5, 5], d6=[3] * 4)
    engine = fight(registry, cfg, hero, rng, allies=0)
    engine.perform("hero", "cast:ice_storm:4:door")
    assert dealt(engine, "goblin_1") == 10 + 12 + ability_mod(hero, "int")
