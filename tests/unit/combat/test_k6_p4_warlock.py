# К6 П4 (docs/plan-k6.md, К2–К7, решения 5, 7, 8, 9): колдун в бою и выборы воззваний.
#   Колдун из сетки (build_hero): Хар 15 (+2), Лов 16; Мистический заряд и Леденящее прикосновение,
#   Сглаз и Адское возмездие; на 2 ур. -- Мучительный взрыв (на Мистический заряд) и Взор дьявола.
#   Воин-гоблин: КД 15, HP 40 в тестах; стоит у двери (соседняя зона) -- заряд без помехи.
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    give_weapon,
    hp,
    make_engine,
    mon,
    option_ids,
    part,
    set_hp,
)

from ai_dm.combat.actions import warlock
from ai_dm.combat.controllers import AutoHeroController
from ai_dm.core.clock import GameClock
from ai_dm.core.rng import Rng
from ai_dm.devtools.grid_heroes import build_hero, warlock_choices
from ai_dm.rules import invocation_swap, invocations
from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import always_prepared, weapon_ability
from ai_dm.rules.progression import (
    apply_level_choices,
    choice_errors,
    choice_options,
    level_up,
    missing_choices,
    next_choice,
)
from ai_dm.rules.rests import magical_cunning, short_rest
from ai_dm.state.hero import LevelChoices
from ai_dm.ui.combat_menu import CATEGORY_BY_KIND
from ai_dm.ui.menu_rows import RANK_BY_KIND

BLAST = "cast:eldritch_blast:0:goblin_1"


def warlock_hero(registry, level=2, invocations_=None):
    hero = build_hero("warlock", level, registry)
    hero.id = "wl"
    if invocations_ is not None:
        hero.sheet.feature_choices["eldritch_invocations"] = list(invocations_)
    return hero


def engine_of(registry, cfg, rng=None, hero=None, zone="door", **kwargs):
    hero = hero or warlock_hero(registry)
    engine = make_engine(
        registry, cfg, heroes=[hero], monsters=[mon("goblin_1", "goblin_warrior", zone)],
        rng=rng or ScriptedRng(), **kwargs,
    )
    set_hp(engine, "goblin_1", 40)
    return engine


def slots(hero):
    return {k: (p.current, p.max) for k, p in hero.creature.resources.items()
            if k.startswith("pact_slot:")}


# К2: ячейки договора -- короткий отдых

def test_short_rest_restores_pact_slots(registry, cfg):
    hero = warlock_hero(registry, 3)
    hero.creature.resources["pact_slot:2"].current = 0
    short_rest(hero, registry, Rng(1), GameClock(), cfg=cfg)
    assert slots(hero) == {"pact_slot:2": (2, 2)}


def test_short_rest_leaves_other_casters_slots(registry, cfg):
    hero = build_hero("wizard", 3, registry)
    hero.creature.resources["spell_slot:1"].current = 0
    hero.creature.resources["arcane_recovery"].current = 0
    short_rest(hero, registry, Rng(1), GameClock(), cfg=cfg)
    assert hero.creature.resources["spell_slot:1"].current == 0


# К5: Магическая хитрость

def test_magical_cunning_returns_half_the_slots_once(registry):
    hero = warlock_hero(registry, 2)
    hero.creature.resources["pact_slot:1"].current = 0
    assert magical_cunning(hero, registry) == [
        "Магическая хитрость: ячейки договора +1 (1/2)"
    ]
    assert hero.creature.resources["magical_cunning"].current == 0
    assert magical_cunning(hero, registry) == []


def test_magical_cunning_not_spent_when_nothing_to_return(registry):
    hero = warlock_hero(registry, 2)
    assert magical_cunning(hero, registry) == []
    assert hero.creature.resources["magical_cunning"].current == 1


def cunning_app(registry, hero, combat=None):
    from types import SimpleNamespace

    bundle = SimpleNamespace(
        heroes=[hero], manifest=SimpleNamespace(current_hero_id=hero.id),
        session=SimpleNamespace(active_combat=combat),
        world=SimpleNamespace(clock=GameClock()),
    )
    return SimpleNamespace(bundle=bundle, registry=registry, reply=lambda lines: lines)


