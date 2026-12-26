# Шаг 262, П3а (docs/plan-262.md, решения 19 и 25): Monster.skills -- готовый бонус навыка из
# блока монстра (сейчас только stealth); источник -- Open5e API v2 srd-2024,
# сверка -- скрипт вне репо.
import pytest

from ai_dm.content.loader import ContentError, load_registry

MONSTER = """\
id: odd_orc
name: Странный орк
ac: 10
hp: 5
cr: 1/8
abilities: {{str: 10, dex: 10, con: 10, int: 10, wis: 10, cha: 10}}
{skills}"""


def write_monster(tmp_path, skills=""):
    path = tmp_path / "monsters" / "odd_orc.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(MONSTER.format(skills=skills), encoding="utf-8")
    return path


def test_goblin_warrior_has_stealth_from_the_source(registry):
    # Open5e API v2, srd-2024_goblin-warrior, skill_bonuses.stealth = 6 (запрос 2026-11-25)
    assert registry.get("monster", "goblin_warrior").skills["stealth"] == 6


def test_monster_without_skills_key_loads_with_empty_skills(tmp_path):
    write_monster(tmp_path)
    registry = load_registry([tmp_path])
    assert registry.get("monster", "odd_orc").skills == {}


def test_monster_with_stealth_loads(tmp_path):
    write_monster(tmp_path, "skills: {stealth: 4}\n")
    registry = load_registry([tmp_path])
    assert registry.get("monster", "odd_orc").skills == {"stealth": 4}


def test_unknown_skill_raises_content_error_with_the_path(tmp_path):
    path = write_monster(tmp_path, "skills: {lockpicking: 4}\n")
    with pytest.raises(ContentError) as exc:
        load_registry([tmp_path])
    assert str(path) in str(exc.value)


def test_all_66_srd_monsters_load(registry):
    # 32 + 10 зверей для Дикого облика (К5 П4) + Потусторонний скакун (К6 П3)
    # + 9 статблоков призывов (К9.6б) + 8 монстров ПО 3–5 (К10.2) + 3 монстра ПО 6–8 (К10.3)
    # + Адская гончая и два молодых дракона (К10.7)
    assert len(registry.all("monster")) == 66


def test_srd_monster_skills_are_integers(registry):
    for monster in registry.all("monster"):
        for skill, bonus in monster.skills.items():
            assert isinstance(bonus, int) and not isinstance(bonus, bool), (monster.id, skill)
