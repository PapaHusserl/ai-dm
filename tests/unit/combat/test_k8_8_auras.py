# Шаг К8.8 (docs/plan-k8.md, «Тестовые сценарии» К8.8): ауры паладина в бою.
#   * Аура защиты (6): engine.save даёт слагаемое ("аура", n) союзнику стороны паладина в его зоне
#     (герою, NPC, монстру стороны); врагу, чужой зоне, недееспособному и павшему паладину -- нет;
#     два паладина -- одно, большее; у самого паладина слагаемое одно (не дважды с derived);
#   * Аура преданности (Преданность 7) и Аура отваги (10): engine.impose очарования / испуга на
#     паладина и союзника в зоне -> False и строка лога «Аура»; вне зоны и врагу -- накладывается;
#   * подавление: очарованный / испуганный союзник в зоне паладина сохраняет состояние в списке, но
#     его помеха от испуга молчит; вышел из зоны -- помеха снова действует;
#   * paladin_aura.combat_bonus(engine, ref) и paladin_aura.combat_warded(engine, ref).
# Паладин "pal" (Хар 16, +3 по умолчанию), союзник-воин "fighter" (длинный меч +5, 1d8+3),
# союзный воин-гоблин "ally", враг goblin_1 (КД 15, HP 40), все в зале.
import pytest
from combat_kit import (
    ScriptedRng,
    creature,
    down_hero,
    hp,
    make_engine,
    make_fighter,
    mon,
    move_to,
    set_hp,
)

from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import ability_modifier, saving_throw_bonus
from ai_dm.state.creature import AppliedCondition

ABILITY = "wis"
DC = 15
FACE = 10
ATTACK = "attack:longsword:goblin_1"


def new_module():
    from ai_dm.rules import paladin_aura

    return paladin_aura


def paladin_at(registry, level=6, cha=16, ref="pal", subclass="keep"):
    hero = build_hero("paladin", level, registry)
    hero.id = ref
    hero.sheet.abilities["cha"] = cha
    if subclass != "keep":
        hero.sheet.primary.subclass_id = subclass
    return hero


def fighter_hero(registry):
    hero = make_fighter(registry, "fighter")
    hero.sheet.weapon_masteries = []
    return hero


def fight(registry, cfg, pals=(), pal_zone="hall", ally_zone="hall", rng=None, with_fighter=False):
    # воин (если нужен) стоит первым в очереди хода; паладины -- герои партии в pal_zone
    heroes = [(fighter_hero(registry), "hall")] if with_fighter else []
    heroes += [(pal, pal_zone) for pal in pals]
    monsters = [
        mon("goblin_1", "goblin_warrior", "hall"),
        mon("ally", "goblin_warrior", ally_zone, side="heroes", group="allies"),
    ]
    engine = make_engine(
        registry, cfg, heroes=heroes, monsters=monsters, rng=rng or ScriptedRng(d20=[FACE]),
    )
    set_hp(engine, "goblin_1", 40)
    creature(engine, "goblin_1").hp_max = 40
    return engine


def monster_base(engine, ref):
    return FACE + ability_modifier(engine.monster(ref).abilities[ABILITY])


def saved(engine, ref):
    return engine.save(ref, ABILITY, DC)


def cond(condition_id, source="goblin_1"):
    return AppliedCondition(id=condition_id, source=source)


def log_text(engine):
    return "\n".join(engine.state.log)


# --- 2: бонус союзнику в зоне ---

def test_ally_monster_in_the_zone_gets_the_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 3


def test_aura_is_a_named_part_in_the_save_log(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert "аура" in saved(engine, "ally").log.text


def test_aura_goes_to_the_save_line_of_the_combat_log(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    saved(engine, "ally")
    assert "аура" in log_text(engine)


def test_hero_ally_in_the_zone_gets_the_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)], with_fighter=True)
    base = FACE + saving_throw_bonus(engine.heroes["fighter"], registry, ABILITY)
    assert saved(engine, "fighter").total == base + 3


