# К9.11 (docs/plan-k9.md, «К9.11 — критерии и тестовые сценарии», решения 5, 27): чародей 6–10.
#   * Родство со стихией (Дракон 6, `elemental_affinity`, варианты affinity_<тип>): сопротивление
#     выбранному типу; + мод. Хар к одному броску урона заклинания этого типа (после
#     Преобразованного -- по новому типу);
#   * Воплощённое чародейство (7, `sorcery_incarnate`): при пустом пуле Врождённого -- пункт
#     «Врождённое чародейство (2 очка)» бонусным действием за 2 очка;
#   * под активным Врождённым -- пункты «Метамагия (вторая): …» на то же заклинание (решение 27).
import pytest
from combat_kit import ScriptedRng, creature, hp, make_engine, mon, turn

from ai_dm.content.models.common import DAMAGE_TYPE_WORDS
from ai_dm.devtools.grid_heroes import build_hero
from ai_dm.rules.derived import ability_mod, spell_save_dc

AFFINITY = "elemental_affinity"
POINTS = "sorcery_points"
INNATE = "innate_sorcery"
PLAIN = "Врождённое чародейство"
PAID = "Врождённое чародейство (2 очка)"
SECOND = "Метамагия (вторая): "
TYPES = ("acid", "cold", "fire", "lightning", "poison")


