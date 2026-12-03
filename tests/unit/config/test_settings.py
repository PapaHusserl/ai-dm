# Ожидаемый API: ai_dm.config.settings (+ ai_dm/config/defaults.toml в пакете)
#   RulesConfig(BaseModel, extra="forbid") с вложенными секциями (все тоже extra="forbid"):
#     .time:   round_s=6, short_rest_s=3600, long_rest_s=28800, min_advance_s=600,
#              turn_s=900 (обычный ход без сдвига часов мастером),
#              advance_categories: dict[str, int] -- секунды для "hour", "day", "week"
#              ("month" в конфиге нет: длина месяца берётся из календаря)
#     .combat: max_rounds=100
#     .defeat: robbery_gold_percent=50, left_to_die_hours_dice="1d8", left_to_die_hp=1
#     .saves:  autosave_keep=3 (сколько автосейвов хранить, кроме текущего auto)
#     .xp:     quest_minor_percent=10, quest_medium_percent=25, quest_major_percent=50
#   load_rules_config(toml_text: str | None = None, path: Path | None = None) -> RulesConfig
#     -- defaults.toml + (необязательно) пользовательский toml (строка или файл) поверх,
#        слияние по ключам вглубь: переопределённый ключ меняется, остальные остаются из defaults.
#        Неизвестный ключ (в любой секции, и на верхнем уровне) -> pydantic.ValidationError.
#   Глобального состояния нет: каждый вызов возвращает новый объект.
import pytest
from pydantic import ValidationError

from ai_dm.config.settings import LEVEL_CAP, RulesConfig, load_rules_config


def test_defaults_load():
    assert isinstance(load_rules_config(), RulesConfig)


def test_default_time_values():
    t = load_rules_config().time
    assert t.round_s == 6
    assert t.short_rest_s == 3600
    assert t.long_rest_s == 8 * 3600
    assert t.min_advance_s == 600


def test_default_advance_categories():
    cats = load_rules_config().time.advance_categories
    assert set(cats) == {"hour", "day", "week"}
    assert cats["day"] == 86400
    assert cats["week"] == 7 * 86400
    assert cats["hour"] == 3600
    assert 0 < cats["hour"] < cats["day"]


def test_default_turn_s_is_a_quarter_hour():
    assert load_rules_config().time.turn_s == 900


def test_override_turn_s_keeps_siblings():
    cfg = load_rules_config(toml_text="[time]\nturn_s = 300\n")
    assert cfg.time.turn_s == 300
    assert cfg.time.min_advance_s == 600


def test_default_round_limit():
    assert load_rules_config().combat.max_rounds == 100


def test_default_robbery_percent():
    assert load_rules_config().defeat.robbery_gold_percent == 50


def test_default_left_to_die():
    d = load_rules_config().defeat
    assert d.left_to_die_hours_dice == "1d8"
    assert d.left_to_die_hp == 1


def test_default_xp_shares():
    xp = load_rules_config().xp
    assert xp.quest_minor_percent == 10
    assert xp.quest_medium_percent == 25
    assert xp.quest_major_percent == 50


def test_override_from_string():
    cfg = load_rules_config(toml_text="[combat]\nmax_rounds = 30\n")
    assert cfg.combat.max_rounds == 30


def test_override_keeps_other_keys():
    cfg = load_rules_config(toml_text="[combat]\nmax_rounds = 30\n")
    assert cfg.time.round_s == 6
    assert cfg.defeat.robbery_gold_percent == 50


def test_override_single_key_inside_section_keeps_siblings():
    cfg = load_rules_config(toml_text="[time]\nmin_advance_s = 60\n")
    assert cfg.time.min_advance_s == 60
    assert cfg.time.long_rest_s == 8 * 3600


def test_override_one_advance_category_keeps_others():
    cfg = load_rules_config(toml_text="[time.advance_categories]\nhour = 300\n")
    assert cfg.time.advance_categories["hour"] == 300
    assert cfg.time.advance_categories["day"] == 86400


