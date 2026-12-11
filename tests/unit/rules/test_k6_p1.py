# К6 П1: паладин и колдун 1-5 -- данные классов и подклассов (П1, К1), заклинательство и ячейки
# договора (П3, К2), воззвания с предусловиями (К3, К4), пулы наложения рук, канала, бесплатных
# кары и скакуна, хитрости (П2, П5, П6, П9, К5), Клятва преданности и Исчадие (П7, К6),
# покровитель-NPC (К7), ASI (П8, К8), лист (О1), повышение (О3), сейв (О4).
import pytest

from ai_dm.config.settings import load_rules_config
from ai_dm.core.clock import GameClock
from ai_dm.core.rng import Rng
from ai_dm.devtools.grid_heroes import build_hero, paladin_choices, warlock_choices
from ai_dm.game.sheet_text import (
    class_choice_texts,
    class_pool_texts,
    pact_slot_text,
    patron_line,
)
from ai_dm.rules.builder import ValidationErrors, build_character
from ai_dm.rules.derived import (
    always_prepared,
    prepared_limit,
    resource_maxes,
    spell_slots,
    spell_slots_for,
)
from ai_dm.rules.hero_options import (
    fighting_styles,
    level1_option_feature,
    level1_option_ids,
    order_choices,
)
from ai_dm.rules.patron import ensure_patron, patron_data, patron_of
from ai_dm.rules.picks import (
    damage_cantrips,
    has_prerequisite,
    level1_allowed,
    level1_list_features,
    list_count,
    list_errors,
    list_options,
    prerequisites_met,
)
from ai_dm.rules.progression import (
    apply_level_choices,
    level_up,
    next_choice,
    required_choices,
    sync_resources,
)
from ai_dm.rules.rests import long_rest, short_rest
from ai_dm.state.hero import LevelChoices
from ai_dm.state.world import WorldState

CFG = load_rules_config()
MAKERS = {"paladin": paladin_choices, "warlock": warlock_choices}
HALF_PREPARED = [2, 3, 4, 5, 6, 6, 7, 7, 9, 9, 10, 10, 11, 11, 12, 12, 14, 14, 15, 15]
WARLOCK_PREPARED = [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15]
NO_PREREQ = ["armor_of_shadows", "eldritch_mind", "pact_of_the_blade", "pact_of_the_chain",
             "pact_of_the_tome"]


def build(registry, class_id, **changes):
    return build_character(MAKERS[class_id]().model_copy(update=changes), registry)


def up(hero, registry, **choices):
    level_up(hero, registry, hp_method="average")
    result = apply_level_choices(hero, registry, LevelChoices(level=hero.sheet.level, **choices))
    assert result is None, result.messages
    return hero


def warlock_at(registry, level):
    # колдун до level без заговоров (их список -- К6 П2): выборы уровня вручную
    hero = build(registry, "warlock")
    picks = {2: ["devils_sight", "pact_of_the_blade"], 5: ["thirsting_blade", "eldritch_smite"]}
    while hero.sheet.level < level:
        target = hero.sheet.level + 1
        choices = {}
        if target in picks:
            choices["feature_choices"] = {"eldritch_invocations": picks[target]}
        if target == 3:
            choices["subclass_id"] = "fiend_patron"
        if target == 4:
            choices["asi"] = {"cha": 2}
        up(hero, registry, **choices)
    return hero


def world():
    return WorldState(world_id="w", rng=Rng(7).state)


def rest_short(hero, registry):
    short_rest(hero, registry, Rng(seed=1), GameClock(), CFG)


def rest_long(hero, registry):
    long_rest(hero, registry, GameClock(), CFG)


# П1, К1: данные классов


@pytest.mark.parametrize("class_id, die, armor, weapons, mastery", [
    ("paladin", 10, ["light", "medium", "heavy", "shield"], ["simple", "martial"], 2),
    ("warlock", 8, ["light"], ["simple"], 0),
])
def test_class_data_matches_srd(registry, class_id, die, armor, weapons, mastery):
    c = registry.get("class", class_id)
    assert (c.hit_die, c.saving_throws, c.skill_choices.count) == (die, ["wis", "cha"], 2)
    assert (c.armor_training, c.weapon_training, c.weapon_mastery_count) == (
        armor, weapons, mastery
    )


