# К9.9 (docs/plan-k9.md, «К9.9 — критерии и тестовые сценарии», решения 4, 23) вне боя:
#   * Благословенный целитель (Жизнь 6): cast_spell с ячейкой лечит другого -- жрец сам +2 + круг;
#   * Божественное вмешательство (10): cast_spell с divine_intervention=true -- любое заклинание
#     жреца 1-5 круга, даже не подготовленное, без ячейки, кругом заклинания; один раз;
#   * длинный отдых возвращает вмешательство, короткий -- нет.
import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)
from protocol_kit import ScriptedRng, make_ctx, req
from test_utility_spells import put_npc
from test_wizard_rest_cast import bundle_with, rest

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Invalid

POOL = "divine_intervention"


def cleric(registry, level=10):
    hero = build_hero("cleric", level, registry)
    hero.id = "hero"
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    bundle = bundle_with(registry, hero)
    put_npc(bundle, "orc", hp=40).creature.hp_current = 1
    return bundle


def go(registry, cfg, bundle, rng=None, **fields):
    ctx = make_ctx(registry, cfg, rng=rng, bundle=bundle)
    return ctx, apply(ctx, req("cast_spell", **fields))


def slots(bundle):
    pools = bundle.heroes[0].creature.resources
    return {k: v.current for k, v in pools.items() if k.startswith("spell_slot:")}


def orc_hp(bundle):
    return bundle.world.npcs["orc"].creature.hp_current


def wis_mod(bundle):
    return (bundle.heroes[0].sheet.abilities["wis"] - 10) // 2


def intervene(registry, cfg, bundle, spell_id="tongues", rng=None, **fields):
    # Языки: жреческое заклинание за действие, не подготовленное жрецом 10
    data = {"spell_id": spell_id, "circle": 3, "target": "", "free": False} | fields
    return go(registry, cfg, bundle, rng or ScriptedRng(), divine_intervention=True, **data)


# --- Благословенный целитель ---

def test_blessed_healer_heals_the_caster_outside_combat(registry, cfg):
    bundle = cleric(registry)
    bundle.heroes[0].creature.hp_current = 1
    go(registry, cfg, bundle, ScriptedRng(d8=[3, 4]),
       spell_id="cure_wounds", circle=1, target="orc", free=False)
    assert bundle.heroes[0].creature.hp_current == 1 + 2 + 1


def test_blessed_healer_uses_the_slot_circle_outside_combat(registry, cfg):
    bundle = cleric(registry)
    bundle.heroes[0].creature.hp_current = 1
    go(registry, cfg, bundle, ScriptedRng(d8=[1, 1, 1, 1]),
       spell_id="cure_wounds", circle=2, target="orc", free=False)
    assert bundle.heroes[0].creature.hp_current == 1 + 2 + 2


def test_blessed_healer_is_logged_outside_combat(registry, cfg):
    bundle = cleric(registry)
    bundle.heroes[0].creature.hp_current = 1
    _, decision = go(registry, cfg, bundle, ScriptedRng(d8=[3, 4]),
                     spell_id="cure_wounds", circle=1, target="orc", free=False)
    assert any("Благословенный целитель" in line for line in decision.log)


def test_healing_oneself_gives_no_blessed_healer_outside_combat(registry, cfg):
    bundle = cleric(registry)
    bundle.heroes[0].creature.hp_current = 1
    _, decision = go(registry, cfg, bundle, ScriptedRng(d8=[3, 4]),
                     spell_id="cure_wounds", circle=1, target="hero", free=False)
    # 2d8 (3 + 4) + мод. Мдр + Ученик жизни (2 + круг)
    assert bundle.heroes[0].creature.hp_current == 1 + 7 + wis_mod(bundle) + 3
    assert not any("Благословенный целитель" in line for line in decision.log)


def test_cleric_five_has_no_blessed_healer_outside_combat(registry, cfg):
    bundle = cleric(registry, level=5)
    bundle.heroes[0].creature.hp_current = 1
    go(registry, cfg, bundle, ScriptedRng(d8=[3, 4]),
       spell_id="cure_wounds", circle=1, target="orc", free=False)
    assert bundle.heroes[0].creature.hp_current == 1


# --- Божественное вмешательство вне боя ---

def test_unprepared_cleric_spell_is_cast_by_intervention(registry, cfg):
    bundle = cleric(registry)
    assert "tongues" not in bundle.heroes[0].sheet.prepared_of()
    _, decision = intervene(registry, cfg, bundle)
    assert not isinstance(decision, Invalid), decision


def test_intervention_heals_at_the_spell_circle(registry, cfg):
    bundle = cleric(registry)
    # 2d8 круга заклинания: лишний d8 (усиление) упал бы на ScriptedRng
    rng = ScriptedRng(d8=[3, 4])
    intervene(registry, cfg, bundle, "cure_wounds", rng, circle=1, target="orc")
    assert orc_hp(bundle) >= 1 + 7 + wis_mod(bundle)
    assert rng.left("d8") == 0


def test_intervention_costs_no_slot(registry, cfg):
    bundle = cleric(registry)
    before = slots(bundle)
    intervene(registry, cfg, bundle)
    assert slots(bundle) == before