def test_override_from_file(tmp_path):
    p = tmp_path / "ai-dm.toml"
    p.write_text("[defeat]\nrobbery_gold_percent = 25\n", encoding="utf-8")
    assert load_rules_config(path=p).defeat.robbery_gold_percent == 25


def test_override_does_not_leak_between_calls():
    load_rules_config(toml_text="[combat]\nmax_rounds = 5\n")
    assert load_rules_config().combat.max_rounds == 100


def test_unknown_top_level_key_is_error():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text="bogus = 1\n")


def test_unknown_key_in_section_is_error():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text="[combat]\nmax_roundz = 5\n")


def test_rules_config_direct_unknown_key_is_error():
    with pytest.raises(ValidationError):
        RulesConfig.model_validate({"bogus": 1})


def test_default_travel_pace():
    assert load_rules_config().time.travel_pace == {"slow": 3200, "normal": 4800, "fast": 6400}


def test_invalid_left_to_die_dice_is_error():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text='[defeat]\nleft_to_die_hours_dice = "abc"\n')


def test_default_autosave_keep():
    assert load_rules_config().saves.autosave_keep == 3


def test_override_autosave_keep():
    assert load_rules_config(toml_text="[saves]\nautosave_keep = 5\n").saves.autosave_keep == 5


# этап 2: новые секции RulesConfig. Значения give_item / gold -- в конфиге, выбраны тестировщиком
#   .scene:  max_player_turns=30, max_time_jump_s=3600 (скачок времени больше -- закрывает сцену)
#   .attitude: step=10 (за один npc_update), per_scene=20 (суммарно за сцену)
#   .limits: give_item_max_qty=20, max_enemies=6,
#            gold_explicit_max_cp_by_level: dict[int, int] -- потолок явной награды золотом в
#            медных (мм) по уровню героя 1..5: 5_000 / 10_000 / 25_000 / 50_000 / 100_000

def test_default_scene_section():
    scene = load_rules_config().scene
    assert scene.max_player_turns == 30
    assert scene.max_time_jump_s == 3600


def test_default_attitude_section():
    attitude = load_rules_config().attitude
    assert attitude.step == 10
    assert attitude.per_scene == 30


def test_default_locations_section():
    assert load_rules_config().locations.inside_max_m == 500


def test_default_limits_section():
    limits = load_rules_config().limits
    assert limits.give_item_max_qty == 20
    assert limits.max_enemies == 6


def test_default_gold_limits_by_level():
    gold = load_rules_config().limits.gold_explicit_max_cp_by_level
    assert gold == {
        1: 5_000, 2: 10_000, 3: 25_000, 4: 50_000, 5: 100_000,
        6: 150_000, 7: 200_000, 8: 300_000, 9: 400_000, 10: 500_000,
        11: 750_000, 12: 1_000_000, 13: 1_250_000, 14: 1_500_000, 15: 2_000_000,
        16: 2_500_000, 17: 3_500_000, 18: 5_000_000, 19: 7_500_000, 20: 10_000_000,
    }


def test_gold_limits_grow_with_level():
    gold = load_rules_config().limits.gold_explicit_max_cp_by_level
    values = [gold[level] for level in range(1, 21)]
    assert values == sorted(values)


def test_override_gold_limit_for_one_level_keeps_others():
    text = "[limits.gold_explicit_max_cp_by_level]\n3 = 99\n"
    gold = load_rules_config(text).limits.gold_explicit_max_cp_by_level
    assert gold[3] == 99
    assert gold[1] == 5_000


@pytest.mark.parametrize("section", ["scene", "attitude", "limits"])
def test_unknown_key_in_new_rules_section_is_rejected(section):
    with pytest.raises(ValidationError):
        load_rules_config(f"[{section}]\nbogus = 1\n")


# ключи потолка золота -- ровно 1..LEVEL_CAP (ревью партии 1, п.5; К0б: 1..20)