def test_skill_lists_are_srd(registry):
    assert registry.get("class", "paladin").skill_choices.options == [
        "athletics", "insight", "intimidation", "medicine", "persuasion", "religion",
    ]
    assert registry.get("class", "warlock").skill_choices.options == [
        "arcana", "deception", "history", "intimidation", "investigation", "nature", "religion",
    ]


@pytest.mark.parametrize("class_id, items, equip, gold_a, gold_b", [
    ("paladin", ["chain_mail", "shield", "longsword", *["javelin"] * 6, "holy_symbol",
                 "priests_pack"], ["chain_mail", "shield", "longsword"], 900, 15000),
    ("warlock", ["leather_armor", "sickle", "dagger", "dagger", "arcane_focus", "occult_book",
                 "scholars_pack"], ["leather_armor", "sickle"], 1500, 10000),
])
def test_starting_kits_are_srd(registry, class_id, items, equip, gold_a, gold_b):
    a, b = registry.get("class", class_id).starting_kits
    assert (sorted(a.items), a.equip, a.gold_cp) == (sorted(items), equip, gold_a)
    assert (b.id, b.items, b.gold_cp) == ("b", [], gold_b)


@pytest.mark.parametrize("class_id, hp", [("paladin", 10 + 2), ("warlock", 8 + 2)])
def test_class_builds_level_1(registry, class_id, hp):
    hero = build(registry, class_id)
    assert hero.sheet.class_id == class_id and hero.creature.hp_max == hp


def test_paladin_kit_wears_chain_mail_and_shield(registry):
    hero = build(registry, "paladin")
    assert (hero.equipped.armor, hero.equipped.shield) == ("chain_mail", "shield")


def test_paladin_needs_two_masteries(registry):
    result = build(registry, "paladin", weapon_masteries=["longsword"])
    assert isinstance(result, ValidationErrors) and "mastery_count_invalid" in result.codes


# П3, К2: заклинательство


def test_paladin_is_half_caster_on_charisma(registry):
    sc = registry.get("class", "paladin").spellcasting
    assert (sc.ability, sc.progression, sc.cantrips, sc.prepared_swap) == ("cha", "half", 0, 1)
    assert [sc.prepared_by_level[n] for n in range(1, 21)] == HALF_PREPARED


def test_paladin_slots_on_1_and_5(registry):
    assert spell_slots(build(registry, "paladin"), registry) == {1: 2}
    assert spell_slots(build_hero("paladin", 5, registry), registry) == {1: 4, 2: 2}
    assert prepared_limit(build_hero("paladin", 5, registry), registry) == 6


def test_warlock_pact_magic_table(registry):
    sc = registry.get("class", "warlock").spellcasting
    assert (sc.ability, sc.progression, sc.prepared_swap) == ("cha", "pact", None)
    assert sc.cantrips_by_level == {1: 2, 4: 3, 10: 4}
    assert [sc.prepared_by_level[n] for n in range(1, 21)] == WARLOCK_PREPARED


@pytest.mark.parametrize("level, slots", [
    (1, {1: 1}), (2, {1: 2}), (3, {2: 2}), (4, {2: 2}), (5, {3: 2}), (11, {5: 3}), (20, {5: 4}),
])
def test_pact_slots_are_one_circle(registry, level, slots):
    assert spell_slots_for(registry, "pact", level) == slots


def test_pact_slots_outside_table_are_empty(registry):
    assert spell_slots_for(registry, "pact", 21) == {}


def test_warlock_pools_follow_pact_circle(registry):
    hero = warlock_at(registry, 2)
    assert hero.creature.resources["spell_slot:1"].max == 2
    hero = warlock_at(registry, 5)
    slots = {k: v.max for k, v in hero.creature.resources.items() if k.startswith("spell_slot:")}
    assert slots == {"spell_slot:3": 2}


def test_sync_keeps_created_slot_without_max(registry):
    # ячейка, созданная сверх таблицы (Источник магии: max 0), не удаляется
    from ai_dm.state.creature import ResourcePool

    hero = build_hero("sorcerer", 2, registry)
    hero.creature.resources["spell_slot:4"] = ResourcePool(current=1, max=0)
    sync_resources(hero, registry)
    assert "spell_slot:4" in hero.creature.resources


def test_warlock_level_3_can_prepare_level_2_spells_circle(registry):
    hero = warlock_at(registry, 3)
    assert max(spell_slots(hero, registry)) == 2
    assert prepared_limit(hero, registry) == 4


