# К9.12 (docs/plan-k9.md, «К9.12 — критерии и тестовые сценарии», решения 5, 28, 29) вне боя:
#   * Связь с покровителем (колдун 9, пул `contact_patron`): cast_spell с contact_patron=true --
#     Связь с иным планом без ячейки, спасбросок Инт успешен сам; раз до длинного отдыха;
#     без флага -- обычный каст ячейкой;
#   * Стойкость исчадия (Исчадие 10): rest{resilience_swap: <fiendish_тип>} меняет выбранный тип
#     на коротком и длинном отдыхе (образец -- test_k8_10_tactics_swap.py); силовой и неверный
#     вариант -- Invalid до отдыха.
import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)
import pytest
from protocol_kit import ScriptedRng, dump, make_ctx, req
from test_wizard_rest_cast import bundle_with, rest

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Invalid
from ai_dm.rules.damage import apply_damage

POOL = "contact_patron"
KEY = "fiendish_resilience"
SPELL = "contact_other_plane"


def warlock(registry, level=9, choice=None):
    hero = build_hero("warlock", level, registry)
    hero.id = "hero"
    if choice is not None:
        hero.sheet.feature_choices[KEY] = [f"fiendish_{choice}"]
    return bundle_with(registry, hero)


def pools(bundle):
    return bundle.heroes[0].creature.resources


def slot5(bundle):
    # ячейки договора колдуна 9 -- пятого круга
    return pools(bundle)["pact_slot:5"].current


def go(registry, cfg, bundle, **fields):
    ctx = make_ctx(registry, cfg, rng=ScriptedRng(), bundle=bundle)
    return ctx, apply(ctx, req("cast_spell", **fields))


def contact(registry, cfg, bundle, spell_id=SPELL, **fields):
    data = {"spell_id": spell_id, "circle": 5, "target": "hero", "free": False} | fields
    return go(registry, cfg, bundle, contact_patron=True, **data)


# --- Связь с покровителем ---

def test_contact_is_cast_by_the_feature(registry, cfg):
    _, decision = contact(registry, cfg, warlock(registry))
    assert not isinstance(decision, Invalid), decision


def test_contact_costs_no_slot(registry, cfg):
    bundle = warlock(registry)
    before = slot5(bundle)
    contact(registry, cfg, bundle)
    assert slot5(bundle) == before


def test_contact_spends_the_charge(registry, cfg):
    bundle = warlock(registry)
    contact(registry, cfg, bundle)
    assert pools(bundle)[POOL].current == 0


def test_contact_is_logged_with_the_automatic_save(registry, cfg):
    _, decision = contact(registry, cfg, warlock(registry))
    text = "\n".join(decision.log)
    assert "Связь с покровителем" in text
    assert "Связь с иным планом" in text
    assert "спасбросок Инт" in text


def test_second_contact_is_refused_and_changes_nothing(registry, cfg):
    bundle = warlock(registry)
    contact(registry, cfg, bundle)
    before = slot5(bundle)
    _, decision = contact(registry, cfg, bundle)
    assert isinstance(decision, Invalid)
    assert decision.code == "no_contact_patron"
    assert slot5(bundle) == before
    assert pools(bundle)[POOL].current == 0


def test_contact_refuses_another_spell(registry, cfg):
    bundle = warlock(registry)
    _, decision = contact(registry, cfg, bundle, spell_id="hex", circle=1)
    assert isinstance(decision, Invalid)
    assert decision.code == "bad_spell"
    assert pools(bundle)[POOL].current == 1


def test_contact_refuses_another_circle(registry, cfg):
    bundle = warlock(registry)
    _, decision = contact(registry, cfg, bundle, circle=6)
    assert isinstance(decision, Invalid)
    assert decision.code == "bad_circle"
    assert pools(bundle)[POOL].current == 1


def test_contact_log_has_the_exact_phrase(registry, cfg):
    _, decision = contact(registry, cfg, warlock(registry))
    assert any("без ячейки, спасбросок Инт успешен сам" in line for line in decision.log)


def test_warlock_eight_has_no_contact(registry, cfg):
    _, decision = contact(registry, cfg, warlock(registry, level=8))
    assert isinstance(decision, Invalid)
    assert decision.code == "no_feature"


def test_contact_of_any_patron_is_cast(registry, cfg):
    bundle = warlock(registry)
    bundle.heroes[0].sheet.primary.subclass_id = None
    _, decision = contact(registry, cfg, bundle)
    assert not isinstance(decision, Invalid), decision


def test_contact_flag_defaults_to_false():
    request = req("cast_spell", spell_id=SPELL, circle=5, target="hero", free=False)
    assert request.contact_patron is False


def test_ordinary_cast_does_not_spend_the_charge(registry, cfg):
    bundle = warlock(registry)
    go(registry, cfg, bundle, spell_id=SPELL, circle=5, target="hero", free=False)
    assert pools(bundle)[POOL].current == 1


def test_ordinary_cast_spends_a_slot(registry, cfg):
    bundle = warlock(registry)
    before = slot5(bundle)
    _, decision = go(registry, cfg, bundle, spell_id=SPELL, circle=5, target="hero", free=False)
    assert not isinstance(decision, Invalid), decision
    assert slot5(bundle) == before - 1


