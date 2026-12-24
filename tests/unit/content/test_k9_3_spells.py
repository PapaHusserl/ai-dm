# К9.3 (docs/plan-k9.md): 28 заклинаний 4-5 круга без механики -- вид utility, effect_text своими
# словами, круг, классы, концентрация и ритуал по open5e srd-2024.
import pytest

from ai_dm.rules.spellcasting import spell_kind

FOURTH = {
    "arcane_eye": "wizard",
    "control_water": "cleric druid wizard",
    "divination": "cleric druid wizard",
    "fabricate": "wizard",
    "hallucinatory_terrain": "bard druid warlock wizard",
    "locate_creature": "bard cleric druid paladin ranger wizard",
    "private_sanctum": "wizard",
    "secret_chest": "wizard",
    "stone_shape": "cleric druid wizard",
}
FIFTH = {
    "awaken": "bard druid",
    "commune": "cleric",
    "commune_with_nature": "druid ranger",
    "contact_other_plane": "warlock wizard",
    "creation": "sorcerer wizard",
    "dream": "bard warlock wizard",
    "geas": "bard cleric druid paladin wizard",
    "hallow": "cleric",
    "legend_lore": "bard cleric wizard",
    "mislead": "bard warlock wizard",
    "modify_memory": "bard wizard",
    "passwall": "wizard",
    "planar_binding": "bard cleric druid warlock wizard",
    "reincarnate": "druid",
    "scrying": "bard cleric druid warlock wizard",
    "seeming": "bard sorcerer wizard",
    "telepathic_bond": "bard wizard",
    "teleportation_circle": "bard sorcerer warlock wizard",
    "tree_stride": "druid ranger",
}
EXPECTED = {**{k: (4, v) for k, v in FOURTH.items()}, **{k: (5, v) for k, v in FIFTH.items()}}
RITUALS = {"divination", "commune", "commune_with_nature", "contact_other_plane", "telepathic_bond"}
CONCENTRATION = {"arcane_eye", "control_water", "locate_creature", "mislead", "modify_memory",
                 "scrying", "tree_stride"}


def test_twenty_eight_spells():
    assert len(EXPECTED) == 28


@pytest.mark.parametrize("spell_id", sorted(EXPECTED))
def test_utility_spell(registry, spell_id):
    spell = registry.get("spell", spell_id)
    level, classes = EXPECTED[spell_id]
    assert spell.level == level
    assert set(spell.classes) == set(classes.split())
    assert spell_kind(spell) == "utility"
    assert spell.effect_text
    assert spell.ritual == (spell_id in RITUALS)
    assert spell.concentration == (spell_id in CONCENTRATION)


@pytest.mark.parametrize("spell_id, casting_time", [
    ("awaken", "8h"), ("hallow", "24h"), ("planar_binding", "1h"), ("reincarnate", "1h"),
    ("arcane_eye", "action"), ("scrying", "10m"),
])
def test_casting_time(registry, spell_id, casting_time):
    assert registry.get("spell", spell_id).casting_time == casting_time


def test_geas_lasts_thirty_days(registry):
    assert registry.get("spell", "geas").duration_s == 30 * 86400
