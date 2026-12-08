# 174. Мутант merge_new 27 — запись added при догрузке пака
status: done
priority: low
updated: 2026-12-08

(mutmut У1 П4, docs/plan-u1.md) `ai_dm.campaign.merge.x_merge_new__mutmut_27` выжил: `report.added.append(f"{kind}:{entity.id}")`
→ `append(None)` в цикле `adds` не ловится тестами. Строка старая, не из П4.

## Закрыто
Р3.8, 2026-12-08: тест `test_merge_new_reports_added_faction` (`tests/unit/campaign/test_delays.py`) — docs/plan-r3.md, шаг 8.