def test_gold_limits_extra_level_is_rejected():
    text = "[limits.gold_explicit_max_cp_by_level]\n21 = 500000\n"
    with pytest.raises(ValidationError):
        load_rules_config(text)


def test_gold_limits_extra_level_zero_is_rejected():
    text = "[limits.gold_explicit_max_cp_by_level]\n0 = 1\n"
    with pytest.raises(ValidationError):
        load_rules_config(text)


def test_gold_limits_missing_level_is_rejected():
    data = load_rules_config().model_dump()
    del data["limits"]["gold_explicit_max_cp_by_level"][4]
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_gold_limits_missing_level_20_is_rejected():
    data = load_rules_config().model_dump()
    del data["limits"]["gold_explicit_max_cp_by_level"][20]
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_gold_limits_missing_level_6_is_rejected():
    data = load_rules_config().model_dump()
    del data["limits"]["gold_explicit_max_cp_by_level"][6]
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_gold_limits_level_5_cap_is_no_longer_enough():
    data = load_rules_config().model_dump()
    gold = data["limits"]["gold_explicit_max_cp_by_level"]
    data["limits"]["gold_explicit_max_cp_by_level"] = {k: v for k, v in gold.items() if k <= 5}
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


# потолок уровня в конфиге и предел редкости по уровням

def test_level_cap_is_20():
    assert LEVEL_CAP == 20


def test_level_cap_equals_max_level_of_xp_table(registry):
    from ai_dm.rules.progression import max_level

    assert max_level(registry) == LEVEL_CAP


def test_default_rarity_cap_by_level():
    cap = load_rules_config().loot.rarity_cap_by_level
    assert sorted(cap) == list(range(1, 21))
    assert [cap[level] for level in range(1, 5)] == ["uncommon"] * 4
    assert [cap[level] for level in range(5, 11)] == ["rare"] * 6
    assert [cap[level] for level in range(11, 17)] == ["very_rare"] * 6
    assert [cap[level] for level in range(17, 21)] == ["legendary"] * 4


def test_rarity_cap_extra_level_is_rejected():
    data = load_rules_config().model_dump()
    data["loot"]["rarity_cap_by_level"][21] = "legendary"
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_rarity_cap_missing_level_is_rejected():
    data = load_rules_config().model_dump()
    del data["loot"]["rarity_cap_by_level"][19]
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_rarity_cap_level_zero_is_rejected():
    data = load_rules_config().model_dump()
    data["loot"]["rarity_cap_by_level"][0] = "common"
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


def test_rarity_cap_only_five_levels_is_rejected():
    data = load_rules_config().model_dump()
    cap = data["loot"]["rarity_cap_by_level"]
    data["loot"]["rarity_cap_by_level"] = {k: v for k, v in cap.items() if k <= 5}
    with pytest.raises(ValidationError):
        RulesConfig.model_validate(data)


# К7х: [combat].fall_step_ft и [disarm].mode / enemy_chance

def test_default_fall_step_is_ten_feet():
    assert load_rules_config().combat.fall_step_ft == 10


def test_fall_step_can_be_overridden():
    assert load_rules_config(toml_text="[combat]\nfall_step_ft = 5\n").combat.fall_step_ft == 5


def test_fall_step_override_keeps_the_other_combat_keys():
    cfg = load_rules_config(toml_text="[combat]\nfall_step_ft = 5\n")
    assert cfg.combat.max_rounds == 100


def test_fall_step_must_be_an_integer():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text='[combat]\nfall_step_ft = "ten"\n')


def test_default_disarm_mode_and_chance():
    cfg = load_rules_config()
    assert (cfg.disarm.mode, cfg.disarm.enemy_chance) == ("check", 0)


def test_disarm_mode_save_is_allowed():
    assert load_rules_config(toml_text='[disarm]\nmode = "save"\n').disarm.mode == "save"