def test_intervention_spends_the_charge(registry, cfg):
    bundle = cleric(registry)
    intervene(registry, cfg, bundle)
    assert bundle.heroes[0].creature.resources[POOL].current == 0


def test_second_intervention_is_refused(registry, cfg):
    bundle = cleric(registry)
    intervene(registry, cfg, bundle)
    _, decision = intervene(registry, cfg, bundle, spell_id="cure_wounds", circle=1, target="orc")
    assert isinstance(decision, Invalid)
    assert orc_hp(bundle) == 1


def test_intervention_is_cast_on_the_spell_circle_only(registry, cfg):
    bundle = cleric(registry)
    _, decision = intervene(registry, cfg, bundle, circle=4)
    assert isinstance(decision, Invalid)
    assert bundle.heroes[0].creature.resources[POOL].current == 1


def test_intervention_refuses_a_spell_of_another_class(registry, cfg):
    bundle = cleric(registry)
    _, decision = intervene(registry, cfg, bundle, spell_id="magic_missile", rng=ScriptedRng())
    assert isinstance(decision, Invalid)
    assert bundle.heroes[0].creature.resources[POOL].current == 1


def test_cleric_nine_has_no_intervention(registry, cfg):
    bundle = cleric(registry, level=9)
    _, decision = intervene(registry, cfg, bundle)
    assert isinstance(decision, Invalid)


def test_intervention_flag_defaults_to_false(registry, cfg):
    request = req("cast_spell", spell_id="cure_wounds", circle=1, target="hero", free=False)
    assert request.divine_intervention is False


def test_ordinary_cast_does_not_spend_the_intervention(registry, cfg):
    bundle = cleric(registry)
    go(registry, cfg, bundle, ScriptedRng(d8=[3, 4]),
       spell_id="cure_wounds", circle=1, target="orc", free=False)
    assert bundle.heroes[0].creature.resources[POOL].current == 1


# --- Отдых ---

def test_short_rest_does_not_return_the_intervention(registry, cfg):
    bundle = cleric(registry)
    intervene(registry, cfg, bundle)
    rest(registry, cfg, bundle, kind="short")
    assert bundle.heroes[0].creature.resources[POOL].current == 0


def test_long_rest_returns_the_intervention(registry, cfg):
    bundle = cleric(registry)
    intervene(registry, cfg, bundle)
    rest(registry, cfg, bundle, kind="long")
    assert bundle.heroes[0].creature.resources[POOL].current == 1


# --- Правила вмешательства напрямую (выжившие мутанты) ---

def test_fifth_circle_cleric_spell_fits_the_intervention(registry):
    from ai_dm.rules import intervention

    assert intervention.fits(registry.get("spell", "mass_cure_wounds"))


def test_prepared_lists_the_prepared_cleric_spells(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 10, registry)
    hero.sheet.prepared_of().append("guiding_bolt")
    assert "guiding_bolt" in intervention.prepared(hero, registry)


def test_prepared_without_a_cleric_list_gives_only_the_always_prepared(registry):
    from ai_dm.rules import intervention
    from ai_dm.rules.derived import always_prepared

    hero = build_hero("cleric", 10, registry)
    hero.sheet.spells_prepared = {}
    assert intervention.prepared(hero, registry) == list(
        dict.fromkeys(always_prepared(hero, registry))
    )


def test_problem_names_a_hero_without_the_feature(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 9, registry)
    spell = registry.get("spell", "cure_wounds")
    assert intervention.problem(hero, spell, 1, registry) == (
        "no_feature", f"у {hero.name} нет Божественного вмешательства",
    )


def test_problem_names_a_spent_intervention(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 10, registry)
    hero.creature.resources[POOL].current = 0
    spell = registry.get("spell", "cure_wounds")
    assert intervention.problem(hero, spell, 1, registry) == (
        "no_intervention", "Божественное вмешательство уже было — до длинного отдыха",
    )


def test_problem_names_a_spell_that_does_not_fit(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 10, registry)
    spell = registry.get("spell", "magic_missile")
    assert intervention.problem(hero, spell, 1, registry) == (
        "bad_spell", f"{spell.name}: вмешательство — заклинание жреца 1–5 круга за действие",
    )


def test_problem_names_a_wrong_circle(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 10, registry)
    spell = registry.get("spell", "cure_wounds")
    assert intervention.problem(hero, spell, 3, registry) == (
        "bad_circle", f"{spell.name}: вмешательство — только кругом 1",
    )


def test_problem_is_none_for_a_fitting_cast(registry):
    from ai_dm.rules import intervention

    hero = build_hero("cleric", 10, registry)
    spell = registry.get("spell", "cure_wounds")
    assert intervention.problem(hero, spell, 1, registry) is None


def test_dead_cleric_gets_no_blessed_healer(registry):
    from ai_dm.rules.spellcasting import blessed_healer

    hero = build_hero("cleric", 10, registry)
    hero.status = "dead"
    assert blessed_healer(hero, registry, registry.get("spell", "cure_wounds"), 1, True) is None
