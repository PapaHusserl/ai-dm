# К9. Умения 6–10 заклинателей

## Суть

Герой 6–10 уровня у барда, жреца, друида, чародея, колдуна и волшебника (с подклассами из репо) играет
по SRD 5.2. Сейчас на 6–10 в `srd/data/classes/<class>.yaml` только ASI (и Экспертиза барда 9);
подклассы (`srd/data/subclasses/<class>/`) обрываются на 3–5. В `srd/data/spells/` нет заклинаний
4-го и 5-го круга (есть 0–3: 27/57/57/42), а ячейки 4-го круга — с 7 уровня, 5-го — с 9.
Образец — К8 (docs/plan-k8.md) и К8с.

Опись (по SRD 5.2 по памяти, сверка с open5e `srd-2024` — в простых шагах):

| Класс | Подкласс в репо | Умения 6–10 |
|---|---|---|
| Бард | Коллегия знаний | Magical Discoveries (6), Countercharm (7), Magical Secrets (10) |
| Жрец | Домен жизни | Blessed Healer (6), Blessed Strikes (7), Divine Intervention (10); заклинания домена 7, 9 |
| Друид | Круг земли | Natural Recovery (6), Elemental Fury (7), Nature's Ward (10); заклинания круга 7, 9 |
| Чародей | Драконья магия | Elemental Affinity (6), Sorcery Incarnate (7), Metamagic (10); заклинания 7, 9 |
| Колдун | Исчадие | Dark One's Own Luck (6), Contact Patron (9), Fiendish Resilience (10); заклинания 7, 9; число воззваний |
| Волшебник | Воплощение | Sculpt Spells (6), Empowered Evocation (10) |

## Решения

1. Заклинания 4–5 круга — все из SRD 5.2 для шести классов, механика как у 1–3 (Влад, 2026-12-16).
2. Шаг сложный — раскладывает `kaban-raskladchik` на простые шаги, коммит на каждый (Влад, 2026-12-16).
3. Р1 = а: 12 заклинаний без готового вида — механикой в К9.6 (Влад, 2026-12-16; рекомендация раскладчика была «б»).
4. Р2 = б: Божественное вмешательство — в бою подменю из подготовленных, вне боя любое текстом (Влад, 2026-12-16).
5. Р3 = а: догон пропущенных выборов — меню при загрузке, К9.14 в силе (Влад, 2026-12-16).
6. К9.4 — двумя коммитами: К9.4а — 8 заклинаний раскладки, К9.4б — 10 перенесённых из К9.1–К9.2; объём не
   урезается (Влад, 2026-12-16).
7. К9.5 Превращение: себя или союзника — меню зверей с допустимым ПО; врага — самый слабый зверь сам (Влад, 2026-12-16).
8. К9.5 Изгнание: исчадие, фея, элементаль, аберрация, небожитель после 10 раундов концентрации пропадают
   насовсем — побеждены (Влад, 2026-12-16).
9. К9.5 Стена огня бьёт всех в зоне, союзников тоже (Влад, 2026-12-16).
10. К9.5 Превращение и Защита от смерти работают и вне боя (Влад, 2026-12-16).
11. К9.6а Подчинение зверя/личности: в ход подчинённого — меню его действий у игрока; без приказа бьёт врагов
    сам (Влад, 2026-12-16). Принято по факту (коммит К9.6а): приказ — пунктом меню героя
    без траты действия, а не меню в ход подчинённого («Правки по ходу»).
12. К9.6а Стена силы и Каменная стена закрывают выбранную зону: никто не входит и не выходит; у Каменной —
    КД 15 и HP панели, можно разбить (Влад, 2026-12-16).
13. К9.6а Принуждение: бонусным действием пункт «Принуждение: гнать в ▸ зона»; очарованные в свой ход идут
    туда, затем спасбросок (Влад, 2026-12-16).
14. К9.6б Статблоки призывов растут от круга ячейки (КД, HP, урон, число атак) и бьют бонусом атаки
    заклинателя, как в SRD 2024 (Влад, 2026-12-16).
15. К9.6б Форма призыва — пункт меню на каждую: насекомое — сороконожка, паук, оса; дракон —
    хроматический, металлический, самоцветный (Влад, 2026-12-16).
16. К9.6б Оживление предметов — три пункта: N средних, N/2 больших, один огромный; N — модификатор
    заклинательной характеристики; смешанных наборов нет (Влад, 2026-12-16).
17. К9.6б Без приказа призванный бьёт сам тактикой движка; приказ — пункт меню героя, как решение 11
    (Влад, 2026-12-16).
18. К9.7 Новые воззвания — механикой там, где бой (Жизнепийца, Дар защитников); заклинательные —
    через `spell_access` без ячейки (Влад, 2026-12-17).

## Простые шаги

Раскладчик, 2026-12-16, HEAD 90aa321. Пятнадцать шагов, каждый — свой коммит. Данные — `src/ai_dm/srd/data/` (ниже
`data/`), код — `src/ai_dm/`. Формат строки: что сделать — файлы — проверка — после.

Список заклинаний сверен с open5e `srd-2024` (2026-12-16, запрос по кругу): 4-й круг — 34, 5-й — 38, всего 72; у каждого
есть хотя бы один из шести классов. Поля заклинаний (дистанция, длительность, урон, спасбросок) и умения классов — не
проверено: сверяются первым делом в своём шаге.

Общее для шагов:

- первым делом — сверка состава шага с open5e `srd-2024` (источник сверки — решение 47 К3, `plan-k3.md`): уровень, текст,
  числа, классы; расхождение с описью или с этой раскладкой — править по open5e и записать строкой в «Правки по ходу»;
- заклинание — YAML в `data/spells/<id>.yaml` по образцу 3-го круга: готовый вид — `fireball.yaml` (область, спасбросок,
  урон), `hold_person.yaml` (состояние с повтором), `spirit_guardians.yaml` (`aura`), `moonbeam.yaml` (`summon`),
  `misty_step.yaml` (`teleport`); без механики — `type: utility` + `effect_text` (`tiny_hut.yaml`). Вид определяет
  `rules/spellcasting.py:91` `spell_kind`. `classes:` — полный список open5e, с паладином и следопытом (их 4–5 круг — К11);
- счётчики `tests/unit/content/test_k3_spells.py:32` («183 заклинания») и `:38` (по кругам и классам) правит каждый шаг
  заклинаний под новое число;
- умение — строка `features:` в YAML класса или подкласса, YAML в `data/features/`, код в `combat/actions/<класс>.py` или
  `rules/`; пункт меню боя — как в К8 (`combat/available.py`, `combat/engine.py`, `ui/menu_rows.py`, `ui/combat_menu.py`);
- тесты — новыми файлами `tests/unit/<каталог>/test_k9_<N>_*.py` (имена в `combat/` и `rules/` разные — «Правки по ходу»
  К8.4); в шагах классов — `build_hero(<класс>, 10, registry)` (`devtools/grid_heroes.py:218`) имеет умения шага, герой
  5-го уровня — нет;
- проверка шага — одна команда: `uv run pytest -q <файлы шага> tests/unit/content tests/unit/devtools && uv run ruff check
  src tests && make smells` → все passed, ruff чист, smells ≤ 200 (сейчас 199 — запас 1; вырос — упростить в том же шаге).
  Прогон — щадяще (`taskpolicy -b`, handoff). `make cov`, `make dead`, mutmut — один раз, в К9.15;
- сейв v26 не меняется: выборы — в `feature_choices` листа, пулы — в `resources`; понадобилось поле — стоп и вопрос Владу.

