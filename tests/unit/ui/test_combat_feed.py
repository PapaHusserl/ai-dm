# Журнал боя в ленте (docs/plan-pk.md, П2б; решения 13 и 29): ai_dm.ui.combat_feed.feed_lines
from pathlib import Path

from ai_dm.ui.combat_feed import feed_lines

GOLDEN = Path(__file__).resolve().parents[2] / "golden" / "goblins3_win.txt"
HEAD_GOBLIN2 = "--- раунд 1, ход: Воин-гоблин 2 ---"


def test_action_with_two_details_is_one_line_joined_by_dot():
    lines = [
        "Воин-гоблин 1 -> Арн: Атака (короткий лук): d20 (17) + 4 бонус атаки = 21 "
        "против КД 19 → попадание",
        "  Урон (короткий лук): 1d6 (3) + 2 = 5 колющий",
        "  Арн: HP 7/12",
    ]
    out, _ = feed_lines(lines)
    assert out == [
        "Воин-гоблин 1 -> Арн: Атака (короткий лук): d20 (17) + 4 бонус атаки = 21 против КД 19 → "
        "попадание · Урон (короткий лук): 1d6 (3) + 2 = 5 колющий · Арн: HP 7/12"
    ]


def test_action_without_details_stays_as_is():
    out, _ = feed_lines(["Воин-гоблин 2 идёт: У двери"])
    assert out == ["Воин-гоблин 2 идёт: У двери"]


def test_three_details_keep_order_of_the_log():
    lines = [
        "Арн -> Воин-гоблин 1: Атака (длинный меч): d20 (13) + 3 Сил = 18 против КД 15 → попадание",
        "  Урон: 5 рубящий",
        "  Воин-гоблин 1: HP 5/10",
        "  Воин-гоблин 1: Ослабление",
    ]
    out, _ = feed_lines(lines)
    assert len(out) == 1
    assert out[0].count(" · ") == 3
    details = ["Урон: 5 рубящий", "Воин-гоблин 1: HP 5/10", "Воин-гоблин 1: Ослабление"]
    assert out[0].split(" · ")[1:] == details


def test_details_join_their_own_action_not_the_next_one():
    out, _ = feed_lines(["Первый", "  подробность", "Второй"])
    assert out == ["Первый · подробность", "Второй"]


def test_round_line_stands_once_per_round_and_no_turn_headers():
    lines = [
        HEAD_GOBLIN2, "действие 1",
        "--- раунд 1, ход: Воин-гоблин 1 ---", "действие 2",
        "--- раунд 2, ход: Арн ---", "действие 3",
    ]
    out, shown = feed_lines(lines)
    assert out == ["— раунд 1 —", "действие 1", "действие 2", "— раунд 2 —", "действие 3"]
    assert shown == "2"


def test_round_already_shown_is_not_repeated():
    out, shown = feed_lines([HEAD_GOBLIN2, "действие"], shown_round="1")
    assert out == ["действие"]
    assert shown == "1"


def test_new_round_after_shown_round_is_written():
    out, _ = feed_lines(["--- раунд 2, ход: Арн ---", "действие"], shown_round="1")
    assert out == ["— раунд 2 —", "действие"]


def test_fight_start_resets_round_count():
    out, shown = feed_lines(["Бой начался", HEAD_GOBLIN2, "действие"], shown_round="1")
    assert out == ["Бой начался", "— раунд 1 —", "действие"]
    assert shown == "1"


def test_fight_start_without_turn_head_returns_no_shown_round():
    out, shown = feed_lines(["Бой начался"], shown_round="2")
    assert out == ["Бой начался"]
    assert shown is None


def test_detail_right_after_turn_head_is_not_glued_to_round_line():
    out, _ = feed_lines([HEAD_GOBLIN2, "  Арн: HP 7/12"])
    assert out == ["— раунд 1 —", "Арн: HP 7/12"]


def test_detail_right_after_turn_head_is_not_glued_to_previous_turn_action():
    out, _ = feed_lines(["действие", HEAD_GOBLIN2, "  Арн: HP 7/12"], shown_round="1")
    assert out == ["действие", "Арн: HP 7/12"]


def test_detail_at_list_start_is_its_own_line_without_indent():
    out, _ = feed_lines(["  Арн: HP 7/12", "действие"])
    assert out == ["Арн: HP 7/12", "действие"]


def test_empty_lines_keep_shown_round():
    assert feed_lines([], shown_round="3") == ([], "3")


def test_golden_goblins3_win_in_39_lines_with_23_dots_and_no_indent():
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    out, shown = feed_lines(lines)
    assert len(out) == 39
    assert sum(x.count(" · ") for x in out) == 23
    assert not [x for x in out if x.startswith(" ")]
    assert shown == "6"
