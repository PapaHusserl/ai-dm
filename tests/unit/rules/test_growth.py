# Ожидаемый API: ai_dm.rules.growth (шаг 150.2, docs/plan-150.md)
#   note_roll(hero, request) -> None
#       прибавляет 1 в hero.growth.rolls по ключу: kind="check" с навыком -> "check:<хар>:<навык>",
#       без навыка -> "check:<хар>"; kind="save" -> "save:<хар>";
#       kind="attack" с ability (шаг 150.3) -> "attack:<хар>", без ability не считается;
#       damage не считается; actor не HeroState (монстр) -- не считается.
#   roll_pipeline.roll вызывает note_roll для героя-актора; от настроек мира счёт не зависит.
from ai_dm.core.rng import Rng
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.state.creature import CreatureState
from ai_dm.state.hero import BackgroundSpec, CharacterSheet, ClassLevel, HeroState


def make_hero():
    sheet = CharacterSheet(
        species_id="human",
        classes=[ClassLevel(class_id="fighter")], level_history=["fighter"] * 1,
        background=BackgroundSpec(
            name="Солдат",
            abilities=["str", "dex", "con"],
            skills=["athletics", "intimidation"],
            tool="dice_set",
            feat="savage_attacker",
        ),
        abilities={"str": 17, "dex": 13, "con": 15, "int": 8, "wis": 10, "cha": 12},
        skill_proficiencies=["athletics", "intimidation", "perception", "survival"],
    )
    return HeroState(
        id="h1", ordinal=1, name="Арн", sheet=sheet,
        creature=CreatureState(hp_current=12, hp_max=12),
    )


def request(actor, kind, ability=None, skill=None):
    return RollRequest(
        kind=kind, actor=actor, actor_id=getattr(actor, "id", "m1"),
        ability=ability, skill=skill, dc=12,
    )


def test_check_with_skill_counts_by_ability_and_skill():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "cha", "persuasion"))
    assert hero.growth.rolls == {"check:cha:persuasion": 1}


def test_check_with_skill_accumulates():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    for _ in range(3):
        note_roll(hero, request(hero, "check", "cha", "persuasion"))
    assert hero.growth.rolls["check:cha:persuasion"] == 3


def test_check_without_skill_counts_by_ability_only():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "str"))
    assert hero.growth.rolls == {"check:str": 1}


def test_check_skills_of_same_ability_counted_separately():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "check", "cha", "persuasion"))
    note_roll(hero, request(hero, "check", "cha", "deception"))
    assert hero.growth.rolls == {"check:cha:persuasion": 1, "check:cha:deception": 1}


def test_save_counts_by_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "save", "con"))
    assert hero.growth.rolls == {"save:con": 1}


def test_attack_with_ability_counts_by_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "str"))
    assert hero.growth.rolls == {"attack:str": 1}


def test_attack_accumulates_per_ability():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "str"))
    note_roll(hero, request(hero, "attack", "str"))
    note_roll(hero, request(hero, "attack", "dex"))
    assert hero.growth.rolls == {"attack:str": 2, "attack:dex": 1}


def test_attack_ignores_skill_in_key():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack", "int", "arcana"))
    assert hero.growth.rolls == {"attack:int": 1}


def test_attack_without_ability_is_not_counted():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "attack"))
    assert hero.growth.rolls == {}


def test_monster_attack_is_ignored_without_error():
    from ai_dm.rules.growth import note_roll

    monster = CreatureState(hp_current=5, hp_max=5)
    note_roll(monster, request(monster, "attack", "str"))
    assert not hasattr(monster, "growth")


def test_damage_is_not_counted():
    from ai_dm.rules.growth import note_roll

    hero = make_hero()
    note_roll(hero, request(hero, "damage", "str"))
    assert hero.growth.rolls == {}


def test_non_hero_actor_is_ignored_without_error():
    from ai_dm.rules.growth import note_roll

    monster = CreatureState(hp_current=5, hp_max=5)
    note_roll(monster, request(monster, "save", "dex"))
    assert not hasattr(monster, "growth")


# стык с конвейером