1. **К9.1 Заклинания 4-го круга, готовые виды** (11, только данные): `blight`, `ice_storm`, `vitriolic_sphere`,
   `phantasmal_killer` (урон с повтором — образец `phantasmal_force.yaml`, `burn`), `charm_monster`, `black_tentacles`
   (область + опутан + урон), `conjure_minor_elementals` (доп. урон — образец `hex.yaml`), `conjure_woodland_beings`
   (`aura`), `faithful_hound` и `guardian_of_faith` (`summon`), `dimension_door` (`teleport`) — файлы: `data/spells/`
   (11 новых), `tests/unit/content/test_k3_spells.py`, `tests/unit/content/test_k9_1_spells.py` (новый) — проверка: `uv run
   pytest -q tests/unit/content tests/unit/devtools tests/unit/combat/test_k9_1_cast.py && uv run ruff check src tests &&
   make smells` → passed; каждое из 11 имеет `spell_kind`, сотворяется в бою ячейкой 4-го круга, урон и спасбросок — по
   open5e — после: нет.
2. **К9.2 Заклинания 5-го круга, готовые виды** (9, только данные): `cone_of_cold`, `flame_strike` (два типа урона —
   образец `ice_knife.yaml`), `mass_cure_wounds`, `hold_monster` (как `hold_person.yaml` без `target_types`), `cloudkill`
   и `insect_plague` (область с уроном на концентрации — образец `moonbeam.yaml`), `conjure_elemental` и `arcane_hand`
   (`summon`), `contagion` (спасбросок + отравлен) — файлы: `data/spells/` (9 новых), `test_k3_spells.py`,
   `tests/unit/content/test_k9_2_spells.py` (новый) — проверка: `uv run pytest -q tests/unit/content tests/unit/devtools
   tests/unit/combat/test_k9_2_cast.py && uv run ruff check src tests && make smells` → passed; сотворяются ячейкой 5-го
   круга — после: 1.
3. **К9.3 Заклинания 4–5 круга без механики** (28, только данные, `utility` + `effect_text` своими словами — решение 39
   К3): 4-й — `arcane_eye`, `control_water`, `divination`, `fabricate`, `hallucinatory_terrain`, `locate_creature`,
   `private_sanctum`, `secret_chest`, `stone_shape`; 5-й — `awaken`, `commune`, `commune_with_nature`,
   `contact_other_plane`, `creation`, `dream`, `geas`, `hallow`, `legend_lore`, `mislead`, `modify_memory`, `passwall`,
   `planar_binding`, `reincarnate`, `scrying`, `seeming`, `telepathic_bond`, `teleportation_circle`, `tree_stride`;
   ритуалы — `ritual: true` по open5e; при Р1 = б сюда же 12 заклинаний шага 6 — файлы: `data/spells/` (28 или 40 новых),
   `test_k3_spells.py`, `tests/unit/content/test_k9_3_spells.py` (новый) — проверка: `uv run pytest -q tests/unit/content
   tests/unit/devtools tests/unit/protocol/test_k9_3_utility.py && uv run ruff check src tests && make smells` → passed;
   `cast_spell` вне боя тратит ячейку и отдаёт рассказчику `effect_text` — после: нет (Р1 — до старта).
4. **К9.4 Заклинания 4–5 круга, доработка готовых видов** (8, малый код — параметр к существующему виду):
   `greater_invisibility` (`invisible`, атака и заклинание не снимают — образец `invisibility.yaml`), `stoneskin`
   (`resist` сразу тремя типами — образец `protection_from_energy.yaml`), `fire_shield` (`resist` огонь или холод по
   варианту + ответный урон 2d8 попавшему в ближнем бою), `freedom_of_movement` (иммунитет к параличу и опутыванию,
   труднопроходимое не замедляет), `aura_of_life` (союзникам в зоне сопротивление некротическому; союзник с 0 HP в начале
   хода — 1 HP), `greater_restoration` (`remove_condition` шире + степень истощения), `raise_dead` (`revive` с порогом
   10 дней — образец `revivify.yaml`, `combat/actions/revive.py`), `dispel_evil_and_good` (`ward` — образец
   `protection_from_evil_and_good.yaml`) — файлы: `data/spells/` (8 новых), `content/models/spells.py`,
   `combat/actions/cast_effects.py`, `combat/actions/cast_conditions.py`, `combat/actions/revive.py`,
   `protocol/handlers/utility_spells.py`, `test_k3_spells.py` — проверка: `uv run pytest -q
   tests/unit/combat/test_k9_4_spells.py tests/unit/protocol/test_k9_4_spells.py tests/unit/content tests/unit/devtools &&
   uv run ruff check src tests && make smells` → passed; тесты заклинаний К3 зелёные без правок — после: 1.
5. **К9.5 Заклинания 4-го круга, новые виды — короткий список** (4, новый код): `banishment` (спасбросок Хар; провал —
   цель вне боя на время концентрации: недееспособна и нецелеуказуема, возвращается в свою зону), `polymorph` (герой или
   согласный союзник — облик зверя по образцу Дикого облика, `rules/wild_shape.py`, `combat/actions/druid.py:54`; врага —
   спасбросок Мдр, статблок зверя до 0 его временных HP), `death_ward` (метка на 8 ч: первый раз при 0 HP — 1 HP вместо
   падения, метка снята), `wall_of_fire` (зона с уроном 5d8 огнём при входе и в конце хода — образец зон
   `combat/actions/cast_zones.py` и `hazard` у `spike_growth.yaml`) — файлы: `data/spells/` (4 новых),
   `content/models/spells.py`, `combat/actions/cast_effects.py`, `combat/actions/cast_zones.py`, `combat/actions/cast.py`,
   `rules/wild_shape.py`, `combat/downed.py` (не проверено: место «HP упали до 0» найти grep-ом в шаге),
   `test_k3_spells.py` — проверка: `uv run pytest -q tests/unit/combat/test_k9_5_spells.py tests/unit/content
   tests/unit/devtools && uv run ruff check src tests && make smells` → passed; тесты Дикого облика К5 зелёные без правок —
   после: 4.
6. **К9.6 Заклинания 4–5 круга, остальные новые виды** (12; только при Р1 = а, иначе они уходят текстом в шаг 3, а шаг —
   ⛔ в ROADMAP и пункт BACKLOG «механика 12 заклинаний 4–5 круга»): `compulsion`, `confusion`, `dominate_beast`,
   `dominate_person`, `resilient_sphere`, `telekinesis`, `antilife_shell`, `wall_of_force`, `wall_of_stone`,
   `giant_insect`, `animate_objects`, `summon_dragon` (три последних — со статблоками в `data/monsters/`, образец призыва
   со статблоком — `animate_dead.yaml`, `conjure`). При Р1 = а шаг идёт двумя коммитами: 6а — контроль и преграды (9),
   6б — призывы со статблоками (3) — файлы: `data/spells/` (12 новых), `data/monsters/` (3–5 новых),
   `content/models/spells.py`, `combat/actions/cast_effects.py`, `combat/actions/cast_zones.py`,
   `combat/controllers.py` (не проверено: чем движок ходит за подчинённого), `test_k3_spells.py` — проверка: `uv run
   pytest -q tests/unit/combat/test_k9_6_spells.py tests/unit/content tests/unit/devtools && uv run ruff check src tests &&
   make smells` → passed — после: 5.
