# К8. Умения 6–10 воинских классов

## Суть

Герой 6–10 уровня у варвара, воина, монаха, плута и паладина (с подклассами из репо) играет по SRD 5.2.
Сейчас на уровнях 6–10 у этих классов в YAML есть только ASI; подклассы обрываются на 3-м
(у Преданности — заклинания на 5). Масштабирование уже есть: число ярости (6), Второе дыхание (10),
Божественный канал (6), мастерство оружия варвара (10). Образец — К8с (docs/plan-k8s.md):
строки `features:` в `<class>.yaml`, YAML в `srd/data/features/`, код в `combat/actions/`,
dev-герой — `devtools/grid_heroes.py:build_hero`.

Опись (по SRD 5.2 по памяти разведчика, сверка с open5e `srd-2024` — в простых шагах):

| Класс | Ур. | Умения |
|---|---|---|
| Варвар | 6–10 | Mindless Rage (Берсерк, 6), Feral Instinct и Instinctive Pounce (7), Brutal Strike (9), Intimidating Presence (Берсерк, 10) |
| Воин | 6–10 | Additional Fighting Style (Чемпион, 7), Indomitable и Tactical Master (9), Heroic Warrior (Чемпион, 10) |
| Монах | 6–10 | Empowered Strikes и Wholeness of Body (Открытая ладонь, 6), Evasion (7), Acrobatic Movement (9), Heightened Focus и Self-Restoration (10) |
| Плут | 6–10 | Expertise (6), Reliable Talent и Evasion (7), Supreme Sneak (Вор, 9) |
| Паладин | 6–10 | Aura of Protection (6), Aura of Devotion (Преданность, 7), Abjure Foes и заклинания клятвы 9 (9), Aura of Courage (10) |
| Следопыт | 7 | Охотник — Defensive Tactics (BACKLOG 318) |

Не проверено разведчиком: урон ярости +3 на 9, Unarmored Movement +15/+20 на 6/10, кость Martial Arts,
Наложение рук по уровням — сверить в простых шагах.

## Решения

1. Шаг сложный — раскладывает `kaban-raskladchik` на простые шаги по классам, коммит на каждый (Влад, 2026-12-14).
2. BACKLOG 54 и 58 (монстры: повторные спасброски, перезарядка, коготь упыря) — из К8 в К10 (Влад, 2026-12-14).
3. BACKLOG 318 — в К8 только 7-й уровень Охотника (Defensive Tactics); 11 и 15 — к К11 (Влад, 2026-12-14).
4. BACKLOG 319 — в К8: общий путь «умение вне боя» отдельным простым шагом; подключить Второе дыхание,
   Неутомимость, Наложение рук, Целостность тела и другие такие умения (Влад, 2026-12-14).
5. Р1 = а: умение вне боя — текстом хода, рассказчик шлёт `use_feature` (Влад, 2026-12-14).
6. Р2 = а: недостающие заклинания паладина 3-го круга дописать в К8.9 (Влад, 2026-12-14; рекомендация была «б»).
7. Р3 = а: догон пропущенных выборов — меню при загрузке, К8.11 в силе (Влад, 2026-12-14).
8. К8.3: Жестокий удар — бесплатные пункты меню «Жестокий удар — толчок / подсечка» до атаки, как варианты Хитрого
   удара плута (Влад, 2026-12-14).
9. К8.3: Ответный удар (Берсерк 10) срабатывает сам, если реакция не потрачена, как Отражение атак (Влад, 2026-12-14).
10. К8.3: Инстинктивный бросок — механикой: пункт «Ярость с броском в <зону>» — ярость и переход в соседнюю зону без
    траты движения (Влад, 2026-12-14; в раскладке было «текстом»).
11. К8.4: Несгибаемость срабатывает сама на первый проваленный спасбросок, который переброс с прибавкой может спасти,
    как Тактический ум и вдохновение (Влад, 2026-12-14).
12. К8.4: Мастер тактики — бесплатные пункты меню «Мастер тактики — толчок / ослабление / замедление» до атаки, на одну
    следующую атаку оружием с мастерством, как Жестокий удар (Влад, 2026-12-14).

## Простые шаги

Раскладчик, 2026-12-14, HEAD 36cecfb. Двенадцать шагов, каждый — свой коммит. Данные — `src/ai_dm/srd/data/` (ниже `data/`),
код — `src/ai_dm/`. Общее для шагов К8.3–К8.10:

- первым делом — сверка умений шага с open5e `srd-2024` (источник сверки проекта — решение 47 К3, `plan-k3.md:88`):
  уровень, текст, числа; расхождение с описью — править по open5e и записать строкой в «Правки по ревью»;