def test_cunning_command(registry):
    from ai_dm.game.commands import COMMANDS

    hero = warlock_hero(registry, 2)
    app = cunning_app(registry, hero, combat="бой")
    assert COMMANDS["cunning"](app, "") == ["Магическая хитрость — минута обряда, в бою нельзя."]
    app = cunning_app(registry, hero)
    assert COMMANDS["cunning"](app, "") == [
        "Магическая хитрость: возвращать нечего или уже использована."
    ]
    hero.creature.resources["pact_slot:1"].current = 0
    assert COMMANDS["cunning"](app, "") == ["Магическая хитрость: ячейки договора +1 (1/2)"]
    assert app.bundle.world.clock.now_s == 60


def test_magical_cunning_without_the_feature(registry):
    assert magical_cunning(warlock_hero(registry, 1), registry) == []


# К3: Мучительный и Отталкивающий взрыв (решение 8 -- выбранный заговор)

def test_agonizing_blast_adds_charisma(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]))
    engine.perform("wl", BLAST)
    assert hp(engine, "goblin_1") == 40 - 5 - 2


def test_agonizing_blast_only_for_the_chosen_cantrip(registry, cfg):
    hero = warlock_hero(registry)
    hero.sheet.feature_choices["agonizing_blast_cantrip"] = ["chill_touch"]
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]), hero=hero)
    engine.perform("wl", BLAST)
    assert hp(engine, "goblin_1") == 40 - 5


def test_repelling_blast_pushes_to_the_next_zone(registry, cfg):
    hero = warlock_hero(registry, invocations_=["armor_of_shadows", "repelling_blast"])
    hero.sheet.feature_choices["repelling_blast_cantrip"] = ["eldritch_blast"]
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]), hero=hero, zone="hall")
    # рядом с врагом -- дальнобойная с помехой (два d20)
    engine.rng.queues["d20"] = [15, 15]
    engine.perform("wl", BLAST)
    assert part(engine, "goblin_1").zone_id != "hall"
    assert hp(engine, "goblin_1") == 35


def test_repelling_blast_spares_huge_targets(registry, cfg, monkeypatch):
    hero = warlock_hero(registry, invocations_=["repelling_blast"])
    hero.sheet.feature_choices["repelling_blast_cantrip"] = ["eldritch_blast"]
    engine = engine_of(registry, cfg, hero=hero)
    monkeypatch.setattr(warlock, "target_size", lambda engine, ref: "huge")
    spell = registry.get("spell", "eldritch_blast")
    assert warlock.repel(engine, "wl", spell, "goblin_1") == []


def test_invoked_needs_a_hero(registry, cfg):
    engine = engine_of(registry, cfg)
    assert not warlock.invoked(engine, "goblin_1", "agonizing_blast", "eldritch_blast")


# К4: Договор клинка, Жаждущий клинок, Таинственная кара

def blade_hero(registry, level=5, extra=("thirsting_blade", "eldritch_smite")):
    hero = warlock_hero(registry, level, ["pact_of_the_blade", *extra])
    # без Свирепого атакующего: одна кость урона оружием
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    give_weapon(hero, registry, "sickle")
    return hero


def test_pact_blade_attacks_with_charisma(registry):
    hero = blade_hero(registry)
    hero.sheet.abilities["str"] = 8
    assert weapon_ability(hero, registry.get("weapon", "sickle")) == "cha"
    assert weapon_ability(hero, registry.get("weapon", "light_crossbow")) == "dex"
    hero.sheet.feature_choices["eldritch_invocations"] = []
    assert weapon_ability(hero, registry.get("weapon", "sickle")) == "str"


def test_thirsting_blade_gives_a_second_attack(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[2]), hero=blade_hero(registry), zone="hall")
    engine.perform("wl", "attack:sickle:goblin_1")
    assert engine.part("wl").turn.attacks_left == 1


def test_no_second_attack_without_pact_weapon(registry, cfg):
    hero = blade_hero(registry)
    give_weapon(hero, registry, "light_crossbow")
    engine = engine_of(registry, cfg, hero=hero, zone="hall")
    assert warlock_extra(engine) is False


def warlock_extra(engine):
    from ai_dm.combat.actions.attack import extra_attack

    return extra_attack(engine, "wl")


def test_eldritch_smite_after_a_pact_weapon_hit(registry, cfg):
    rng = ScriptedRng(d20=[15], d4=[2], d8=[3, 4, 5, 6])
    engine = engine_of(registry, cfg, rng, hero=blade_hero(registry), zone="hall")
    engine.perform("wl", "attack:sickle:goblin_1")
    ids = option_ids(engine, "wl")
    assert "eldritch_smite:3" in ids and "eldritch_smite_skip" in ids
    before = hp(engine, "goblin_1")
    engine.perform("wl", "eldritch_smite:3")
    assert hp(engine, "goblin_1") == before - 18
    assert engine.heroes["wl"].creature.resources["pact_slot:3"].current == 1
    assert any(c.id == "prone" for c in creature(engine, "goblin_1").conditions)
    # раз в ход: окна больше нет
    assert not [i for i in option_ids(engine, "wl") if i.startswith("eldritch_smite")]


