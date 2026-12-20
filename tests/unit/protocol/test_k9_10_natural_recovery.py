# К9.10 (docs/plan-k9.md, «К9.10 — критерии и тестовые сценарии», решения 24–25) вне боя:
#   * Естественное восстановление, каст: cast_spell с natural_recovery=true -- заклинание местности
#     без ячейки, кругом заклинания; один раз до длинного отдыха (пул `natural_recovery`);
#   * ячейки: короткий отдых сам возвращает ячейки (пул `natural_recovery_slots`), строка в логе;
#   * длинный отдых возвращает оба пула, короткий -- ни каст, ни ячейки второй раз.
import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)
from protocol_kit import ScriptedRng, make_ctx, req
from test_wizard_rest_cast import bundle_with, rest

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.protocol.apply import apply
from ai_dm.protocol.decision import Invalid

CAST_POOL = "natural_recovery"
SLOT_POOL = "natural_recovery_slots"
LAND = "circle_of_the_land_spells"


def druid(registry, level=6, land="land_arid"):
    hero = build_hero("druid", level, registry)
    hero.id = "hero"
    hero.sheet.feature_choices[LAND] = [land]
    return bundle_with(registry, hero)


def pools(bundle):
    return bundle.heroes[0].creature.resources


def slots(bundle):
    return {k: v.current for k, v in pools(bundle).items() if k.startswith("spell_slot:")}


def empty_slots(bundle):
    for name, pool in pools(bundle).items():
        if name.startswith("spell_slot:"):
            pool.current = 0


def go(registry, cfg, bundle, **fields):
    ctx = make_ctx(registry, cfg, rng=ScriptedRng(), bundle=bundle)
    return ctx, apply(ctx, req("cast_spell", **fields))


def natural(registry, cfg, bundle, spell_id="blur", **fields):
    # Размытый образ -- заклинание местности Пустыни, 2 круга, на себя
    data = {"spell_id": spell_id, "circle": 2, "target": "hero", "free": False} | fields
    return go(registry, cfg, bundle, natural_recovery=True, **data)


# --- Каст вне боя ---

def test_land_spell_is_cast_by_natural_recovery(registry, cfg):
    _, decision = natural(registry, cfg, druid(registry))
    assert not isinstance(decision, Invalid), decision


def test_natural_recovery_costs_no_slot_outside_combat(registry, cfg):
    bundle = druid(registry)
    before = slots(bundle)
    natural(registry, cfg, bundle)
    assert slots(bundle) == before


def test_natural_recovery_spends_the_charge_outside_combat(registry, cfg):
    bundle = druid(registry)
    natural(registry, cfg, bundle)
    assert pools(bundle)[CAST_POOL].current == 0
    assert pools(bundle)[SLOT_POOL].current == 1


def test_natural_recovery_is_logged_outside_combat(registry, cfg):
    _, decision = natural(registry, cfg, druid(registry))
    assert any("Естественное восстановление" in line for line in decision.log)


def test_second_natural_recovery_is_refused(registry, cfg):
    bundle = druid(registry)
    natural(registry, cfg, bundle)
    before = slots(bundle)
    _, decision = natural(registry, cfg, bundle)
    assert isinstance(decision, Invalid)
    assert slots(bundle) == before


def test_natural_recovery_refuses_an_ordinary_spell(registry, cfg):
    bundle = druid(registry)
    _, decision = natural(registry, cfg, bundle, spell_id="cure_wounds", circle=1)
    assert isinstance(decision, Invalid)
    assert pools(bundle)[CAST_POOL].current == 1


def test_natural_recovery_refuses_a_spell_of_another_land(registry, cfg):
    bundle = druid(registry)
    _, decision = natural(registry, cfg, bundle, spell_id="hold_person", target="hero")
    assert isinstance(decision, Invalid)
    assert pools(bundle)[CAST_POOL].current == 1


def test_natural_recovery_follows_a_land_changed_at_rest(registry, cfg):
    bundle = druid(registry, land="land_polar")
    _, decision = natural(registry, cfg, bundle, spell_id="blur")
    assert isinstance(decision, Invalid)


def test_natural_recovery_is_cast_on_the_spell_circle_only(registry, cfg):
    bundle = druid(registry)
    _, decision = natural(registry, cfg, bundle, circle=3)
    assert isinstance(decision, Invalid)
    assert pools(bundle)[CAST_POOL].current == 1


def test_druid_five_has_no_natural_recovery(registry, cfg):
    _, decision = natural(registry, cfg, druid(registry, level=5))
    assert isinstance(decision, Invalid)


def test_natural_recovery_flag_defaults_to_false(registry, cfg):
    request = req("cast_spell", spell_id="blur", circle=2, target="hero", free=False)
    assert request.natural_recovery is False


def test_ordinary_cast_does_not_spend_natural_recovery(registry, cfg):
    bundle = druid(registry)
    go(registry, cfg, bundle, spell_id="blur", circle=2, target="hero", free=False)
    assert pools(bundle)[CAST_POOL].current == 1


# --- Ячейки на коротком отдыхе ---

def test_short_rest_returns_the_slots(registry, cfg):
    bundle = druid(registry)
    empty_slots(bundle)
    rest(registry, cfg, bundle, kind="short")
    assert slots(bundle)["spell_slot:3"] == 1
    assert pools(bundle)[SLOT_POOL].current == 0


def test_short_rest_logs_the_recovery(registry, cfg):
    bundle = druid(registry)
    empty_slots(bundle)
    _, decision = rest(registry, cfg, bundle, kind="short")
    assert "Естественное восстановление: ячейка 3 круга" in decision.log


def test_short_rest_with_full_slots_keeps_the_pool(registry, cfg):
    bundle = druid(registry)
    rest(registry, cfg, bundle, kind="short")
    assert pools(bundle)[SLOT_POOL].current == 1


def test_second_short_rest_returns_no_more_slots(registry, cfg):
    bundle = druid(registry)
    empty_slots(bundle)
    rest(registry, cfg, bundle, kind="short")
    before = slots(bundle)
    rest(registry, cfg, bundle, kind="short")
    assert slots(bundle) == before


def test_short_rest_does_not_return_the_cast(registry, cfg):
    bundle = druid(registry)
    natural(registry, cfg, bundle)
    rest(registry, cfg, bundle, kind="short")
    assert pools(bundle)[CAST_POOL].current == 0


def test_short_rest_of_a_druid_five_returns_no_slots(registry, cfg):
    bundle = druid(registry, level=5)
    empty_slots(bundle)
    rest(registry, cfg, bundle, kind="short")
    assert sum(slots(bundle).values()) == 0


def test_long_rest_returns_both_pools(registry, cfg):
    bundle = druid(registry)
    natural(registry, cfg, bundle)
    empty_slots(bundle)
    rest(registry, cfg, bundle, kind="short")
    rest(registry, cfg, bundle, kind="long")
    assert pools(bundle)[CAST_POOL].current == 1
    assert pools(bundle)[SLOT_POOL].current == 1