- образец — К8с П1 (`docs/plan-k8s.md`, «Файлы»): строка `features:` в YAML класса или подкласса, YAML умения в
  `data/features/`, код в `combat/actions/<класс>.py`, пункт меню боя — `combat/available.py` + таблица `combat/engine.py:117`
  + `ui/menu_rows.py:18` + `ui/combat_menu.py:46`;
- тесты — новыми файлами `tests/unit/<каталог>/test_k8_<N>_*.py`; в каждом — `build_hero(<класс>, 10, registry)`
  (`devtools/grid_heroes.py:201`) имеет умения шага, герой 5-го уровня — нет;
- проверка шага — одна команда: `uv run pytest -q <файлы шага> tests/unit/content tests/unit/devtools && uv run ruff check
  src tests && make smells` → все passed, ruff чист, smells ≤ 200 (сейчас 199 — запас 1; вырос — упростить в том же шаге).
  Прогон — щадяще (`taskpolicy -b`, handoff). `make cov`, `make dead`, mutmut — один раз, в К8.12 (как 150.11);
- умение без механики зон (лазание, бег по воде, рывок на полскорости) — текст на листе и в контексте мастера, как
  Странствие (решение 8 К8с); строка в `docs/rules-adaptation.md` — в К8.12.

1. **К8.1 Общий путь «умение вне боя»** (BACKLOG 319, решение 4): новый запрос рассказчика `use_feature` (`feature_id`,
   дальше — поля К8.2) по образцу `UseItem` (`protocol/requests.py:407`) и обработчика `use_item`
   (`protocol/handlers/resources.py:451`, `heal_once` :500); таблица «умение → функция» в новом
   `protocol/handlers/feature_use.py`; подключить Второе дыхание и Неутомимость — правило вынести из
   `combat/actions/features.py:8` и `:25` в общую функцию (`rules/`), бой зовёт её же; отказы: нет умения, пул пуст, идёт
   бой; строка правила в промпте мастера и сдвиг `STATIC_MAX` (`tests/unit/master/test_static_budget.py:109`) — по замеру
   `make prompt-budget` — файлы: `protocol/requests.py`, `protocol/handlers/feature_use.py` (новый),
   `protocol/handlers/__init__.py`, `rules/feature_use.py` (новый), `combat/actions/features.py`, `master/prompt.py`,
   `tests/unit/master/test_static_budget.py` — проверка: `uv run pytest -q tests/unit/protocol/test_k8_1_use_feature.py
   tests/unit/combat/test_k8s_tireless.py tests/unit/master/test_static_budget.py && uv run ruff check src tests && make
   smells` → passed; воин вне боя: HP +1d10 + уровень, пул −1; следопыт 10: `hp_temp`, пул −1; пустой пул и бой — отказ —
   после: нет (Р1 — до старта).
2. **К8.2 Наложение рук вне боя** (BACKLOG 319): в `use_feature` — поля `target` (герой или NPC сцены, образец
   `spell_target`, `resources.py:528`) и `amount`/`cure`; правило вынести из `combat/actions/paladin.py:235` в общую
   функцию; лечение очками запаса, 5 очков — снять отравление — файлы: `protocol/requests.py`,
   `protocol/handlers/feature_use.py`, `rules/feature_use.py`, `combat/actions/paladin.py` — проверка: `uv run pytest -q
   tests/unit/protocol/test_k8_2_lay_on_hands.py tests/unit/combat/test_k6_p3_paladin.py && uv run ruff check src tests &&
   make smells` → passed; на себя и на NPC, больше запаса — отказ, отравление снято за 5 — после: 1.
3. **К8.3 Варвар 6–10**: Mindless Rage (Берсерк 6: в ярости иммунитет к очарованию и испугу, состояния снимаются при входе
   в ярость), Feral Instinct (7: преимущество на инициативу — `combat/initiative.py:11`), Instinctive Pounce (7: текст),
   Brutal Strike (9: при Безрассудной атаке отказ от преимущества одной атаки → +1d10 урона и толчок либо замедление —
   эффекты мастерств `data/masteries/push.yaml`, `slow.yaml`), умение Берсерка 10-го уровня — по сверке (опись называет
   Intimidating Presence; по памяти раскладчика в SRD 5.2 на 10-м — Retaliation, Intimidating Presence — на 14-м; не
   проверено: open5e не открывал). Урон ярости +3 с 9-го уже есть (`rules/rage.py:10`) — файлы: `data/classes/barbarian.yaml`,
   `data/subclasses/barbarian/berserker.yaml`, `data/features/` (4–5 новых), `combat/actions/barbarian.py`,
   `combat/initiative.py`, `combat/available.py`, `combat/engine.py`, `ui/menu_rows.py`, `ui/combat_menu.py` — проверка:
   `uv run pytest -q tests/unit/combat/test_k8_3_barbarian.py tests/unit/content tests/unit/devtools && uv run ruff check src
   tests && make smells` → passed — после: нет.