def test_pipeline_roll_counts_hero_check(registry):
    hero = make_hero()
    roll(request(hero, "check", "str", "athletics"), Rng(1), registry)
    assert hero.growth.rolls == {"check:str:athletics": 1}


def test_pipeline_roll_counts_hero_save(registry):
    hero = make_hero()
    roll(request(hero, "save", "con"), Rng(1), registry)
    assert hero.growth.rolls == {"save:con": 1}


def test_pipeline_roll_counts_each_roll(registry):
    hero = make_hero()
    for _ in range(3):
        roll(request(hero, "check", "str", "athletics"), Rng(1), registry)
    assert hero.growth.rolls == {"check:str:athletics": 3}


def test_pipeline_roll_for_monster_works_and_counts_nothing(registry):
    monster = CreatureState(hp_current=5, hp_max=5)
    result = roll(request(monster, "check", "str", "athletics"), Rng(1), registry)
    assert result.kind == "check"
    assert not hasattr(monster, "growth")


def test_pipeline_roll_counts_hero_attack_with_ability(registry):
    hero = make_hero()
    roll(request(hero, "attack", "str"), Rng(1), registry)
    assert hero.growth.rolls == {"attack:str": 1}


def test_pipeline_roll_does_not_count_hero_attack_without_ability(registry):
    hero = make_hero()
    roll(request(hero, "attack"), Rng(1), registry)
    assert hero.growth.rolls == {}


# пометки и порядок вариантов окна повышения (шаг 150.7)

def mark(hero, kind, ident, reason="спас караван"):
    from ai_dm.state.hero import GrowthMark

    hero.growth.marks.append(GrowthMark(kind=kind, id=ident, reason=reason))


def learn(hero, spell_id, source):
    from ai_dm.state.hero import LearnedSpell

    hero.growth.learned.append(LearnedSpell(spell_id=spell_id, source=source))


