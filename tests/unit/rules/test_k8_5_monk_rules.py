# Шаг К8.5 (docs/plan-k8.md, «Тестовые сценарии» К8.5): монах 6-10, правила вне боя.
#   * умения в данных: Мощные удары (6), Уклонение (7, общее с плутом), Акробатическое
#     движение (9), Самовосстановление (10); Движение без доспехов: поле эффекта value_by_level
#     {2: 10, 6: 15, 10: 20} (образец max_by_level);
#   * rules/evasion.scale(creature, registry, ability, total, saved, half_on_success) -> int:
#     Уклонение при спасброске Лов -- успех 0, провал половина (вниз); не действует при
#     недееспособности, при другой характеристике и у монаха 6;
#   * ловушка вне боя (protocol/handlers/hazard.py) учитывает Уклонение.
# Допущение доебы: первый аргумент scale -- герой (HeroState): умения живут в листе героя,
# CreatureState их не знает (вопрос к папе/кабану).
import pytest
from test_apply_traps import trap_ctx, trigger

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.game.sheet_text import sheet_stat_lines
from ai_dm.rules.derived import hero_feature_ids, hero_speed
from ai_dm.state.creature import AppliedCondition

NEW_FEATURES = ("empowered_strikes", "evasion", "acrobatic_movement", "self_restoration")
ROOF_DICE = {"d10": [5, 5, 5, 6]}  # 4d10 = 21, половина 10


def monk(registry, level):
    hero = build_hero("monk", level, registry)
    hero.equipped.armor = None
    hero.equipped.shield = None
    return hero


# --- умения в данных ---

def test_hero_ten_has_the_new_features(registry):
    ids = hero_feature_ids(build_hero("monk", 10, registry), registry)
    for wanted in NEW_FEATURES:
        assert wanted in ids


def test_hero_five_has_none_of_the_new_features(registry):
    ids = hero_feature_ids(build_hero("monk", 5, registry), registry)
    for absent in NEW_FEATURES:
        assert absent not in ids


@pytest.mark.parametrize("feature_id", NEW_FEATURES)
def test_new_features_exist_in_the_registry(registry, feature_id):
    assert registry.get("feature", feature_id).id == feature_id


@pytest.mark.parametrize(
    "feature_id, level",
    [("empowered_strikes", 6), ("evasion", 7), ("acrobatic_movement", 9), ("self_restoration", 10)],
)
def test_monk_class_gives_the_feature_at_its_level(registry, feature_id, level):
    rows = registry.get("class", "monk").features
    assert [r.level for r in rows if r.feature == feature_id] == [level]


@pytest.mark.parametrize(
    "feature_id, level",
    [("empowered_strikes", 6), ("evasion", 7), ("acrobatic_movement", 9), ("self_restoration", 10)],
)
def test_hero_has_the_feature_from_its_level_and_not_before(registry, feature_id, level):
    before = hero_feature_ids(build_hero("monk", level - 1, registry), registry)
    at = hero_feature_ids(build_hero("monk", level, registry), registry)
    assert feature_id not in before and feature_id in at


def test_unarmored_movement_has_the_bonus_by_level(registry):
    (effect,) = registry.get("feature", "unarmored_movement").effects
    assert effect.value_by_level == {2: 10, 6: 15, 10: 20}


# --- 8: Акробатическое движение -- текст без механики ---

def test_acrobatic_movement_is_text_only(registry):
    feature = registry.get("feature", "acrobatic_movement")
    assert feature.description.strip()
    assert feature.effects == []


# --- 6: движение без доспехов ---

@pytest.mark.parametrize(
    "level, speed", [(2, 40), (5, 40), (6, 45), (9, 45), (10, 50)],
)
def test_unarmored_speed_grows_with_level(registry, level, speed):
    assert hero_speed(monk(registry, level), registry) == speed


@pytest.mark.parametrize("level", [6, 10])
@pytest.mark.parametrize("slot, item", [("shield", "shield"), ("armor", "leather_armor")])
def test_no_speed_bonus_in_armor_or_with_shield(registry, level, slot, item):
    hero = monk(registry, level)
    setattr(hero.equipped, slot, item)
    assert hero_speed(hero, registry) == 30


@pytest.mark.parametrize("level, speed", [(6, 45), (10, 50)])
def test_sheet_shows_the_speed(registry, level, speed):
    text = "\n".join(sheet_stat_lines(monk(registry, level), registry, 200))
    assert f"Скорость {speed} фт." in text


# --- 2-3, 5: rules/evasion.scale ---

def scale(hero, registry, ability="dex", total=20, saved=True, half=True):
    from ai_dm.rules.evasion import scale as evasion_scale

    return evasion_scale(hero, registry, ability, total, saved, half)


def test_evasion_saved_dex_gives_nothing_instead_of_half(registry):
    assert scale(monk(registry, 7), registry, saved=True) == 0


def test_evasion_failed_dex_gives_half_instead_of_full(registry):
    assert scale(monk(registry, 7), registry, saved=False) == 10


def test_evasion_failed_rounds_down(registry):
    assert scale(monk(registry, 7), registry, total=15, saved=False) == 7


def test_evasion_saved_with_mode_none_is_still_nothing(registry):
    assert scale(monk(registry, 7), registry, saved=True, half=False) == 0