4. **К8.4 Воин 6–10**: Additional Fighting Style (Чемпион 7: второй боевой стиль в меню уровня — образец выбора
   `rules/progression.py:295`, `:360`, `:483`), Indomitable (9: провален спасбросок — переброс с прибавкой уровня воина,
   пул 1, длинный отдых; срабатывает как Тактический ум — образец `rules/tactical_mind.py:9`), Tactical Master (9: в атаке
   оружием с мастерством — вместо него push, sap или slow; варианты в меню атаки), Heroic Warrior (Чемпион 10: в начале хода
   в бою без героического вдохновения — получить его, `state/hero.py:324`). Второе дыхание ×4 с 10-го уже есть — файлы:
   `data/subclasses/fighter/champion.yaml`, `data/classes/fighter.yaml`, `data/features/` (4 новых), `rules/progression.py`,
   `rules/indomitable.py` (новый), `rules/checks.py`, `combat/actions/fighter.py`, `combat/available.py` — проверка: `uv run
   pytest -q tests/unit/rules/test_k8_4_fighter.py tests/unit/combat/test_k8_4_fighter.py tests/unit/content
   tests/unit/devtools && uv run ruff check src tests && make smells` → passed — после: нет.
5. **К8.5 Монах 6–10, постоянные умения**: Empowered Strikes (6: безоружный удар — урон силовым полем), Evasion (7:
   спасбросок Лов на половину урона — успех 0, провал половина; не действует при недееспособности) — одно умение
   `evasion.yaml` на монаха и плута, код — в месте расчёта «половина при успехе» (`combat/actions/cast.py:328`,
   `combat/aura.py:64`; ловушки и `damage` вне боя — не проверено: место найти grep-ом в шаге), Acrobatic Movement (9:
   текст), Self-Restoration (10: в конце своего хода снимается одно из состояний — очарован, испуган, отравлен), Unarmored
   Movement +15 с 6-го и +20 с 10-го — сейчас в `data/features/unarmored_movement.yaml` постоянное `value: 10`, нужна
   прибавка по уровню (поле эффекта по образцу `max_by_level`, `content/models/common.py:233`; читает
   `rules/derived.py:668`) — файлы: `data/classes/monk.yaml`, `data/features/` (4 новых + `unarmored_movement.yaml`),
   `content/models/common.py`, `rules/derived.py`, `combat/actions/monk.py`, `combat/actions/cast.py`, `combat/aura.py` —
   проверка: `uv run pytest -q tests/unit/rules/test_k8_5_monk.py tests/unit/combat/test_k8_5_monk.py tests/unit/content
   tests/unit/devtools && uv run ruff check src tests && make smells` → passed; `/sheet` монаха-человека: 6 ур. — 45 фт.,
   10 ур. — 50 фт. — после: нет.
6. **К8.6 Монах 6–10, умения с действием**: Wholeness of Body (Открытая ладонь 6: бонусным действием лечение — кость боевых
   искусств + мод. Мдр, раз — мод. Мдр (не меньше 1), длинный отдых; в бою — пункт меню, вне боя — строка в таблице
   `use_feature` из К8.1; минимум пула — как у Неутомимости, `max_add`), Heightened Focus (10: Шквал ударов — три удара;
   Терпеливая оборона за очко — временные HP 2 кости боевых искусств; Шаг ветра с союзником — текст) — файлы:
   `data/subclasses/monk/open_hand.yaml`, `data/classes/monk.yaml`, `data/features/` (2 новых), `combat/actions/monk.py`,
   `combat/available.py`, `combat/engine.py`, `ui/menu_rows.py`, `ui/combat_menu.py`, `rules/feature_use.py`,
   `protocol/handlers/feature_use.py` — проверка: `uv run pytest -q tests/unit/combat/test_k8_6_monk.py
   tests/unit/protocol/test_k8_6_wholeness.py tests/unit/content tests/unit/devtools && uv run ruff check src tests && make
   smells` → passed — после: 1, 5.