def test_named_npc_ally_in_the_zone_gets_the_aura(registry, cfg):
    engine = make_engine(
        registry, cfg, heroes=[paladin_at(registry)], rng=ScriptedRng(d20=[FACE]),
        monsters=[mon("npc", "goblin_warrior", "hall", side="heroes", group="allies", named=True)],
    )
    assert saved(engine, "npc").total == monster_base(engine, "npc") + 3


def test_aura_is_the_charisma_modifier(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, cha=20)])
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 5


def test_aura_is_at_least_plus_one(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, cha=8)])
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 1


def test_ally_in_another_zone_gets_no_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)], ally_zone="balcony")
    result = saved(engine, "ally")
    assert result.total == monster_base(engine, "ally")
    assert "аура" not in result.log.text


def test_paladin_five_gives_no_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=5)])
    assert saved(engine, "ally").total == monster_base(engine, "ally")


def test_incapacitated_paladin_gives_no_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    creature(engine, "pal").conditions.append(cond("incapacitated"))
    assert saved(engine, "ally").total == monster_base(engine, "ally")


def test_dead_paladin_gives_no_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    down_hero(engine, "pal")
    assert saved(engine, "ally").total == monster_base(engine, "ally")


def test_paladin_in_another_zone_gives_no_aura_to_the_ally(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)], pal_zone="balcony")
    assert saved(engine, "ally").total == monster_base(engine, "ally")


# --- 3: два паладина ---

def test_two_paladins_give_one_larger_bonus(registry, cfg):
    pals = [paladin_at(registry, cha=14, ref="weak"), paladin_at(registry, cha=18, ref="strong")]
    engine = fight(registry, cfg, pals)
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 4


def test_two_paladins_the_order_does_not_matter(registry, cfg):
    pals = [paladin_at(registry, cha=18, ref="strong"), paladin_at(registry, cha=14, ref="weak")]
    engine = fight(registry, cfg, pals)
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 4


def test_two_paladins_one_aura_part_in_the_log(registry, cfg):
    pals = [paladin_at(registry, cha=14, ref="weak"), paladin_at(registry, cha=18, ref="strong")]
    engine = fight(registry, cfg, pals)
    assert saved(engine, "ally").log.text.count("аура") == 1


def test_incapacitated_strong_paladin_leaves_the_weaker_aura(registry, cfg):
    pals = [paladin_at(registry, cha=14, ref="weak"), paladin_at(registry, cha=20, ref="strong")]
    engine = fight(registry, cfg, pals)
    creature(engine, "strong").conditions.append(cond("stunned"))
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 2


def test_strong_paladin_in_another_zone_leaves_the_weaker_aura(registry, cfg):
    weak = paladin_at(registry, cha=14, ref="weak")
    strong = paladin_at(registry, cha=20, ref="strong")
    engine = fight(registry, cfg, [weak, strong])
    move_to(engine, "strong", "balcony")
    assert saved(engine, "ally").total == monster_base(engine, "ally") + 2


# --- у самого паладина слагаемое одно ---

def test_paladin_save_has_one_aura_part(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert saved(engine, "pal").log.text.count("аура") == 1


def test_paladin_save_total_has_the_aura_once(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    pal = engine.heroes["pal"]
    assert saved(engine, "pal").total == FACE + saving_throw_bonus(pal, registry, ABILITY)


def test_paladin_save_with_a_stronger_paladin_beside_takes_the_larger(registry, cfg):
    pals = [paladin_at(registry, cha=14, ref="weak"), paladin_at(registry, cha=20, ref="strong")]
    engine = fight(registry, cfg, pals)
    base = FACE + saving_throw_bonus(engine.heroes["weak"], registry, ABILITY) - 2
    assert saved(engine, "weak").total == base + 5


# --- 4: враги ---

def test_enemy_in_the_paladin_zone_gets_no_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    result = saved(engine, "goblin_1")
    assert result.total == monster_base(engine, "goblin_1")
    assert "аура" not in result.log.text


def test_combat_bonus_of_an_enemy_is_zero(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert new_module().combat_bonus(engine, "goblin_1") == 0


# --- combat_bonus ---

def test_combat_bonus_of_an_ally_in_the_zone(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert new_module().combat_bonus(engine, "ally") == 3


def test_combat_bonus_in_another_zone_is_zero(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)], ally_zone="balcony")
    assert new_module().combat_bonus(engine, "ally") == 0


def test_combat_bonus_takes_the_larger_of_two(registry, cfg):
    pals = [paladin_at(registry, cha=14, ref="weak"), paladin_at(registry, cha=18, ref="strong")]
    engine = fight(registry, cfg, pals)
    assert new_module().combat_bonus(engine, "ally") == 4


def test_combat_bonus_of_the_paladin_himself(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry)])
    assert new_module().combat_bonus(engine, "pal") == 3


