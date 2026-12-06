"""Журнал боя в ленте TUI: действие с подробностями -- одной строкой (plan-pk.md, 13, 29)."""

import re

ROUND_HEAD = re.compile(r"^--- раунд (\d+), ход: .+ ---$")
FIGHT_START = "Бой начался"
DETAIL = "  "
JOIN = " · "


def feed_lines(lines, shown_round=None):
    # строки лога боя -> строки ленты и номер последнего показанного раунда; заголовок хода
    # даёт «— раунд N —» только при смене раунда (решение 29), «Бой начался» сбрасывает счёт
    # подробность клеится только к строке действия того же хода; без неё -- своей строкой
    out = []
    joinable = False
    for line in lines:
        head = ROUND_HEAD.match(line)
        if head:
            joinable = False
            if head.group(1) != shown_round:
                shown_round = head.group(1)
                out.append(f"— раунд {shown_round} —")
        elif line.startswith(DETAIL):
            if joinable:
                out[-1] += JOIN + line.strip()
            else:
                out.append(line.strip())
        else:
            if line == FIGHT_START:
                shown_round = None
            out.append(line)
            joinable = True
    return out, shown_round