7. **К8.7 Плут 6–10**: Expertise (6: ещё два навыка — вторая строка `expertise` в `rogue.yaml`; счёт — `expertise_total`,
   `rules/progression.py:222`; живой плут выше 6-го доберёт меню догона К8с — `expertise_due` :247), Reliable Talent (7:
   проверка освоенного навыка — на к20 меньше 10 считается 10), Evasion (7: только строка в `rogue.yaml`, код — из К8.5),
   Supreme Sneak (Вор 9: вариант Хитрого удара «скрытная атака» за 1к6 — атака из укрытия не снимает невидимость; образец —
   варианты `cunning_strike` в `combat/actions/rogue.py`). Рост костей Скрытой атаки до 5к6 на 9-м — не проверено: в шаге
   проверить тестом — файлы: `data/classes/rogue.yaml`, `data/subclasses/rogue/thief.yaml`, `data/features/` (2 новых),
   `rules/checks.py`, `combat/actions/rogue.py`, `combat/available.py` — проверка: `uv run pytest -q
   tests/unit/rules/test_k8_7_rogue.py tests/unit/combat/test_k8_7_rogue.py tests/unit/game/test_k8s_expertise_catchup.py
   tests/unit/content tests/unit/devtools && uv run ruff check src tests && make smells` → passed — после: 5.
8. **К8.8 Паладин, ауры**: Aura of Protection (6: мод. Хар, не меньше +1, к спасброскам паладина и союзников в его зоне,
   пока паладин дееспособен — `rules/derived.py:134` для героя, спасброски союзников в бою — по стороне и зоне), Aura of
   Devotion (Преданность 7: в ауре иммунитет к очарованию), Aura of Courage (10: в ауре иммунитет к испугу, наложенный испуг
   в ауре не действует) — одна функция «ауры паладина» на три умения — файлы: `data/classes/paladin.yaml`,
   `data/subclasses/paladin/oath_of_devotion.yaml`, `data/features/` (3 новых), `rules/paladin_aura.py` (новый),
   `rules/derived.py`, `rules/modifiers/conditions.py` — проверка: `uv run pytest -q tests/unit/rules/test_k8_8_auras.py
   tests/unit/combat/test_k8_8_auras.py tests/unit/content tests/unit/devtools && uv run ruff check src tests && make smells`
   → passed; `/sheet` паладина 6 с Хар 16: спасброски +3 — после: нет.
9. **К8.9 Паладин 9**: Abjure Foes (вариант Божественного канала: действием до мод. Хар врагов в зоне — спасбросок Мдр,
   провал — испуг на минуту или до урона; образец варианта канала — `combat/actions/paladin_channel.py`, `sacred_weapon`),
   заклинания клятвы 9-го уровня — `oath_of_devotion_spells_9.yaml` по образцу `oath_of_devotion_spells_5.yaml`
   (`beacon_of_hope`, `dispel_magic` — оба файла в `data/spells/` есть), сверка списка паладина 3-го круга с open5e: в
   данных шесть (`create_food_and_water`, `daylight`, `dispel_magic`, `magic_circle`, `remove_curse`, `revivify`);
   недостающие — по Р2 — файлы: `data/classes/paladin.yaml`, `data/subclasses/paladin/oath_of_devotion.yaml`,
   `data/features/` (2 новых), `combat/actions/paladin_channel.py`, `combat/available.py` — проверка: `uv run pytest -q
   tests/unit/combat/test_k8_9_paladin.py tests/unit/combat/test_k6_p3_paladin.py tests/unit/content tests/unit/devtools &&
   uv run ruff check src tests && make smells` → passed — после: 8 (испуг и Аура отваги — общий код состояний).
10. **К8.10 Охотник 7 — Defensive Tactics** (BACKLOG 318, только 7-й уровень — решение 3): выбор из двух в меню 7-го
    уровня и смена на отдыхе — образец «Добычи охотника» (`hunters_prey`, `protocol/handlers/resources.py:1598`
    `prey_invalid`, `:1608` `apply_prey`); Escape the Horde — провоцированные атаки по герою с помехой
    (`combat/opportunity.py:24`); Multiattack Defense — существо, попавшее по герою, до конца хода атакует его с помехой —
    файлы: `data/subclasses/ranger/hunter.yaml`, `data/features/` (1–3 новых), `rules/progression.py`,
    `combat/opportunity.py`, `combat/actions/attack.py`, `protocol/handlers/resources.py` — проверка: `uv run pytest -q
    tests/unit/combat/test_k8_10_hunter.py tests/unit/rules/test_k8_10_hunter.py tests/unit/content tests/unit/devtools && uv
    run ruff check src tests && make smells` → passed — после: нет.
11. **К8.11 Догон пропущенных выборов при загрузке** (только при Р3 = а; иначе шаг пропускается, ⛔ в ROADMAP): герой выше
    7-го без второго стиля Чемпиона или без Тактики Охотника получает меню при запуске и `/load` — обобщение догона
    экспертизы К8с (`rules/progression.py` `expertise_owed`, `game/app.py:200` `start_pending`, `:212` `menu_for`, `:468`
    `choose_expertise`) — файлы: `rules/progression.py`, `game/app.py` — проверка: `uv run pytest -q
    tests/unit/game/test_k8_11_catchup.py tests/unit/game/test_k8s_expertise_catchup.py && uv run ruff check src tests && make
    smells` → passed — после: 4, 10.
