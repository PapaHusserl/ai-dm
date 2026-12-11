# К-мульти, КМ4 (docs/plan-k-multi.md): выборы уровня -- по поднимаемому классу.
#   «класс» = класс последнего уровня (level_history[-1]); «уровень» для умений, подкласса, ПХ,
#   экспертизы, мастерства -- уровень этого класса; подкласс пишется в запись этого класса;
#   choices.class_id, если задан, обязан совпасть с поднимаемым (class_mismatch).
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    needed_choices,
    required_choices,
)
from ai_dm.state.hero import LevelChoices


def fighter(registry, level=1):
    hero = build_character(fighter_choices("hero"), registry)
    while hero.sheet.level < level:
        level_up(hero, registry)
    return hero


def fighter_rogue(registry, fighter_level, rogue_level):
    hero = fighter(registry, fighter_level)
    for _ in range(rogue_level):
        level_up(hero, registry, class_id="rogue")
    return hero


def test_leveled_is_last_level_class(registry):
    hero = fighter_rogue(registry, 4, 1)
    assert hero.sheet.leveled.class_id == "rogue"
    assert hero.sheet.leveled.level == 1
    assert fighter(registry, 2).sheet.leveled.class_id == "fighter"


def test_fighter4_rogue1_no_asi_but_rogue_expertise(registry):
    hero = fighter_rogue(registry, 4, 1)
    needed = required_choices(hero, registry, hero.sheet.leveled.level)
    assert "asi_or_feat" not in needed
    assert "expertise" in needed
    assert "fighting_style" not in needed


def test_fighter4_itself_still_asi(registry):
    hero = fighter(registry, 4)
    assert "asi_or_feat" in required_choices(hero, registry, hero.sheet.leveled.level)


def test_rogue3_under_fighter5_offers_rogue_subclass(registry):
    hero = fighter_rogue(registry, 5, 3)
    rogue_subs = [s.id for s in registry.subclasses_of("rogue")]
    assert rogue_subs
    assert "subclass" in needed_choices(hero, registry, LevelChoices(level=8))
    assert choice_options(hero, registry, "subclass") == rogue_subs


def test_rogue_subclass_goes_to_rogue_entry(registry):
    hero = fighter_rogue(registry, 3, 3)
    fighter_sub = hero.sheet.primary.subclass_id
    sub = registry.subclasses_of("rogue")[0].id
    choices = LevelChoices(level=6, subclass_id=sub)
    assert apply_level_choices(hero, registry, choices) is None
    rogue = next(c for c in hero.sheet.classes if c.class_id == "rogue")
    assert rogue.subclass_id == sub
    assert hero.sheet.primary.subclass_id == fighter_sub


def test_fighter_subclass_not_offered_on_rogue_level(registry):
    hero = fighter_rogue(registry, 2, 1)
    fighter_sub = registry.subclasses_of("fighter")[0].id
    choices = LevelChoices(level=3, subclass_id=fighter_sub)
    codes = [e[0] for e in choice_errors(hero, registry, choices)]
    assert "subclass_invalid" in codes


def test_class_mismatch(registry):
    hero = fighter_rogue(registry, 1, 1)
    codes = [e[0] for e in choice_errors(hero, registry, LevelChoices(level=2, class_id="fighter"))]
    assert codes == ["class_mismatch"]


def test_class_id_matching_is_fine(registry):
    hero = fighter_rogue(registry, 1, 1)
    codes = [e[0] for e in choice_errors(hero, registry, LevelChoices(level=2, class_id="rogue"))]
    assert "class_mismatch" not in codes


def test_expertise_options_on_rogue_level(registry):
    hero = fighter_rogue(registry, 4, 1)
    assert choice_options(hero, registry, "expertise")


def test_commit_fighter3_rogue1_needs_only_rogue_choices(registry):
    # находка КМ3: воин 3 -> плут 1 требовал ПХ и мастерство по уровню персонажа
    from ai_dm.rules.level_up import begin_level_up, commit_level_up

    hero = fighter(registry, 3)
    begin_level_up(hero, registry, class_id="rogue")
    hero.pending_level.draft.expertise = hero.sheet.skill_proficiencies[:2]
    # навык плута при входе в класс (КМ9)
    known = hero.sheet.skill_proficiencies
    skill = next(s for s in registry.get("class", "rogue").skill_choices.options if s not in known)
    hero.pending_level.draft.feature_choices["multiclass_skill"] = [skill]
    err = commit_level_up(hero, registry)
    assert err is None, (err.codes, err.messages)
    assert hero.sheet.class_level("rogue") == 1
    assert sorted(hero.sheet.skill_expertise) == sorted(hero.sheet.skill_proficiencies[:2])
