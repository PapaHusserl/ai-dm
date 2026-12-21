# ТБ #45 (docs/plan-tb.md п.3): замер статики запроса рассказчика -- правила (narrator_rules.md)
# и схемы инструментов режима -- с порогом STATIC_MAX (ratchet). Замер:
# PromptBuilder.static_tokens(mode) -> {rules, tools, total} по общему chars_per_token (не по
# провайдеру); реестр пака не участвует (monster_ids и world.md паков в статику не входят).
#
# STATIC_MAX = замер explore.total + небольшой запас (раньше +3 %, с У1 П2 -- десятки токенов).
# Поднимать порог только с причиной здесь:
#   ТБ (2026-10-17): порог введён, 28900 = 28022 + 3 %.
#   Ж0 п.0 (2026-10-17): static_tokens считает схемы с ensure_ascii=False (раньше кириллица в
#   \uXXXX удваивала tools): explore.total 28022 -> 17666 (rules 8167, tools 9499);
#   18200 = 17666 + 3 %.
#   Ж0 п.18 (2026-10-18): правило записи памяти NPC и поля memory_kind/memory_text в npc_update;
#   explore.total 17666 -> 18185; 18700 = 18185 + 3 %.
#   Ж3 п.9 (2026-10-18): запросы knowledge_note и scene_mood, раздел правил «Журнал знаний и
#   настроение сцены»; explore.total 18458 -> 19462; 20050 = 19462 + 3 %.
#   Ж1 коммит 2 (2026-10-18): поле name в npc_update и правило о выживших; замер 19736, порог
#   20050 не менялся.
#   Ж2 коммит 2 (2026-10-18): поля goal_* в npc_update, правило «Цели NPC»; explore.total
#   19736 -> 20344; 20960 = 20344 + 3 %.
#   Фикс ЖП3 П3 (2026-10-20): правила (103 spent без держателя, 99 hit_dice, 101 вещь от NPC,
#   108 зелье от спутника) и описания TakeItem/UseItem; порог 20960 превышен,
#   замер 20988; 21620 = 20988 + 3 %.
#   Фикс Э10а П1 (2026-10-21): ориентир длины в «Стиле повествования» (narrator_rules.md);
#   explore.total 20988 -> 21307 (rules 10530, tools 10777); порог 21620 не менялся.
#   Фикс ЖП4 П2 (2026-10-22): поля until/until_hour в advance_time (131), фраза про until в
#   «Время двигай…» и known_locations П1; порог 21620 превышен, замер 21663;
#   22310 = 21663 + 3 %.
#   У0 П2 (2026-10-22): абзац про ночлег (два шага: service, затем rest long) в narrator_rules.md,
#   цена фичи принята в П1; порог 22310 превышен, замер 22418; 23090 = 22418 + 3 %.
#   Добавка narrator_rules_openai.md в замер не входит (она внутри system[0] только у openai).
import json
from importlib import resources

import pytest
from master_kit import app_cfg

from ai_dm.config.app import load_settings
from ai_dm.llm.types import ToolSpec
from ai_dm.master.context import estimate_tokens
from ai_dm.master.prompt import PromptBuilder
from ai_dm.protocol.schema import MODE_TOOLS, tool_set