def test_note_ability_counts_rolls_of_that_ability(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:cha:persuasion": 2, "save:cha": 1, "check:str": 5}
    assert note_for(hero, registry, "asi_or_feat", "cha+2") == "отыграно: 3 бросков Харизма"


def test_note_ability_counts_attack_rolls(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"attack:str": 4}
    assert note_for(hero, registry, "asi_or_feat", "str+2") == "отыграно: 4 бросков Сила"


def test_note_ability_without_rolls_needs_master_justification(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str": 5}
    assert note_for(hero, registry, "asi_or_feat", "cha+2") == "нужно обоснование мастера"


def test_note_ability_mark_gives_master_reason(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "ability", "cha", "убедил совет")
    assert note_for(hero, registry, "asi_or_feat", "cha+2") == "отмечено мастером: убедил совет"


def test_note_ability_rolls_win_over_mark(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"save:cha": 2}
    mark(hero, "ability", "cha", "убедил совет")
    assert note_for(hero, registry, "asi_or_feat", "cha+2") == "отыграно: 2 бросков Харизма"


def test_note_ability_mark_of_other_ability_does_not_count(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "ability", "str")
    assert note_for(hero, registry, "asi_or_feat", "cha+2") == "нужно обоснование мастера"


def test_note_pair_sums_rolls_of_both_abilities(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str": 2, "save:con": 3}
    note = note_for(hero, registry, "asi_or_feat", "str+con")
    assert note.startswith("отыграно: 5 бросков")
    assert "Сила" in note
    assert "Телосложение" in note


def test_note_pair_with_one_ability_played_counts_that_one(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str": 2}
    assert note_for(hero, registry, "asi_or_feat", "str+con").startswith("отыграно: 2 бросков")


def test_note_pair_with_mark_on_one_ability_gives_reason(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "ability", "con", "выжил в пустыне")
    note = note_for(hero, registry, "asi_or_feat", "str+con")
    assert note == "отмечено мастером: выжил в пустыне"


def test_note_pair_without_play_needs_master_justification(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    assert note_for(hero, registry, "asi_or_feat", "str+con") == "нужно обоснование мастера"


def test_note_feat_without_mark_needs_master_justification(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str": 9}
    assert note_for(hero, registry, "asi_or_feat", "tough") == "нужно обоснование мастера"


def test_note_feat_mark_gives_master_reason(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "feat", "tough", "прошёл проверку Сл 20")
    note = note_for(hero, registry, "asi_or_feat", "tough")
    assert note == "отмечено мастером: прошёл проверку Сл 20"


def test_note_expertise_counts_skill_check_rolls(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str:athletics": 3}
    assert note_for(hero, registry, "expertise", "athletics") == "отыграно: 3 бросков Атлетика"


def test_note_expertise_ignores_other_skill_and_plain_check(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:str": 4, "check:cha:persuasion": 2}
    assert note_for(hero, registry, "expertise", "athletics") == "нужно обоснование мастера"


def test_note_expertise_mark_gives_master_reason(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "skill", "athletics", "тренировался с гладиаторами")
    assert note_for(hero, registry, "expertise", "athletics") == (
        "отмечено мастером: тренировался с гладиаторами"
    )


def test_note_skill_pick_steps_use_skill_rolls(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:wis:survival": 1}
    expected = "отыграно: 1 бросков Выживание"
    assert note_for(hero, registry, "primal_skill", "survival") == expected
    assert note_for(hero, registry, "multiclass_skill", "survival") == expected


def test_note_spell_learned_shows_source(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    learn(hero, "fireball", "scroll")
    assert note_for(hero, registry, "spells", "fireball") == "узнано: свиток"


def test_note_spell_sources_in_russian(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    for spell_id, source in (("a", "teacher"), ("b", "book"), ("c", "seen")):
        learn(hero, spell_id, source)
    assert note_for(hero, registry, "spells", "a") == "узнано: учитель"
    assert note_for(hero, registry, "spells", "b") == "узнано: книга"
    assert note_for(hero, registry, "spells", "c") == "узнано: увидено"


def test_note_spell_mark_gives_master_reason(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    mark(hero, "spell", "fireball", "прошёл проверку Сл 20")
    note = note_for(hero, registry, "spells", "fireball")
    assert note == "отмечено мастером: прошёл проверку Сл 20"


def test_note_spell_unknown_needs_master_justification(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    learn(hero, "shield", "book")
    assert note_for(hero, registry, "spells", "fireball") == "нужно обоснование мастера"


def test_note_for_other_steps_is_none(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    assert note_for(hero, registry, "subclass", "champion") is None
    assert note_for(hero, registry, "fighting_style", "archery") is None


def test_ordered_puts_played_abilities_first_by_descending_count(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:cha:persuasion": 3, "save:cha": 1, "attack:str": 2}
    options = ["str+2", "dex+2", "cha+2", "con+wis"]
    assert ordered(hero, registry, "asi_or_feat", options) == ["cha+2", "str+2", "dex+2", "con+wis"]


def test_ordered_keeps_original_order_of_unplayed(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"save:con": 1}
    options = ["str+2", "dex+2", "con+2", "tough", "alert"]
    assert ordered(hero, registry, "asi_or_feat", options) == [
        "con+2", "str+2", "dex+2", "tough", "alert",
    ]


def test_ordered_asi_weighs_rolls_by_increase(registry):
    # вес = броски × прибавка: dex+2 = 4×2 = 8, str+con = 2+3 = 5
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:str": 2, "save:con": 3, "check:dex": 4}
    options = ["wis+2", "str+con", "dex+2"]
    assert ordered(hero, registry, "asi_or_feat", options) == ["dex+2", "str+con", "wis+2"]


def test_ordered_pair_of_played_abilities_beats_plus_two_of_less_played(registry):
    # str+con = 1+5 = 6, str+2 = 1×2 = 2: пара выше
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:str": 1, "save:con": 5}
    options = ["str+2", "str+con"]
    assert ordered(hero, registry, "asi_or_feat", options) == ["str+con", "str+2"]


def test_ordered_mark_without_rolls_goes_after_played_by_rolls(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:cha": 1}
    mark(hero, "ability", "str")
    options = ["dex+2", "str+2", "cha+2", "wis+2"]
    assert ordered(hero, registry, "asi_or_feat", options) == ["cha+2", "str+2", "dex+2", "wis+2"]


def test_ordered_feat_with_mark_goes_before_unplayed(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    mark(hero, "feat", "tough")
    options = ["str+2", "alert", "tough"]
    assert ordered(hero, registry, "asi_or_feat", options) == ["tough", "str+2", "alert"]


def test_ordered_skills_by_skill_rolls(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:str:athletics": 1, "check:wis:survival": 4}
    options = ["perception", "athletics", "survival"]
    assert ordered(hero, registry, "expertise", options) == ["survival", "athletics", "perception"]


def test_ordered_learned_spell_goes_first(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    learn(hero, "shield", "book")
    options = ["fireball", "shield", "magic_missile"]
    assert ordered(hero, registry, "spells", options) == ["shield", "fireball", "magic_missile"]


def test_ordered_does_not_add_learned_spell_outside_options(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    learn(hero, "shield", "book")
    options = ["fireball", "magic_missile"]
    assert ordered(hero, registry, "spells", options) == options


def test_ordered_keeps_option_set_and_does_not_mutate_input(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:cha": 2}
    options = ["str+2", "cha+2", "tough"]
    result = ordered(hero, registry, "asi_or_feat", options)
    assert sorted(result) == sorted(options)
    assert options == ["str+2", "cha+2", "tough"]


def test_ordered_other_step_keeps_order(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:cha": 2}
    options = ["champion", "battle_master"]
    assert ordered(hero, registry, "subclass", options) == options


# owed_of / scene_of (шаг 150.9)
#   owed_of(hero, registry) -> list[str]: по черновику hero.pending_level.draft,
#       строки «<шаг>: <название>» для выборов с пометкой «нужно обоснование мастера»:
#       asi_or_feat (Мудрость +2 / «Сила +1, Мудрость +1» / название черты),
#       expertise (название навыка), spells (название заклинания); порядок -- как в черновике;
#       отыгранные и отмеченные мастером выборы не входят; чужие шаги не входят.
#   scene_of(hero, registry) -> str: «<Класс>, уровень <N>. Выбрано: <названия через «; »>.
#       Отыграно: <хар. и навыки с числом бросков, по убыванию>. Отметки мастера: <причины>.»
#       Блок «Отыграно:» -- только при бросках, «Отметки мастера:» -- только при отметках.

def pending_hero(registry, **draft):
    from ranger_kit import ranger_at

    from ai_dm.rules.level_up import begin_level_up

    hero = ranger_at(registry, 3)
    begin_level_up(hero, registry)
    for name, value in draft.items():
        setattr(hero.pending_level.draft, name, value)
    return hero


def test_owed_unplayed_asi_is_listed_with_step_and_label(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, asi={"wis": 2})
    assert owed_of(hero, registry) == ["asi_or_feat: Мудрость +2"]


def test_owed_unplayed_pair_asi_names_both_abilities(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, asi={"str": 1, "wis": 1})
    assert owed_of(hero, registry) == ["asi_or_feat: Сила +1, Мудрость +1"]


def test_owed_played_asi_is_not_listed(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, asi={"wis": 2})
    hero.growth.rolls = {"save:wis": 1}
    assert owed_of(hero, registry) == []


def test_owed_master_marked_asi_is_not_listed(registry):
    from ai_dm.rules.growth import owed_of
    from ai_dm.state.hero import GrowthMark

    hero = pending_hero(registry, asi={"wis": 2})
    hero.growth.marks.append(GrowthMark(kind="ability", id="wis", reason="убедил"))
    assert owed_of(hero, registry) == []


def test_owed_unplayed_feat_is_listed_by_registry_name(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, feat="alert")
    assert owed_of(hero, registry) == [f"asi_or_feat: {registry.get('feat', 'alert').name}"]


def test_owed_expertise_lists_only_unplayed_skills(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, expertise=["survival", "stealth"])
    hero.growth.rolls = {"check:wis:survival": 2}
    assert owed_of(hero, registry) == ["expertise: Скрытность"]


def test_owed_spells_list_unplayed_by_name_and_skip_learned(registry):
    from ai_dm.rules.growth import owed_of
    from ai_dm.state.hero import LearnedSpell

    hero = pending_hero(registry, spells_add=["cure_wounds", "alarm"])
    hero.growth.learned.append(LearnedSpell(spell_id="alarm", source="book"))
    assert owed_of(hero, registry) == [f"spells: {registry.get('spell', 'cure_wounds').name}"]


def test_owed_ignores_foreign_steps(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, fighting_style="archery", subclass_id="beast_master")
    assert owed_of(hero, registry) == []


def test_owed_empty_draft_is_empty(registry):
    from ai_dm.rules.growth import owed_of

    assert owed_of(pending_hero(registry), registry) == []


def test_owed_does_not_change_the_hero(registry):
    from ai_dm.rules.growth import owed_of

    hero = pending_hero(registry, asi={"wis": 2})
    before = hero.model_dump_json()
    owed_of(hero, registry)
    assert hero.model_dump_json() == before


def test_scene_names_class_and_new_level(registry):
    from ai_dm.rules.growth import scene_of

    scene = scene_of(pending_hero(registry, asi={"wis": 2}), registry)
    assert registry.get("class", "ranger").name in scene
    assert "уровень 4" in scene


def test_scene_lists_the_chosen(registry):
    from ai_dm.rules.growth import scene_of

    scene = scene_of(pending_hero(registry, asi={"wis": 2}), registry)
    assert "Выбрано:" in scene
    assert "Мудрость +2" in scene


def test_scene_shows_played_abilities_by_descending_rolls(registry):
    from ai_dm.rules.growth import scene_of

    hero = pending_hero(registry, asi={"wis": 2})
    hero.growth.rolls = {"save:str": 1, "save:wis": 4}
    played = scene_of(hero, registry).split("Отыграно:")[1]
    assert played.index("Мудрость") < played.index("Сила")


def test_scene_shows_played_skill(registry):
    from ai_dm.rules.growth import scene_of

    hero = pending_hero(registry, asi={"wis": 2})
    hero.growth.rolls = {"check:wis:survival": 3}
    assert "Выживание" in scene_of(hero, registry).split("Отыграно:")[1]


def test_scene_shows_master_marks_with_reason(registry):
    from ai_dm.rules.growth import scene_of
    from ai_dm.state.hero import GrowthMark

    hero = pending_hero(registry, asi={"cha": 2})
    hero.growth.marks.append(GrowthMark(kind="ability", id="cha", reason="уговорил стражу"))
    scene = scene_of(hero, registry)
    assert "Отметки мастера:" in scene
    assert "уговорил стражу" in scene


def test_scene_without_play_has_no_played_or_marks_blocks(registry):
    from ai_dm.rules.growth import scene_of

    scene = scene_of(pending_hero(registry, asi={"wis": 2}), registry)
    assert "Отыграно:" not in scene
    assert "Отметки мастера:" not in scene


def test_scene_does_not_change_the_hero(registry):
    from ai_dm.rules.growth import scene_of

    hero = pending_hero(registry, asi={"wis": 2})
    hero.growth.rolls = {"save:wis": 2}
    before = hero.model_dump_json()
    scene_of(hero, registry)
    assert hero.model_dump_json() == before


# разбор выживших мутантов (шаг 150.11)

def test_ordered_equal_weight_keeps_original_order(registry):
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:wis": 1, "check:str": 1}
    assert ordered(hero, registry, "asi_or_feat", ["wis+2", "str+2"]) == ["wis+2", "str+2"]


def test_ordered_plus_two_weighs_exactly_double(registry):
    # str+2 = 2×2 = 4 меньше пары str+con = 2+3 = 5
    from ai_dm.rules.growth import ordered

    hero = make_hero()
    hero.growth.rolls = {"check:str": 2, "save:con": 3}
    assert ordered(hero, registry, "asi_or_feat", ["str+2", "str+con"]) == ["str+con", "str+2"]


def test_draft_picks_takes_asi_skill_and_spell_steps_only(registry):
    from ai_dm.rules.growth import draft_picks

    hero = pending_hero(
        registry, asi={"wis": 2},
        feature_choices={"primal_skill": ["survival"], "cantrip": ["light"],
                         "fighting_style": ["archery"]},
    )
    assert draft_picks(hero.pending_level.draft) == [
        ("asi_or_feat", "wis+2"), ("primal_skill", "survival"), ("cantrip", "light"),
    ]


def test_pick_label_unknown_skill_falls_back_to_key(registry):
    from ai_dm.rules.growth import pick_label

    assert pick_label(registry, "expertise", "juggling") == "juggling"


def test_pick_label_unknown_spell_falls_back_to_key(registry):
    from ai_dm.rules.growth import pick_label

    assert pick_label(registry, "spells", "no_such_spell") == "no_such_spell"


def test_pick_label_unknown_feat_falls_back_to_key(registry):
    from ai_dm.rules.growth import pick_label

    assert pick_label(registry, "asi_or_feat", "no_such_feat") == "no_such_feat"


def test_note_unknown_skill_shows_key_as_name(registry):
    from ai_dm.rules.growth import note_for

    hero = make_hero()
    hero.growth.rolls = {"check:wis:juggling": 1}
    assert note_for(hero, registry, "expertise", "juggling") == "отыграно: 1 бросков juggling"


def test_played_summary_sums_keys_of_one_ability():
    from ai_dm.rules.growth import played_summary

    hero = make_hero()
    hero.growth.rolls = {"save:wis": 1, "check:wis": 2}
    assert played_summary(hero) == ["Мудрость 3"]


def test_played_summary_sums_keys_of_one_skill():
    from ai_dm.rules.growth import played_summary

    hero = make_hero()
    hero.growth.rolls = {"check:wis:survival": 2, "check:str:survival": 1}
    assert played_summary(hero) == ["Выживание 3", "Мудрость 2", "Сила 1"]


def test_played_summary_orders_by_count_not_by_name():
    from ai_dm.rules.growth import played_summary

    hero = make_hero()
    hero.growth.rolls = {"attack:str": 4, "save:wis": 1}
    assert played_summary(hero) == ["Сила 4", "Мудрость 1"]


def test_played_summary_unknown_skill_shows_key():
    from ai_dm.rules.growth import played_summary

    hero = make_hero()
    hero.growth.rolls = {"check:wis:juggling": 2}
    assert played_summary(hero) == ["Мудрость 2", "juggling 2"]


def test_scene_exact_text(registry):
    from ai_dm.rules.growth import scene_of

    hero = pending_hero(registry, asi={"wis": 2}, expertise=["survival", "stealth"])
    hero.growth.rolls = {"save:str": 1, "save:wis": 3, "check:wis:survival": 1}
    mark(hero, "ability", "cha", "уговорил стражу")
    mark(hero, "ability", "str", "спас караван")
    cls = registry.get("class", "ranger").name
    assert scene_of(hero, registry) == (
        f"{cls}, уровень 4. Выбрано: Мудрость +2; Выживание; Скрытность. "
        "Отыграно: Мудрость 4, Сила 1, Выживание 1. "
        "Отметки мастера: уговорил стражу; спас караван."
    )


def test_prompt_block_keys_and_rule(registry):
    from ai_dm.rules.growth import PROMPT_RULE, prompt_block

    block = prompt_block(make_hero(), registry)
    assert block == {"rule": PROMPT_RULE, "learned": []}


def test_prompt_block_learned_names_known_spell(registry):
    from ai_dm.rules.growth import prompt_block

    hero = make_hero()
    learn(hero, "magic_missile", "book")
    assert prompt_block(hero, registry)["learned"] == [registry.get("spell", "magic_missile").name]


def test_prompt_block_learned_unknown_spell_shows_id(registry):
    from ai_dm.rules.growth import prompt_block

    hero = make_hero()
    learn(hero, "no_such_spell", "book")
    assert prompt_block(hero, registry)["learned"] == ["no_such_spell"]
