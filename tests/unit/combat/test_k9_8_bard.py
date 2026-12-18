# К9.8 (docs/plan-k9.md, критерий 3; решение 19): Контрочарование барда 7 в бою --
#   countercharm.combat_save с against «очарован»/«испуган»: провал -> переброс с преимуществом
#   за реакцию барда стороны цели в 30 фт. (своя или соседняя зона), новый итоговый; строка в логе.
from combat_kit import ScriptedRng, creature, make_engine, make_fighter, mon, part

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules import countercharm
from ai_dm.rules.derived import saving_throw_bonus
from ai_dm.state.creature import AppliedCondition

ABILITY = "wis"
DC = 15
FEAR = ("frightened",)


def bard_at(registry, level):
    hero = build_hero("bard", level, registry)
    hero.id = "bard"
    return hero


def fight(registry, cfg, d20, bard_level=7, bard_zone="hall", fighter_zone="hall"):
    fighter = make_fighter(registry)
    bard = bard_at(registry, bard_level)
    engine = make_engine(
        registry, cfg, heroes=[(fighter, fighter_zone), (bard, bard_zone)],
        rng=ScriptedRng(d20=list(d20)), monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    return engine, fighter


def face(registry, hero, total):
    return total - saving_throw_bonus(hero, registry, ABILITY)


def save(registry, cfg, totals, against=FEAR, **kw):
    # первая кость даёт итог totals[0], дальше -- сырые кости
    fighter = make_fighter(registry)
    first = face(registry, fighter, totals[0])
    engine, fighter = fight(registry, cfg, [first, *totals[1:]], **kw)
    return engine, countercharm.combat_save(engine, "hero", ABILITY, DC, against)


def log(engine):
    return "\n".join(engine.state.log)


def test_failed_save_against_fear_is_rerolled_with_advantage(registry, cfg):
    engine, result = save(registry, cfg, [5, 3, 19])
    assert result.outcome == "success"
    assert result.natural == 19


def test_reroll_spends_the_bard_reaction_and_is_logged(registry, cfg):
    engine, _ = save(registry, cfg, [5, 3, 19])
    assert part(engine, "bard").turn.reaction is False
    assert "Контрочарование" in log(engine)


def test_charm_also_counts(registry, cfg):
    _, result = save(registry, cfg, [5, 18, 2], against=("charmed",))
    assert (result.outcome, result.natural) == ("success", 18)


def test_new_roll_is_final_even_if_it_fails(registry, cfg):
    _, result = save(registry, cfg, [5, 2, 3])
    assert result.outcome == "fail"
    assert result.natural == 3


def test_other_conditions_are_not_helped(registry, cfg):
    engine, result = save(registry, cfg, [5], against=("poisoned",))
    assert result.outcome == "fail"
    assert part(engine, "bard").turn.reaction is True


def test_save_without_against_is_not_helped(registry, cfg):
    _, result = save(registry, cfg, [5], against=())
    assert result.outcome == "fail"


def test_success_does_not_spend_the_reaction(registry, cfg):
    engine, result = save(registry, cfg, [16])
    assert result.outcome == "success"
    assert part(engine, "bard").turn.reaction is True


def test_bard_six_has_no_countercharm(registry, cfg):
    _, result = save(registry, cfg, [5, 19, 19], bard_level=6)
    assert result.outcome == "fail"


def test_adjacent_zone_is_within_thirty_feet(registry, cfg):
    _, result = save(registry, cfg, [5, 19, 19], bard_zone="door")
    assert result.outcome == "success"


def test_two_zones_away_is_too_far(registry, cfg):
    _, result = save(registry, cfg, [5, 19, 19], bard_zone="door", fighter_zone="balcony")
    assert result.outcome == "fail"


def test_spent_reaction_means_no_reroll(registry, cfg):
    fighter = make_fighter(registry)
    engine, _ = fight(registry, cfg, [face(registry, fighter, 5), 19, 19])
    part(engine, "bard").turn.reaction = False
    assert countercharm.combat_save(engine, "hero", ABILITY, DC, FEAR).outcome == "fail"


def test_unconscious_bard_does_not_help(registry, cfg):
    fighter = make_fighter(registry)
    engine, _ = fight(registry, cfg, [face(registry, fighter, 5), 19, 19])
    creature(engine, "bard").hp_current = 0
    assert countercharm.combat_save(engine, "hero", ABILITY, DC, FEAR).outcome == "fail"


def test_incapacitated_bard_does_not_help(registry, cfg):
    fighter = make_fighter(registry)
    engine, _ = fight(registry, cfg, [face(registry, fighter, 5), 19, 19])
    creature(engine, "bard").conditions.append(AppliedCondition(id="stunned", source="x"))
    assert countercharm.combat_save(engine, "hero", ABILITY, DC, FEAR).outcome == "fail"


def test_skipped_participant_does_not_stop_the_search(registry, cfg):
    fighter = make_fighter(registry)
    spent = bard_at(registry, 7)
    spent.id = "spent_bard"
    helper = bard_at(registry, 7)
    helper.id = "helper_bard"
    engine = make_engine(
        registry, cfg, heroes=[(fighter, "hall"), (spent, "hall"), (helper, "hall")],
        rng=ScriptedRng(d20=[face(registry, fighter, 5), 2, 19]),
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    part(engine, "spent_bard").turn.reaction = False
    result = countercharm.combat_save(engine, "hero", ABILITY, DC, FEAR)
    assert result.outcome == "success"
    assert part(engine, "helper_bard").turn.reaction is False


def test_bard_helps_himself(registry, cfg):
    bard = bard_at(registry, 7)
    first = 5 - saving_throw_bonus(bard, registry, ABILITY)
    engine = make_engine(
        registry, cfg, heroes=[bard], rng=ScriptedRng(d20=[first, 2, 19]),
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    assert countercharm.combat_save(engine, "bard", ABILITY, DC, FEAR).outcome == "success"


def test_enemy_save_is_not_helped(registry, cfg):
    engine, _ = fight(registry, cfg, [1, 19, 19])
    assert countercharm.combat_save(engine, "goblin_1", ABILITY, 30, FEAR).outcome == "fail"
    assert part(engine, "bard").turn.reaction is True


def rider_engine(registry, cfg, condition):
    from ai_dm.content.models.monsters import HitRider

    fighter = make_fighter(registry)
    engine, _ = fight(registry, cfg, [face(registry, fighter, 5), 2, 19])
    return engine, HitRider(condition=condition, save=ABILITY, dc=DC)


def test_monster_fear_rider_is_countercharmed(registry, cfg):
    from ai_dm.combat import monster_traits

    engine, rider = rider_engine(registry, cfg, "frightened")
    assert monster_traits.rider_saved(engine, "hero", rider)
    assert part(engine, "bard").turn.reaction is False


def test_monster_poison_rider_is_not_countercharmed(registry, cfg):
    from ai_dm.combat import monster_traits

    engine, rider = rider_engine(registry, cfg, "poisoned")
    assert not monster_traits.rider_saved(engine, "hero", rider)
    assert part(engine, "bard").turn.reaction is True