7. **К9.7 Прогрессия 6–10: данные и рост**: всегда подготовленные заклинания 7 и 9 уровня — `life_domain_spells_7`/`_9`,
   `draconic_spells_7`/`_9`, `fiend_spells_7`/`_9` по образцу `life_domain_spells_5.yaml`; у `land_arid`, `land_polar`,
   `land_temperate`, `land_tropical` — строки `spell_access` с `level: 7` и `level: 9` (образец — `land_arid.yaml`,
   `fireball` с `level: 5`; читает `rules/derived.py:798`); списки — по сверке (по памяти раскладчика: Жизнь —
   `aura_of_life`, `death_ward` / `greater_restoration`, `mass_cure_wounds`; земля — `blight`, `ice_storm`,
   `freedom_of_movement`, `polymorph` / `wall_of_stone`, `cone_of_cold`, `tree_stride`, `insect_plague`; дракон —
   `arcane_eye`, `charm_monster` / `legend_lore`, `summon_dragon`; Исчадие — `fire_shield`, `wall_of_fire` / `geas`,
   `insect_plague`). Сверка воззваний с open5e: в `eldritch_invocations.yaml` нет воззваний с предусловием 7 и 9 уровня
   (по памяти — Whispers of the Grave 7, Gift of the Protectors 9, Visions of Distant Realms 9, Ascendant Step 5) —
   недостающие дописать по образцу `one_with_shadows.yaml` (`min_level`). Тестами закрепить то, что уже в данных: ячейки
   4–5 круга (`tables/spell_slots_full.yaml`, `pact_slots.yaml`), подготовка заклинаний 4–5 круга в меню уровня
   (`rules/progression.py:492`), заговор на 10-м, книга волшебника +2 за уровень, воззвания 6 на 7-м и 7 на 9-м,
   Метамагия 4 на 10-м (`picks_by_level`), канал жреца и Дикий облик ×3 с 6-го, кость Вдохновения к10 с 10-го, Помощь
   земли 3к6 с 10-го (не проверено: есть ли в коде), заклинание 3-го круга ячейкой 5-го (`upcast`); `build_hero` шести
   классов на 10-м готовит заклинания 4–5 круга — файлы: `data/features/` (6 новых + 4 `land_*` + воззвания),
   `data/subclasses/cleric/life_domain.yaml`, `sorcerer/draconic_sorcery.yaml`, `warlock/fiend_patron.yaml`,
   `data/features/eldritch_invocations.yaml`, `devtools/grid_heroes.py` — проверка: `uv run pytest -q
   tests/unit/rules/test_k9_7_progression.py tests/unit/content tests/unit/devtools && uv run ruff check src tests && make
   smells` → passed; `/sheet` жреца Жизни 9: четыре заклинания домена 7 и 9 вне лимита — после: 1–5 (и 6 при Р1 = а).
8. **К9.8 Бард 6–10**: Magical Discoveries (Знания 6: два заклинания из списков жреца, друида и волшебника, всегда
   подготовлены; выбор в меню уровня — образец `savant_spell`, `rules/spellbook.py:4` `PICK_KEYS`, `:34` `picks_due`),
   Countercharm (7: реакцией — переброс с преимуществом проваленного спасброска от очарования или испуга, себе или
   союзнику в 30 фт.; срабатывает сам — образец `rules/indomitable.py:8`), Magical Secrets (10: при подготовке — списки
   барда, жреца, друида и волшебника; правка `rules/progression.py:492` `spell_candidates`) — файлы:
   `data/classes/bard.yaml`, `data/subclasses/bard/college_of_lore.yaml`, `data/features/` (3 новых),
   `rules/spellbook.py`, `rules/progression.py`, `rules/countercharm.py` (новый), `combat/engine.py` — проверка: `uv run
   pytest -q tests/unit/rules/test_k9_8_bard_rules.py tests/unit/combat/test_k9_8_bard.py tests/unit/content
   tests/unit/devtools && uv run ruff check src tests && make smells` → passed — после: 7.
9. **К9.9 Жрец 6–10**: Blessed Healer (Жизнь 6: лечишь заклинанием другого — сам +2 + круг ячейки; рядом с Учеником
   жизни, `disciple_of_life`), Blessed Strikes (7: выбор в меню уровня — Divine Strike, раз в ход +1d8 некротического или
   излучения к попаданию оружием, либо Potent Spellcasting, + мод. Мдр к урону заговора; образец выбора —
   `divine_order.yaml`, `options`), Divine Intervention (10: действием Магия — заклинание жреца до 5-го круга без ячейки
   и компонентов, раз до длинного отдыха; форма — Р2) — файлы: `data/classes/cleric.yaml`,
   `data/subclasses/cleric/life_domain.yaml`, `data/features/` (5 новых), `combat/actions/cleric.py`,
   `combat/actions/cast_support.py`, `combat/actions/attack.py`, `combat/available.py`, `protocol/requests.py`,
   `protocol/handlers/resources.py` — проверка: `uv run pytest -q tests/unit/combat/test_k9_9_cleric.py
   tests/unit/protocol/test_k9_9_intervention.py tests/unit/master/test_static_budget.py tests/unit/content
   tests/unit/devtools && uv run ruff check src tests && make smells` → passed; `STATIC_MAX` — по замеру `make
   prompt-budget`, если тронут `narrator_rules.md` — после: 7 (Р2 — до старта).
10. **К9.10 Друид 6–10**: Natural Recovery (Земля 6: раз до длинного отдыха — заклинание местности без ячейки; на коротком
    отдыхе — вернуть ячейки суммой кругов до половины уровня друида, раз до длинного — образец
    `rules/arcane_recovery.py`, вызов `protocol/handlers/resources.py:1192`), Elemental Fury (7: выбор в меню уровня —
    Potent Spellcasting, + мод. Мдр к урону заговора, либо Primal Strike, раз в ход +1d8 холода, огня, молнии или грома к
    попаданию оружием или в облике зверя; общий код с Blessed Strikes шага 9), Nature's Ward (Земля 10: иммунитет к
    отравлению, сопротивление по местности — огонь, холод, молния, яд) — файлы: `data/classes/druid.yaml`,
    `data/subclasses/druid/circle_of_the_land.yaml`, `data/features/` (5 новых), `rules/natural_recovery.py` (новый),
    `protocol/handlers/resources.py`, `combat/actions/druid.py`, `combat/actions/cast_support.py`, `rules/derived.py` —
    проверка: `uv run pytest -q tests/unit/rules/test_k9_10_druid_rules.py tests/unit/combat/test_k9_10_druid.py
    tests/unit/content tests/unit/devtools && uv run ruff check src tests && make smells` → passed — после: 7, 9.
11. **К9.11 Чародей 6–10**: Elemental Affinity (Дракон 6: выбор типа — кислота, холод, огонь, молния, яд; сопротивление
    ему и + мод. Хар к одному броску урона заклинания этого типа; выбор — умение с `options`), Sorcery Incarnate (7: при
    пустом пуле Врождённого чародейства — включить за 2 очка чародейства; под ним — два варианта Метамагии на заклинание;
    `combat/actions/sorcerer.py:32` `innate`, `combat/actions/metamagic.py`), Метамагия 10 — уже в данных, здесь только
    тест меню уровня — файлы: `data/classes/sorcerer.yaml`, `data/subclasses/sorcerer/draconic_sorcery.yaml`,
    `data/features/` (2 новых + варианты типа), `combat/actions/sorcerer.py`, `combat/actions/metamagic.py`,
    `combat/actions/cast_support.py`, `rules/derived.py` — проверка: `uv run pytest -q
    tests/unit/combat/test_k9_11_sorcerer.py tests/unit/rules/test_k9_11_sorcerer_rules.py tests/unit/content
    tests/unit/devtools && uv run ruff check src tests && make smells` → passed — после: 7.