def sorc_at(registry, level, affinity=None, known=(), points=None, pool=None):
    # Savage Attacker снят (бросает кубики урона дважды)
    hero = build_hero("sorcerer", level, registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    if affinity is None:
        hero.sheet.feature_choices.pop(AFFINITY, None)
    else:
        hero.sheet.feature_choices[AFFINITY] = [f"affinity_{affinity}"]
    hero.sheet.feature_choices["metamagic"] = list(known)
    if "fire_bolt" not in hero.sheet.known_of():
        hero.sheet.known_of().append("fire_bolt")
    if points is not None:
        hero.creature.resources[POINTS].current = points
    if pool is not None:
        hero.creature.resources[INNATE].current = pool
    return hero


def fight(registry, cfg, rng, hero, zone="door", goblins=1):
    monsters = [mon(f"goblin_{n}", "goblin_warrior", zone) for n in range(1, goblins + 1)]
    engine = make_engine(registry, cfg, heroes=[hero], rng=rng, monsters=monsters)
    for n in range(1, goblins + 1):
        creature(engine, f"goblin_{n}").hp_current = 100
    return engine


def cha(hero):
    return ability_mod(hero, "cha")


def dealt(engine, ref="goblin_1"):
    return 100 - hp(engine, ref)


def points(engine):
    return creature(engine, "hero").resources[POINTS].current


def labels(engine, start):
    return [o.label for o in engine.available_actions("hero") if o.label.startswith(start)]


def find(engine, label):
    return next(o for o in engine.available_actions("hero") if o.label == label)


def innate_labels(engine):
    return labels(engine, PLAIN)


def innate_active(engine):
    return any(e.id == INNATE for e in creature(engine, "hero").active_effects)


# --- Родство со стихией: урон заклинания ---

def bolt(registry, cfg, level=6, affinity="fire", known=(), variant=None):
    # Огненный снаряд 2d10 (с 5 уровня): 5 + 5
    hero = sorc_at(registry, level, affinity, known=known)
    engine = fight(registry, cfg, ScriptedRng(d20=[18], d10=[5, 5]), hero)
    if variant:
        engine.perform("hero", f"metamagic:transmuted_spell:{variant}")
    engine.perform("hero", "cast:fire_bolt:0:goblin_1")
    return engine


def test_the_affinity_adds_charisma_once_to_a_cantrip_of_its_type(registry, cfg):
    engine = bolt(registry, cfg)
    hero = engine.heroes["hero"]
    assert cha(hero) > 1
    # два кубика, бонус один раз
    assert dealt(engine) == 10 + cha(hero)


def test_another_type_gets_no_bonus(registry, cfg):
    assert dealt(bolt(registry, cfg, affinity="cold")) == 10


def test_old_sorcerer_without_a_choice_gets_no_bonus(registry, cfg):
    assert dealt(bolt(registry, cfg, affinity=None)) == 10


def test_sorcerer_five_gets_no_bonus_even_with_a_choice(registry, cfg):
    assert dealt(bolt(registry, cfg, level=5)) == 10


def test_the_affinity_adds_charisma_once_to_a_leveled_spell(registry, cfg):
    # Огненные ладони 3d6: три кубика, бонус один раз
    hero = sorc_at(registry, 6, "fire")
    rng = ScriptedRng(d20=[1], d6=[3, 3, 3])
    engine = fight(registry, cfg, rng, hero, zone="hall")
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert dealt(engine) == 9 + cha(hero)


def test_the_bonus_goes_to_every_target_once(registry, cfg):
    hero = sorc_at(registry, 6, "fire")
    rng = ScriptedRng(d20=[1, 1], d6=[3] * 6)
    engine = fight(registry, cfg, rng, hero, zone="hall", goblins=2)
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert dealt(engine, "goblin_1") == dealt(engine, "goblin_2")
    assert dealt(engine, "goblin_1") == 9 + cha(hero)


def test_a_spell_of_another_type_gets_no_bonus_at_a_higher_circle(registry, cfg):
    # аффинити на холод, Огненные ладони -- огонь
    hero = sorc_at(registry, 6, "cold")
    rng = ScriptedRng(d20=[1], d6=[3, 3, 3])
    engine = fight(registry, cfg, rng, hero, zone="hall")
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert dealt(engine) == 9


def test_the_bonus_is_named_in_the_log(registry, cfg):
    engine = bolt(registry, cfg)
    assert "Родство со стихией" in "\n".join(engine.state.log)


def test_transmuted_spell_counts_as_the_new_type(registry, cfg):
    engine = bolt(registry, cfg, affinity="cold", known=["transmuted_spell"], variant="cold")
    assert dealt(engine) == 10 + cha(engine.heroes["hero"])


def test_transmuted_away_from_the_affinity_type_loses_the_bonus(registry, cfg):
    engine = bolt(registry, cfg, affinity="fire", known=["transmuted_spell"], variant="cold")
    assert dealt(engine) == 10


# --- Родство со стихией: сопротивление ---

def ward(registry, cfg, level=6, affinity="fire"):
    return fight(registry, cfg, ScriptedRng(), sorc_at(registry, level, affinity))


@pytest.mark.parametrize("damage_type", TYPES)
def test_the_chosen_type_is_halved_in_combat(registry, cfg, damage_type):
    engine = ward(registry, cfg, affinity=damage_type)
    assert engine.damage("hero", 10, damage_type).final == 5


@pytest.mark.parametrize("damage_type", TYPES)
def test_another_type_is_not_resisted_in_combat(registry, cfg, damage_type):
    engine = ward(registry, cfg, affinity="fire" if damage_type != "fire" else "cold")
    assert engine.damage("hero", 10, damage_type).final == 10


def test_sorcerer_five_has_no_resistance_in_combat(registry, cfg):
    assert ward(registry, cfg, level=5).damage("hero", 10, "fire").final == 10


def test_old_sorcerer_has_no_resistance_in_combat(registry, cfg):
    engine = fight(registry, cfg, ScriptedRng(), sorc_at(registry, 6))
    assert engine.damage("hero", 10, "fire").final == 10


# --- Воплощённое чародейство: платное Врождённое ---

def innate_fight(registry, cfg, level=7, pool=0, points=7):
    hero = sorc_at(registry, level, "fire", points=points, pool=pool)
    return fight(registry, cfg, ScriptedRng(), hero)


def test_the_paid_innate_is_offered_with_an_empty_pool(registry, cfg):
    engine = innate_fight(registry, cfg)
    assert innate_labels(engine) == [PAID]


def test_the_paid_innate_is_a_bonus_action(registry, cfg):
    assert find(innate_fight(registry, cfg), PAID).cost == "bonus"


def test_the_paid_innate_spends_two_points_and_the_bonus_action(registry, cfg):
    engine = innate_fight(registry, cfg, points=5)
    engine.perform("hero", find(engine, PAID).id)
    assert points(engine) == 3
    assert turn(engine, "hero").bonus is False


def test_the_paid_innate_switches_the_innate_on_and_keeps_the_pool_empty(registry, cfg):
    engine = innate_fight(registry, cfg)
    hero = engine.heroes["hero"]
    dc = spell_save_dc(hero, engine.registry)
    engine.perform("hero", find(engine, PAID).id)
    assert innate_active(engine)
    assert creature(engine, "hero").resources[INNATE].current == 0
    assert spell_save_dc(hero, engine.registry) == dc + 1


def test_the_paid_innate_is_gone_once_it_is_active(registry, cfg):
    engine = innate_fight(registry, cfg)
    engine.perform("hero", find(engine, PAID).id)
    assert innate_labels(engine) == []


def test_two_points_are_enough(registry, cfg):
    assert innate_labels(innate_fight(registry, cfg, points=2)) == [PAID]


def test_one_point_is_not_enough(registry, cfg):
    assert innate_labels(innate_fight(registry, cfg, points=1)) == []


def test_a_non_empty_pool_gives_the_ordinary_item_only(registry, cfg):
    engine = innate_fight(registry, cfg, pool=1)
    assert innate_labels(engine) == [PLAIN]


def test_the_ordinary_innate_does_not_spend_points(registry, cfg):
    engine = innate_fight(registry, cfg, pool=1, points=5)
    engine.perform("hero", INNATE)
    assert points(engine) == 5
    assert creature(engine, "hero").resources[INNATE].current == 0


def test_active_innate_with_an_empty_pool_offers_nothing(registry, cfg):
    engine = innate_fight(registry, cfg, pool=1)
    engine.perform("hero", INNATE)
    assert innate_labels(engine) == []


def test_sorcerer_six_has_no_paid_innate(registry, cfg):
    assert innate_labels(innate_fight(registry, cfg, level=6)) == []


# --- Вторая Метамагия под Врождённым ---

KNOWN = ("empowered_spell", "heightened_spell", "seeking_spell")


def meta_fight(registry, cfg, level=7, known=KNOWN, points=3, active=True, rng=None):
    hero = sorc_at(registry, level, "fire", known=known, points=points, pool=1)
    engine = fight(registry, cfg, rng or ScriptedRng(), hero, zone="hall")
    if active:
        engine.perform("hero", INNATE)
        creature(engine, "hero").resources[INNATE].current = 0
    return engine


def first(engine, option_id="empowered_spell"):
    engine.perform("hero", f"metamagic:{option_id}")


def name_of(registry, option_id):
    return registry.get("feature", option_id).name


def choose_second_heightened(registry, engine):
    label = f"{SECOND}{name_of(registry, 'heightened_spell')} (2 очк.)"
    engine.perform("hero", find(engine, label).id)


def second_has(registry, engine, option_id):
    return any(name_of(registry, option_id) in label for label in labels(engine, SECOND))


def test_a_second_metamagic_is_offered_under_the_innate(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    assert second_has(registry, engine, "heightened_spell")
    assert second_has(registry, engine, "seeking_spell")


def test_no_second_item_before_the_first_is_chosen(registry, cfg):
    assert labels(meta_fight(registry, cfg), SECOND) == []


def test_the_chosen_first_option_is_not_offered_as_the_second(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    assert not second_has(registry, engine, "empowered_spell")


def test_only_known_options_are_offered_as_the_second(registry, cfg):
    engine = meta_fight(registry, cfg, known=("empowered_spell", "seeking_spell"))
    first(engine)
    assert not second_has(registry, engine, "heightened_spell")
    assert second_has(registry, engine, "seeking_spell")


def test_the_second_item_names_its_price(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    assert f"{SECOND}{name_of(registry, 'heightened_spell')} (2 очк.)" in labels(engine, SECOND)


def test_the_second_is_limited_by_the_points_left_after_the_first(registry, cfg):
    # 2 очка: Усиленное (1) + остаётся 1 -- Повышенное (2) не по карману, Ищущее (1) -- да
    engine = meta_fight(registry, cfg, points=2)
    first(engine)
    assert not second_has(registry, engine, "heightened_spell")
    assert second_has(registry, engine, "seeking_spell")


def test_no_second_item_when_the_first_takes_all_the_points(registry, cfg):
    engine = meta_fight(registry, cfg, points=1)
    first(engine)
    assert labels(engine, SECOND) == []


def test_no_second_item_without_the_innate(registry, cfg):
    engine = meta_fight(registry, cfg, active=False)
    first(engine)
    assert labels(engine, SECOND) == []


def test_no_second_item_below_level_seven(registry, cfg):
    engine = meta_fight(registry, cfg, level=6)
    first(engine)
    assert labels(engine, SECOND) == []


def test_choosing_the_second_spends_no_points(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    choose_second_heightened(registry, engine)
    assert points(engine) == 3


def test_no_third_item_after_two_are_chosen(registry, cfg):
    engine = meta_fight(registry, cfg, points=7)
    first(engine)
    choose_second_heightened(registry, engine)
    assert labels(engine, SECOND) == []


def test_both_options_work_on_the_same_spell_and_spend_both_prices(registry, cfg):
    # Огненные ладони: Усиленное (1) -- перебросок кубиков урона, Повышенное (2) -- помеха на
    # спасбросок цели (два d20 вместо одного); кубики 1,1,1 -> переброс в 6,6
    rng = ScriptedRng(d20=[1, 1, 1], d6=[1, 1, 1, 6, 6, 6])
    engine = meta_fight(registry, cfg, rng=rng)
    first(engine)
    choose_second_heightened(registry, engine)
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert points(engine) == 0
    assert dealt(engine) > 3
    assert rng.calls.count("d20") == 2


def test_the_paid_innate_unlocks_the_second_item_too(registry, cfg):
    hero = sorc_at(
        registry, 7, "fire", known=("empowered_spell", "seeking_spell"), points=4, pool=0,
    )
    engine = fight(registry, cfg, ScriptedRng(), hero, zone="hall")
    engine.perform("hero", find(engine, PAID).id)
    first(engine)
    assert second_has(registry, engine, "seeking_spell")


def test_the_second_item_is_gone_after_the_cast(registry, cfg):
    rng = ScriptedRng(d20=[1, 1], d6=[3, 3, 3, 6, 6, 6])
    engine = meta_fight(registry, cfg, points=7, rng=rng)
    first(engine)
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert labels(engine, SECOND) == []


# --- Пункты Метамагии: подпись, цена хода и id (первый и второй) ---

def label_of(registry, option_id, head=""):
    return f"{head}{name_of(registry, option_id)} (1 очк.)"


def test_the_first_item_has_no_prefix_in_its_label(registry, cfg):
    engine = meta_fight(registry, cfg, active=False)
    assert label_of(registry, "empowered_spell") in labels(engine, "")


def test_the_first_item_is_free(registry, cfg):
    engine = meta_fight(registry, cfg, active=False)
    assert find(engine, label_of(registry, "empowered_spell")).cost == "free"


def test_the_second_item_is_free(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    assert find(engine, label_of(registry, "seeking_spell", SECOND)).cost == "free"


def test_the_second_item_id_carries_the_second_mark(registry, cfg):
    engine = meta_fight(registry, cfg)
    first(engine)
    assert find(engine, label_of(registry, "seeking_spell", SECOND)).id == (
        "metamagic:seeking_spell:second"
    )


def test_the_second_variant_id_keeps_the_second_mark_and_the_variant(registry, cfg):
    engine = meta_fight(registry, cfg, known=("empowered_spell", "transmuted_spell"))
    first(engine)
    ids = [o.id for o in engine.available_actions("hero") if o.label.startswith(SECOND)]
    assert "metamagic:transmuted_spell:second:cold" in ids


# --- Урон заклинаний: заговор со спасброском, область, бросок атаки ---

def spray(registry, cfg, affinity, known=(), rng=None):
    # Ядовитые брызги: заговор со спасброском цели (2d12 с 5 уровня); цель проваливает (d20 = 1)
    hero = sorc_at(registry, 6, affinity, known=known)
    hero.sheet.known_of().append("poison_spray")
    engine = fight(registry, cfg, rng or ScriptedRng(d20=[1], d12=[5, 3]), hero)
    return engine


def hands(registry, cfg, rng, affinity="fire", known=()):
    return fight(registry, cfg, rng, sorc_at(registry, 6, affinity, known=known), zone="hall")


def log_lines(engine):
    return engine.state.log


def test_the_affinity_adds_charisma_once_to_a_save_cantrip(registry, cfg):
    engine = spray(registry, cfg, "poison")
    engine.perform("hero", "cast:poison_spray:0:goblin_1")
    assert dealt(engine) == 8 + cha(engine.heroes["hero"])


def test_empowered_spell_rerolls_the_dice_of_a_save_cantrip(registry, cfg):
    # 2d12: 1, 1 -> переброс 12, 12; цель другого типа, бонуса родства нет
    rng = ScriptedRng(d20=[1], d12=[1, 1, 12, 12])
    engine = spray(registry, cfg, "fire", known=("empowered_spell",), rng=rng)
    first(engine)
    engine.perform("hero", "cast:poison_spray:0:goblin_1")
    assert dealt(engine) == 24


def test_a_save_cantrip_names_its_damage_type_in_the_log(registry, cfg):
    engine = spray(registry, cfg, "fire")
    engine.perform("hero", "cast:poison_spray:0:goblin_1")
    word = DAMAGE_TYPE_WORDS["poison"]
    assert any("Урон (Ядовитые брызги)" in line and word in line for line in log_lines(engine))


def test_an_attack_cantrip_names_its_damage_type_in_the_log(registry, cfg):
    engine = bolt(registry, cfg)
    word = DAMAGE_TYPE_WORDS["fire"]
    assert any("Урон (Огненный снаряд)" in line and word in line for line in log_lines(engine))


def test_potent_spellcasting_adds_wisdom_to_an_attack_cantrip(registry, cfg):
    # заговор по броску атаки (Сотворение пламени 2d8 с 5 уровня): 5 + 3 + мод. Мдр
    hero = build_hero("druid", 7, registry)
    hero.sheet.feats = [f for f in hero.sheet.feats if f != "savage_attacker"]
    hero.sheet.feature_choices["elemental_fury"] = ["potent_spellcasting"]
    hero.sheet.known_of().append("produce_flame")
    engine = fight(registry, cfg, ScriptedRng(d20=[18], d8=[5, 3]), hero)
    engine.perform("hero", "cast:produce_flame:0:goblin_1")
    assert ability_mod(hero, "wis") > 0
    assert dealt(engine) == 8 + ability_mod(hero, "wis")


def test_the_area_roll_names_the_affinity_bonus_in_the_log(registry, cfg):
    engine = hands(registry, cfg, ScriptedRng(d20=[1], d6=[3, 3, 3]))
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert any("Родство со стихией" in line for line in log_lines(engine))


def test_the_area_roll_names_the_spell_in_the_log(registry, cfg):
    engine = hands(registry, cfg, ScriptedRng(d20=[1], d6=[3, 3, 3]))
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert any("Урон (Огненные руки): 3d6" in line for line in log_lines(engine))


def test_empowered_spell_rerolls_the_dice_of_an_area_spell(registry, cfg):
    # 3d6: 1, 1, 1 -> переброс 6, 6, 6; родство на холод, бонуса нет
    rng = ScriptedRng(d20=[1], d6=[1, 1, 1, 6, 6, 6])
    engine = hands(registry, cfg, rng, affinity="cold", known=("empowered_spell",))
    first(engine)
    engine.perform("hero", "cast:burning_hands:1:hall")
    assert dealt(engine) == 18
