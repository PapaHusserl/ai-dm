# К-мульти, КМ7 (docs/plan-k-multi.md): места «класс героя» -- по уровню своего класса или
#   «любой класс героя»; места «уровень персонажа» (заговоры, цены, опыт) -- без изменений.
from types import SimpleNamespace

from protocol_kit import fighter_choices

from ai_dm.combat import sneak
from ai_dm.core.rng import Rng
from ai_dm.rules import rage
from ai_dm.rules.builder import build_character
from ai_dm.rules.derived import is_caster
from ai_dm.rules.divine import own_favor
from ai_dm.rules.patron import ensure_patron, patron_kind
from ai_dm.state.hero import ClassLevel
from ai_dm.state.world import WorldState


def hero_with(registry, *classes):
    hero = build_character(fighter_choices("hero"), registry)
    hero.sheet.classes = [ClassLevel(class_id=c[0], level=c[1], subclass_id=(c[2:] or [None])[0])
                          for c in classes]
    return hero


def test_class_helpers(registry):
    sheet = hero_with(registry, ("paladin", 2), ("warlock", 3, "fiend_patron")).sheet
    assert sheet.has_class("warlock") and not sheet.has_class("rogue")
    assert sheet.subclass_of("warlock") == "fiend_patron"
    assert sheet.subclass_of("paladin") is None
    assert sheet.subclass_of("rogue") is None


def test_fighter2_rogue3_sneak_dice_by_rogue_level(registry):
    hero = hero_with(registry, ("fighter", 2), ("rogue", 3))
    engine = SimpleNamespace(registry=registry, heroes={"h": hero})
    assert sneak.dice_count(engine, "h") == 2


def test_rage_damage_by_barbarian_level(registry):
    assert rage.damage_bonus(hero_with(registry, ("fighter", 8), ("barbarian", 1))) == 2
    assert rage.damage_bonus(hero_with(registry, ("fighter", 1), ("barbarian", 9))) == 3


def test_paladin2_warlock3_has_patron(registry):
    hero = hero_with(registry, ("paladin", 2), ("warlock", 3, "fiend_patron"))
    assert patron_kind(hero)[0] == "исчадие"
    world = WorldState(world_id="w", rng=Rng(7).state)
    assert ensure_patron(world, hero) is not None


def test_no_warlock_no_patron(registry):
    world = WorldState(world_id="w", rng=Rng(7).state)
    assert ensure_patron(world, hero_with(registry, ("fighter", 3))) is None


def test_second_class_cleric_has_favor(registry):
    hero = hero_with(registry, ("fighter", 3), ("cleric", 1))
    hero.deity_id = "god"
    hero.favor = {"god": 4}
    assert own_favor(hero) == 4
    assert own_favor(hero_with(registry, ("fighter", 3))) is None


def test_is_caster_any_class(registry):
    assert not is_caster(hero_with(registry, ("fighter", 3)), registry)
    assert is_caster(hero_with(registry, ("fighter", 3), ("wizard", 1)), registry)
    assert is_caster(hero_with(registry, ("wizard", 1), ("fighter", 3)), registry)