12. **К9.12 Колдун 6–10**: Dark One's Own Luck (Исчадие 6: +1d10 к проверке или спасброску, пул — мод. Хар, не меньше 1,
    длинный отдых; срабатывает сам на провал, который бросок может спасти, — образец `rules/tactical_mind.py:9`), Contact
    Patron (9: `contact_other_plane` всегда подготовлено; раз до длинного отдыха — без ячейки и с автоуспехом спасброска),
    Fiendish Resilience (10: сопротивление одному типу урона, кроме силового; выбор в меню уровня, смена на отдыхе —
    новое поле запроса `rest` в таблице смен, `protocol/handlers/resources.py:87` `swaps`, образец `tactics_swap`),
    воззвания 7 и 9 уровня из шага 7 — механика тех, что боевые, остальные — текст — файлы:
    `data/subclasses/warlock/fiend_patron.yaml`, `data/classes/warlock.yaml`, `data/features/` (3 новых + варианты типа),
    `rules/dark_luck.py` (новый), `rules/checks.py`, `combat/engine.py`, `combat/actions/warlock.py`,
    `protocol/requests.py`, `protocol/handlers/resources.py`, `master/prompts/narrator_rules.md` — проверка: `uv run pytest
    -q tests/unit/rules/test_k9_12_warlock_rules.py tests/unit/combat/test_k9_12_warlock.py
    tests/unit/master/test_static_budget.py tests/unit/content tests/unit/devtools && uv run ruff check src tests && make
    smells` → passed; `STATIC_MAX` — по замеру — после: 3, 7.
13. **К9.13 Волшебник 6–10**: Sculpt Spells (Воплотитель 6: в области своего заклинания воплощения — до 1 + круг существ
    автоматически успешны в спасброске и не получают урона; движок берёт союзников в области), Empowered Evocation (10:
    + мод. Инт к одному броску урона заклинания воплощения волшебника) — рядом с Мощным заговором,
    `combat/actions/cast_support.py:99` — файлы: `data/subclasses/wizard/evoker.yaml`, `data/features/` (2 новых),
    `combat/actions/cast_support.py`, `combat/actions/cast.py` — проверка: `uv run pytest -q
    tests/unit/combat/test_k9_13_wizard.py tests/unit/content tests/unit/devtools && uv run ruff check src tests && make
    smells` → passed; Огненный шар Воплотителя 6 по зоне с союзником: союзник без урона — после: 7.
14. **К9.14 Догон пропущенных выборов при загрузке** (по Р3): герой, переросший уровень выбора, получает меню при запуске
    и `/load` — два заклинания Знаний 6, Blessed Strikes жреца 7, Elemental Fury друида 7, тип Дракона 6, тип Исчадия 10;
    воззвания 7 и 9 и Метамагия 10 — если счёт выбранного меньше положенного. Обобщение догона К8.11:
    `rules/progression.py:288` `styles_owed`, `:297` `tactics_owed`, `:301` `catchup_options`; `game/app.py:65`
    `CATCHUP_LINES`, `:221` `next_catchup`, `:501` `choose_catchup` — файлы: `rules/progression.py`, `game/app.py` —
    проверка: `uv run pytest -q tests/unit/game/test_k9_14_catchup.py tests/unit/game/test_k8_11_catchup.py
    tests/unit/game/test_k8s_expertise_catchup.py && uv run ruff check src tests && make smells` → passed — после: 8–12.
15. **К9.15 Закрытие**: скрипт сверки с open5e — 72 заклинания (круг, школа, классы, концентрация, ритуал, урон) и
    умения 6–10 шести классов и подклассов (scratchpad, в репо не идёт; образец — «Итог» К8); `docs/rules-adaptation.md` —
    раздел «Заклинатели 6–10 (К9)»: упрощения заклинаний и умений; `docs/glossary.md` — названия заклинаний и умений;
    `docs/TZ.md`, `docs/ARCHITECTURE.md` — новые виды эффектов и поля запросов; ворота целиком (`make cov`, `make smells`,
    `make dead`, mutmut только по новым модулям и функциям К9 с TESTS по каталогу модуля — как решение 21 К8, сначала
    посчитать мутантов; гонит оркестратор, handoff); «Итог»; ✅ в ROADMAP; handoff — проверка: `make cov` → ≥ 94 %,
    0 failed; `make smells` ≤ 200; `make dead` чисто — после: 1–14.

Порядок. Заклинания — первыми: умения классов на них опираются (всегда подготовленные 7 и 9, Contact Patron, Divine
Intervention, Sculpt Spells). Внутри заклинаний — от данных без кода к новому коду: шаги 1–3 — только YAML, их можно
делать подряд без остановок; 4 — параметры к готовым видам; 5 и 6 — новые виды. Прогрессия (7) — после заклинаний, до
классов: она даёт герою 10-го уровня заклинания 4–5 круга, на которых стоят тесты классов. Классы 8–13 друг от друга
не зависят, кроме друида после жреца (общий код «+1d8 к удару раз в ход» и «+ мод. к урону заговора»); при заминке на
одном сессия берёт следующий. Догон — после классов, закрытие — последним.

### Развилки Владу (вопросы)

- **Р1. Двенадцать заклинаний без готового вида — механикой или текстом** (блокирует состав шагов 3 и 6). Подчинение
  зверя и личности, Смятение, Принуждение, Упругая сфера, Телекинез, Преграда жизни, Силовая стена, Каменная стена,
  Гигантское насекомое, Оживление предметов, Призыв дракона: движку нужны управление чужим существом, преграды между
  зонами и новые статблоки. (а) механикой в К9 — шаг 6 двумя коммитами; (б) в К9 — текстом (`utility`: ячейка тратится,
  исход описывает рассказчик), механика — пунктом беклога. Рекомендую (б): так в К3 легли 49 заклинаний 1–3 круга
  (решение 1 — «как у 1–3»); четыре самых ходовых боевых — Изгнание, Превращение, Защита от смерти, Стена огня — идут
  механикой в любом случае (шаг 5).
- **Р2. Как жрец 10 выбирает заклинание Божественного вмешательства** (блокирует шаг 9). (а) в бою — подменю
  «Божественное вмешательство ▸» со всеми заклинаниями жреца 1–5 круга (≈ 60 строк), вне боя — текстом хода, рассказчик
  шлёт `cast_spell` с пометкой; (б) в бою — подменю только из подготовленных и всегда подготовленных, вне боя — любое
  заклинание жреца текстом; (в) только текстом, в бою пункта нет. Рекомендую (б): меню остаётся коротким, а главное
  применение вне боя (Воскрешение, Высшее восстановление без подготовки) сохраняется.
- **Р3. Догон выборов у живых героев-заклинателей** (блокирует шаг 14). (а) меню при загрузке на каждый пропущенный
  выбор, как К8.11 (решения 7 и 20 К8): строки «<Умение>: выберите …», порядок — по уровню умения, пропуска нет;
  (б) без догона — выборы получат только новые герои и те, кто дорастёт. Рекомендую (а): правило принято в К8с и К8.
  Есть ли живые заклинатели выше 5-го уровня — не проверено: сейвы не разбирал.

### Решено раскладчиком

- Коды — К9.1…К9.15, как К8.1…К8.12.
- Раскладка заклинаний по шагам — по виду механики, не по алфавиту и не по кругу: у шага один образец в репо. Вид
  заклинания, указанный здесь, — предварительный; в шаге его уточняет сверка с open5e и `spell_kind`. Заклинание, не
  влезшее в готовый вид без нового кода, из шагов 1–2 переходит в шаг 4, а не правит движок на месте.
- Упрощения «как у 1–3»: область на концентрации с уроном за ход (Облако смерти, Нашествие насекомых, Страж веры,
  Верный пёс, Длань) — видом `summon`, как Лунный луч и Пылающий шар; каждое упрощение — строкой в rules-adaptation (шаг 15).