def test_eldritch_smite_window_closes_on_other_choice(registry, cfg):
    rng = ScriptedRng(d20=[15], d4=[2])
    engine = engine_of(registry, cfg, rng, hero=blade_hero(registry), zone="hall")
    engine.perform("wl", "attack:sickle:goblin_1")
    engine.perform("wl", "eldritch_smite_skip")
    assert not [i for i in option_ids(engine, "wl") if i.startswith("eldritch_smite")]


def test_no_eldritch_smite_without_the_invocation(registry, cfg):
    hero = blade_hero(registry, extra=("thirsting_blade",))
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d4=[2]), hero=hero, zone="hall")
    engine.perform("wl", "attack:sickle:goblin_1")
    assert not [i for i in option_ids(engine, "wl") if i.startswith("eldritch_smite")]


def test_eldritch_smite_helpers_ignore_monsters(registry, cfg):
    engine = engine_of(registry, cfg)
    warlock.close_window(engine, "goblin_1")
    assert warlock.smite_options(engine, "goblin_1") == []
    assert warlock.auto_pick(engine, [], "goblin_1") is None


@pytest.mark.parametrize("kind", ["eldritch_smite", "eldritch_smite_skip"])
def test_menu_knows_warlock_kinds(kind):
    assert CATEGORY_BY_KIND[kind] == "free" and RANK_BY_KIND[kind] == -3


# К6: Благословение тёмного

def test_dark_ones_blessing_on_a_kill(registry, cfg):
    hero = warlock_hero(registry, 3)
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]), hero=hero)
    set_hp(engine, "goblin_1", 3)
    engine.perform("wl", BLAST)
    assert part(engine, "goblin_1").status == "dead"
    # Хар +2 + уровень 3
    assert creature(engine, "wl").hp_temp == 5


def test_no_blessing_before_level_3(registry, cfg):
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]))
    set_hp(engine, "goblin_1", 3)
    engine.perform("wl", BLAST)
    assert creature(engine, "wl").hp_temp == 0


def test_blessing_does_not_lower_temp_hp(registry, cfg):
    hero = warlock_hero(registry, 3)
    engine = engine_of(registry, cfg, ScriptedRng(d20=[15], d10=[5]), hero=hero)
    creature(engine, "wl").hp_temp = 9
    set_hp(engine, "goblin_1", 3)
    engine.perform("wl", BLAST)
    assert creature(engine, "wl").hp_temp == 9


def test_blessing_ignores_unknown_attacker(registry, cfg):
    engine = engine_of(registry, cfg, hero=warlock_hero(registry, 3))
    warlock.dark_blessing(engine, "goblin_1", None)
    warlock.dark_blessing(engine, "goblin_1", "nobody")
    assert creature(engine, "wl").hp_temp == 0


# О2: авто-колдун

def test_auto_warlock_hexes_then_blasts(registry, cfg):
    engine = engine_of(registry, cfg)
    auto = AutoHeroController(engine)
    # Доспехи теней -- первым ходом (доделка К6), дальше Сглаз
    engine.perform("wl", auto.choose_turn(engine.available_actions("wl"), "wl"))
    engine.part("wl").turn.action = True
    first = auto.choose_turn(engine.available_actions("wl"), "wl")
    assert first.startswith("cast:hex:")
    engine.rng = ScriptedRng(d20=[15], d10=[5], d6=[2])
    engine.perform("wl", first)
    assert auto.choose_turn(engine.available_actions("wl"), "wl") == BLAST


def test_auto_warlock_smites(registry, cfg):
    engine = engine_of(
        registry, cfg, ScriptedRng(d20=[15], d4=[2]), hero=blade_hero(registry), zone="hall"
    )
    engine.perform("wl", "attack:sickle:goblin_1")
    auto = AutoHeroController(engine)
    assert auto.choose_turn(engine.available_actions("wl"), "wl") == "eldritch_smite:3"


def test_auto_warlock_skips_smite_without_slots(registry, cfg):
    engine = engine_of(
        registry, cfg, ScriptedRng(d20=[15], d4=[2]), hero=blade_hero(registry), zone="hall"
    )
    engine.perform("wl", "attack:sickle:goblin_1")
    options = engine.available_actions("wl")
    options = [o for o in options if o.kind != "eldritch_smite"]
    assert warlock.auto_pick(engine, options, "wl") == "eldritch_smite_skip"