def test_disarm_mode_unknown_value_is_rejected():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text='[disarm]\nmode = "foo"\n')


@pytest.mark.parametrize("value", [0, 1, 50, 100])
def test_enemy_chance_in_range_is_allowed(value):
    cfg = load_rules_config(toml_text=f"[disarm]\nenemy_chance = {value}\n")
    assert cfg.disarm.enemy_chance == value


@pytest.mark.parametrize("value", [-1, 101, 1000])
def test_enemy_chance_out_of_range_is_rejected(value):
    with pytest.raises(ValidationError):
        load_rules_config(toml_text=f"[disarm]\nenemy_chance = {value}\n")


def test_default_day_parts():
    assert load_rules_config().time.day_parts == {
        "morning": 6, "day": 12, "evening": 18, "night": 21,
    }


def test_day_parts_valid_override_is_accepted():
    cfg = load_rules_config(toml_text="[time.day_parts]\nmorning = 5\nnight = 23\n")
    assert cfg.time.day_parts == {"morning": 5, "day": 12, "evening": 18, "night": 23}


def test_day_parts_extra_key_is_rejected():
    with pytest.raises(ValidationError):
        load_rules_config(toml_text="[time.day_parts]\ndusk = 20\n")


@pytest.mark.parametrize("body", ["morning = 13", "day = 18", "evening = 21", "night = 12"])
def test_day_parts_not_ascending_is_rejected(body):
    with pytest.raises(ValidationError):
        load_rules_config(toml_text=f"[time.day_parts]\n{body}\n")


@pytest.mark.parametrize("body", ["morning = -1", "night = 24"])
def test_day_parts_hour_out_of_day_is_rejected(body):
    with pytest.raises(ValidationError):
        load_rules_config(toml_text=f"[time.day_parts]\n{body}\n")


def time_config(day_parts):
    from ai_dm.config.settings import TimeConfig

    return TimeConfig(
        round_s=6, short_rest_s=3600, long_rest_s=28800, min_advance_s=600, turn_s=900,
        morning_hour=6, day_parts=day_parts, advance_categories={"hour": 3600},
        travel_pace={"normal": 4800}, route_kinds={}, transports={}, journey_from_s=7200,
    )


def test_day_parts_direct_valid_is_accepted():
    parts = {"morning": 6, "day": 12, "evening": 18, "night": 21}
    assert time_config(parts).day_parts == parts


@pytest.mark.parametrize("turn_s", [0, -1])
def test_turn_s_below_one_is_rejected(turn_s):
    from ai_dm.config.settings import TimeConfig

    with pytest.raises(ValidationError):
        TimeConfig(
            round_s=6, short_rest_s=3600, long_rest_s=28800, min_advance_s=600, turn_s=turn_s,
            morning_hour=6, day_parts={"morning": 6, "day": 12, "evening": 18, "night": 21},
            advance_categories={"hour": 3600}, travel_pace={"normal": 4800},
            route_kinds={}, transports={}, journey_from_s=7200,
        )


@pytest.mark.parametrize("missing", ["route_kinds", "transports", "journey_from_s"])
def test_time_config_without_route_kinds_or_transports_is_rejected(missing):
    from ai_dm.config.settings import TimeConfig

    fields = dict(
        round_s=6, short_rest_s=3600, long_rest_s=28800, min_advance_s=600, turn_s=900,
        morning_hour=6, day_parts={"morning": 6, "day": 12, "evening": 18, "night": 21},
        advance_categories={"hour": 3600}, travel_pace={"normal": 4800},
        route_kinds={}, transports={}, journey_from_s=7200,
    )
    del fields[missing]
    with pytest.raises(ValidationError) as caught:
        TimeConfig(**fields)
    assert [(e["type"], e["loc"]) for e in caught.value.errors()] == [("missing", (missing,))]


def test_default_config_journey_from_s_is_two_hours():
    # М0 П3а: порог «путь отрезками» и длина отрезка -- один ключ
    assert load_rules_config().time.journey_from_s == 7200