def test_combat_bonus_without_paladins_is_zero(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=5)])
    assert new_module().combat_bonus(engine, "ally") == 0


# --- 5: иммунитет к очарованию (Преданность 7) ---

def test_charm_on_the_devotion_paladin_is_refused(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert engine.impose("pal", cond("charmed")) is False
    assert "charmed" not in [c.id for c in creature(engine, "pal").conditions]


def test_charm_on_an_ally_in_the_zone_is_refused(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert engine.impose("ally", cond("charmed")) is False
    assert creature(engine, "ally").conditions == []


def test_charm_refusal_is_logged_with_the_aura(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    engine.impose("ally", cond("charmed"))
    assert "Аура" in engine.state.log[-1]


def test_charm_on_an_ally_in_another_zone_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)], ally_zone="balcony")
    assert engine.impose("ally", cond("charmed")) is True
    assert "charmed" in [c.id for c in creature(engine, "ally").conditions]


def test_charm_on_an_enemy_in_the_zone_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert engine.impose("goblin_1", cond("charmed", source="pal")) is True


def test_other_conditions_in_the_aura_are_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert engine.impose("ally", cond("poisoned")) is True


def test_fear_in_the_aura_of_devotion_seven_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert engine.impose("ally", cond("frightened")) is True


def test_charm_with_paladin_six_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=6)])
    assert engine.impose("ally", cond("charmed")) is True


def test_charm_with_a_non_devotion_paladin_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=9, subclass=None)])
    assert engine.impose("ally", cond("charmed")) is True


def test_charm_with_an_incapacitated_devotion_paladin_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    creature(engine, "pal").conditions.append(cond("incapacitated"))
    assert engine.impose("ally", cond("charmed")) is True


def test_combat_warded_of_an_ally_in_the_zone(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    assert new_module().combat_warded(engine, "ally") == {"charmed"}


def test_combat_warded_in_another_zone_is_empty(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)], ally_zone="balcony")
    assert new_module().combat_warded(engine, "ally") == set()


def test_combat_warded_of_an_enemy_is_empty(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert new_module().combat_warded(engine, "goblin_1") == set()


def test_combat_warded_unites_the_wards_of_every_paladin(registry, cfg):
    # слабый паладин после сильного не стирает его защиту от испуга
    pals = [paladin_at(registry, level=10, ref="pal"), paladin_at(registry, level=7, ref="pal2")]
    engine = fight(registry, cfg, pals)
    assert new_module().combat_warded(engine, "ally") == {"charmed", "frightened"}


def test_combat_warded_of_the_paladin_himself(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert new_module().combat_warded(engine, "pal") == {"charmed", "frightened"}


# --- 6: очарованный союзник входит в зону / выходит ---

def test_charmed_ally_entering_the_zone_is_warded_and_keeps_the_condition(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)], ally_zone="balcony")
    creature(engine, "ally").conditions.append(cond("charmed"))
    assert new_module().combat_warded(engine, "ally") == set()
    move_to(engine, "ally", "hall")
    assert new_module().combat_warded(engine, "ally") == {"charmed"}
    assert "charmed" in [c.id for c in creature(engine, "ally").conditions]


def test_charmed_ally_leaving_the_zone_is_affected_again(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=7)])
    creature(engine, "ally").conditions.append(cond("charmed"))
    move_to(engine, "ally", "balcony")
    assert new_module().combat_warded(engine, "ally") == set()


def test_charmed_ally_beside_paladin_six_is_not_warded(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=6)])
    creature(engine, "ally").conditions.append(cond("charmed"))
    assert new_module().combat_warded(engine, "ally") == set()