# решения 7 и 8: подвыборы и замена воззвания при повышении

def level_to(hero, registry, **choices):
    level_up(hero, registry, hp_method="average")
    if hero.sheet.level == 3:
        choices.setdefault("subclass_id", "fiend_patron")
    result = LevelChoices(level=hero.sheet.level, **choices)
    # подготовленные заклинания уровня -- первыми вариантами
    while next_choice(hero, registry, result) == "spells":
        result.spells_add.append(choice_options(hero, registry, "spells", result)[0])
    return result


def test_sub_pick_follows_the_invocation(registry):
    hero = warlock_hero(registry, 1)
    choices = level_to(
        hero, registry,
        feature_choices={"eldritch_invocations": ["repelling_blast", "devils_sight"]},
        spells_add=["bane"],
    )
    assert next_choice(hero, registry, choices) == "repelling_blast_cantrip"
    # Леденящее прикосновение -- атака заклинанием, тоже подходит
    assert choice_options(hero, registry, "repelling_blast_cantrip", choices) == [
        "eldritch_blast", "chill_touch",
    ]
    assert "не выбрано: заговор для Отталкивающего взрыва" in missing_choices(
        hero, registry, choices
    )
    choices.feature_choices["repelling_blast_cantrip"] = ["chill_touch"]
    # замена -- в конце, по умолчанию «нет»
    assert next_choice(hero, registry, choices) == invocations.DROP
    assert choice_options(hero, registry, invocations.DROP, choices)[0] == "none"
    choices.feature_choices[invocations.DROP] = ["none"]
    assert next_choice(hero, registry, choices) is None
    assert apply_level_choices(hero, registry, choices) is None
    assert hero.sheet.feature_choices["repelling_blast_cantrip"] == ["chill_touch"]
    assert invocations.DROP not in hero.sheet.feature_choices


def test_bad_sub_pick_is_rejected(registry):
    hero = warlock_hero(registry, 1)
    choices = level_to(
        hero, registry,
        feature_choices={
            "eldritch_invocations": ["agonizing_blast", "devils_sight"],
            "agonizing_blast_cantrip": ["fire_bolt"],
        },
    )
    assert any("Мучительного" in text for _, text in choice_errors(hero, registry, choices))


def test_swap_replaces_an_invocation(registry):
    hero = warlock_hero(registry, 2)
    choices = level_to(hero, registry, feature_choices={
        invocations.DROP: ["devils_sight"], invocations.NEW: ["mask_of_many_faces"],
    })
    assert apply_level_choices(hero, registry, choices) is None
    known = hero.sheet.feature_choices["eldritch_invocations"]
    assert "devils_sight" not in known and "mask_of_many_faces" in known


def test_swap_needs_a_new_invocation(registry):
    hero = warlock_hero(registry, 2)
    choices = level_to(hero, registry, feature_choices={invocations.DROP: ["devils_sight"]})
    assert next_choice(hero, registry, choices) == invocations.NEW
    new = choice_options(hero, registry, invocations.NEW, choices)
    assert "mask_of_many_faces" in new
    # снятое и уже известные заново не предлагаются
    assert not {"devils_sight", "agonizing_blast"} & set(new)
    assert "не выбрано: новое воззвание вместо снятого" in missing_choices(
        hero, registry, choices
    )


def test_swap_cannot_drop_a_prerequisite(registry):
    hero = warlock_hero(registry, 5, ["pact_of_the_blade", "thirsting_blade", "devils_sight"])
    choices = level_to(hero, registry)
    options = choice_options(hero, registry, invocations.DROP, choices)
    assert "pact_of_the_blade" not in options and "thirsting_blade" in options
    choices.feature_choices[invocations.DROP] = ["pact_of_the_blade"]
    choices.feature_choices[invocations.NEW] = ["mask_of_many_faces"]
    texts = [t for _, t in choice_errors(hero, registry, choices)]
    assert "замена воззвания: это воззвание снять нельзя" in texts


def test_new_without_drop_is_rejected(registry):
    hero = warlock_hero(registry, 2)
    choices = level_to(hero, registry, feature_choices={invocations.NEW: ["mask_of_many_faces"]})
    texts = [t for _, t in choice_errors(hero, registry, choices)]
    assert "замена воззвания: недопустимое новое воззвание" in texts


