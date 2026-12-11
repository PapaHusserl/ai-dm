# К6 П1 (О1, К7): лист у рассказчика -- пулы наложения рук, канала, бесплатных кары и скакуна,
# хитрости; ячейки договора; воззвания названиями; покровитель-NPC в hero.patron.
from master_kit import app_cfg

from ai_dm.core.rng import Rng
from ai_dm.devtools.grid_heroes import build_hero, warlock_choices
from ai_dm.master.prompt import PromptBuilder, caster_extras, oath_pact_extras
from ai_dm.rules.builder import build_character
from ai_dm.rules.patron import ensure_patron, patron_data
from ai_dm.state.world import WorldState


def sheet_data(hero, registry):
    return PromptBuilder(app_cfg()).sheet_data(hero, registry)


def warlock(registry):
    return build_character(warlock_choices(), registry)


def test_paladin_5_pools(registry):
    data = sheet_data(build_hero("paladin", 5, registry), registry)
    assert data["lay_on_hands"] == {"current": 25, "max": 25}
    assert data["channel_divinity"] == {"current": 2, "max": 2}
    assert data["paladins_smite"] == {"current": 1, "max": 1}
    assert data["faithful_steed"] == {"current": 1, "max": 1}
    assert "pact_slots" not in data


def test_paladin_3_knows_tenets_and_sacred_weapon(registry):
    data = sheet_data(build_hero("paladin", 3, registry), registry)
    ids = {f["id"] for f in data["features"]}
    assert {"tenets_of_devotion", "sacred_weapon"} <= ids
    assert data["subclass"] == "oath_of_devotion"


def test_warlock_1_pact_slots_and_invocation(registry):
    data = sheet_data(warlock(registry), registry)
    assert data["pact_slots"] == {"circle": 1, "current": 1, "max": 1}
    assert data["eldritch_invocations"] == ["Доспех теней"]


def test_pool_reflects_current_value(registry):
    hero = build_hero("paladin", 2, registry)
    hero.creature.resources["lay_on_hands"].current = 3
    assert oath_pact_extras(hero, registry)["lay_on_hands"] == {"current": 3, "max": 10}


def test_spent_pact_slot(registry):
    hero = warlock(registry)
    hero.creature.resources["spell_slot:1"].current = 0
    assert oath_pact_extras(hero, registry)["pact_slots"]["current"] == 0


def test_pact_slots_without_pool_count_as_zero_current(registry):
    hero = warlock(registry)
    del hero.creature.resources["spell_slot:1"]
    assert oath_pact_extras(hero, registry)["pact_slots"] == {"circle": 1, "current": 0, "max": 1}


def test_invocation_sub_picks_are_named(registry):
    hero = warlock(registry)
    hero.sheet.feature_choices["agonizing_blast_cantrip"] = ["eldritch_blast"]
    hero.sheet.feature_choices["first_ones_feat"] = ["skilled"]
    data = oath_pact_extras(hero, registry)
    assert data["agonizing_blast_cantrip"] == [registry.get("spell", "eldritch_blast").name]
    assert data["first_ones_feat"] == [registry.get("feat", "skilled").name]


def test_tome_picks_are_spell_names_and_unknown_stay_raw(registry):
    hero = warlock(registry)
    hero.sheet.feature_choices["tome_cantrips"] = ["fire_bolt", "no_such_spell"]
    data = oath_pact_extras(hero, registry)
    assert data["tome_cantrips"] == [registry.get("spell", "fire_bolt").name, "no_such_spell"]
    assert "tome_rituals" not in data


def test_fighter_has_no_k6_fields(registry):
    assert oath_pact_extras(build_hero("fighter", 3, registry), registry) == {}
    assert caster_extras(build_hero("fighter", 3, registry), registry) == {}


def test_patron_data_for_narrator(registry):
    world = WorldState(world_id="w", rng=Rng(3).state)
    hero = warlock(registry)
    npc = ensure_patron(world, hero)
    data = patron_data(world, hero)
    assert data == {
        "id": npc.id, "name": npc.name, "kind": "неведомый покровитель",
        "appearance": data["appearance"], "attitude": 25, "status": "alive",
    }
    assert "голос в тенях" in data["appearance"]


def narrator_hero(registry, cfg, hero):
    import json

    from master_kit import make_bundle, make_ctx

    bundle = make_bundle(registry)
    bundle.heroes = [hero]
    ctx = make_ctx(registry, cfg, bundle=bundle)
    if hero.sheet.class_id == "warlock":
        ensure_patron(bundle.world, hero)
    request = PromptBuilder(app_cfg()).build(ctx, "Взываю к покровителю.", "explore")
    return json.loads(request.messages[0].content[0].text)["hero"]


def test_narrator_message_carries_the_patron(registry, cfg):
    data = narrator_hero(registry, cfg, warlock(registry))
    assert data["patron"]["kind"] == "неведомый покровитель"
    paladin = build_hero("paladin", 1, registry)
    assert "patron" not in narrator_hero(registry, cfg, paladin)
