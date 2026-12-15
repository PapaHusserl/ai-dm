# Шаг К8.10 (docs/plan-k8.md, «Тестовые сценарии» К8.10, п. 6-7, решение 19): смена Тактики
# защиты охотника на отдыхе (образец -- test_apply_rest_prey.py).
#   rest{kind: short | long, tactics_swap: <id варианта>} -- смена
#   feature_choices["defensive_tactics"] на escape_the_horde / multiattack_defense: отдых
#   применён, лог «Тактика защиты: <новое>
#   (было: <старое>)», result["tactics"] == id нового варианта; "" -- без смены (в запросе None,
#   в result нет ключа);
#   проверки до отдыха (Invalid, бандл байт-в-байт прежний): no_feature, unknown_option
#   (в message допустимые), same_option, no_choice; герой на 0 HP -- rest_impossible;
#   работает вместе с prey_swap (плохая смена любой из двух отменяет обе).
#   Грей: следопыт 3 ур.; тест делает его охотником 7 ур. (subclass hunter) с выбранной Тактикой.
from pathlib import Path

import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)
import pytest
from protocol_kit import dump, make_ctx, req

from ai_dm.campaign.loader import load_pack, pack_content_dir
from ai_dm.content.loader import load_registry
from ai_dm.game.starter import new_world_from_pack
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Invalid
from ai_dm.protocol.requests import Rest, parse_request
from ai_dm.protocol.schema import tool_defs
from ai_dm.rules.derived import hero_feature_ids

DRAGON = Path(__file__).resolve().parents[3] / "campaigns" / "drunk_dragon"
NARRATOR_RULES = (
    Path(__file__).parents[3] / "src" / "ai_dm" / "master" / "prompts" / "narrator_rules.md"
)
KEY = "defensive_tactics"
ESCAPE = "escape_the_horde"
MULTI = "multiattack_defense"


@pytest.fixture
def dragon(cfg):
    registry = load_registry([pack_content_dir(DRAGON)])
    bundle = new_world_from_pack(
        registry, cfg, load_pack(DRAGON, registry), hero="grey", seed=1, world_id="w1",
        saved_at="2026-01-01T00:00:00",
    )
    return registry, bundle


def hunter(bundle, tactics=ESCAPE, level=7):
    sheet = bundle.heroes[0].sheet
    sheet.primary.subclass_id = "hunter"
    sheet.primary.level = level
    sheet.feature_choices = {"hunters_prey": ["colossus_slayer"], KEY: [tactics]}
    return bundle.heroes[0]


def rest(registry, cfg, bundle, kind="long", **fields):
    ctx = make_ctx(registry, cfg, bundle=bundle)
    return ctx, apply(ctx, req("rest", kind=kind, **fields))


def tactics(bundle):
    return bundle.heroes[0].sheet.feature_choices[KEY]


# --- успех ---

@pytest.mark.parametrize("kind", ["short", "long"])
def test_rest_with_tactics_swap_is_accepted(dragon, cfg, kind):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, kind=kind, tactics_swap=MULTI)
    assert d.status == "accepted"


@pytest.mark.parametrize("kind", ["short", "long"])
def test_tactics_choice_is_replaced(dragon, cfg, kind):
    registry, bundle = dragon
    hunter(bundle)
    rest(registry, cfg, bundle, kind=kind, tactics_swap=MULTI)
    assert tactics(bundle) == [MULTI]


def test_swap_back_to_escape_the_horde(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle, MULTI)
    rest(registry, cfg, bundle, kind="short", tactics_swap=ESCAPE)
    assert tactics(bundle) == [ESCAPE]


@pytest.mark.parametrize("kind", ["short", "long"])
def test_tactics_log_line_names_new_and_old(dragon, cfg, kind):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, kind=kind, tactics_swap=MULTI)
    assert "Тактика защиты: Защита от мультиатаки (было: Ускользание от орды)" in d.log


def test_tactics_log_line_for_the_reverse_swap(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle, MULTI)
    ctx, d = rest(registry, cfg, bundle, tactics_swap=ESCAPE)
    assert "Тактика защиты: Ускользание от орды (было: Защита от мультиатаки)" in d.log


@pytest.mark.parametrize("kind", ["short", "long"])
def test_tactics_result_has_the_new_option(dragon, cfg, kind):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, kind=kind, tactics_swap=MULTI)
    assert d.result["tactics"] == MULTI


def test_tactics_swap_still_restores_hp_on_a_long_rest(dragon, cfg):
    registry, bundle = dragon
    hero = hunter(bundle)
    hero.creature.hp_current = 5
    rest(registry, cfg, bundle, tactics_swap=MULTI)
    assert hero.creature.hp_current == hero.creature.hp_max