# П2, П5, П6, П9, К5: пулы


def test_lay_on_hands_is_five_per_level(registry):
    for level in range(1, 6):
        hero = build_hero("paladin", level, registry)
        assert resource_maxes(hero, registry)["lay_on_hands"] == 5 * level


def test_lay_on_hands_back_on_long_rest_only(registry):
    hero = build_hero("paladin", 2, registry)
    hero.creature.resources["lay_on_hands"].current = 0
    rest_short(hero, registry)
    assert hero.creature.resources["lay_on_hands"].current == 0
    rest_long(hero, registry)
    assert hero.creature.resources["lay_on_hands"].current == 10


def test_paladin_free_smite_from_2_and_steed_from_5(registry):
    assert "paladins_smite" not in resource_maxes(build(registry, "paladin"), registry)
    maxes = resource_maxes(build_hero("paladin", 4, registry), registry)
    assert maxes["paladins_smite"] == 1 and "faithful_steed" not in maxes
    assert resource_maxes(build_hero("paladin", 5, registry), registry)["faithful_steed"] == 1


def test_paladin_channel_two_uses_one_back_on_short_rest(registry):
    hero = build_hero("paladin", 3, registry)
    pool = hero.creature.resources["channel_divinity"]
    assert pool.max == 2
    pool.current = 0
    rest_short(hero, registry)
    assert pool.current == 1
    rest_long(hero, registry)
    assert pool.current == 2


def test_paladin_channel_three_uses_on_11(registry):
    effect = registry.get("feature", "paladin_channel_divinity").effects[0]
    assert effect.max_by_level == {3: 2, 11: 3}


def test_magical_cunning_once_per_long_rest(registry):
    hero = warlock_at(registry, 2)
    pool = hero.creature.resources["magical_cunning"]
    pool.current = 0
    rest_short(hero, registry)
    assert pool.current == 0
    rest_long(hero, registry)
    assert pool.current == 1


# П4: боевой стиль на 2 уровне, Благословенный воин


def test_paladin_style_on_level_2(registry):
    hero = build(registry, "paladin")
    level_up(hero, registry, hp_method="average")
    assert "fighting_style" in required_choices(hero, registry, 2)


def test_blessed_warrior_only_for_paladin(registry):
    assert "blessed_warrior" in [f.id for f in fighting_styles(registry, "paladin")]
    assert "blessed_warrior" not in [f.id for f in fighting_styles(registry, "fighter")]
    assert "druidic_warrior" not in [f.id for f in fighting_styles(registry, "paladin")]


def test_level_up_style_menu_filters_by_class(registry):
    from ai_dm.rules.progression import choice_errors, choice_options

    hero = build(registry, "paladin")
    level_up(hero, registry, hp_method="average")
    options = choice_options(hero, registry, "fighting_style")
    assert "blessed_warrior" in options and "druidic_warrior" not in options
    errors = choice_errors(hero, registry, LevelChoices(level=2, fighting_style="druidic_warrior"))
    assert any("не для этого класса" in text for _, text in errors)


def test_blessed_warrior_gives_guidance_and_sacred_flame(registry):
    hero = up(build(registry, "paladin"), registry, fighting_style="blessed_warrior")
    assert {"guidance", "sacred_flame"} <= set(always_prepared(hero, registry))


# П7, К6: подклассы


def test_devotion_spells_on_3_and_5(registry):
    hero = build_hero("paladin", 3, registry)
    assert hero.sheet.subclass_id == "oath_of_devotion"
    prepared = always_prepared(hero, registry)
    assert {"protection_from_evil_and_good", "shield_of_faith"} <= set(prepared)
    assert "aid" not in prepared
    assert {"aid", "zone_of_truth"} <= set(always_prepared(build_hero("paladin", 5, registry),
                                                           registry))


def test_devotion_has_sacred_weapon_and_tenets(registry):
    refs = registry.get("subclass", "oath_of_devotion").features
    assert {(r.level, r.feature) for r in refs} >= {(3, "sacred_weapon"), (3, "tenets_of_devotion")}


def test_fiend_spells_on_3_and_5(registry):
    hero = warlock_at(registry, 3)
    assert {"burning_hands", "command", "scorching_ray", "suggestion"} <= set(
        always_prepared(hero, registry)
    )
    assert {"fireball", "stinking_cloud"} <= set(always_prepared(warlock_at(registry, 5),
                                                                registry))