- `classes:` у заклинаний — полный список open5e, включая паладина и следопыта; их ячейки 4–5 круга — К11, там данные
  уже будут. Заклинаний 4–5 круга только для паладина или следопыта в `srd-2024` нет.
- Умения с реакцией или «можно применить» срабатывают сами, когда помогают, — как Несгибаемость и Тактический ум
  (решения 9 и 11 К8): Countercharm, Dark One's Own Luck, Sculpt Spells (движок берёт союзников в области), Empowered
  Evocation, Elemental Affinity, Blessed Healer.
- Blessed Strikes, Elemental Fury, тип Дракона и тип Исчадия — умения с `options`: выбор в общем меню вариантов при
  росте уровня, отдельного кода меню нет.
- Смена типа Fiendish Resilience на отдыхе — полем запроса `rest` в таблице `swaps`, как `tactics_swap` (решение 19 К8).
- Contact Patron — раз до длинного отдыха бесплатное сотворение `contact_other_plane` вне боя; само заклинание — текст.
- BACKLOG 244 (потеря и переписывание книги волшебника) в К9 не берётся: К9 код книги не трогает, только тест роста;
  пункт остаётся без строки. BACKLOG 248 (монстры-заклинатели) — К10, как в ROADMAP.
- Сетка боя 6–10 и авто-герой с заклинаниями 4–5 круга — К10; в К9 `build_hero` только собирает героя 10-го уровня.
- Русские названия заклинаний и умений — рабочие в шаге, окончательные — по `docs/glossary.md` в шаге 15.
- ROADMAP: К9 ▶, подшаги строками; шаг 6 — с пометкой «при Р1 = а».

## К9.4а — критерии и тестовые сценарии

Числа, сроки и классы — по open5e `srd-2024`; расхождение — строкой в «Правки по ходу».

1. `greater_invisibility` — касание, концентрация до 1 мин: цель невидима; атака и заклинание невидимость
   не снимают (у `invisibility` снимают — тест не меняется).
2. `stoneskin` — касание, концентрация до 1 ч: сопротивление дробящему, колющему и рубящему сразу.
3. `fire_shield` — на себя, 10 мин без концентрации; выбор «тёплый» (сопротивление холоду) или «холодный»
   (огню); врага, попавшего по заклинателю рукопашной атакой из его зоны, бьёт 2d8 огнём или холодом.
4. `freedom_of_movement` — касание, 1 ч: паралич и опутывание с цели снимаются и не ложатся заново;
   труднопроходимая местность не тратит лишнего движения.
5. `aura_of_life` — аура на заклинателе, концентрация до 10 мин: союзникам в его зоне сопротивление
   некротическому; живой союзник с 0 HP в зоне в начале своего хода получает 1 HP.
6. `greater_restoration` — касание: снимает одну степень истощения или одно из состояний
   (очарован, окаменел и др. — по open5e); снижение характеристик и максимума HP — текстом.
7. `raise_dead` — касание, сотворение 1 ч: мёртвый именованный NPC не старше 10 дней возвращается
   (HP и штраф к d20 — по open5e); в бою недоступно, вне боя — как `revivify`.
8. `dispel_evil_and_good` — концентрация до 1 мин: защита от тех же типов, что у `protection_from_evil_and_good`;
   изгнание и снятие очарования — по open5e (механикой то, что ложится на ward и cure, прочее — текстом).
9. Все 8 — в меню боя ячейкой своего круга (кроме `raise_dead`); счётчики `test_k3_spells.py` — 229.
10. Проверка: `uv run pytest -q tests/unit/combat/test_k9_4_spells.py tests/unit/protocol/test_k9_4_spells.py
    tests/unit/content tests/unit/devtools && uv run ruff check src tests && make smells` → passed, smells ≤ 200;
    тесты К3 зелёные без правок.

Решено без вопроса: `raise_dead` в бою не сотворяется (время сотворения 1 ч по SRD).

## К9.4б — критерии и тестовые сценарии

Сверено с open5e `srd-2024` 2026-12-16; числа ниже — оттуда.

1. `ice_storm` — цилиндр r20, 300 фт, спасбросок Лов: 2d10 дробящего + 4d6 холода, успех — половина;
   апкаст +1d10 дробящего. Механика: урон двумя типами в области (общий код с `flame_strike`);
   труднопроходимость — текстом.
2. `flame_strike` — цилиндр r10, 60 фт, спасбросок Лов: 5d6 огня + 5d6 излучения, успех — половина;
   апкаст +1d6 каждому типу. Сопротивление считается по каждому типу отдельно.
3. `vitriolic_sphere` — сфера r20, 150 фт, Лов: 10d4 кислоты; провалившим — ещё 5d4 в конце их
   следующего хода; успех — половина первого урона без отложенного; апкаст +2d4 к первому.
4. `phantasmal_killer` — 120 фт, конц. 1 мин, Мдр: провал — 4d10 психического и помеха на атаки и
   проверки; успех — половина, заклинание кончается. В конце каждого хода цели — спасбросок Мдр:
   провал — урон снова, успех — конец. Апкаст +1d10.
5. `black_tentacles` — квадрат 20 фт, 90 фт, конц. 1 мин, Сил: провал — 3d6 дробящего и опутан до
   конца заклинания; спасбросок и при входе / конце хода в зоне (раз в ход). Опутанный действием —
   проверка Атлетики против СЛ; труднопроходимость — текстом.
6. `conjure_minor_elementals` — на себя, эманация 15 фт, конц. 10 мин: каждая попавшая атака
   заклинателя по существу в эманации +2d8 (кислота, холод, огонь или молния — тип, к которому
   у цели нет сопротивления, решено без вопроса); апкаст +1d8; труднопроходимость — текстом.
7. `faithful_hound` — 30 фт, 8 ч, без концентрации: в начале хода заклинателя пёс кусает одного врага
   рядом — спасбросок Лов, провал — 4d8 силового. Неуязвим; сторож и пароль — текстом.
8. `guardian_of_faith` — 30 фт, 8 ч, без концентрации: враг, впервые за ход вошедший в 10 фт или
   начавший там ход, — Лов, 20 излучения (успех — 10); страж исчезает, нанеся всего 60 урона.
9. `conjure_elemental` — 60 фт, конц. 10 мин; стихия при сотворении (вариант, как у `fire_shield`):
   воздух — молния, земля — гром, огонь — огонь, вода — холод. Враг, начавший ход в 5 фт от духа
   (если дух никого не держит), — Лов: провал — 8d8 и опутан; опутанный в начале хода — спасбросок:
   провал — 4d8, успех — свободен. Апкаст +1d8.
10. `contagion` — касание, Тел: провал — 11d8 некротического и отравлен; способность выбирается при
    сотворении (вариант): помеха спасброскам ею, пока отравлен. Спасбросок Тел в конце каждого хода
    до трёх успехов (конец) или трёх провалов (на 7 дней — до конца боя механикой, дальше текстом).
    Снятие отравления (`cure`) — спасбросок Тел, провал — не снимается.
11. Все 10 — в меню боя ячейкой своего круга; счётчики `test_k3_spells.py` — 239; тесты К3 и К9.4а
    зелёные без правок.
12. Проверка: `uv run pytest -q tests/unit/combat/test_k9_4b_spells.py tests/unit/content
    tests/unit/devtools tests/unit/combat tests/unit/protocol tests/unit/rules && uv run ruff check src
    tests && make smells` → passed, smells ≤ 200.

## К9.5 — критерии и тестовые сценарии

Сверено с open5e `srd-2024` 2026-12-16; решения 7–10.