def test_dropping_agonizing_blast_forgets_its_cantrip(registry):
    hero = warlock_hero(registry, 2)
    choices = level_to(hero, registry, feature_choices={
        invocations.DROP: ["agonizing_blast"], invocations.NEW: ["mask_of_many_faces"],
    })
    assert apply_level_choices(hero, registry, choices) is None
    assert "agonizing_blast_cantrip" not in hero.sheet.feature_choices


def test_lessons_of_the_first_ones_grants_an_origin_feat(registry):
    hero = warlock_hero(registry, 2)
    choices = level_to(hero, registry, feature_choices={
        invocations.DROP: ["devils_sight"], invocations.NEW: ["lessons_of_the_first_ones"],
    })
    assert next_choice(hero, registry, choices) == "first_ones_feat"
    options = choice_options(hero, registry, "first_ones_feat", choices)
    assert "alert" in options and "skilled" not in options
    choices.feature_choices["first_ones_feat"] = ["alert"]
    assert apply_level_choices(hero, registry, choices) is None
    assert "alert" in hero.sheet.feats
    # снятие Уроков Первых забирает черту
    again = level_to(hero, registry, feature_choices={
        invocations.DROP: ["lessons_of_the_first_ones"], invocations.NEW: ["devils_sight"],
    })
    assert apply_level_choices(hero, registry, again) is None
    assert "alert" not in hero.sheet.feats


def test_no_swap_for_other_classes(registry):
    hero = build_hero("sorcerer", 2, registry)
    assert invocation_swap.swap_next(hero, registry, LevelChoices(level=2)) is None


# Договор тома (К4): заговоры и ритуалы Книги теней

def tome_choices(**changes):
    feature_choices = {
        "eldritch_invocations": ["pact_of_the_tome"],
        "tome_cantrips": ["fire_bolt", "light", "sacred_flame"],
        "tome_rituals": ["detect_magic", "alarm"],
    }
    feature_choices.update(changes)
    return warlock_choices().model_copy(update={"feature_choices": feature_choices})


def test_tome_at_creation_prepares_its_spells(registry):
    hero = build_character(tome_choices(), registry)
    prepared = always_prepared(hero, registry)
    assert {"fire_bolt", "light", "sacred_flame", "detect_magic", "alarm"} <= set(prepared)


def test_tome_at_creation_needs_all_picks(registry):
    result = build_character(tome_choices(tome_rituals=["alarm"]), registry)
    assert not hasattr(result, "sheet")
    assert "feature_choice_invalid" in result.codes


def test_tome_on_level_up_offers_only_unknown_cantrips(registry):
    hero = warlock_hero(registry, 1, ["armor_of_shadows"])
    choices = level_to(
        hero, registry,
        feature_choices={"eldritch_invocations": ["pact_of_the_tome", "devils_sight"]},
    )
    assert next_choice(hero, registry, choices) == "tome_cantrips"
    offered = choice_options(hero, registry, "tome_cantrips", choices)
    assert offered and not set(hero.sheet.known_of()) & set(offered)
    assert set(offered) <= set(invocations.tome_candidates(registry, "tome_cantrips"))


def test_armor_of_shadows_out_of_combat_costs_nothing(registry):
    from ai_dm.rules.spellcasting import free_cast_left, spend_cast

    hero = warlock_hero(registry, 2)
    spell = registry.get("spell", "mage_armor")
    before = slots(hero)
    # по желанию, без пула: бесплатное применение есть всегда, тратить нечего
    assert free_cast_left(hero, registry, spell)
    spend_cast(hero, registry, spell, True, 1)
    assert slots(hero) == before


def test_tome_rituals_are_rituals(registry):
    assert "alarm" in invocations.tome_candidates(registry, "tome_rituals")
    assert "bless" not in invocations.tome_candidates(registry, "tome_rituals")


def test_tome_cantrip_is_cast_in_combat(registry, cfg):
    hero = build_character(tome_choices(), registry)
    hero.id = "wl"
    engine = engine_of(registry, cfg, hero=hero)
    assert any(i.startswith("cast:fire_bolt:") for i in option_ids(engine, "wl"))


# решение 5: покровитель от игрока

def test_patron_from_the_player(registry):
    from ai_dm.rules.patron import ensure_patron, patron_data
    from ai_dm.state.world import WorldState

    choices = warlock_choices().model_copy(update={"feature_choices": {
        "eldritch_invocations": ["armor_of_shadows"], "patron": ["Велиал", "голос из колодца"],
    }})
    hero = build_character(choices, registry)
    world = WorldState(world_id="w", rng=Rng(7).state)
    npc = ensure_patron(world, hero)
    assert npc.name == "Велиал"
    assert patron_data(world, hero)["appearance"] == "голос из колодца"


