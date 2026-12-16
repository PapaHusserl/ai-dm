# К9.3 (docs/plan-k9.md): заклинание 4-5 круга без механики вне боя тратит ячейку своего круга
# и отдаёт рассказчику effect_text.
import pytest
from test_wizard_rest_cast import cast, wizard_bundle


@pytest.mark.parametrize("spell_id, circle", [("arcane_eye", 4), ("passwall", 5)])
def test_cast_spends_a_slot_and_returns_effect_text(registry, cfg, spell_id, circle):
    bundle = wizard_bundle(registry, level=9)
    bundle.heroes[0].sheet.prepared_of().append(spell_id)
    pool = bundle.heroes[0].creature.resources[f"spell_slot:{circle}"]
    before = pool.current
    _, d = cast(registry, cfg, bundle, spell_id)
    assert pool.current == before - 1
    assert d.result["effect"] == registry.get("spell", spell_id).effect_text