def test_fiend_has_dark_ones_blessing(registry):
    refs = registry.get("subclass", "fiend_patron").features
    assert (3, "dark_ones_blessing") in {(r.level, r.feature) for r in refs}


# П8, К8: ASI на 4, Дополнительная атака на 5


@pytest.mark.parametrize("class_id", ["paladin", "warlock"])
def test_asi_on_4(registry, class_id):
    features = registry.get("class", class_id).features
    asi = [r.level for r in features if r.feature == "ability_score_improvement"]
    assert asi == [4, 8, 12, 16, 19]


def test_paladin_extra_attack_on_5(registry):
    refs = registry.get("class", "paladin").features
    assert (5, "extra_attack") in {(r.level, r.feature) for r in refs}


# К3, К4: воззвания


def test_invocations_by_level_are_srd(registry):
    feature = registry.get("feature", "eldritch_invocations")
    assert feature.picks_by_level == {1: 1, 2: 3, 5: 5, 7: 6, 9: 7, 12: 8, 15: 9, 18: 10}


def test_level_1_invocations_are_without_prerequisite(registry):
    feature = registry.get("feature", "eldritch_invocations")
    assert sorted(level1_allowed(registry, feature)) == NO_PREREQ
    warlock = registry.get("class", "warlock")
    assert level1_list_features(registry, warlock) == {"eldritch_invocations"}
    assert level1_option_feature(registry, warlock).id == "eldritch_invocations"
    assert sorted(level1_option_ids(registry, warlock)) == NO_PREREQ


def test_order_choices_for_warlock(registry):
    assert order_choices(registry, "warlock", "pact_of_the_tome") == {
        "eldritch_invocations": ["pact_of_the_tome"]
    }


def test_level1_allowed_of_plain_options_is_all(registry):
    feature = registry.get("feature", "divine_order")
    assert level1_allowed(registry, feature) == feature.options


def test_warlock_needs_one_invocation(registry):
    result = build(registry, "warlock", feature_choices={})
    assert isinstance(result, ValidationErrors) and "feature_choice_invalid" in result.codes


def test_warlock_cannot_start_with_prerequisite_invocation(registry):
    result = build(registry, "warlock", feature_choices={"eldritch_invocations": ["devils_sight"]})
    assert isinstance(result, ValidationErrors) and "feature_choice_invalid" in result.codes


def test_warlock_invocation_is_a_hero_feature(registry):
    hero = build(registry, "warlock")
    assert hero.sheet.feature_choices == {"eldritch_invocations": ["armor_of_shadows"]}
    assert "mage_armor" in always_prepared(hero, registry)


def test_level_2_gives_two_more_invocations(registry):
    hero = build(registry, "warlock")
    level_up(hero, registry, hp_method="average")
    assert list_count(hero, registry, "eldritch_invocations") == 2
    assert next_choice(hero, registry, LevelChoices(level=2)) == "eldritch_invocations"


def test_level_3_and_4_give_no_invocation(registry):
    hero = warlock_at(registry, 2)
    level_up(hero, registry, hp_method="average")
    assert list_count(hero, registry, "eldritch_invocations") == 0


def test_level_2_options_respect_prerequisites(registry):
    hero = build(registry, "warlock")
    level_up(hero, registry, hp_method="average")
    options = list_options(hero, registry, "eldritch_invocations")
    assert "armor_of_shadows" not in options
    assert {"devils_sight", "fiendish_vigor", "mask_of_many_faces"} <= set(options)
    # уровень 5 и Договор клинка -- ещё нет; Мистический заряд сетки (П4) открывает Мучит. взрыв
    assert not {"thirsting_blade", "gift_of_the_depths"} & set(options)
    assert "agonizing_blast" in options


def test_level_5_blade_options(registry):
    hero = warlock_at(registry, 4)
    level_up(hero, registry, hp_method="average")
    options = list_options(hero, registry, "eldritch_invocations")
    assert {"thirsting_blade", "eldritch_smite", "gift_of_the_depths"} <= set(options)
    assert "investment_of_the_chain_master" not in options


def test_requires_met_by_pick_in_same_choices(registry):
    hero = build(registry, "warlock")
    level_up(hero, registry, hp_method="average")
    hero.sheet.primary.level = 5
    choices = LevelChoices(level=5, feature_choices={
        "eldritch_invocations": ["pact_of_the_chain", "investment_of_the_chain_master"],
    })
    assert not [e for e in list_errors(hero, registry, choices) if "недоступен" in e[1]]