def test_after_the_charge_the_cast_uses_a_slot(registry, cfg):
    bundle = warlock(registry)
    contact(registry, cfg, bundle)
    before = slot5(bundle)
    _, decision = go(registry, cfg, bundle, spell_id=SPELL, circle=5, target="hero", free=False)
    assert not isinstance(decision, Invalid), decision
    assert slot5(bundle) == before - 1


def test_short_rest_does_not_return_the_contact(registry, cfg):
    bundle = warlock(registry)
    contact(registry, cfg, bundle)
    rest(registry, cfg, bundle, kind="short")
    assert pools(bundle)[POOL].current == 0


def test_long_rest_returns_the_contact(registry, cfg):
    bundle = warlock(registry)
    contact(registry, cfg, bundle)
    rest(registry, cfg, bundle, kind="long")
    assert pools(bundle)[POOL].current == 1


# --- Стойкость исчадия: смена типа на отдыхе ---

def choice(bundle):
    return bundle.heroes[0].sheet.feature_choices[KEY]


@pytest.mark.parametrize("kind", ["short", "long"])
def test_rest_with_resilience_swap_is_accepted(registry, cfg, kind):
    bundle = warlock(registry, 10, "fire")
    _, decision = rest(registry, cfg, bundle, kind=kind, resilience_swap="fiendish_cold")
    assert decision.status == "accepted"


@pytest.mark.parametrize("kind", ["short", "long"])
def test_resilience_choice_is_replaced(registry, cfg, kind):
    bundle = warlock(registry, 10, "fire")
    rest(registry, cfg, bundle, kind=kind, resilience_swap="fiendish_cold")
    assert choice(bundle) == ["fiendish_cold"]


@pytest.mark.parametrize("kind", ["short", "long"])
def test_resilience_log_line_and_result(registry, cfg, kind):
    bundle = warlock(registry, 10, "fire")
    _, decision = rest(registry, cfg, bundle, kind=kind, resilience_swap="fiendish_cold")
    line = next(s for s in decision.log if s.startswith("Стойкость исчадия:"))
    assert "(было:" in line
    assert decision.result["resilience"] == "fiendish_cold"


def test_the_resistance_follows_the_swap(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    rest(registry, cfg, bundle, kind="short", resilience_swap="fiendish_cold")
    hero = bundle.heroes[0]
    assert apply_damage(hero, 10, "cold", registry).final == 5
    assert apply_damage(hero, 10, "fire", registry).final == 10


def test_empty_resilience_swap_changes_nothing(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    _, decision = rest(registry, cfg, bundle, kind="short", resilience_swap="")
    assert "resilience" not in decision.result
    assert choice(bundle) == ["fiendish_fire"]
    assert not any("Стойкость исчадия" in line for line in decision.log)


def test_rest_without_resilience_swap_changes_nothing(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    _, decision = rest(registry, cfg, bundle, kind="long")
    assert "resilience" not in decision.result
    assert choice(bundle) == ["fiendish_fire"]


def test_rest_without_resilience_swap_works_for_a_non_fiend(registry, cfg):
    _, decision = rest(registry, cfg, warlock(registry, 9), kind="long")
    assert decision.status == "accepted"


def test_force_swap_is_invalid_and_leaves_the_bundle_unchanged(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    before = bundle.model_dump_json()
    ctx, decision = rest(registry, cfg, bundle, kind="short", resilience_swap="fiendish_force")
    assert isinstance(decision, Invalid)
    assert decision.code == "unknown_option"
    assert dump(ctx) == before
    assert choice(bundle) == ["fiendish_fire"]


def test_unknown_swap_is_invalid_with_the_allowed_ids(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    before = bundle.model_dump_json()
    ctx, decision = rest(registry, cfg, bundle, resilience_swap="foo")
    assert isinstance(decision, Invalid)
    assert decision.code == "unknown_option"
    assert "fiendish_cold" in decision.message
    assert dump(ctx) == before


def test_same_swap_is_invalid(registry, cfg):
    bundle = warlock(registry, 10, "fire")
    before = bundle.model_dump_json()
    ctx, decision = rest(registry, cfg, bundle, resilience_swap="fiendish_fire")
    assert isinstance(decision, Invalid)
    assert decision.code == "same_option"
    assert dump(ctx) == before


def test_warlock_nine_swap_is_no_feature(registry, cfg):
    bundle = warlock(registry, 9)
    before = bundle.model_dump_json()
    ctx, decision = rest(registry, cfg, bundle, resilience_swap="fiendish_cold")
    assert isinstance(decision, Invalid)
    assert decision.code == "no_feature"
    assert dump(ctx) == before


def test_swap_without_a_recorded_choice_is_no_choice(registry, cfg):
    bundle = warlock(registry, 10)
    bundle.heroes[0].sheet.feature_choices.pop(KEY, None)
    _, decision = rest(registry, cfg, bundle, resilience_swap="fiendish_cold")
    assert isinstance(decision, Invalid)
    assert decision.code == "no_choice"


def test_a_bad_swap_cancels_the_whole_rest(registry, cfg):
    # плохая смена отменяет весь отдых: часы не двигаются
    bundle = warlock(registry, 10, "fire")
    start = bundle.world.clock.now_s
    rest(registry, cfg, bundle, kind="short", resilience_swap="fiendish_force")
    assert bundle.world.clock.now_s == start