# У0 П2: замер explore.total 22418 + 3 %.
# У1 П2: фраза о платной близости, решение 30 (23090 -> 23150).
# У1 П3: абзац «Услуги» -- последствия компании и «вонь», решение 33 (замер 23235; 23150 -> 23240).
# 164: пометка о покупке из окна /shop, services без цен (замер 23325; 23240 -> 23340).
# У1 П4: `hero.boons` в правилах, решение Р5 (замер 23370; 23340 -> 23380).
# Фикс dusk П1 (170): фраза о location_create, решение 4/Р4 (замер 23445; 23380 -> 23460).
# Фикс dusk П2 (142): правило scene_mood -- метка переносится, если те же место и NPC
# (narrator_rules.md:124; замер 23475; 23460 -> 23490).
# 182: инструмент wash и фраза о мытье (замер 23661: rules 11917, tools 11744; 23490 -> 23680).
# ДН: фразы о time.part, ночном визите, count (minute без count) и location_create перед
# travel_to + поле count в advance_time, time.hour и правило «сон — rest long, без until»
# (замер 23921; 23680 -> 23940).
# ФС П2: фраза правил о scene_recap (замер 23997; 23940 -> 24030).
# ФС П3: поле location_id в npc_update, фразы о absent_npcs, переносе и уходе gone без причины
# (замер 24212; 24030 -> 24240).
# БП: фраза правил о поштучных боеприпасах в give_item (замер 24281; 24240 -> 24300).
# К3 П2: CastSpell.ritual, фраза о книге волшебника (замер 24357; 24300 -> 24380).
# К3 П3б: CastSpell.variant, фраза об utility (замер 24481: rules 12528, tools 11953;
# 24380 -> 24500).
# Л1 П2: фраза `absent_location` и пометка «пришёл в» в правилах, перечень `trade_kind` в
# NpcCreate (замер 24569: rules 12605, tools 11964; 24500 -> 24600).
# ФД2 П2: абзац о товаре вне каталога в правилах и поле GiveCustomItem.npc_id (замер 24798:
# rules 12748, tools 12050; 24600 -> 24830).
# К3б П4: фраза о `minions`, решение 41 (замер 24858: rules 12808, tools 12050; 24830 -> 24880).
# М0 П2: поля инструментов kind/needs_transport/destination/purpose и правила о перевозке, роде
# пути и цели времени (замер 25186: rules 12932, tools 12254; 24880 -> 25200).
# М0 П3б: правила о пути отрезками, блок `journey`, решение 117 (замер 25430: rules
# 13176, tools 12254; 25200 -> 25450).
# М0 П4, решение 129: часы работы (open_hour/close_hour), запрос delayed_condition, правила о
# часах и отложенных состояниях (замер 26452: rules 13514, tools 12938; 25450 -> 26480;
# перемерить после последней правки правил).
# М0 П5, решение 140: поле condition у npc_update, фраза о состояниях NPC и связях (замер 26725:
# rules 13690, tools 13035; 26480 -> 26750).
# 270: фраза о последствиях в «Кто что делает» (замер 26814: rules 13779, tools 13035;
# 26750 -> 26840).
# 265 П1, решение 20: фразы о позиции проверки (position) вместо stakes, о позиции торга и
# пометке рискованных вариантов (замер 26977: rules 13862, tools 13115; 26840 -> 27010).
# 265 П2: обязательная цена провала, полосы тяжести, цена торга, failed_roll_ref у take_item
# (замер 27282: rules 14039, tools 13243; 27010 -> 27310).
# 265 П3: фраза о позиции импровизации в разделе «Бой» (замер 27358: rules 14115, tools 13243;
# 27310 -> 27390).
# 262 П2: абзац «Ловушки» в narrator_rules.md и поле hostile у location_create (замер 27605:
# rules 14291, tools 13314; 27390 -> 27640).
# 262 П3: запросы trap_search, trap_disarm, trap_trigger, trap_escape и их абзац в «Ловушки»
# (замер 28309: rules 14419, tools 13890; 27640 -> 28340).
# 262 П4: абзац «Засады» в narrator_rules.md и поле garrison у location_create (замер 28654:
# rules 14580, tools 14074; 28340 -> 28690).
# 266 П2: раздел «Напряжение» в narrator_rules.md и запрос reckless_action (замер 29196: rules
# 14920, tools 14276; 28690 -> 29230).
# 267 П1: поле owner у location_create и фраза про хозяина в «Засады» (замер 29286: rules 14968,
# tools 14318; 29230 -> 29320).
# 267 П2: фраза про блок reprisal и owner_dead в «Засады» (замер 29394: rules 15076, tools 14318;
# 29320 -> 29430).
# ПК П2а: «Повод рассказа» в «Рассказ о бое» -- рассказчика зовут на поворотный момент боя
# (замер 29506: rules 15188, tools 14318; 29430 -> 29540).
# ПК П4: абзац о ходе-беседе в «Стиле повествования» -- 300–700 знаков и флаг full_text
# (замер 29635: rules 15317, tools 14318; 29540 -> 29670).
# Му2: метки scene_mood sea/sorrow/feast -- значения enum и строка правила
# (замер 29716; 29670 -> 29750).
# К6 П1: строка о покровителе колдуна (`patron`) в правилах (замер 30226: rules 15714,
# tools 14512; 30190 -> 30260).
# К6 доделки: `rest` `cunning` (Магическая хитрость, решение 10) -- значение enum и строка правила
# (замер 30304; 30260 -> 30340).
# 150.5: вызовы growth_mark и spell_learned всегда в схеме (решение 6 plan-150.md)
# (замер 30883; 30340 -> 30920).
# 150.6: вызов hero_appearance (решение 6) (замер 31042; 30920 -> 31080).
# К8.1: вызов use_feature и строка правила (решение 4 plan-k8.md) (замер 31310; 31080 -> 31350).
# К9.8: поле against спасброска — Контрочарование вне боя (решение 19 plan-k9.md)
# (замер 31695; 31680 -> 31730).
# К9.9: поле divine_intervention у cast_spell (решение 4 plan-k9.md) (замер 31751; 31730 -> 31790).
# К9.10: поле natural_recovery у cast_spell (замер 31805; 31790 -> 31830).
# К9.12: поля contact_patron у cast_spell и resilience_swap у rest (решение 29 plan-k9.md)
# (замер 31921; 31830 -> 31950).
STATIC_MAX = 31950