def test_unmet_requirement_is_error(registry):
    hero = warlock_at(registry, 4)
    level_up(hero, registry, hp_method="average")
    choices = LevelChoices(level=5, feature_choices={
        "eldritch_invocations": ["investment_of_the_chain_master", "gift_of_the_depths"],
    })
    errors = list_errors(hero, registry, choices)
    assert any("недоступен" in text for _, text in errors)


def test_known_invocation_cannot_repeat(registry):
    hero = warlock_at(registry, 4)
    level_up(hero, registry, hp_method="average")
    choices = LevelChoices(level=5, feature_choices={
        "eldritch_invocations": ["devils_sight", "gift_of_the_depths"],
    })
    assert list_errors(hero, registry, choices)


def test_prerequisite_flags(registry):
    get = lambda f: registry.get("feature", f)  # noqa: E731
    assert not has_prerequisite(get("pact_of_the_blade"))
    assert has_prerequisite(get("devils_sight"))
    assert has_prerequisite(get("agonizing_blast"))
    assert get("thirsting_blade").requires == ["pact_of_the_blade"]


def test_damage_cantrip_prerequisite(registry):
    hero = warlock_at(registry, 2)
    hero.sheet.spells_known["warlock"] = ["light"]
    assert damage_cantrips(hero, registry) == []
    assert not prerequisites_met(hero, registry, "agonizing_blast", set())
    # заговор колдуна с уроном (подменяем классы Леденящего прикосновения)
    spell = registry.get("spell", "chill_touch")
    original = list(spell.classes)
    spell.classes.append("warlock")
    try:
        hero.sheet.spells_known["warlock"] = ["chill_touch", "light"]
        assert damage_cantrips(hero, registry) == ["chill_touch"]
        assert prerequisites_met(hero, registry, "agonizing_blast", set())
    finally:
        spell.classes[:] = original


def test_invocations_accumulate(registry):
    hero = warlock_at(registry, 5)
    assert hero.sheet.feature_choices["eldritch_invocations"] == [
        "armor_of_shadows", "devils_sight", "pact_of_the_blade", "thirsting_blade",
        "eldritch_smite",
    ]


def test_gift_of_the_depths_free_water_breathing(registry):
    hero = warlock_at(registry, 4)
    up(hero, registry, feature_choices={
        "eldritch_invocations": ["gift_of_the_depths", "pact_of_the_chain"],
    })
    assert resource_maxes(hero, registry)["gift_of_the_depths"] == 1
    assert {"water_breathing", "find_familiar"} <= set(always_prepared(hero, registry))


def test_lessons_of_the_first_ones_offered(registry):
    # решение 8 (П4): Уроки Первых -- с вложенным выбором черты
    assert "lessons_of_the_first_ones" in registry.get(
        "feature", "eldritch_invocations"
    ).options


def test_unknown_requires_is_content_error():
    from ai_dm.content.loader import check_refs
    from ai_dm.content.models.features import Feature

    feature = Feature(id="x", name="x", description="", source="s", license="l",
                      requires=["nope"])
    items = {kind: {} for kind in (
        "weapon", "class", "subclass", "feature", "species", "background", "spell", "trap",
        "monster",
    )}
    items["feature"]["x"] = feature
    errors = check_refs(items, {("feature", "x"): "x.yaml"})
    assert any("requires" in e for e in errors)


# К7: покровитель -- NPC мира


def test_patron_created_for_warlock(registry):
    w = world()
    hero = build(registry, "warlock")
    npc = ensure_patron(w, hero)
    assert npc is not None and w.npcs[npc.id] is npc
    assert patron_of(w, hero) is npc and npc.attitude == 25 and not npc.named
    assert npc.known_name == npc.name and npc.location_id is None
    assert "неведомый" in npc.notes


def test_patron_is_created_once_and_follows_subclass(registry):
    w = world()
    hero = build(registry, "warlock")
    first = ensure_patron(w, hero)
    rng_after = w.rng
    hero = warlock_at(registry, 3)
    hero.id = "hero"
    again = ensure_patron(w, hero)
    assert again is first and len(w.npcs) == 1 and w.rng == rng_after
    assert "исчадие" in again.notes
    assert patron_data(w, hero)["kind"] == "исчадие"


