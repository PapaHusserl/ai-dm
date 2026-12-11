# К-мульти, КМ9 (docs/plan-k-multi.md): вход в класс не первым -- выбор навыка из списка класса
#   (multiclass_training.skills, ключ multiclass_skill) и музыкального инструмента барда
#   (instruments, ключ multiclass_instrument); инструменты класса (воровские плута) -- сразу во
#   владения; стартовому классу и следующим уровням нового класса шага нет.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.level_up import begin_level_up, commit_level_up, current_step, step_options
from ai_dm.rules.progression import (
    MC_INSTRUMENT,
    MC_SKILL,
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    required_choices,
)
from ai_dm.state.hero import ClassLevel, LevelChoices


def fighter(registry, level=1):
    hero = build_character(fighter_choices("hero"), registry)
    while hero.sheet.level < level:
        level_up(hero, registry)
    return hero


def entered(registry, class_id, fighter_level=3):
    hero = fighter(registry, fighter_level)
    level_up(hero, registry, class_id=class_id)
    return hero


def free_skills(hero, registry, class_id):
    known = hero.sheet.skill_proficiencies
    return [s for s in registry.get("class", class_id).skill_choices.options if s not in known]


def test_rogue_entry_gives_thieves_tools(registry):
    hero = fighter(registry, 3)
    assert "thieves_tools" not in hero.sheet.tool_proficiencies
    level_up(hero, registry, class_id="rogue")
    assert hero.sheet.tool_proficiencies.count("thieves_tools") == 1


def test_rogue_entry_requires_rogue_skill(registry):
    hero = entered(registry, "rogue")
    assert MC_SKILL in required_choices(hero, registry, 1)
    assert MC_INSTRUMENT not in required_choices(hero, registry, 1)
    assert choice_options(hero, registry, MC_SKILL) == free_skills(hero, registry, "rogue")
    missing = missing_choices(hero, registry, LevelChoices(level=4))
    assert "не выбран: навык нового класса" in missing


def test_skill_pick_applied(registry):
    hero = entered(registry, "rogue")
    skill = free_skills(hero, registry, "rogue")[0]
    choices = LevelChoices(level=4, feature_choices={MC_SKILL: [skill]})
    assert MC_SKILL not in " ".join(missing_choices(hero, registry, choices))
    assert apply_level_choices(hero, registry, choices) is None
    assert skill in hero.sheet.skill_proficiencies
    assert MC_SKILL not in hero.sheet.feature_choices


def test_skill_pick_errors(registry):
    hero = entered(registry, "rogue")
    known = hero.sheet.skill_proficiencies[0]
    free = free_skills(hero, registry, "rogue")
    bad = {
        "чужой": [known],
        "два": free[:2],
        "повтор": [free[0], free[0]],
    }
    for name, picks in bad.items():
        choices = LevelChoices(level=4, feature_choices={MC_SKILL: picks})
        assert [c for c, _ in choice_errors(hero, registry, choices)] == ["option_invalid"], name


def test_no_step_for_starting_class_or_second_level(registry):
    hero = fighter(registry, 2)
    assert MC_SKILL not in required_choices(hero, registry, 2)
    rogue2 = entered(registry, "rogue")
    level_up(rogue2, registry, class_id="rogue")
    assert MC_SKILL not in required_choices(rogue2, registry, 2)
    picks = free_skills(rogue2, registry, "rogue")[:1]
    choices = LevelChoices(level=5, feature_choices={MC_SKILL: picks})
    assert "не выбирается" in " ".join(t for _, t in choice_errors(rogue2, registry, choices))


def test_wizard_entry_no_skill_step(registry):
    hero = entered(registry, "wizard")
    assert not {MC_SKILL, MC_INSTRUMENT} & required_choices(hero, registry, 1)


def bard_entered(registry):
    # вход в барда без sync_resources: ресурсы заклинателя второго класса -- КМ11
    hero = fighter(registry, 3)
    hero.sheet.classes.append(ClassLevel(class_id="bard", level=1))
    hero.sheet.level_history.append("bard")
    return hero


def test_bard_entry_skill_and_instrument(registry):
    hero = bard_entered(registry)
    needed = required_choices(hero, registry, 1)
    assert {MC_SKILL, MC_INSTRUMENT} <= needed
    tools = choice_options(hero, registry, MC_INSTRUMENT)
    assert tools
    assert tools == [t for t in registry.get("class", "bard").tool_training
                     if t not in hero.sheet.tool_proficiencies]
    choices = LevelChoices(level=4, feature_choices={
        MC_SKILL: free_skills(hero, registry, "bard")[:1], MC_INSTRUMENT: tools[:1],
    })
    assert not [e for e in choice_errors(hero, registry, choices) if e[0] == "option_invalid"]
    assert MC_INSTRUMENT not in " ".join(missing_choices(hero, registry, choices))


def test_level_up_menu_offers_rogue_skill(registry):
    hero = fighter(registry, 3)
    begin_level_up(hero, registry, class_id="rogue")
    hero.pending_level.draft.expertise = hero.sheet.skill_proficiencies[:2]
    assert current_step(hero, registry) == MC_SKILL
    options = step_options(hero, registry)
    hero.pending_level.draft.feature_choices[MC_SKILL] = [options[0]]
    assert current_step(hero, registry) is None
    assert commit_level_up(hero, registry) is None
    assert options[0] in hero.sheet.skill_proficiencies
    assert "thieves_tools" in hero.sheet.tool_proficiencies