1. `banishment` — 30 фт, конц. 1 мин, спасбросок Хар; классы cleric, paladin, sorcerer, warlock, wizard.
   Провал — цель уходит из боя: недееспособна, её нельзя выбрать целью, она не ходит. Конец
   концентрации раньше 10 раундов — цель возвращается в свою зону. Исчадие, фея, элементаль,
   аберрация, небожитель после 10 раундов — побеждены насовсем (бой может закончиться победой).
   Апкаст — +1 цель за круг выше 4-го.
2. `polymorph` — 60 фт, конц. 1 ч, Мдр; классы bard, druid, sorcerer, wizard. Себя или союзника —
   без спасброска, меню зверей с ПО ≤ уровня (ПО) цели; облик как Дикий облик (КД, скорость,
   Сил/Лов/Тел, атаки зверя) плюс временные HP = HP зверя; заклинания недоступны. Врага — спасбросок,
   провал — самый слабый зверь сам. Временные HP кончились или концентрация снята — облик спадает.
   Вне боя — облик себя или союзника на 1 ч.
3. `death_ward` — касание, 8 ч без концентрации; классы cleric, paladin. Первый раз, когда HP цели
   упали бы до 0, — остаётся 1 HP, метка снята (и при «мгновенной смерти» от огромного урона).
   Вне боя метка вешается и доживает до боя, если 8 ч не прошли.
4. `wall_of_fire` — 120 фт, конц. 1 мин, Лов; классы druid, sorcerer, wizard. Стена в выбранной зоне:
   при появлении всем в зоне — 5d8 огня, успех — половина; дальше 5d8 тому, кто входит в зону
   (раз в ход) или заканчивает в ней ход. Бьёт всех, союзников тоже. Апкаст +1d8.
   Сторона стены и форма кольца — текстом.
5. Все 4 — в меню боя ячейкой 4-го круга; счётчики `test_k3_spells.py` — 243; тесты Дикого облика К5,
   К3, К9.4а/б зелёные без правок.
6. Проверка: `uv run pytest -q tests/unit/combat/test_k9_5_spells.py tests/unit/content tests/unit/devtools
   tests/unit/combat tests/unit/protocol tests/unit/rules && uv run ruff check src tests && make smells`
   → passed, smells ≤ 200.

Решено без вопроса: изгнанная цель для движка — вне поля, как «down» без смерти, на сцене текстом.

## К9.6а — критерии и тестовые сценарии

Сверено с open5e `srd-2024` 2026-12-16; решения 11–13.

1. `compulsion` — 30 фт, конц. 1 мин, Мдр; bard. Провал — очарован; бонусным «гнать в ▸ зона»; очарованный
   в свой ход идёт к этой зоне всем движением, затем спасбросок — успех снимает с него.
2. `confusion` — сфера r10, 90 фт, конц. 1 мин, Мдр; bard, druid, sorcerer, wizard. Провал — без бонусных
   и реакций; к10 в начале хода: 1 — уходит в случайную соседнюю зону, 2–6 — стоит, 7–8 — рукопашная по
   случайному в зоне, 9–10 — ходит как обычно; спасбросок в конце хода. Апкаст +5 фт радиуса.
3. `dominate_beast` (4; druid, ranger, sorcerer) и `dominate_person` (5; bard, sorcerer, wizard) — 60 фт,
   конц. 1 мин, Мдр (преимущество, если бой с ним идёт). Провал — очарован, сражается за героев: ход —
   меню его действий у игрока (решение 11); урон — повтор спасброска. Цель — зверь / гуманоид.
4. `resilient_sphere` — 30 фт, конц. 1 мин, Лов (несогласный); wizard. Внутри: не получает урона извне и
   не наносит наружу; не двигается сама — текстом.
5. `telekinesis` — 60 фт, конц. 10 мин, Сил; sorcerer, wizard. При сотворении и действием позже: провал —
   цель в выбранную зону (≤ 30 фт) и опутана до конца следующего хода заклинателя; предметы — текстом.
6. `antilife_shell` — на себя, конц. 1 ч; druid. Существа, кроме нежити и конструктов, не входят в зону
   заклинателя и не атакуют его в ближнем бою (дальние и заклинания — можно); заклинатель ушёл из зоны —
   заклинание кончается.
7. `wall_of_force` — 120 фт, конц. 10 мин; wizard. Выбранная зона закрыта: никто не входит и не
   выходит, урон сквозь — нет (решение 12).
8. `wall_of_stone` — 120 фт, конц. 10 мин, Лов; druid, sorcerer, wizard. Зона закрыта, как у Стены силы;
   стену можно разбить (КД 15, 180 HP — 6 дюймов × 30; иммунитет яду и психическому); спасбросок
   запертым — текстом; навсегда после 10 мин — текстом.
9. Все 9 — в меню боя ячейкой своего круга; счётчики `test_k3_spells.py` — 252; тесты К3, К9.4–К9.5
   зелёные без правок.
10. Проверка: `uv run pytest -q tests/unit/combat/test_k9_6a_spells.py tests/unit/content tests/unit/devtools
    tests/unit/combat tests/unit/protocol tests/unit/rules && uv run ruff check src tests && make smells` → passed,
    smells ≤ 200.

Решено без вопроса: Сфера на союзника — защита (без спасброска); ломание стены — атака по «панели» как цели.

## К9.6б — критерии и тестовые сценарии

Сверено с open5e `srd-2024` 2026-12-16 (заклинания); статблоков Giant Insect, Animated Object,
Draconic Spirit в open5e нет — по SRD 5.2 (описания заклинаний), числа сверить в шаге. Решения 14–17.

1. `giant_insect` — 4 круг, 60 фт, конц. 10 мин; druid. Три пункта формы (решение 15). Статблок
   «Гигантское насекомое»: КД 11 + круг, HP 30 + 10 за круг выше 4-го, атак — половина круга,
   укол — бонус атаки заклинателя, урон растёт с кругом; черты формы (полёт осы, паутина паука,
   яд сороконожки) — по SRD 5.2.
2. `animate_objects` — 5 круг, 120 фт, конц. 1 мин; bard, sorcerer, wizard. Три пункта состава
   (решение 16); статблок «Оживлённый предмет»: КД 15, HP 10 / 20 / 40 по размеру, удар — бонус
   атаки заклинателя; апкаст +1d4 / 1d6 / 1d12 урона за круг выше 5-го. Приказ тратит бонусное
   действие героя (SRD).
3. `summon_dragon` — 5 круг, 60 фт, конц. 1 ч; wizard. Три пункта семейства (решение 15).
   Статблок «Драконий дух»: КД 14 + круг, HP 50 + 10 за круг выше 5-го, когти — половина круга
   атак, дыхание конусом 30 фт (спасбросок Лов, сл. заклинателя), сопротивления по семейству.
4. Призванные встают в бой на стороне героев (как Скакун паладина), ходят сразу после
   заклинателя; без приказа бьют сами; приказ — «Приказ <имя>: атаковать → <враг>» (решение 17).
5. Исчезают на 0 HP, по концу концентрации или срока; вне боя — сотворение кладёт их в
   призванных героя до конца срока (как Оживление мёртвых), в бой они встают сами.
6. Все 3 — в меню боя ячейкой своего круга и выше; счётчики `test_k3_spells.py` — 255; тесты К3,
   К9.4–К9.6а и Скакуна зелёные без правок.
7. Проверка: `uv run pytest -q tests/unit/combat/test_k9_6b_spells.py tests/unit/content
   tests/unit/devtools tests/unit/combat tests/unit/protocol tests/unit/rules && uv run ruff check
   src tests && make smells` → passed, smells ≤ 200.

## К9.7 — критерии и тестовые сценарии

Списки — по сверке с open5e `srd-2024`, не по памяти. Решение 18.

1. `life_domain_spells_7`/`_9`, `draconic_spells_7`/`_9`, `fiend_spells_7`/`_9` — по образцу
   `_5`, в подклассах на 7 и 9; заклинания вне лимита подготовки.
