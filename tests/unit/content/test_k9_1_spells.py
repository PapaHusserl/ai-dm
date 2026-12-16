# К9.1 (docs/plan-k9.md): четыре заклинания 4-го круга с готовым видом -- круг, классы по open5e
# srd-2024, вид для меню боя.
import pytest

from ai_dm.rules.spellcasting import spell_kind

EXPECTED = {
    "blight": ({"druid", "sorcerer", "warlock", "wizard"}, "save"),
    "charm_monster": ({"bard", "druid", "sorcerer", "warlock", "wizard"}, "condition"),
    "conjure_woodland_beings": ({"druid", "ranger"}, "aura"),
    "dimension_door": ({"bard", "sorcerer", "warlock", "wizard"}, "teleport"),
}


@pytest.mark.parametrize("spell_id", sorted(EXPECTED))
def test_fourth_circle_spell(registry, spell_id):
    spell = registry.get("spell", spell_id)
    classes, kind = EXPECTED[spell_id]
    assert spell.level == 4
    assert set(spell.classes) == classes
    assert spell_kind(spell) == kind
    assert spell.upcast is not None or spell_id == "dimension_door"