def test_creation_steps_for_tome_and_patron(registry):
    from ai_dm.game.hero_steps import STEPS, Draft, creation_choices, step_index

    draft = Draft(class_id="warlock", divine_order="pact_of_the_tome", cantrips=["light"])
    tome = STEPS[step_index("tome_cantrips")]
    assert tome.needs(draft, registry) and tome.count(draft, registry) == 3
    assert "light" not in [o.value for o in tome.options(draft, registry)]
    rituals = STEPS[step_index("tome_rituals")]
    assert rituals.count(draft, registry) == 2
    name = STEPS[step_index("patron_name")]
    assert name.needs(draft, registry)
    assert name.put(draft, "-", registry) is None and draft.patron_name == ""
    assert name.put(draft, "x" * 201, registry) == "не длиннее 200 символов"
    look = STEPS[step_index("patron_look")]
    assert look.put(draft, " в дыму ", registry) is None
    draft.tome_cantrips = ["fire_bolt"]
    result = creation_choices(draft, registry)
    assert result["patron"] == ["", "в дыму"] and result["tome_cantrips"] == ["fire_bolt"]
    assert not STEPS[step_index("patron_name")].needs(Draft(class_id="wizard"), registry)


def test_divine_order_edit_keeps_tome_and_patron():
    from ai_dm.game.hero_create import put_divine_order
    from ai_dm.rules.hero_options import order_value

    data = {"choices": {"feature_choices": {
        "eldritch_invocations": ["pact_of_the_tome"], "patron": ["Велиал", ""],
    }}}
    assert order_value({"patron": ["Велиал"], "x": ["y"]}) == "y"
    put_divine_order(data, "armor_of_shadows")
    assert data["choices"]["feature_choices"] == {
        "eldritch_invocations": ["armor_of_shadows"], "patron": ["Велиал", ""],
    }


def test_patron_too_long_is_rejected(registry):
    choices = warlock_choices().model_copy(update={"feature_choices": {
        "eldritch_invocations": ["armor_of_shadows"], "patron": ["x" * 201],
    }})
    assert "feature_choice_invalid" in build_character(choices, registry).codes


# К6 доделки: решение 10 (rest cunning), лист рассказчика, Доспехи теней

def cunning_ctx(registry, cfg, hero):
    from protocol_kit import make_bundle, make_ctx

    bundle = make_bundle(registry)
    hero.id = "hero"
    hero.location_id = bundle.heroes[0].location_id
    bundle.heroes = [hero]
    return make_ctx(registry, cfg, bundle=bundle)


def test_narrator_rest_cunning_returns_pact_slots(registry, cfg):
    from protocol_kit import req

    from ai_dm.protocol.apply import apply

    hero = warlock_hero(registry, 3)
    hero.creature.resources["pact_slot:2"].current = 0
    ctx = cunning_ctx(registry, cfg, hero)
    result = apply(ctx, req("rest", kind="cunning"))
    assert result.status == "accepted"
    assert result.log == ["Магическая хитрость: ячейки договора +1 (1/2)"]
    assert ctx.bundle.world.clock.now_s == 60
    assert ctx.rested is False
    again = apply(ctx, req("rest", kind="cunning"))
    assert again.status == "rejected"
    assert ctx.bundle.world.clock.now_s == 60


def test_narrator_sheet_shows_invocation_picks(registry):
    from ai_dm.master.prompt import oath_pact_extras

    hero = warlock_hero(registry, 2)
    hero.sheet.feature_choices["tome_cantrips"] = ["light"]
    hero.sheet.feature_choices["first_ones_feat"] = ["alert"]
    data = oath_pact_extras(hero, registry)
    assert data["agonizing_blast_cantrip"] == ["Мистический заряд"]
    assert data["tome_cantrips"] == ["Свет"]
    assert data["first_ones_feat"] == [registry.get("feat", "alert").name]
    assert "tome_rituals" not in data


def test_armor_of_shadows_is_free_on_self_and_auto_warlock_casts_it(registry, cfg):
    hero = warlock_hero(registry, 2)
    assert hero.equipped.armor is None  # сетка снимает кожаный доспех
    engine = engine_of(registry, cfg, hero=hero)
    ids = option_ids(engine, "wl")
    assert "cast:mage_armor:1:wl:free" in ids
    before = hero.creature.resources["pact_slot:1"].current
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("wl"), "wl")
    assert choice == "cast:mage_armor:1:wl:free"
    engine.perform("wl", choice)
    assert hero.creature.resources["pact_slot:1"].current == before
    assert "mage_armor" in {e.id for e in hero.creature.active_effects}
    later = AutoHeroController(engine).choose_turn(engine.available_actions("wl"), "wl")
    assert "mage_armor" not in later