2. `land_arid/polar/temperate/tropical` — `spell_access` с `level: 7` и `level: 9`.
3. Воззвания: дописать `ascendant_step` (5), `whispers_of_the_grave` (7),
   `gift_of_the_protectors`, `lifedrinker`, `visions_of_distant_realms` (9) с `min_level`;
   в меню уровня только с нужного уровня колдуна.
4. Жизнепийца: попадание оружием пакта — +1d6 (некрот./психич./излучение) и трата кости
   хитов на лечение (SRD 5.2). Дар защитников: союзник в книге теней при 0 HP — 1 HP,
   раз до длинного отдыха. Шёпот могилы, Видения, Восходящий шаг — заклинание без ячейки.
5. Тесты на то, что уже в данных: ячейки 4–5 круга, пакт, подготовка 4–5 в меню, заговор
   на 10, книга +2, воззвания 6/7, Метамагия 4, канал и Дикий облик ×3, Вдохновение к10,
   Помощь земли 3к6 (если есть в коде; нет — строкой в «Правки по ходу»), upcast 3→5,
   `build_hero` шести классов на 10 готовит 4–5 круг.
6. `/sheet` жреца Жизни 9: четыре заклинания домена 7 и 9 вне лимита.
7. Проверка: `uv run pytest -q tests/unit/rules/test_k9_7_progression.py tests/unit/content
   tests/unit/devtools` + затронутые combat-тесты, ruff, smells ≤ 200.

## Правки по ходу

- К9.1 (сверка open5e, 2026-12-16): в готовый вид легли 4 из 11 — `blight` (save), `charm_monster` (condition),
  `conjure_woodland_beings` (aura; Отход бонусным — не механикой), `dimension_door` (teleport 500; спутник и 4d6 при
  занятом месте — текстом). Семь — в К9.4 по правилу раскладки: `ice_storm` (два типа урона, `cast_area` берёт один),
  `vitriolic_sphere` (отложенные 5d4), `phantasmal_killer` (урон + помеха + повтор с уроном), `black_tentacles`
  (`cast_area` не накладывает состояние), `conjure_minor_elementals` (доп. урон по всем в эманации, не метка одной
  цели), `faithful_hound` и `guardian_of_faith` (`summon` держит концентрацию и бьёт бонусным — у них концентрации
  нет, бьют сами; лимит 60 урона у Стража).
- К9.2 (сверка open5e, 2026-12-16): в готовый вид легли 6 из 9 — `cone_of_cold` (area, конус 60), `mass_cure_wounds`
  (heal, 6 целей), `hold_monster` (condition, любой тип), `cloudkill` и `insect_plague` (summon со спасброском Тел;
  заслонение, дрейф облака, труднопроходимость — текстом), `arcane_hand` (summon с атакой 5d8, апкаст 2d8; толчок,
  захват, укрытие — текстом). Три — в К9.4 по правилу раскладки: `flame_strike` (огонь + излучение, `cast_area` берёт
  один тип — как `ice_storm`), `conjure_elemental` (выбор стихии и опутывание — `summon` их не умеет), `contagion`
  (спасбросок + урон + отравлен — `spell_kind` такого вида не даёт; три успеха/провала).
- К9.3 (сверка open5e, 2026-12-16): 28 заклинаний `utility` + `effect_text`; время сотворения, концентрация,
  ритуал и классы — по open5e srd-2024 (ритуалы: `divination`, `commune`, `commune_with_nature`,
  `contact_other_plane`, `telepathic_bond`). Решено без вопроса: «до рассеивания» (`hallow`, `secret_chest`) и
  «1 раунд» (`teleportation_circle`) — `instant`, срок в описании; `creation` — 24h (самый долгий материал),
  сроки по материалам — в описании; дальность Special (`dream`) — `self`; апкаст (`geas`, `modify_memory`,
  `planar_binding`, `private_sanctum`, `creation`) — текстом в описании, вид utility его не считает.

- К9.4а (сверка open5e, 2026-12-16): `greater_invisibility` — только классы bard, sorcerer, wizard; невидимость
  2024 атакой не снимается — готовый `invisible` с источником-заклинанием уже так работает. `raise_dead` — 1 HP
  (по open5e), штраф −4 к d20 вернувшегося NPC снижается на 1 в сутки мира (у NPC длинный отдых не ведётся —
  решено без вопроса). `aura_of_life` — «максимум HP нельзя уменьшить» текстом (механики снижения максимума нет).
  `freedom_of_movement` — блок только для состояний из заклинаний; плавание, снижение скорости магией и
  выход из немагических пут за 5 футов — текстом. `dispel_evil_and_good` — помеха атакам (ward без блока
  очарования, параметр `block`), пункты боя «изгнать» (спасбросок Хар; провал — цель выбывает) и «снять
  чары»; оба кончают заклинание. `greater_restoration` — порядок снятия: окаменение, очарование, истощение;
  проклятие и снижение характеристик — текстом. Вне боя `cure` теперь снимает состояние (раньше вид шёл в
  общую ветку без эффекта) — касается и `lesser_restoration`. Сотворение 1 ч вне боя часы не двигает — как
  у прочих долгих заклинаний. Тест вне боя — `protocol/test_k9_4_outside.py` (одинаковое имя с
  `combat/test_k9_4_spells.py` ломает сбор pytest). Счётчики по классам в `test_k5_p2_spells.py` и
  `test_k6_p2_spells.py` падали с К9.1 (ворота шагов их не гоняли) — ограничены кругами 0–3.
- К9.4б (2026-12-16): решено без вопроса — русские названия рабочие (Огненный столп,
  Воображаемый убийца, Призыв малых элементалей; окончательные — К9.15); цилиндры — `sphere`
  того же радиуса; Страж веры — 20d1 (фиксированные 20); пёс и страж не двигаются (перемещение
  пса — текстом); щупальца бьют всех в зоне, кроме заклинателя; повтор элементаля — половина
  костей (4d8, с апкастом 9d8 → 4d8); Заражение вне боя снимается без спасброска; «7 дней» —
  до срока заклинания без повторов. Стражи — новый вид `sentry`, длящиеся эффекты — модуль
  `cast_lasting` (повтор у них в `end_turn`, а не в `repeat_saves`).
- К9.5 (сверка open5e, 2026-12-16): решено без вопроса — изгнанный выбывает статусом `fled` с
  меткой `banished`, возврат — в свою зону; если изгнаны все враги, бой кончается победой.
  Гоблин SRD 2024 — фея: после минуты не возвращается. Стена огня — страж `when: wall`, цель —
  любая зона в 120 фт; заклинатель в своей стене не горит; вход и конец хода — урон раз в ход.
  Превращение: вне боя — только на себя (союзников-героев вне боя нет); облик героя — общий
  с Диким обликом (`kind form`, id `polymorph`), бой его не снимает; врагу подменяется
  `monster_id`, тип существа и КД без снаряжения — по прежнему/новому статблоку. Конец облика
  по временным HP снимает концентрацию заклинателя. Защита от смерти — вид `defense`, проверка в
  `apply_damage` (и вне боя), избыток урона после неё не убивает.