def test_tactics_swap_still_advances_the_clock_on_a_short_rest(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    start = bundle.world.clock.now_s
    rest(registry, cfg, bundle, kind="short", tactics_swap=MULTI)
    assert bundle.world.clock.now_s == start + cfg.time.short_rest_s


def test_new_option_is_in_hero_features_after_the_swap(dragon, cfg):
    registry, bundle = dragon
    hero = hunter(bundle)
    assert KEY in hero_feature_ids(hero, registry)
    rest(registry, cfg, bundle, kind="short", tactics_swap=MULTI)
    assert hero.sheet.feature_choices[KEY] == [MULTI]


# --- без смены ---

def test_empty_tactics_swap_is_the_same_as_none(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap="")
    assert "tactics" not in d.result
    assert tactics(bundle) == [ESCAPE]
    assert not any("Тактика защиты" in line for line in d.log)


def test_rest_without_tactics_swap_changes_nothing(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, kind="short")
    assert "tactics" not in d.result
    assert tactics(bundle) == [ESCAPE]


def test_rest_without_tactics_swap_works_for_a_non_hunter(dragon, cfg):
    registry, bundle = dragon
    ctx, d = rest(registry, cfg, bundle)
    assert d.status == "accepted"
    assert "tactics" not in d.result


# --- отказы до отдыха ---

def test_same_option_is_invalid(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap=ESCAPE)
    assert isinstance(d, Invalid)
    assert d.code == "same_option"


def test_same_option_leaves_the_bundle_byte_for_byte_unchanged(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    bundle.heroes[0].creature.hp_current = 5
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap=ESCAPE)
    assert dump(ctx) == before


def test_unknown_option_is_invalid_with_the_allowed_ids(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap="foo")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_option"
    assert ESCAPE in d.message
    assert MULTI in d.message


def test_unknown_option_leaves_the_bundle_unchanged_and_the_clock_still(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    bundle.heroes[0].creature.hp_current = 5
    start = bundle.world.clock.now_s
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, kind="short", tactics_swap="foo")
    assert dump(ctx) == before
    assert bundle.world.clock.now_s == start


def test_option_of_another_feature_is_unknown(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap="horde_breaker")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_option"


def test_hunter_before_level_seven_is_invalid_no_feature(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle, level=6)
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI)
    assert isinstance(d, Invalid)
    assert d.code == "no_feature"
    assert dump(ctx) == before


def test_hero_without_the_feature_is_invalid_no_feature(dragon, cfg):
    registry, bundle = dragon
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI)
    assert isinstance(d, Invalid)
    assert d.code == "no_feature"
    assert dump(ctx) == before


@pytest.mark.parametrize("kind", ["short", "long"])
def test_swap_without_a_recorded_choice_is_invalid_no_choice(dragon, cfg, kind):
    registry, bundle = dragon
    hunter(bundle)
    bundle.heroes[0].sheet.feature_choices = {}
    ctx, d = rest(registry, cfg, bundle, kind=kind, tactics_swap=MULTI)
    assert isinstance(d, Invalid)
    assert d.code == "no_choice"


def test_swap_at_zero_hp_is_rest_impossible_and_tactics_stay(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    bundle.heroes[0].creature.hp_current = 0
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI)
    assert isinstance(d, Invalid)
    assert d.code == "rest_impossible"
    assert dump(ctx) == before
    assert tactics(bundle) == [ESCAPE]


# --- вместе с prey_swap ---

def test_tactics_and_prey_swaps_work_together(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI, prey_swap="horde_breaker")
    assert d.status == "accepted"
    assert tactics(bundle) == [MULTI]
    assert bundle.heroes[0].sheet.feature_choices["hunters_prey"] == ["horde_breaker"]
    assert d.result["tactics"] == MULTI
    assert d.result["prey"] == "horde_breaker"


def test_both_log_lines_are_present(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI, prey_swap="horde_breaker")
    assert any(line.startswith("Тактика защиты:") for line in d.log)
    assert any(line.startswith("Добыча охотника:") for line in d.log)


def test_bad_prey_swap_cancels_the_tactics_swap(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap=MULTI, prey_swap="foo")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_option"
    assert dump(ctx) == before
    assert tactics(bundle) == [ESCAPE]


def test_bad_tactics_swap_cancels_the_prey_swap(dragon, cfg):
    registry, bundle = dragon
    hunter(bundle)
    before = bundle.model_dump_json()
    ctx, d = rest(registry, cfg, bundle, tactics_swap="foo", prey_swap="horde_breaker")
    assert isinstance(d, Invalid)
    assert d.code == "unknown_option"
    assert dump(ctx) == before


# --- запрос и описания (п. 7) ---

def test_rest_without_tactics_swap_has_none():
    assert parse_request({"type": "rest", "kind": "long"}).tactics_swap is None


def test_rest_with_empty_tactics_swap_has_none():
    assert parse_request({"type": "rest", "kind": "short", "tactics_swap": ""}).tactics_swap is None


def test_rest_tactics_swap_keeps_the_option_id():
    data = {"type": "rest", "kind": "short", "tactics_swap": MULTI}
    assert parse_request(data).tactics_swap == MULTI


def test_rest_schema_has_a_required_string_tactics_swap():
    schema_of = tool_defs(["rest"])[0]["input_schema"]
    assert schema_of["properties"]["tactics_swap"]["type"] == "string"
    assert "tactics_swap" in schema_of["required"]
    assert schema_of["properties"]["tactics_swap"]["description"] != ""


def test_rest_tactics_swap_description_names_both_options():
    prop = tool_defs(["rest"])[0]["input_schema"]["properties"]["tactics_swap"]
    assert ESCAPE in prop["description"]
    assert MULTI in prop["description"]


def test_rest_neutral_has_an_empty_tactics_swap():
    assert Rest.NEUTRAL["tactics_swap"] == ""


def test_narrator_rules_name_both_tactics_options():
    text = NARRATOR_RULES.read_text(encoding="utf-8")
    assert ESCAPE in text
    assert MULTI in text