def journey_time_config(journey_from_s):
    from ai_dm.config.settings import TimeConfig

    return TimeConfig(
        round_s=6, short_rest_s=3600, long_rest_s=28800, min_advance_s=600, turn_s=900,
        morning_hour=6, day_parts={"morning": 6, "day": 12, "evening": 18, "night": 21},
        advance_categories={"hour": 3600}, travel_pace={"normal": 4800},
        route_kinds={}, transports={}, journey_from_s=journey_from_s,
    )


def test_journey_from_s_one_is_accepted():
    assert journey_time_config(1).journey_from_s == 1


@pytest.mark.parametrize("journey_from_s", [0, -1])
def test_journey_from_s_below_one_is_rejected(journey_from_s):
    with pytest.raises(ValidationError):
        journey_time_config(journey_from_s)


def test_day_parts_missing_key_is_rejected():
    with pytest.raises(ValidationError):
        time_config({"morning": 6, "day": 12, "evening": 18})


def test_day_parts_keys_in_wrong_order_are_rejected():
    with pytest.raises(ValidationError):
        time_config({"day": 12, "morning": 6, "evening": 18, "night": 21})


def test_day_parts_equal_hours_are_rejected():
    with pytest.raises(ValidationError):
        time_config({"morning": 6, "day": 6, "evening": 18, "night": 21})


def test_day_parts_edge_hours_0_and_23_are_accepted():
    toml = "[time.day_parts]\nmorning = 0\nday = 1\nevening = 2\nnight = 23\n"
    assert load_rules_config(toml_text=toml).time.day_parts["night"] == 23


def test_disarm_override_keeps_the_unarmed_types():
    cfg = load_rules_config(toml_text="[disarm]\nenemy_chance = 10\n")
    assert cfg.disarm.unarmed_types == ["humanoid", "fey"]


# М0 П6а: ступени отношения [attitude.tiers] и ключи механик со ступенями (п. 29 «Умолчаний»;
# имена ключей -- образец из плана, окончательные -- у кабана)

def tier_toml(*rows):
    return "".join(
        f'[[attitude.tiers]]\nid = "{tid}"\nname = "{tid}"\nfrom = {low}\n' for tid, low in rows
    )


TIER_KEYS = [
    ("parley", "friendly_tier", "buddy"),
    ("parley", "hostile_tier", "foe"),
    ("trade", "good_tier", "friend"),
    ("trade", "refuse_tier", "enemy"),
    ("services", "romance_tier", "close"),
    ("services", "free_tier", "friend"),
    ("survivors", "revenge_tier", "foe"),
]


@pytest.mark.parametrize("section,key,value", TIER_KEYS)
def test_default_tier_keys(section, key, value):
    assert getattr(getattr(load_rules_config(), section), key) == value


@pytest.mark.parametrize("section,key,value", TIER_KEYS)
def test_unknown_tier_id_in_key_is_error_with_key_name(section, key, value):
    # тот же ключ с настоящим id грузится, с чужим -- ошибка с именем ключа
    load_rules_config(toml_text=f'[{section}]\n{key} = "{value}"\n')
    with pytest.raises(ValidationError, match=key):
        load_rules_config(toml_text=f'[{section}]\n{key} = "nobody"\n')


def test_refuse_tier_equal_to_good_tier_is_error():
    load_rules_config(toml_text='[trade]\nrefuse_tier = "buddy"\n')
    with pytest.raises(ValidationError, match="refuse_tier"):
        load_rules_config(toml_text='[trade]\nrefuse_tier = "friend"\n')


def test_refuse_tier_above_good_tier_is_error():
    load_rules_config(toml_text='[trade]\nrefuse_tier = "buddy"\n')
    with pytest.raises(ValidationError, match="refuse_tier"):
        load_rules_config(toml_text='[trade]\nrefuse_tier = "close"\n')