12. **К8.12 Закрытие**: скрипт сверки умений 6–10 пяти классов и подклассов с open5e (scratchpad, в репо не идёт; образец —
    «Приёмка» К8с); `docs/rules-adaptation.md` — раздел «Воинские классы 6–10 (К8)» и «Умения вне боя»;
    `docs/glossary.md` — новые названия; `docs/TZ.md` — строка об уровнях (образец — решение 2 К8с); `docs/ARCHITECTURE.md` —
    запрос `use_feature`; ворота целиком (`make cov`, `make smells`, `make dead`, mutmut по изменённым функциям с узким
    TESTS — гонит оркестратор, handoff); «Итог»; карточка `docs/done/319-…`; 318 остаётся в BACKLOG (11 и 15 — К11); ✅ в
    ROADMAP; handoff — проверка: `make cov` → ≥ 94 %, 0 failed; `make smells` ≤ 200; `make dead` чисто — после: 1–11.

Порядок. Общий путь «умение вне боя» — первым (К8.1–К8.2), до классов: три его умения (Второе дыхание, Неутомимость,
Наложение рук) уже в коде и от шагов классов не зависят; это единственный шаг с новым запросом рассказчика и сдвигом
`STATIC_MAX` — самый рискованный, его живую проверку Влад может начать, пока идут классы; Целостность тела (К8.6) тогда
сразу пишется одной функцией для боя и вне боя, строкой в готовую таблицу, а не переделывается в конце. Классы — от
простого к связанному: варвар и воин независимы; монах раньше плута — у них общее Уклонение; ауры паладина раньше
Отвержения врагов — общий код испуга; Охотник и догон — после классов; закрытие — последним. К8.3, К8.4, К8.5, К8.8, К8.10
друг от друга не зависят — при заминке на одном сессия берёт следующий.

### Развилки Владу

- **Р1. Как игрок применяет умение вне боя** (блокирует К8.1). (а) текстом хода: рассказчик шлёт запрос `use_feature`, как
  `use_item` и `cast_spell`; цена — правило в промпте мастера, `STATIC_MAX` растёт (≈ десятки токенов, вход кэшируется);
  (б) командой игрока (`/use <умение>`, как `/cunning`) — промпт не растёт, но рассказчик о применении не знает и сцену
  не описывает. Рекомендую (а): так уже работают предметы и заклинания; вариант (б) Р-К8с-3 описывал то же.
- **Р2. Недостающие заклинания паладина 3-го круга** (блокирует состав К8.9). С 9-го уровня у паладина ячейки 3-го круга,
  в данных шесть заклинаний; сверка с open5e может показать недостающие (как четыре у следопыта в К8с, решение 6 там).
  (а) дописать недостающие YAML в К8.9; (б) в К8.9 только сверка, недостающие — пунктом беклога в К9 «Умения 6–10
  заклинателей». Рекомендую (б): К8 — про умения, шаг и так двенадцать простых; паладин до К9 играет шестью.
- **Р3. Догон пропущенных выборов у живых героев** (блокирует К8.11). Герой, уже переросший 7-й уровень, второй стиль
  Чемпиона и Тактику Охотника сам не получит. (а) меню при загрузке, как догон экспертизы К8с (решения 4 и 9 там);
  (б) без догона — выбор придёт только новым героям. Рекомендую (а): правило К8с уже принято, цена — К8.11. Классы и
  уровни живых героев, кроме Грея и Миры (следопыты 11, Повелители зверей — `plan-k8s.md:205`), не проверено: формат
  сейвов не разбирал.

### Решено раскладчиком

- Коды — К8.1…К8.12 (как 150.1…150.11), не К8а…: буквенный ряд упирается в занятый код К8с.
- Сверка с SRD — в начале каждого шага класса и сводным скриптом в К8.12; при расхождении с описью прав open5e.
  Умение Берсерка 10-го уровня — какое даст сверка (см. К8.3).
- Монах и паладин — по два шага: постоянные умения и умения с действием — разная природа и разные файлы.
- Уклонение — одно умение на монаха и плута, код в К8.5; у плута в К8.7 — только строка YAML.
- Несгибаемость срабатывает сама при провале спасброска, как Тактический ум (`rules/tactical_mind.py`); если в шаге
  окажется, что Тактический ум спрашивает игрока, — Несгибаемость спрашивает так же.