def test_evasion_failed_with_mode_none_gives_half(registry):
    assert scale(monk(registry, 7), registry, saved=False, half=False) == 10


def test_evasion_works_for_the_monk_ten_too(registry):
    assert scale(monk(registry, 10), registry, saved=False) == 10


def test_monk_six_saved_dex_takes_half(registry):
    assert scale(monk(registry, 6), registry, saved=True) == 10


def test_monk_six_saved_odd_total_takes_half_rounded_down_to_an_int(registry):
    result = scale(monk(registry, 6), registry, total=15, saved=True)
    assert result == 7
    assert isinstance(result, int)


def test_monk_six_failed_dex_takes_full(registry):
    assert scale(monk(registry, 6), registry, saved=False) == 20


def test_monk_six_saved_with_mode_none_takes_nothing(registry):
    assert scale(monk(registry, 6), registry, saved=True, half=False) == 0


@pytest.mark.parametrize("ability", ["str", "con", "wis"])
def test_other_ability_save_has_no_evasion_failed(registry, ability):
    assert scale(monk(registry, 7), registry, ability, saved=False) == 20


@pytest.mark.parametrize("ability", ["str", "con", "wis"])
def test_other_ability_save_has_no_evasion_saved(registry, ability):
    assert scale(monk(registry, 7), registry, ability, saved=True) == 10


@pytest.mark.parametrize("condition", ["incapacitated", "stunned", "paralyzed", "unconscious"])
def test_incapacitated_monk_has_no_evasion_failed(registry, condition):
    hero = monk(registry, 7)
    hero.creature.conditions.append(AppliedCondition(id=condition, source="test"))
    assert scale(hero, registry, saved=False) == 20


@pytest.mark.parametrize("condition", ["incapacitated", "stunned", "paralyzed", "unconscious"])
def test_incapacitated_monk_has_no_evasion_saved(registry, condition):
    hero = monk(registry, 7)
    hero.creature.conditions.append(AppliedCondition(id=condition, source="test"))
    assert scale(hero, registry, saved=True) == 10


# --- 4: ловушка вне боя ---

def monk_trap(registry, cfg, level, trap_id, **queues):
    ctx = trap_ctx(registry, cfg, [(trap_id, "hidden")], **queues)
    hero = build_hero("monk", level, registry)
    hero.creature.hp_max = hero.creature.hp_current = 200
    hero.location_id = "forest"
    ctx.bundle.heroes[0] = hero
    return ctx


def lost(ctx):
    return 200 - ctx.hero.creature.hp_current


def test_trap_saved_monk_seven_takes_nothing(registry, cfg):
    ctx = monk_trap(registry, cfg, 7, "collapsing_roof", d20=[1, 20], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 0


def test_trap_failed_monk_seven_takes_half(registry, cfg):
    ctx = monk_trap(registry, cfg, 7, "collapsing_roof", d20=[1, 1], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 10


def test_trap_evasion_is_named_in_the_log_when_saved(registry, cfg):
    ctx = monk_trap(registry, cfg, 7, "collapsing_roof", d20=[1, 20], **ROOF_DICE)
    assert any("Уклонение" in line for line in trigger(ctx).log)


def test_trap_evasion_is_named_in_the_log_when_failed(registry, cfg):
    ctx = monk_trap(registry, cfg, 7, "collapsing_roof", d20=[1, 1], **ROOF_DICE)
    assert any("Уклонение" in line for line in trigger(ctx).log)


def test_trap_saved_monk_six_takes_half(registry, cfg):
    ctx = monk_trap(registry, cfg, 6, "collapsing_roof", d20=[1, 20], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 10


def test_trap_failed_monk_six_takes_full(registry, cfg):
    ctx = monk_trap(registry, cfg, 6, "collapsing_roof", d20=[1, 1], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 21


def test_trap_monk_six_has_no_evasion_line(registry, cfg):
    ctx = monk_trap(registry, cfg, 6, "collapsing_roof", d20=[1, 1], **ROOF_DICE)
    assert not any("Уклонение" in line for line in trigger(ctx).log)


def test_trap_without_half_failed_monk_seven_takes_half(registry, cfg):
    # «Отравленные дротики»: Лов, при успехе урона нет (как mode none), 4d10 = 21
    ctx = monk_trap(registry, cfg, 7, "poisoned_darts", d20=[1, 1], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 10


def test_trap_without_half_failed_monk_six_takes_full(registry, cfg):
    ctx = monk_trap(registry, cfg, 6, "poisoned_darts", d20=[1, 1], **ROOF_DICE)
    trigger(ctx)
    assert lost(ctx) == 21


def test_trap_without_half_saved_monk_seven_takes_nothing(registry, cfg):
    ctx = monk_trap(registry, cfg, 7, "poisoned_darts", d20=[1, 20])
    trigger(ctx)
    assert lost(ctx) == 0


def test_trap_saved_fighter_still_takes_half(registry, cfg):
    ctx = trap_ctx(registry, cfg, [("collapsing_roof", "hidden")], d20=[1, 20], **ROOF_DICE)
    trigger(ctx)
    assert 200 - ctx.hero.creature.hp_current == 10