MODES = sorted(MODE_TOOLS)


def builder(app=None):
    return PromptBuilder(app or load_settings().app)


def rules_text():
    return (resources.files("ai_dm.master") / "prompts" / "narrator_rules.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize("mode", MODES)
def test_static_total_is_within_threshold(mode):
    assert builder().static_tokens(mode)["total"] <= STATIC_MAX


def test_rules_explain_hero_boons():
    assert "hero.boons" in rules_text()


@pytest.mark.parametrize("mode", MODES)
def test_static_total_is_rules_plus_tools(mode):
    tokens = builder().static_tokens(mode)
    assert tokens["total"] == tokens["rules"] + tokens["tools"]


@pytest.mark.parametrize("mode", MODES)
def test_static_parts_are_positive(mode):
    tokens = builder().static_tokens(mode)
    assert tokens["rules"] > 0
    assert tokens["tools"] > 0


@pytest.mark.parametrize("mode", MODES)
def test_static_result_has_exactly_three_keys(mode):
    assert set(builder().static_tokens(mode)) == {"rules", "tools", "total"}


def test_explore_is_the_largest_static_mode():
    totals = {mode: builder().static_tokens(mode)["total"] for mode in MODES}
    assert totals["explore"] == max(totals.values())


def test_rules_tokens_are_the_same_in_every_mode():
    rules = {builder().static_tokens(mode)["rules"] for mode in MODES}
    assert len(rules) == 1


def test_rules_tokens_are_estimate_of_rules_file_by_common_cpt():
    app = load_settings().app
    expected = estimate_tokens(rules_text(), app.master.chars_per_token)
    assert builder(app).static_tokens("explore")["rules"] == expected


@pytest.mark.parametrize("mode", MODES)
def test_tools_tokens_are_estimate_of_serialized_tool_schemas(mode):
    app = load_settings().app
    specs = [ToolSpec.model_validate(d) for d in tool_set(mode)]
    dumped = json.dumps([s.model_dump(mode="json") for s in specs], ensure_ascii=False)
    expected = estimate_tokens(dumped, app.master.chars_per_token)
    assert builder(app).static_tokens(mode)["tools"] == expected


def test_static_tokens_follow_common_chars_per_token():
    loose = load_settings().app
    loose.master.chars_per_token = 5.0
    tight = load_settings().app
    tight.master.chars_per_token = 2.5
    for part in ("rules", "tools"):
        fine = builder(tight).static_tokens("explore")[part]
        coarse = builder(loose).static_tokens("explore")[part]
        assert 2 * coarse - 1 <= fine <= 2 * coarse


def test_static_tokens_do_not_depend_on_role_provider():
    anthropic = app_cfg()
    gemini = app_cfg()
    gemini.roles = gemini.profiles["gemini"]
    assert builder(anthropic).static_tokens("explore") == builder(gemini).static_tokens("explore")


def narrator_models(app):
    roles = [app.roles.narrator, app.alternatives.narrator]
    roles += [profile.narrator for profile in app.profiles.values()]
    models = {role.model for role in roles}
    models |= {key.partition(":")[2] for key in app.llm.narrator_chain}
    return sorted(models)


def test_narrator_models_are_found_in_default_config():
    models = narrator_models(load_settings().app)
    assert {"gemini-3.8-flash", "claude-opus-5-5", "gpt-6.1-sol"} <= set(models)


def test_context_cap_is_at_least_8000():
    # Ж0 п.0 (решение 1): запас под динамику не меньше 8k
    assert load_settings().app.master.context_cap >= 8000


def test_static_max_plus_context_cap_fits_window_80_of_every_narrator_model():
    # иначе потолок динамики сжимается окном, а вытеснение режет память на ровном месте
    app = load_settings().app
    for model in narrator_models(app):
        window80 = app.context_windows[model] * 80 // 100
        assert STATIC_MAX + app.master.context_cap <= window80, model


def test_static_tokens_ignore_per_provider_cpt():
    app = app_cfg()
    base = builder(app).static_tokens("explore")
    app.master.chars_per_token_by_provider = {"anthropic": 1.0, "gemini": 9.0}
    assert builder(app).static_tokens("explore") == base
