# К-мульти, КМ13 (docs/plan-k-multi.md): лист мультиклассового героя -- заголовок
#   «воин 3 (Чемпион) / плут 2», умения группами по классам без повторов, спасброски стартового
#   класса, заклинания блоком на класс со своим лимитом, ячейки договора своей строкой;
#   одноклассовый -- как раньше.
from protocol_kit import fighter_choices

from ai_dm.game.sheet_text import (
    classes_text,
    description_lines,
    feature_groups,
    sheet_stat_lines,
    slots_lines,
    spell_entry_lines,
    spell_names,
    spells_lines,
    title_line,
)
from ai_dm.rules.builder import build_character
from ai_dm.state.hero import ClassLevel


def fighter_rogue(registry):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [
        ClassLevel(class_id="fighter", level=3, subclass_id="champion"),
        ClassLevel(class_id="rogue", level=2),
    ]
    hero.sheet.level_history = ["fighter"] * 3 + ["rogue"] * 2
    return hero


def warlock_wizard(registry):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [
        ClassLevel(class_id="warlock", level=3), ClassLevel(class_id="wizard", level=2),
    ]
    hero.sheet.level_history = ["warlock"] * 3 + ["wizard"] * 2
    hero.sheet.abilities.update({"cha": 16, "int": 14})
    hero.sheet.spells_known = {
        "warlock": ["eldritch_blast", "hex"], "wizard": ["fire_bolt", "magic_missile", "sleep"],
    }
    hero.sheet.spells_prepared = {"wizard": ["magic_missile"]}
    return hero


def test_classes_text_with_and_without_subclass(registry):
    hero = fighter_rogue(registry)
    assert classes_text(hero, registry) == "воин 3 (Чемпион) / плут 2"
    assert classes_text(hero, registry, subclasses=False) == "воин 3 / плут 2"


def test_title_line_lists_classes_and_total_level(registry):
    line = title_line(fighter_rogue(registry), registry)
    assert ", воин 3 (Чемпион) / плут 2, 5 ур., опыт " in line


def test_title_line_single_class_unchanged(registry):
    hero = build_character(fighter_choices("hero"), registry)
    assert ", воин 1 ур., опыт 0/300" in title_line(hero, registry)


def test_feature_groups_by_class_without_repeats(registry):
    groups = feature_groups(fighter_rogue(registry), registry)
    titles = [title for title, _ids in groups]
    assert titles[:3] == ["Воин", "Чемпион", "Плут"]
    fighter, rogue = groups[0][1], groups[2][1]
    assert "sneak_attack" in rogue and "sneak_attack" not in fighter
    assert "second_wind" in fighter
    shared = (set(fighter) & set(rogue)) - {"ability_score_improvement", "expertise"}
    assert not shared


def test_rogue_features_by_rogue_level(registry):
    rogue = dict(feature_groups(fighter_rogue(registry), registry))["Плут"]
    allowed = {r.feature for r in registry.get("class", "rogue").features if r.level <= 2}
    assert set(rogue) <= allowed
    assert "cunning_action" in rogue


def test_saving_throws_of_starting_class(registry):
    lines = sheet_stat_lines(fighter_rogue(registry), registry, 200)
    saves = next(line for line in lines if line.startswith("Спасброски:"))
    assert "★Сил" in saves and "★Тел" in saves
    assert "★Лов" not in saves and "★Инт" not in saves


def test_pact_slots_own_line_beside_regular(registry):
    lines = slots_lines(warlock_wizard(registry), registry)
    assert lines == ["1 круг: ●●● (3/3)", "Ячейки договора (2 круг) 2/2"]


def test_spells_block_per_class_with_own_limit(registry):
    lines = spells_lines(warlock_wizard(registry), registry, 200, with_description=False)
    warlock, wizard = lines.index("Колдун:"), lines.index("Волшебник:")
    assert warlock < wizard
    own = lines[warlock:wizard]
    assert any("Мистический заряд" in line for line in own)
    assert not any("Огненный снаряд" in line for line in own)
    rest = lines[wizard:]
    assert "Подготовлено (1/5):" in rest
    assert any(line.startswith("Книга заклинаний (2)") for line in rest)


def test_wizard_block_lists_prepared_not_the_whole_book(registry):
    lines = spells_lines(warlock_wizard(registry), registry, 200, with_description=False)
    assert not any(line.startswith("  Усыпление (") for line in lines)
    assert any(line.startswith("  Волшебная стрела (") for line in lines)
    assert any(line.startswith("  Огненный снаряд (") for line in lines)


def test_spells_without_description_have_no_description_lines(registry):
    lines = spells_lines(warlock_wizard(registry), registry, 200, with_description=False)
    assert not any(line.startswith("    ") for line in lines)


def test_spells_with_description_put_it_under_the_entry(registry):
    lines = spells_lines(warlock_wizard(registry), registry, 200, with_description=True)
    head = next(i for i, line in enumerate(lines) if line.startswith("  Волшебная стрела ("))
    text = registry.get("spell", "magic_missile").description
    assert lines[head + 1:head + 1 + len(description_lines(text, 200))] == (
        description_lines(text, 200)
    )


def test_spell_entry_lines_unknown_spell_is_bare_name():
    assert spell_entry_lines("mystery", None, 80, True) == ["  mystery"]


def test_spell_entry_lines_description_follows_header(registry):
    spell = registry.get("spell", "magic_missile")
    lines = spell_entry_lines(spell.name, spell, 80, True)
    assert lines[0].startswith(f"  {spell.name} (")
    assert lines[1:] == description_lines(spell.description, 80)
    assert spell_entry_lines(spell.name, spell, 80, False) == lines[:1]


def test_spell_names_from_all_classes(registry):
    names = spell_names(warlock_wizard(registry), registry)
    assert "Мистический заряд" in names and "Волшебная стрела" in names


def test_single_caster_has_no_class_header(registry):
    hero = warlock_wizard(registry)
    hero.sheet.classes = [ClassLevel(class_id="fighter", level=1), ClassLevel(class_id="wizard",
                                                                              level=2)]
    hero.sheet.level_history = ["fighter", "wizard", "wizard"]
    lines = spells_lines(hero, registry, 200, with_description=False)
    assert "Волшебник:" not in lines and "Воин:" not in lines
    assert "Подготовлено (1/5):" in lines


def test_no_caster_classes(registry):
    assert spells_lines(fighter_rogue(registry), registry, 200) == ["Заклинаний нет."]
