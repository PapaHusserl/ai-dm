# К-мульти, КМ3 (docs/plan-k-multi.md): уровень -- в выбранный класс.
#   level_up / apply_level / hp_gain / begin_level_up принимают class_id (по умолчанию стартовый);
#   новый класс -- запись ClassLevel в конец classes; кость хитов -- класса уровня;
#   level_history -- класс уровня; preview_hero и commit_level_up берут pending_level.class_id.
from protocol_kit import fighter_choices

from ai_dm.rules.builder import build_character
from ai_dm.rules.level_up import begin_level_up, commit_level_up, preview_hero
from ai_dm.rules.progression import apply_level, hp_gain, level_up, proficiency_bonus


def fighter(registry, level=1):
    hero = build_character(fighter_choices("hero"), registry)
    while hero.sheet.level < level:
        level_up(hero, registry)
    return hero


def con_mod(hero):
    return (hero.sheet.abilities["con"] - 10) // 2


def fighter3_rogue1(registry):
    hero = fighter(registry, 3)
    level_up(hero, registry, class_id="rogue")
    return hero


def test_new_class_appended_after_starting(registry):
    hero = fighter3_rogue1(registry)
    assert [(c.class_id, c.level) for c in hero.sheet.classes] == [("fighter", 3), ("rogue", 1)]
    assert hero.sheet.class_id == "fighter"


def test_character_level_is_sum_of_class_levels(registry):
    hero = fighter3_rogue1(registry)
    assert hero.sheet.level == 4
    assert hero.sheet.level_history == ["fighter", "fighter", "fighter", "rogue"]


def test_proficiency_bonus_by_character_level(registry):
    hero = fighter3_rogue1(registry)
    level_up(hero, registry, class_id="rogue")
    assert hero.sheet.level == 5
    assert proficiency_bonus(hero.sheet.level, registry) == 3


def test_hp_gain_uses_hit_die_of_level_class(registry):
    hero = fighter(registry, 3)
    assert hp_gain(hero, registry, "average", None, "rogue") == max(1, 5 + con_mod(hero))
    assert hp_gain(hero, registry, "average", None) == max(1, 6 + con_mod(hero))


def test_level_up_into_rogue_adds_d8_hp(registry):
    hero = fighter(registry, 3)
    before = hero.creature.hp_max
    level_up(hero, registry, class_id="rogue")
    assert hero.creature.hp_max - before == max(1, 5 + con_mod(hero))


def test_hit_dice_pools_per_class(registry):
    pools = fighter3_rogue1(registry).creature.resources
    assert (pools["hit_dice:d10"].max, pools["hit_dice:d8"].max) == (3, 1)


def test_second_level_in_same_new_class_grows_its_entry(registry):
    hero = fighter3_rogue1(registry)
    level_up(hero, registry, class_id="rogue")
    assert [(c.class_id, c.level) for c in hero.sheet.classes] == [("fighter", 3), ("rogue", 2)]
    assert hero.creature.resources["hit_dice:d8"].max == 2


def test_apply_level_default_is_starting_class(registry):
    hero = fighter3_rogue1(registry)
    apply_level(hero, registry, 1)
    assert hero.sheet.class_level("fighter") == 4
    assert hero.sheet.level_history[-1] == "fighter"


def test_begin_level_up_keeps_chosen_class_and_its_hp(registry):
    hero = fighter(registry, 3)
    pending = begin_level_up(hero, registry, class_id="rogue")
    assert pending.class_id == "rogue"
    assert pending.hp_gain == max(1, 5 + con_mod(hero))


def test_begin_level_up_default_class_is_starting(registry):
    hero = fighter3_rogue1(registry)
    assert begin_level_up(hero, registry).class_id == "fighter"


def test_preview_hero_levels_pending_class(registry):
    hero = fighter(registry, 3)
    begin_level_up(hero, registry, class_id="rogue")
    preview = preview_hero(hero, registry)
    assert preview.sheet.class_level("rogue") == 1
    assert hero.sheet.class_level("rogue") == 0


def test_commit_level_up_applies_pending_class(registry):
    # выборы уровня по поднимаемому классу (КМ4): плут 1 требует экспертизу
    hero = fighter(registry, 1)
    begin_level_up(hero, registry, class_id="rogue")
    hero.pending_level.draft.expertise = hero.sheet.skill_proficiencies[:2]
    # навык плута при входе в класс (КМ9)
    known = hero.sheet.skill_proficiencies
    skill = next(s for s in registry.get("class", "rogue").skill_choices.options if s not in known)
    hero.pending_level.draft.feature_choices["multiclass_skill"] = [skill]
    err = commit_level_up(hero, registry)
    assert err is None, (err.codes, err.messages)
    assert [(c.class_id, c.level) for c in hero.sheet.classes] == [("fighter", 1), ("rogue", 1)]
    assert hero.pending_level is None
