# Шаг К8.11 (docs/plan-k8.md, «Тестовые сценарии» К8.11): долги выбора -- правила.
#   * styles_owed(hero, registry) -> int: боевых стилей в feats меньше, чем дают fighting_style
#     классов и additional_fighting_style подклассов (до их уровней); нужен Чемпион 7+;
#   * tactics_owed(hero, registry) -> bool: Охотник 7+ без feature_choices["defensive_tactics"];
#   * catchup_options(hero, registry, key): "fighting_style" -- стили воина без взятых
#     (независимо от sheet.leveled), "defensive_tactics" -- оба варианта Тактики защиты.
from test_k8_10_hunter_rules import hunter_at

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.progression import level_up


def champion_with(registry, styles):
    # Чемпион 7, стили в feats -- ровно перечисленные
    hero = build_hero("fighter", 7, registry)
    hero.sheet.feats = [
        f for f in hero.sheet.feats if registry.get("feat", f).category != "fighting_style"
    ] + list(styles)
    return hero


def test_styles_owed_is_one_for_champion_seven_with_one_style(registry):
    from ai_dm.rules.progression import styles_owed

    assert styles_owed(champion_with(registry, ["defense"]), registry) == 1


def test_styles_owed_is_zero_for_champion_seven_with_two_styles(registry):
    from ai_dm.rules.progression import styles_owed

    assert styles_owed(champion_with(registry, ["defense", "archery"]), registry) == 0


def test_styles_owed_is_zero_for_champion_six(registry):
    from ai_dm.rules.progression import styles_owed

    assert styles_owed(build_hero("fighter", 6, registry), registry) == 0


def test_styles_owed_is_zero_for_other_subclass_fighter_seven(registry):
    from ai_dm.rules.progression import styles_owed

    hero = champion_with(registry, ["defense"])
    hero.sheet.primary.subclass_id = "battle_master"
    assert styles_owed(hero, registry) == 0


def test_styles_owed_is_zero_not_negative_with_too_many_styles(registry):
    from ai_dm.rules.progression import styles_owed

    hero = champion_with(registry, ["defense", "archery", "great_weapon_fighting"])
    assert styles_owed(hero, registry) == 0


def test_catchup_style_options_are_only_for_fighters(registry):
    from ai_dm.rules.progression import catchup_options

    options = catchup_options(champion_with(registry, []), registry, "fighting_style")
    assert {"defense", "archery"} <= set(options)
    assert not {"druidic_warrior", "blessed_warrior"} & set(options)


def test_tactics_owed_for_hunter_seven_without_tactics(registry):
    from ai_dm.rules.progression import tactics_owed

    hero = hunter_at(7, registry)
    hero.sheet.feature_choices.pop("defensive_tactics")
    assert tactics_owed(hero, registry) is True


def test_tactics_not_owed_with_tactics(registry):
    from ai_dm.rules.progression import tactics_owed

    assert tactics_owed(hunter_at(7, registry), registry) is False


def test_tactics_not_owed_for_hunter_six(registry):
    from ai_dm.rules.progression import tactics_owed

    assert tactics_owed(hunter_at(6, registry), registry) is False


def test_tactics_not_owed_for_beast_master_eleven(registry):
    from ai_dm.rules.progression import tactics_owed

    assert tactics_owed(build_hero("ranger", 11, registry), registry) is False


def test_catchup_style_options_skip_taken_ones(registry):
    from ai_dm.rules.progression import catchup_options

    options = catchup_options(champion_with(registry, ["defense"]), registry, "fighting_style")
    assert options
    assert "defense" not in options


def test_catchup_style_options_are_fighting_styles(registry):
    from ai_dm.rules.progression import catchup_options

    options = catchup_options(champion_with(registry, ["defense"]), registry, "fighting_style")
    assert all(registry.get("feat", o).category == "fighting_style" for o in options)


def test_catchup_style_options_ignore_leveled_class(registry):
    # мультикласс: последний повышенный класс -- следопыт, стили всё равно воина
    from ai_dm.rules.progression import catchup_options

    hero = build_hero("fighter", 6, registry)
    level_up(hero, registry)
    plain = catchup_options(hero, registry, "fighting_style")
    level_up(hero, registry, class_id="ranger")
    assert catchup_options(hero, registry, "fighting_style") == plain


def test_catchup_tactics_options_are_both_variants(registry):
    from ai_dm.rules.progression import catchup_options

    hero = hunter_at(7, registry)
    hero.sheet.feature_choices.pop("defensive_tactics")
    options = catchup_options(hero, registry, "defensive_tactics")
    assert set(options) == {"escape_the_horde", "multiattack_defense"}