- Жестокий удар и Мастер тактики переиспользуют эффекты мастерств оружия (`push`, `sap`, `slow`), своих не заводят.
- Ауры паладина действуют на него и на существ его стороны в его зоне боя; вне боя — только на спасброски паладина.
- Умения без механики зон (Instinctive Pounce, Acrobatic Movement, Шаг ветра с союзником) — текстом, по решению 8 К8с.
- Новый обработчик — отдельным файлом `protocol/handlers/feature_use.py`: `resources.py` — 1600+ строк, smells 199/200.
- Тесты и проверка — узкие файлы шага + `tests/unit/content` + `tests/unit/devtools` (handoff: Р3.8 ломал devtools
  незаметно); `make cov`, `make dead`, mutmut — в К8.12.
- Сейв v26 не меняется: пулы — в `CreatureState.resources`, выборы — в листе героя (как у К8с); окажется нужно поле —
  стоп и вопрос Владу, схему меняют только шаги схемы (ROADMAP, шапка).
- `devtools/sim_grid_baseline.yaml` (сетка 1–5) умения 6+ не задевают; сетка 6–10 — К10.
- ROADMAP: К8 ▶, подшаги строками; BACKLOG 54, 58 ↷ в К10; остаток 318 (Охотник 11/15) — заметкой в строке К11.
- Русские названия умений в ROADMAP — рабочие; окончательные — по `docs/glossary.md` в шаге класса.

## Тестовые сценарии

### К8.1

Контракт: запрос `use_feature` (`UseFeature` в `protocol/requests.py`, поле `feature_id`), обработчик
`protocol/handlers/feature_use.py:use_feature(ctx, request)` — в `protocol/apply.py` и `protocol/schema.py` рядом с
`use_item`; правило — `rules/feature_use.py`: `second_wind_heal(hero, registry, rng) -> int` (тратит заряд, лечит по
данным `second_wind`, возвращает вылеченное) и `tireless_temp(hero, registry, rng) -> int` (тратит заряд, временные HP по
данным `tireless`, не меньше 1, не снижает имеющиеся, возвращает итог `hp_temp`); бой (`combat/actions/features.py`)
зовёт их же.

1. Воин вне боя, ранен, заряд есть: accepted; HP + (1d10 + уровень воина), не выше максимума; заряд −1; в логе имя и HP.
2. Следопыт 10 вне боя: `tireless` — accepted; `hp_temp` = max(старое, 1d8 + мод. Мдр, 1); заряд −1.
3. Заряд 0 — Invalid `no_uses`, ничего не меняется.
4. Умения нет у героя (маг шлёт `second_wind`) — Invalid `no_feature`.
5. Id не из таблицы умений вне боя (`rage`, мусор) — Invalid `unknown_feature`, в сообщении список допустимых.
6. Идёт бой (`session.active_combat`) — Invalid `in_combat`, подсказка «пункт меню боя».
7. Герой мёртв — Invalid `hero_dead`.
8. Бой: пункт Второго дыхания и Неутомимости даёт то же, что раньше (тесты К8с и боя воина — зелёные без правок).
9. Тактический сдвиг после Второго дыхания — только в бою; вне боя флага нет и ошибки нет.
10. В правилах рассказчика (`master/prompts/narrator_rules.md`) есть строка `use_feature`; `STATIC_MAX` сдвинут по замеру.

### К8.2

Контракт: `UseFeature` получает поля `target` (`"hero"` или id NPC; нет — сам герой), `amount` (очки; нет — сколько
не хватает до максимума, но не больше запаса) и `cure` (снять отравление за 5 очков). Правило — `rules/feature_use.py`:
`lay_on_hands_heal(pool, creature, amount) -> int` и `lay_on_hands_cure(pool, creature)`; бой
(`combat/actions/paladin.py:lay_on_hands`) зовёт их же. Цель-NPC — как у `spell_target`: в локации, жив, есть
`creature`.

1. Паладин ранен, `amount` 7 на себя: accepted; HP +7; запас −7; в логе имя, цель, HP.
2. Без `amount`: лечит min(запас, недостающее); запас тратится на вылеченное.
3. `amount` больше недостающего: лечит недостающее, тратит только его.
4. `amount` больше запаса — Invalid `not_enough`, ничего не меняется; `amount` < 0 — Invalid `bad_amount`
   (0 — как без `amount`).