def test_no_patron_for_paladin(registry):
    w = world()
    assert ensure_patron(w, build(registry, "paladin")) is None
    assert w.npcs == {} and patron_data(w, build(registry, "paladin")) is None


def test_patron_name_depends_on_world_rng(registry):
    hero = build(registry, "warlock")
    names = {ensure_patron(WorldState(world_id="w", rng=Rng(s).state), hero).name
             for s in range(30)}
    assert len(names) > 1


def test_patron_line_in_sheet(registry):
    w = world()
    hero = build(registry, "warlock")
    npc = ensure_patron(w, hero)
    assert patron_line(w, hero) == f"Покровитель: {npc.name} (неведомый покровитель), отношение 25"
    assert patron_line(world(), hero) is None


def test_patron_survives_save_roundtrip(registry):
    w = world()
    ensure_patron(w, build(registry, "warlock"))
    again = WorldState.model_validate(w.model_dump(mode="json"))
    assert again.npcs == w.npcs


# О1: лист


def test_paladin_sheet_pools(registry):
    texts = class_pool_texts(build_hero("paladin", 5, registry), registry)
    for text in ("Наложение рук 25/25", "Божественный канал 2/2", "Кара без ячейки 1/1",
                 "Скакун без ячейки 1/1"):
        assert text in texts


def test_warlock_sheet_pact_slots_and_invocations(registry):
    hero = warlock_at(registry, 3)
    hero.creature.resources["spell_slot:2"].current = 1
    assert pact_slot_text(hero, registry) == "Ячейки договора (2 круг) 1/2"
    assert "Магическая хитрость 1/1" in class_pool_texts(hero, registry)
    assert ("Воззвания", ["Доспех теней", "Дьявольское зрение", "Договор клинка"]) in (
        class_choice_texts(hero, registry)
    )


def test_no_pact_text_for_paladin_or_fighter(registry):
    assert pact_slot_text(build_hero("paladin", 1, registry), registry) is None
    assert pact_slot_text(build_hero("fighter", 1, registry), registry) is None


# О3: повышение 1->5 через авто-выборы


def test_paladin_auto_level_to_5(registry):
    hero = build_hero("paladin", 5, registry)
    assert (hero.sheet.level, hero.sheet.subclass_id) == (5, "oath_of_devotion")
    assert hero.creature.hp_max == 12 + 4 * 8


def test_paladin_level_3_requires_subclass(registry):
    hero = build_hero("paladin", 2, registry)
    level_up(hero, registry, hp_method="average")
    assert "subclass" in required_choices(hero, registry, 3)


# О4: сейв без смены схемы


def test_hero_roundtrip_keeps_pools_and_invocations(registry):
    from ai_dm.state.hero import HeroState

    hero = warlock_at(registry, 5)
    again = HeroState.model_validate(hero.model_dump(mode="json"))
    assert again.sheet.feature_choices == hero.sheet.feature_choices
    assert again.creature.resources == hero.creature.resources


# бесплатное применение: по желанию (Доспехи теней) и из пула (кара паладина)

def test_free_cast_left_at_will_spell_of_armor_of_shadows(registry):
    from ai_dm.rules.spellcasting import free_cast_left

    hero = warlock_at(registry, 2)
    assert free_cast_left(hero, registry, registry.get("spell", "mage_armor"))


def test_free_cast_left_is_false_for_an_ordinary_spell(registry):
    from ai_dm.rules.spellcasting import free_cast_left

    assert not free_cast_left(warlock_at(registry, 2), registry, registry.get("spell", "hex"))


def test_free_cast_left_follows_the_pool(registry):
    from ai_dm.rules.spellcasting import free_cast_left

    hero = build_hero("paladin", 2, registry)
    spell = registry.get("spell", "divine_smite")
    assert free_cast_left(hero, registry, spell)
    hero.creature.resources["paladins_smite"].current = 0
    assert not free_cast_left(hero, registry, spell)


def test_spend_cast_free_takes_one_from_the_pool_and_keeps_slots(registry):
    from ai_dm.rules.spellcasting import spend_cast

    hero = build_hero("paladin", 2, registry)
    resources = hero.creature.resources
    resources["paladins_smite"].current = resources["paladins_smite"].max = 3
    before = resources["spell_slot:1"].current
    spend_cast(hero, registry, registry.get("spell", "divine_smite"), True, 1)
    assert resources["paladins_smite"].current == 2
    assert resources["spell_slot:1"].current == before