# добор покрытия К6: краевые случаи воззваний

def smite_ids(engine):
    return [i for i in option_ids(engine, "wl") if i.startswith("eldritch_smite")]


def test_repelling_blast_ignores_a_fallen_target(registry, cfg):
    hero = warlock_hero(registry, invocations_=["repelling_blast"])
    hero.sheet.feature_choices["repelling_blast_cantrip"] = ["eldritch_blast"]
    engine = engine_of(registry, cfg, hero=hero)
    part(engine, "goblin_1").status = "dead"
    spell = registry.get("spell", "eldritch_blast")
    assert warlock.repel(engine, "wl", spell, "goblin_1") == []
    assert part(engine, "goblin_1").zone_id == "door"


def test_eldritch_smite_once_per_turn_even_with_second_attack(registry, cfg):
    # вторая атака -- по сбитому с ног: преимущество, два d20
    rng = ScriptedRng(d20=[15, 15, 15], d4=[2, 2], d8=[3, 4, 5, 6])
    engine = engine_of(registry, cfg, rng, hero=blade_hero(registry), zone="hall")
    set_hp(engine, "goblin_1", 200)
    engine.perform("wl", "attack:sickle:goblin_1")
    engine.perform("wl", "eldritch_smite:3")
    engine.perform("wl", "attack:sickle:goblin_1")
    assert smite_ids(engine) == []


def test_eldritch_smite_needs_a_pact_slot(registry, cfg):
    rng = ScriptedRng(d20=[15], d4=[2])
    engine = engine_of(registry, cfg, rng, hero=blade_hero(registry), zone="hall")
    for name, pool in creature(engine, "wl").resources.items():
        if name.startswith("pact_slot:"):
            pool.current = 0
    engine.perform("wl", "attack:sickle:goblin_1")
    assert smite_ids(engine) == []


def test_eldritch_smite_not_on_someone_elses_turn(registry, cfg):
    from types import SimpleNamespace

    engine = engine_of(registry, cfg, hero=blade_hero(registry), zone="hall")
    engine.state.turn_index = engine.state.initiative_order.index("goblin_1")
    info = SimpleNamespace(kind="melee", weapon_id="sickle")
    warlock.open_window(engine, "wl", "goblin_1", info, False)
    assert warlock.window_of(engine, "wl") is None


def test_eldritch_smite_does_not_topple_gargantuan(registry, cfg, monkeypatch):
    rng = ScriptedRng(d20=[15], d4=[2], d8=[3, 4, 5, 6])
    engine = engine_of(registry, cfg, rng, hero=blade_hero(registry), zone="hall")
    monkeypatch.setattr(warlock, "target_size", lambda engine, ref: "gargantuan")
    engine.perform("wl", "attack:sickle:goblin_1")
    engine.perform("wl", "eldritch_smite:3")
    assert not any(c.id == "prone" for c in creature(engine, "goblin_1").conditions)


def test_blessing_only_for_warlocks_and_only_on_enemies(registry, cfg):
    fighter = build_hero("fighter", 3, registry)
    fighter.id = "ft"
    engine = make_engine(
        registry, cfg, heroes=[warlock_hero(registry, 3), fighter],
        monsters=[mon("goblin_1", "goblin_warrior", "door")], rng=ScriptedRng(),
    )
    # союзник пал от руки колдуна -- благословения нет
    warlock.dark_blessing(engine, "ft", "wl")
    assert creature(engine, "wl").hp_temp == 0
    assert creature(engine, "ft").hp_temp == 0
    # враг пал от руки колдуна -- временные хиты только колдуну
    warlock.dark_blessing(engine, "goblin_1", "wl")
    assert creature(engine, "wl").hp_temp == 5
    assert creature(engine, "ft").hp_temp == 0


def test_blessing_for_an_ally_kill_needs_the_same_zone(registry, cfg):
    fighter = build_hero("fighter", 3, registry)
    fighter.id = "ft"
    engine = make_engine(
        registry, cfg, heroes=[(warlock_hero(registry, 3), "hall"), (fighter, "door")],
        monsters=[mon("goblin_1", "goblin_warrior", "door")], rng=ScriptedRng(),
    )
    warlock.dark_blessing(engine, "goblin_1", "ft")
    assert creature(engine, "wl").hp_temp == 0
    part(engine, "wl").zone_id = "door"
    warlock.dark_blessing(engine, "goblin_1", "ft")
    assert creature(engine, "wl").hp_temp == 5