5. Цель — раненый NPC рядом: HP NPC растёт, запас падает.
6. NPC не тот: нет такого — `unknown_npc`; не в локации, мёртв, без `creature` — `bad_target`.
7. Цель здорова и `cure` нет — Invalid `full_hp`.
8. `cure`, цель отравлена, запас ≥ 5: отравление снято, запас −5, HP не меняются.
9. `cure`, цель не отравлена — Invalid `not_poisoned`; запас < 5 — Invalid `no_uses`.
10. Запас 0 — `no_uses`; не паладин — `no_feature`; бой — `in_combat` (проверки К8.1).
11. Бой: пункты Наложения рук дают то же, что раньше (`test_k6_p3_paladin.py` зелёный без правок).
12. Описание полей в `UseFeature` и строка `narrator_rules.md` называют `lay_on_hands`; `STATIC_MAX` — по замеру.

### К8.3

Сверка с open5e `srd-2024` (2026-12-14): Берсерк 10 — Retaliation (Ответный удар), Intimidating Presence — 14-й, в К8
не входит. Жестокий удар: толчок на 15 фт. (в зонах — в соседнюю зону) и подход к цели на полскорости без провокации;
подсечка — скорость −15 фт. до начала хода варвара, на цели одна подсечка. Урон ярости +3 с 9-го — уже в коде.

Критерии: умения 6, 7, 9, 10 в YAML варвара и Берсерка; `build_hero(barbarian, 10)` их имеет, 5-го — нет.

1. Безумная ярость: Берсерк 6 в ярости не получает очарование и испуг (`engine.impose` → False, строка лога).
2. Вход в ярость снимает имеющиеся очарование и испуг у Берсерка 6; у варвара 5 и не-Берсерка — не снимает.
3. Вне ярости Берсерк 6 очарование и испуг получает.
4. Дикий инстинкт: варвар 7 бросает инициативу с преимуществом; при внезапности — помеха и преимущество гасятся
   (обычный бросок); варвар 6 — без преимущества.
5. Инстинктивный бросок: варвар 7 с доступной яростью видит пункты «Ярость с броском в <зону>» по соседним зонам;
   выбор — ярость (как обычная, заряд −1) и переход в зону без траты движения; провокация — по общим правилам
   выхода (Быстрое движение их уже снимает). Варвар 6 пунктов не видит.
6. Жестокий удар: варвар 9 с активной Безрассудной атакой видит бесплатные пункты «Жестокий удар — толчок» и
   «— подсечка»; без Безрассудной, варвар 8, после выбора до атаки — нет.
7. Следующая атака Силой после выбора — без преимущества (Безрассудной); при помехе — пункт не действует
   (метка не тратится); попадание — +1к10 урона типа оружия, метка снимается; промах — метка снимается.
8. Толчок: цель не крупнее Большой уходит в соседнюю зону от варвара; варвар может следовать (пункт/флаг подхода
   без провокации в этом ходу).
9. Подсечка: скорость цели −15 фт. до начала следующего хода варвара; повторная — заменяет, не складывается.
10. Ответный удар: Берсерк 10 получил урон от существа в своей зоне, реакция есть, дееспособен — одна атака
    ближнего боя по нему (основное оружие или безоружный), реакция потрачена, строка лога; урон от существа
    из другой зоны, без реакции, Берсерк 9 — нет.
11. Бой и тесты варвара К4 — зелёные без правок.

### К8.4

Сверка с open5e `srd-2024` (2026-12-14): совпадает с описью — Additional Fighting Style (Чемпион 7), Indomitable и
Tactical Master (9), Heroic Warrior (Чемпион 10). Несгибаемость — переброс с прибавкой уровня воина, новый результат
обязателен, раз до длинного отдыха (13 и 17 — больше зарядов, вне К8).

Критерии: умения в YAML воина и Чемпиона; `build_hero(fighter, 10)` (Чемпион) их имеет, 5-го — нет.

Контракт: умения `additional_fighting_style`, `indomitable` (пул `indomitable`, max 1, длинный отдых), `tactical_master`,
`heroic_warrior`. `rules/indomitable.py:apply(hero, registry, rng, result) -> result` — по образцу
`rules/tactical_mind.py`, зовут `rules/checks.saving_throw` и `combat/engine.save` (для героя). Мастер тактики: пункты
`ActionOption` kind `tactical_master`, id `tactical_master:push|sap|slow`; выбор кладёт на героя флаг-эффект
`tactical_master` (`params.mastery`), `combat/mastery.mastery_of` отдаёт его вместо свойства оружия и снимает метку
после атаки (попадание или промах). Героический воин — в начале хода героя (там же, где другие эффекты начала хода).

1. Чемпион 7: `required_choices` содержит `fighting_style` (умение подкласса); варианты — стили без уже взятого;
   выбранный второй стиль в листе и действует (например, Оборона +1 КД вместе с первым стилем).