def test_refuse_tier_just_below_good_tier_is_fine():
    cfg = load_rules_config(toml_text='[trade]\nrefuse_tier = "buddy"\n')
    assert cfg.trade.refuse_tier == "buddy"


GOOD_TIERS = (
    ("enemy", -100), ("foe", -49), ("neutral", -29), ("buddy", 30), ("friend", 50), ("close", 90),
)


def tiers_with(index, row):
    rows = list(GOOD_TIERS)
    rows[index] = row
    return tier_toml(*rows)


def test_tier_bounds_not_growing_are_error():
    load_rules_config(toml_text=tier_toml(*GOOD_TIERS))
    with pytest.raises(ValidationError, match="tiers"):
        load_rules_config(toml_text=tiers_with(2, ("neutral", -49)))


def test_tier_bounds_descending_are_error():
    load_rules_config(toml_text=tier_toml(*GOOD_TIERS))
    with pytest.raises(ValidationError, match="tiers"):
        load_rules_config(toml_text=tiers_with(2, ("neutral", -60)))


def test_duplicate_tier_id_is_error():
    load_rules_config(toml_text=tier_toml(*GOOD_TIERS))
    with pytest.raises(ValidationError, match="tiers"):
        load_rules_config(toml_text=tiers_with(2, ("foe", -29)))


def test_empty_tier_list_is_error():
    load_rules_config(toml_text=tier_toml(*GOOD_TIERS))
    with pytest.raises(ValidationError, match="tiers"):
        load_rules_config(toml_text="[attitude]\ntiers = []\n")


OLD_ATTITUDE_KEYS = [
    ("parley", "friendly_attitude", 30),
    ("parley", "hostile_attitude", -30),
    ("trade", "attitude_good_from", 50),
    ("trade", "attitude_refuse_at", -50),
    ("services", "romance_from", 90),
    ("survivors", "revenge_attitude_max", -40),
]


@pytest.mark.parametrize("section,key,value", OLD_ATTITUDE_KEYS)
def test_old_numeric_attitude_key_is_load_error_with_its_name(section, key, value):
    with pytest.raises(ValidationError, match=key):
        load_rules_config(toml_text=f"[{section}]\n{key} = {value}\n")


def test_haggle_hostile_below_stays_a_numeric_key():
    cfg = load_rules_config(toml_text="[trade]\nhaggle_hostile_below = 5\n")
    assert cfg.trade.haggle_hostile_below == 5


# шаг 267 П2: пороги к6 ответа противника и срок засады (docs/plan-267.md, «Тесты» 12, 16а)

def test_reprisal_default_dice_thresholds():
    reprisal = load_rules_config().reprisal
    assert (reprisal.help_from, reprisal.ambush_from) == (3, 5)


def test_reprisal_default_ambush_days_is_seven():
    assert load_rules_config().reprisal.ambush_days == 7


def test_reprisal_thresholds_come_from_toml():
    reprisal = load_rules_config(
        toml_text="[reprisal]\nhelp_from = 2\nambush_from = 4\nambush_days = 3\n"
    ).reprisal
    assert (reprisal.help_from, reprisal.ambush_from, reprisal.ambush_days) == (2, 4, 3)


def test_reprisal_help_from_above_ambush_from_is_config_error():
    # предусловие: те же ключи с верным порядком грузятся (иначе ошибка -- от незнакомого ключа)
    load_rules_config(toml_text="[reprisal]\nhelp_from = 4\nambush_from = 6\n")
    with pytest.raises(ValidationError):
        load_rules_config(toml_text="[reprisal]\nhelp_from = 6\nambush_from = 4\n")


def test_reprisal_equal_thresholds_load():
    # подмоге места нет: 1..help_from-1 без ответа, от ambush_from -- засада
    reprisal = load_rules_config(toml_text="[reprisal]\nhelp_from = 5\nambush_from = 5\n").reprisal
    assert reprisal.help_from == reprisal.ambush_from == 5