def test_charmed_ally_beside_a_non_devotion_paladin_is_not_warded(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=9, subclass=None)])
    creature(engine, "ally").conditions.append(cond("charmed"))
    assert new_module().combat_warded(engine, "ally") == set()


# --- 7: испуг (Аура отваги 10) ---

def test_fear_on_the_paladin_ten_is_refused(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert engine.impose("pal", cond("frightened")) is False
    assert "Аура" in engine.state.log[-1]


def test_fear_on_an_ally_in_the_zone_is_refused(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert engine.impose("ally", cond("frightened")) is False
    assert creature(engine, "ally").conditions == []


def test_fear_on_an_ally_in_another_zone_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)], ally_zone="balcony")
    assert engine.impose("ally", cond("frightened")) is True


def test_fear_on_an_enemy_in_the_zone_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert engine.impose("goblin_1", cond("frightened", source="pal")) is True


@pytest.mark.parametrize("level", [7, 9])
def test_fear_beside_paladin_below_ten_is_imposed(registry, cfg, level):
    engine = fight(registry, cfg, [paladin_at(registry, level=level)])
    assert engine.impose("ally", cond("frightened")) is True


def test_fear_beside_non_devotion_paladin_ten_is_refused(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10, subclass=None)])
    assert engine.impose("ally", cond("frightened")) is False


def test_fear_beside_an_incapacitated_paladin_ten_is_imposed(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    creature(engine, "pal").conditions.append(cond("paralyzed"))
    assert engine.impose("ally", cond("frightened")) is True


def test_combat_warded_ten_in_the_zone_is_charm_and_fear(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=10)])
    assert new_module().combat_warded(engine, "ally") == {"charmed", "frightened"}


def test_combat_warded_nine_has_no_fear(registry, cfg):
    engine = fight(registry, cfg, [paladin_at(registry, level=9)])
    assert "frightened" not in new_module().combat_warded(engine, "ally")


# --- 7: помеха испуга подавлена в зоне паладина 10 ---

def frightened_attack(registry, cfg, level, pal_zone, d20):
    rng = ScriptedRng(d20=d20, d8=[5])
    engine = fight(
        registry, cfg, [paladin_at(registry, level=level)], pal_zone=pal_zone, rng=rng,
        with_fighter=True,
    )
    creature(engine, "fighter").conditions.append(cond("frightened"))
    engine.perform("fighter", ATTACK)
    return engine, rng


def test_frightened_ally_in_the_aura_attacks_without_disadvantage(registry, cfg):
    engine, rng = frightened_attack(registry, cfg, 10, "hall", [15])
    assert hp(engine, "goblin_1") == 40 - (5 + 3)
    assert rng.left("d20") == 0


def test_frightened_ally_keeps_the_condition_in_the_aura(registry, cfg):
    engine, _ = frightened_attack(registry, cfg, 10, "hall", [15])
    assert "frightened" in [c.id for c in creature(engine, "fighter").conditions]


def test_frightened_ally_outside_the_aura_attacks_with_disadvantage(registry, cfg):
    engine, rng = frightened_attack(registry, cfg, 10, "balcony", [15, 2])
    assert hp(engine, "goblin_1") == 40
    assert rng.left("d20") == 0


def test_frightened_ally_beside_paladin_nine_attacks_with_disadvantage(registry, cfg):
    engine, rng = frightened_attack(registry, cfg, 9, "hall", [15, 2])
    assert hp(engine, "goblin_1") == 40
    assert rng.left("d20") == 0


def test_frightened_ally_returns_to_disadvantage_after_the_paladin_leaves(registry, cfg):
    rng = ScriptedRng(d20=[15, 2], d8=[5])
    engine = fight(registry, cfg, [paladin_at(registry, level=10)], rng=rng, with_fighter=True)
    creature(engine, "fighter").conditions.append(cond("frightened"))
    move_to(engine, "pal", "balcony")
    engine.perform("fighter", ATTACK)
    assert hp(engine, "goblin_1") == 40
    assert rng.left("d20") == 0
