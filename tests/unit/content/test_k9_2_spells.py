# К9.2 (docs/plan-k9.md): шесть заклинаний 5-го круга с готовым видом -- круг, классы по open5e
# srd-2024, вид для меню боя.
import pytest

from ai_dm.rules.spellcasting import spell_kind

EXPECTED = {
    "cone_of_cold": ({"druid", "sorcerer", "wizard"}, "area"),
    "mass_cure_wounds": ({"bard", "cleric", "druid"}, "heal"),
    "hold_monster": ({"bard", "sorcerer", "warlock", "wizard"}, "condition"),
    "cloudkill": ({"sorcerer", "wizard"}, "summon"),
    "insect_plague": ({"cleric", "druid", "sorcerer"}, "summon"),
    "arcane_hand": ({"sorcerer", "wizard"}, "summon"),
}


@pytest.mark.parametrize("spell_id", sorted(EXPECTED))
def test_fifth_circle_spell(registry, spell_id):
    spell = registry.get("spell", spell_id)
    classes, kind = EXPECTED[spell_id]
    assert spell.level == 5
    assert set(spell.classes) == classes
    assert spell_kind(spell) == kind
    assert spell.upcast is not None


def test_hold_monster_takes_any_creature(registry):
    assert not registry.get("spell", "hold_monster").target_types