2. Воин 7 не-Чемпион и Чемпион 6 — выбора стиля нет.
3. Несгибаемость вне боя (`rules/checks.saving_throw`): воин 9 провалил, переброс с +9 может спасти — переброс,
   заряд −1, в логе «Несгибаемость»; новый результат итоговый, даже если снова провал.
4. Провал, который переброс не спасёт (СЛ > 20 + бонус + уровень), — заряда не тратит; успех — не тратит.
5. Заряд 0 — переброса нет; длинный отдых — заряд 1.
6. Бой (`engine.save`): то же, что 3–5; воин 8 — нет.
7. Порядок с вдохновением: сперва вдохновение (как сейчас), Несгибаемость — если итог всё ещё провал.
8. Мастер тактики: воин 9 с оружием, чьё мастерство выбрано, видит бесплатные пункты «Мастер тактики — толчок /
   ослабление / замедление»; воин 8, без оружия с мастерством, после выбора до атаки — нет.
9. Следующая атака этим оружием: при попадании срабатывает выбранное свойство вместо своего (толчок — в соседнюю зону,
   ослабление — помеха на следующую атаку цели, замедление — −10 фт. при уроне); метка снимается и при промахе.
10. Героический воин: Чемпион 10 в начале своего хода в бою без вдохновения получает его (строка лога); с
    вдохновением — без изменений; вне боя и Чемпион 9 — нет.
11. Бой и тесты воина (К8с, К2) — зелёные без правок.

## Правки по ходу

- К8.1: `devtools/grid_heroes.py` — dev-герой 6+ не собирался (находка доебы): `pick` превращал пару ASI «str+dex» в
  +2 к первой, и ASI уводило характеристику выше 20. Починено (`fitting`, `fits`); тест — все 12 классов собираются на 10.
- К8.1: `STATIC_MAX` 31080 → 31350 (замер explore 31310); счётчики типов запросов 50 → 51, видимых 48 → 49.
- К8.1: smells 200 от `use_feature` (6 return) — проверки вынесены в `refusal`, smells 199.
- К8.2: в схеме протокола нет null — `target` по умолчанию `""`, `amount` по умолчанию 0 = «сколько не хватает»;
  `bad_amount` — только для отрицательного (сценарий 4 и тест поправлены).
- К8.2: в `narrator_rules.md` id и поля без обратных кавычек (тест «только известные инструменты»);
  `STATIC_MAX` 31350 → 31520 (замер explore 31483).

- К8.3: сверка open5e — Берсерк 10 = Retaliation (Intimidating Presence — 14-й, не К8); подсечка −15 фт., а не
  «Замедление» −10 — свой эффект `hamstring`; толчок — `mastery.push`.
- К8.3: два теста доебы поправлены: у варвара 7 зарядов ярости 4 (а не 2) — проверка «заряд −1»; «метка снята после
  попадания» — на подсечке: толчок уводит цель из досягаемости второй атаки.
- К8.3: Жестокий удар — новый модуль `combat/actions/brutal.py`; помеха проверяется сбором модификаторов до броска
  (`attack.brutal_effect`), тег `brutal` снимает преимущество Безрассудной; Ответный удар — из `attack.attack` после урона
  по герою.
- К8.3: `test_k4_barbarian_monk.py::test_subclass_feature_on_level_3` сверяет теперь умения подкласса до 5-го.
- К8.4: сверка open5e совпала с описью. Мастер тактики — метка `tactical_master` подменяет свойство в
  `mastery.mastery_of`, `attack.drop_tactic` снимает её после атаки (параметр `on_hit` поднимал smells до 200);
  второй стиль — `progression.extra_style_at`. Тесты правил — `tests/unit/rules/test_k8_4_fighter_rules.py`
  (одинаковые имена файлов в combat/ и rules/ ломают общий прогон).
- К8.4, решено без вопроса: заряд Несгибаемости тратится и при втором провале (новый результат обязателен).

## Коммит

- К8.1 — ворота зелёные: тесты протокола, master, devtools, К8.1, К8с (≈ 8000 passed), ruff чист, smells 199.
- К8.2 — ворота зелёные: protocol, master, combat, content, devtools (13494 passed, после правок перепрогнаны
  упавшие 3 файла и шаг — зелёные), ruff чист, smells 199.
- К8.3 — ворота зелёные: combat, content, devtools, rules, ui без slow (13107 passed; 1 упавший тест К4 поправлен,
  файл перепрогнан — 73 passed), шаг 65 passed, ruff чист, smells 199.
- К8.4 — ворота зелёные: content, devtools (2418 passed), combat, rules, ui без slow (10749 passed); после правки
  smells перепрогнаны шаг и тесты мастерства, прогрессии, воина (389 passed); ruff чист, smells 199.