- К9.6а (2026-12-16): решение 11 сделано через меню героя — пункт «Приказ <имя>: атаковать →
  <враг>» без траты действия (по SRD приказ отдаётся в ход заклинателя); в свой ход подчинённый
  бьёт цель приказа или идёт к ней, без приказа — тактика движка за героев. Отдельного хода с
  меню за подчинённого нет: интерфейс ведёт одного героя. Решено без вопроса: Принуждение — одной
  строкой на всех врагов в дальности; провоцированных атак при ходе к зоне нет; Смятение 7–8 —
  атака по случайному врагу в зоне (своих не бьёт), радиус апкаста — текстом, апкаста нет;
  Подчинение — апкаст (дольше концентрации) не механикой; последний враг подчинён — победа;
  Телекинез — цель «враг@зона», зона на шаг от цели в дальности, «опутан» — `end_of_turn` с
  value 1; Оболочка — только враги заклинателя; стена режет и заклинания (`in_reach`), урон
  от участника по ту сторону — иммунитет (по тому, чей ход); ломает стену только герой; сфера
  и оболочка гасят провоцированную атаку. Тип цели: гоблин SRD 2024 — фея, не гуманоид.
- К9.6б (2026-12-17): статблоки Giant Insect, Animated Object, Draconic Spirit записаны по SRD 5.2
  по памяти (в open5e их нет) — сверить с PDF при К9.15. Рост блока — поле `summon` монстра и id
  «база@круг:бонус:СЛ» (`content/summon_scale.py`): реестр собирает блок по запросу, id годится
  в сейв. Приказы вынесены из `control.py` в `combat/actions/orders.py` (суммарная сложность
  `control.py` выходила за порог smells). Решено без вопроса: дыхание дракона — после атак
  мультиатаки, по врагам в его зоне, тип — первый из семейства (хроматический — огонь,
  металлический — молния, самоцветный — силовое поле); паутина паука, плевок сороконожки и
  лазание — текстом; предметов не меньше одного места, если модификатор ≤ 0; вне боя призванные
  встают в бой по общему порядку инициативы (как Оживление мёртвых), а не сразу после героя;
  конец концентрации вне боя убирает их из призванных героя.
- К9.7 (сверка open5e, 2026-12-17): списки 7/9 совпали с памятью раскладчика (у Земли — по одному
  на уровень, не два). Новый модуль `combat/actions/pact_gifts.py` — Жизнепийца и Дар защитников
  (в `warlock.py` сложность выходила за порог smells). Решено без вопроса: Жизнепийца срабатывает
  сама, тип урона — первый из некротического, излучения, психического, к которому цель не
  устойчива; кость хитов тратится, только если колдун ранен. Дар: в книге — колдун и союзники по
  порядку отряда, мод. Хар имён (не меньше одного), «убит сразу» — избыток урона ≥ макс. HP; после
  срабатывания идёт обычная проверка концентрации. Сетка (`grid_heroes`) с круга 4 первым берёт
  заклинание нового старшего круга — иначе волшебник и колдун 10 без 4–5 круга. Помощь земли 3к6
  на 10 — уже в коде. Грид-колдун 5+ теперь берёт Восходящий шаг (первый по алфавиту).

## Коммит

- К9.6а: 9 YAML, `combat/actions/control.py`, `combat/actions/telekinesis.py`, `combat/barriers.py`,
  правки движка (начало хода, урон, переход, провоцированная атака, меню), `test_k9_6a_spells.py` (21),
  счётчики `test_k3_spells.py` (252) — ворота: content, devtools, combat, protocol, rules — 17029 passed,
  ruff чист, smells 199.
- К9.6б: 3 YAML заклинаний, 9 статблоков (`giant_insect_*`, `animated_object_*`,
  `draconic_spirit_*`), `content/summon_scale.py`, `combat/actions/conjured.py`,
  `combat/actions/orders.py`, дыхание в `multiattack.py`, призыв вне боя в `minions.py` и
  `resources.py`, `test_k9_6b_spells.py` (48), счётчики `test_k3_spells.py` (255), тесты списка
  монстров рассказчика (без блоков призывов) — `make cov` 98,61 % (31485 passed, 7 красных —
  ждали блоки призывов в списке рассказчика, тесты поправлены, перепрогон 312 passed), ruff
  чист, smells 199, dead чист. Мутации: 83 выживших в диффе — 79 убиты тестами kaban-doeba,
  4 эквивалента; 7 на старых строках (minions.add/participants, registry.has) — в BACKLOG.
  Ревью: 8 правок (повтор призыва вне боя, мультиатака по приказу, проверка мест до траты
  ячейки, `has` только для блоков призыва, блоки скрыты от рассказчика, огромный — один,
  сфера гасит дыхание, `is_scaled`); решено без вопроса — один бонус командует всеми
  предметами (SRD), строка меню на врага. Не правлено: дубли дыхания с death_burst и входа
  в бой с find_steed.

- К9.1: 4 YAML 4-го круга, `test_k9_1_cast.py`, `test_k9_1_spells.py`, счётчики `test_k3_spells.py` (187) — ворота
  шага: 2429 passed, ruff чист, smells 199.
- К9.2: 6 YAML 5-го круга, `test_k9_2_cast.py`, `test_k9_2_spells.py`, счётчики `test_k3_spells.py` (193) — ворота
  шага: 2438 passed, ruff чист, smells 199; три заклинания — в К9.4 («Правки по ходу»).
- К9.3: 28 YAML 4–5 круга (utility), `test_k9_3_spells.py`, `protocol/test_k9_3_utility.py`, счётчики и ритуалы
  `test_k3_spells.py` (221) — ворота шага: 2467 passed, ruff чист, smells 199.
- К9.4а: 8 YAML, `combat/retaliate.py`, `combat/life_aura.py`, `combat/actions/dispel_evil.py`, правки движка
  (impose, урон, начало хода, ход по местности), cure и revive вне боя, `test_k9_4_spells.py` (19),
  `protocol/test_k9_4_outside.py` (9), счётчики `test_k3_spells.py` (229) — ворота: content, devtools, combat,
  protocol, rules — 16946 passed (+ 9 после переименования), ruff чист, smells 199.
- К9.4б: 10 YAML, `combat/sentries.py`, `combat/actions/cast_lasting.py`, урон двух типов в
  `cast_area`, доп. урон элементалей в `attack.py`, «вырваться» из щупалец, спасбросок при
  снятии отравления Заражения, `test_k9_4b_spells.py` (30), счётчики `test_k3_spells.py` (239) —
  ворота: content, devtools, combat, protocol, rules — 16985 passed, ruff чист, smells 199.
- К9.5: 4 YAML, `combat/actions/banish.py`, `combat/actions/polymorph.py`, стена в
  `combat/sentries.py`, Защита от смерти в `rules/damage.py`, облик Превращения в
  `rules/wild_shape.py` и `druid.py`, меню зверей в `available.py`, вне боя в
  `protocol/handlers/resources.py`, `test_k9_5_spells.py` (20), `protocol/test_k9_5_outside.py` (3),
  счётчики `test_k3_spells.py` (243) — ворота: content, devtools, combat, protocol, rules —
  17007 passed + 1 красный К5 (`drop_form` снимал чужой `form`) — починен, перепрогон
  затронутого (rules, druid К5, К9.5) — 5282 passed; ruff чист, smells 199.
- К9.7: 11 YAML умений (заклинания подклассов 7/9, 5 воззваний), 4 `land_*`, 3 подкласса,
  `eldritch_invocations.yaml`, `combat/actions/pact_gifts.py` (Жизнепийца, Дар защитников), хуки в
  `attack.py` и `downed.py`, сетка `grid_heroes.new_circle_first`, `test_k9_7_progression.py` (42),
  `test_k9_7_warlock.py` (31), +4 в `test_grid_heroes.py` — ворота: content, devtools, combat,
  rules, protocol, game — 20662 passed; ruff чист, smells 199. Утечка статблока из теста
  (ловил только mutmut одним процессом) — monkeypatch. Мутации: 298, убиты 251, 46 выживших
  закрыты тестами kaban-doeba (по рассуждению), 1 эквивалент.