# выжившие мутанты К6: авто-колдун -- Сглаз и Доспехи теней; пункты Доспехов теней

def duel_engine(registry, cfg, extra_hero=None):
    heroes = [warlock_hero(registry, 2)] + ([extra_hero] if extra_hero else [])
    engine = make_engine(
        registry, cfg, heroes=heroes, rng=ScriptedRng(),
        monsters=[
            mon("goblin_1", "goblin_warrior", "door"),
            mon("goblin_2", "goblin_warrior", "door"),
        ],
    )
    set_hp(engine, "goblin_1", 40)
    set_hp(engine, "goblin_2", 40)
    return engine


def shadows_on(engine):
    from ai_dm.state.creature import ActiveEffect

    armor = ActiveEffect(id="mage_armor", source="wl", kind="ac")
    creature(engine, "wl").active_effects.append(armor)


def test_auto_warlock_hexes_the_weakest_enemy(registry, cfg):
    engine = duel_engine(registry, cfg)
    set_hp(engine, "goblin_2", 10)
    shadows_on(engine)
    choice = AutoHeroController(engine).choose_turn(engine.available_actions("wl"), "wl")
    assert choice == "cast:hex:1:goblin_2"


def test_auto_warlock_hexes_the_lowest_circle(registry, cfg):
    from ai_dm.state.creature import ResourcePool

    engine = duel_engine(registry, cfg)
    creature(engine, "wl").resources["pact_slot:2"] = ResourcePool(current=2, max=2)
    shadows_on(engine)
    options = engine.available_actions("wl")
    assert "cast:hex:2:goblin_1" in {o.id for o in options}
    # порядок пунктов не должен решать: высшая ячейка первой
    assert warlock.hex_pick(engine, list(reversed(options)), "wl") == "cast:hex:1:goblin_1"


def test_auto_warlock_does_not_hex_twice(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    engine = duel_engine(registry, cfg)
    shadows_on(engine)
    creature(engine, "goblin_1").active_effects.append(
        ActiveEffect(id="hex", source="wl", kind="mark")
    )
    options = engine.available_actions("wl")
    assert "cast:hex:1:goblin_2" in {o.id for o in options}
    assert warlock.auto_pick(engine, options, "wl") is None


def test_armor_of_shadows_picked_when_other_effects_are_on(registry, cfg):
    from ai_dm.state.creature import ActiveEffect

    engine = duel_engine(registry, cfg)
    creature(engine, "wl").active_effects.append(ActiveEffect(id="bless", source="wl", kind="flag"))
    options = engine.available_actions("wl")
    assert warlock.mage_armor_pick(engine, options, "wl") == "cast:mage_armor:1:wl:free"


def test_armor_of_shadows_not_picked_when_already_worn(registry, cfg):
    engine = duel_engine(registry, cfg)
    options = engine.available_actions("wl")
    assert "cast:mage_armor:1:wl:free" in {o.id for o in options}
    shadows_on(engine)
    assert warlock.mage_armor_pick(engine, options, "wl") is None


def test_armor_of_shadows_is_free_only_on_self(registry, cfg):
    ally = build_hero("fighter", 3, registry)
    ally.id = "ft"
    ally.equipped.armor = None
    engine = duel_engine(registry, cfg, ally)
    ids = option_ids(engine, "wl")
    assert "cast:mage_armor:1:ft" in ids and "cast:mage_armor:1:ft:free" not in ids


def test_armor_of_shadows_free_option_label(registry, cfg):
    engine = duel_engine(registry, cfg)
    labels = {o.id: o.label for o in engine.available_actions("wl")}
    assert labels["cast:mage_armor:1:wl:free"] == "Доспехи мага → Морок (без ячейки)"


# К-мульти КМ2: пул договора отдельно; длинный отдых восстанавливает его вместе с обычными


def test_warlock_has_only_pact_pools(registry):
    hero = warlock_hero(registry, level=3)
    names = [n for n in hero.creature.resources if "_slot:" in n]
    assert names == ["pact_slot:2"]


def test_long_rest_restores_pact_slots(registry, cfg):
    from ai_dm.rules.rests import long_rest

    hero = warlock_hero(registry, level=3)
    hero.creature.resources["pact_slot:2"].current = 0
    long_rest(hero, registry, GameClock(), cfg)
    assert hero.creature.resources["pact_slot:2"].current == 2
