# Атрибуция данных SRD 5.2

Данные в этой папке основаны на System Reference Document 5.2 («SRD 5.2») компании Wizards of the Coast LLC,
https://www.dndbeyond.com/srd. SRD 5.2 распространяется по лицензии Creative Commons Attribution 4.0 International,
https://creativecommons.org/licenses/by/4.0/legalcode. Полный текст атрибуции — в `NOTICE` в корне репозитория.

This work includes material taken from the System Reference Document 5.2 ("SRD 5.2") by Wizards of the Coast LLC and
available at https://www.dndbeyond.com/srd. The SRD 5.2 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

## Монстры (К7д)

- `monsters/` — числа (КД, HP, характеристики, ПО, скорости, бонусы атак и кости урона) получены одноразовым импортом
  из Open5e API v2, документ `srd-2024` («System Reference Document 5.2», CC BY 4.0), 2026-10-14.
- Иммунитеты, сопротивления и уязвимости сверены с официальным PDF SRD 5.2.1 и взяты из него: в данных Open5e для
  7 монстров (скелет, тень, призрак, пылевой мефит, огненный и земляной элементали, рой крыс) часть этих полей пуста.
- Скрытность (`skills: {stealth: N}`, 11 монстров; у остальных ключа нет) — из Open5e API v2, документ `srd-2024`
  (`skill_bonuses.stealth`), запрос 2026-11-25; с PDF не сверено.
- Русские названия, описания черт и действий — перевод проекта. Скрипт импорта в репозиторий не входит.

## Ловушки

- `traps/` — 8 ловушек SRD 5.2.1 («Traps»: Collapsing Roof, Falling Net, Fire-Casting Statue, Hidden Pit, Poisoned
  Darts, Poisoned Needle, Rolling Stone, Spiked Pit); числа (СЛ обнаружения и спасбросков, тяжесть, способ
  обезвреживания) — по таблице из `docs/research/research-quests-arcs.md`, составленной по SRD; с PDF не сверено.
- «Катящийся камень» на уровнях 11–16 — `dangerous` вместо `deadly` таблицы (решение проекта).
- Кубы урона в данных ловушек не хранятся: их берёт движок по таблице ТЗ 2.3 от тяжести и уровня героя.
- Русские названия и тексты — перевод проекта.
