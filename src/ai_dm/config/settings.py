import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_dm.content.models.complications import Complication
from ai_dm.content.models.items import Rarity
from ai_dm.core.boon_ids import BOON_IDS
from ai_dm.core.dice import parse_dice
from ai_dm.core.duration import Duration

DEFAULTS_PATH = Path(__file__).parent / "defaults.toml"
# потолок уровня героя; сторож: равен max_level(registry) (старший уровень таблицы xp)
LEVEL_CAP = 20


class RouteKind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    # время пути в процентах от пешего (100 -- как пешком по дороге)
    percent: int = Field(ge=1)
    # id рода транспорта, который нужен ребру этого рода; пусто -- транспорт не нужен
    transport: str = ""


class TransportKind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # имя рода в /sheet
    name: str
    # причина мастеру, когда пути нет без этого транспорта
    only: str
    # True -- ребро этого рода всегда требует транспорт (needs_transport ставит движок)
    always: bool = False


class TimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    round_s: int
    short_rest_s: int
    long_rest_s: int
    min_advance_s: int
    # сколько секунд движок прибавляет к обычному ходу без сдвига часов мастером
    turn_s: int = Field(ge=1)
    # час «утра» для advance_time until=morning
    morning_hour: int = Field(ge=0, le=23)
    # начало частей суток (час): morning, day, evening, night
    day_parts: dict[str, int]
    advance_categories: dict[str, int]
    travel_pace: dict[str, int]
    # роды пути и роды транспорта (М0 П2); порядок transports -- порядок перебора причины no_route
    route_kinds: dict[str, RouteKind]
    transports: dict[str, TransportKind]
    # путь дольше идёт отрезками по столько секунд за вызов travel_to (М0 П3)
    journey_from_s: int = Field(ge=1)
    # состояния, которые мастер может отложить запросом delayed_condition (М0 П4а)
    delayed_conditions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_route_kinds(self):
        for kind_id, kind in self.route_kinds.items():
            if kind.transport and kind.transport not in self.transports:
                raise ValueError(f"route_kinds.{kind_id}: неизвестный транспорт {kind.transport!r}")
        return self

    @field_validator("day_parts")
    @classmethod
    def check_day_parts(cls, value: dict[str, int]) -> dict[str, int]:
        if list(value) != ["morning", "day", "evening", "night"]:
            raise ValueError("day_parts: ровно ключи morning, day, evening, night по порядку")
        hours = list(value.values())
        if any(not 0 <= h <= 23 for h in hours) or hours != sorted(set(hours)):
            raise ValueError("day_parts: часы 0-23 по возрастанию")
        return value


class CombatConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_rounds: int
    improvise_damage_dice: str
    # ступень elevation зоны в футах (падение: 1d6 за 10 фт)
    fall_step_ft: int = 10

    @field_validator("improvise_damage_dice")
    @classmethod
    def check_dice(cls, value: str) -> str:
        parse_dice(value)
        return value


class ParleyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # СЛ переговоров: база (SRD Influence); если Инт цели выше -- Инт цели
    base_dc: int = 15
    # ступень отношения NPC (id из [attitude] tiers): не ниже friendly -- дружелюбный (СЛ ниже),
    # не выше hostile -- враждебный (помеха)
    friendly_tier: str = "buddy"
    hostile_tier: str = "foe"
    friendly_bonus: int = 5
    # цель при HP не больше половины / четверти: СЛ ниже
    hp_half_bonus: int = 2
    hp_quarter_bonus: int = 5
    # выбыла половина группы цели / выбыл лидер группы: СЛ ниже
    losses_bonus: int = 3
    leader_down_bonus: int = 3
    # героев боеспособных вдвое больше врагов: СЛ ниже (только Запугивание)
    overwhelm_bonus: int = 2
    # надбавки к СЛ за исход и за ключевого NPC
    defect_penalty: int = 5
    waver_bonus: int = 2
    quarrel_penalty: int = 2
    key_penalty: int = 5
    # не отвечают на переговоры: Инт не больше min_int и типы существ из списка
    min_int: int = 3
    immune_types: list[str] = ["construct", "ooze", "plant"]
    # провал «переходит» на столько и больше: цель оскорблена
    offended_margin: int = 5
    # отношение именованного NPC после боя (в пределах [attitude] per_scene)
    surrender_attitude: int = 10
    defect_attitude: int = 20
    offended_attitude: int = -10
    # цель обезоружена: СЛ ниже
    disarmed_bonus: int = 2
    # мораль группы при сильном успехе: «сдаться» и «отступить» затрагивают раненых группы цели
    spread_morale: bool = True
    # сильный успех: итог не меньше СЛ + strong_margin (или натуральная 20)
    strong_margin: int = 10


class SurvivorsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # начальное отношение к герою выжившего по исходу: перебежчик, сдавшийся, пощажённый, бежавший
    defected: int = Field(default=40, ge=-100, le=100)
    surrendered: int = Field(default=0, ge=-100, le=100)
    spared: int = Field(default=20, ge=-100, le=100)
    fled: int = Field(default=-40, ge=-100, le=100)
    # бежавший или сдавшийся со ступенью не выше этой (id из attitude.tiers) -- мститель (Ж2)
    revenge_tier: str = "foe"


class DisarmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # типы существ, у которых остаётся безоружный удар, когда оружие отобрано
    unarmed_types: list[str] = ["humanoid", "fey"]
    # бонус мастерства монстра в безоружном ударе
    unarmed_proficiency: int = 2
    # check -- состязание DMG (бросок атаки против проверки цели);
    # save -- спасбросок цели Сил/Лов против СЛ 8 + Сил/Лов + мастерство атакующего
    mode: Literal["check", "save"] = "check"
    # шанс (%) монстра без тега disarmer получить роль обезоруживающего при старте боя, раз за бой
    enemy_chance: int = Field(0, ge=0, le=100)


class TrapsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # пороги броска к6 числа ловушек: меньше one_from -- ни одной, от two_from -- две
    one_from: int = Field(4, ge=1, le=7)
    two_from: int = Field(6, ge=1, le=7)

    @model_validator(mode="after")
    def check_thresholds(self):
        if self.one_from > self.two_from:
            raise ValueError("traps: one_from не больше two_from")
        return self


class ReprisalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # через сколько дней мира после удара созревает ответ хозяина логова
    days: int = Field(default=1, ge=0)
    # пороги к6: меньше help_from -- без ответа, от help_from -- подмога, от ambush_from -- засада
    help_from: int = Field(3, ge=1, le=7)
    ambush_from: int = Field(5, ge=1, le=7)
    # сколько дней мира засада ждёт героя, потом снимается
    ambush_days: int = Field(default=7, ge=1)

    @model_validator(mode="after")
    def check_thresholds(self):
        if self.help_from > self.ambush_from:
            raise ValueError("reprisal: help_from не больше ambush_from")
        return self


class TensionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # секунд времени мира в зоне на один кубик пула
    step_s: int = Field(default=900, ge=1)
    # кубиков в полном пуле: на последнем бросок всех кубиков, сброс
    full: int = Field(default=6, ge=1)
    # сколько секунд теряет осложнение с эффектом time
    lost_time_s: int = Field(default=600, ge=1)
    # границы ступеней словом: до stages[0] -- тихо, до stages[1] -- неспокойно, дальше -- вот-вот
    stages: tuple[int, int] = (2, 4)
    # общая таблица осложнений: у места нет своей таблицы
    complications: list[Complication] = []

    @model_validator(mode="after")
    def check_stages(self):
        if not 1 <= self.stages[0] <= self.stages[1]:
            raise ValueError("tension: stages должны быть 1 <= stages[0] <= stages[1]")
        return self


class CustomItemsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_max: int = 40
    description_max: int = 200
    # новых предметов вне каталога за сцену
    per_scene: int = 15
    # предел цены сюжетного предмета (мм): до уровня high_from_level и с него
    cost_cap_cp: int = 5000
    cost_cap_high_cp: int = 50000
    high_from_level: int = 5


class DefeatConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    robbery_gold_percent: int
    left_to_die_hours_dice: str
    left_to_die_hp: int

    @field_validator("left_to_die_hours_dice")
    @classmethod
    def check_dice(cls, value: str) -> str:
        parse_dice(value)
        return value


class XpConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quest_minor_percent: int
    quest_medium_percent: int
    quest_major_percent: int


class SavesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    autosave_keep: int = 3


class SceneConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_player_turns: int
    max_time_jump_s: int
    max_per_chapter: int


class SeasonConfig(BaseModel):
    # сезон и серии (Р3, docs/plan-r3.md)
    model_config = ConfigDict(extra="forbid")
    episodes_min: int = Field(ge=1)
    episodes_max: int = Field(ge=1)
    respite_every: int = Field(ge=2)
    guns_max: int = Field(ge=0)
    wrap_up_scenes: int = Field(ge=0)

    @model_validator(mode="after")
    def check_range(self):
        if self.episodes_min > self.episodes_max:
            raise ValueError("season.episodes_min больше episodes_max")
        return self


class AttitudeTier(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    # нижняя граница ступени: ступень -- последняя, чья граница не выше отношения
    low: int = Field(alias="from", ge=-100, le=100)


class AttitudeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: int
    per_scene: int
    # от худшей ступени к лучшей
    tiers: list[AttitudeTier]

    @model_validator(mode="after")
    def check_tiers(self):
        if not self.tiers:
            raise ValueError("tiers: список ступеней пуст")
        ids = [t.id for t in self.tiers]
        if len(set(ids)) != len(ids):
            raise ValueError("tiers: id ступеней повторяются")
        lows = [t.low for t in self.tiers]
        if any(a >= b for a, b in zip(lows, lows[1:], strict=False)):
            raise ValueError("tiers: границы ступеней должны строго расти")
        return self


class LocationsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # связь новой локации с местом внутри её родителя не длиннее этого, метров; наружу без лимита
    inside_max_m: int = Field(default=500, gt=0)


class NpcMemoryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # сцен в памяти одного NPC о герое; новая сцена вытесняет сцену с наименьшим весом
    max_scenes: int = Field(default=20, gt=0)
    max_events_per_scene: int = Field(default=5, gt=0)
    # минимальный вес тёплой сцены (WARM_KINDS) при вытеснении, даже если отношение не сдвинулось
    warm_min_weight: int = Field(default=10, ge=1)


class KnowledgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # записей журнала знаний героя на одну сущность; сверх лимита уходит самая старая
    max_per_ref: int = Field(default=5, gt=0)


class FavorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # ТЗ 4.2: шаг ±2 за поступок, ±3 к одному богу за сцену
    step: int = 2
    per_scene: int = 3
    # шанс вмешательства при благосклонности 9 и 10, процентов
    intervention_percent_9: int = 50
    intervention_percent_10: int = 75
    # шаблон then триггера-долга; {god} и {hero} подставляются
    debt_then: str = "{god} требует от {hero} услугу за спасение от смерти"
    servant_cooldown: str = "30d"

    @field_validator("servant_cooldown")
    @classmethod
    def check_cooldown(cls, value: str) -> str:
        Duration.parse(value)
        return value


class LimitsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    give_item_max_qty: int
    max_enemies: int
    consumables_per_scene: int
    gold_explicit_max_cp_by_level: dict[int, int]
    # окно последних ходов, где повтор той же суммы explicit gain отклоняется; 0 -- выкл.
    gold_repeat_turns: int = Field(default=3, ge=0)
    # наград опыта за сцену; сверх лимита award_xp отклоняется; 0 -- выкл.
    xp_awards_per_scene: int = Field(default=1, ge=0)
    # сколько праздных часов подряд терпит движок; следующий hour отклоняется; 0 -- выкл.
    time_repeat_turns: int = Field(default=2, ge=0)
    # кулдаун повторного длинного отдыха от конца предыдущего (строка Duration)
    long_rest_cooldown: str = "12h"
    # сколько движок ждёт сам до конца кулдауна, чтобы провести длинный отдых (строка Duration)
    long_rest_wait_max: str = "8h"

    @field_validator("long_rest_cooldown", "long_rest_wait_max")
    @classmethod
    def check_cooldown(cls, value: str) -> str:
        Duration.parse(value)
        return value

    @field_validator("gold_explicit_max_cp_by_level")
    @classmethod
    def check_levels(cls, value: dict[int, int]) -> dict[int, int]:
        if sorted(value) != list(range(1, LEVEL_CAP + 1)):
            raise ValueError(
                f"ключи gold_explicit_max_cp_by_level должны быть ровно 1..{LEVEL_CAP}"
            )
        return value


class EncounterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # потолок бюджета боя: low, moderate или high (решение G2а: moderate; сложность пака 1.0)
    tier: Literal["low", "moderate", "high"] = "moderate"


class TrophyBand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # трофей с тела с ПО до max_cr включительно: качество и цена в процентах от SRD
    max_cr: float
    quality: Literal["junk", "worn", "used"]
    percent: int


class LootConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # полосы качества трофеев по возрастанию ПО; выше последней -- исходное оружие по полной цене
    trophy_quality: list[TrophyBand] = [
        TrophyBand(max_cr=0.25, quality="junk", percent=10),
        TrophyBand(max_cr=2, quality="worn", percent=25),
        TrophyBand(max_cr=4, quality="used", percent=50),
    ]
    # уровень героя -> наивысшая редкость магического предмета, которую можно выдать
    rarity_cap_by_level: dict[int, Rarity] = {
        1: "uncommon", 2: "uncommon", 3: "uncommon", 4: "uncommon",
        5: "rare", 6: "rare", 7: "rare", 8: "rare", 9: "rare", 10: "rare",
        11: "very_rare", 12: "very_rare", 13: "very_rare", 14: "very_rare", 15: "very_rare",
        16: "very_rare",
        17: "legendary", 18: "legendary", 19: "legendary", 20: "legendary",
    }

    @field_validator("rarity_cap_by_level")
    @classmethod
    def check_levels(cls, value):
        if sorted(value) != list(range(1, LEVEL_CAP + 1)):
            raise ValueError(f"ключи rarity_cap_by_level должны быть ровно 1..{LEVEL_CAP}")
        return value


# категория предмета в торговле: weapon/armor -- по виду модели реестра (Weapon/Armor),
# ammo -- по непустому ammo_for, прочие -- по Item.category
TradeCategory = Literal["weapon", "armor", "ammo", "gear", "consumable", "clothing", "valuable"]


class TradePreset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # что торговец продаёт (категории предметов реестра)
    categories: list[TradeCategory]
    # продаёт ли магические предметы (в пределах редкости по уровню героя)
    magic: bool = False
    # деньги на скупку (мм)
    purse_cp: int = Field(default=5000, ge=0)
    # что скупает у героя
    buys: list[TradeCategory]


class TradeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # покупка = цена экземпляра * buy_factor, продажа = * sell_factor (в пользу торговца)
    buy_factor: float = Field(default=1.0, gt=0)
    sell_factor: float = Field(default=0.5, ge=0)
    # хорошая ступень отношения (не ниже good_tier, id из [attitude] tiers): свои коэффициенты
    good_tier: str = "friend"
    attitude_good_buy_factor: float = Field(default=0.9, gt=0)
    attitude_good_sell_factor: float = Field(default=0.6, ge=0)
    # плохая ступень (не выше refuse_tier): торговец отказывается
    refuse_tier: str = "enemy"
    ops_per_scene: int = Field(default=50, ge=1)
    new_merchants_per_scene: int = Field(default=3, ge=0)
    restock_days: int = Field(default=7, ge=1)
    # торг Убеждением (партия Т5): поправка цены в процентах по исходу проверки
    haggle_success_percent: int = -10
    haggle_strong_percent: int = -20
    haggle_fail_percent: int = 10
    haggle_dc: int = 15
    haggle_good_dc: int = 10
    haggle_strong_margin: int = Field(default=5, ge=1)
    # attitude ниже порога: бросок торга с помехой
    haggle_hostile_below: int = 0
    # потолок суммарной скидки/наценки (отношение + торг), проценты
    price_mod_cap_percent: int = Field(default=20, ge=0, le=99)
    # цена покупки героем при максимальной скидке >= лучшая цена продажи героем * min_margin
    min_margin: float = Field(default=1.3, ge=1)
    presets: dict[str, TradePreset] = {}

    @model_validator(mode="after")
    def check_no_arbitrage(self):
        if self.attitude_good_sell_factor < self.sell_factor:
            raise ValueError("attitude_good_sell_factor не может быть меньше sell_factor")
        if self.attitude_good_buy_factor > self.buy_factor:
            raise ValueError("attitude_good_buy_factor не может быть больше buy_factor")
        strong, success = self.haggle_strong_percent, self.haggle_success_percent
        if not strong <= success <= 0 <= self.haggle_fail_percent:
            raise ValueError("торг: strong <= success <= 0 <= fail")
        # худший случай: герой покупает с макс. скидкой, а продаёт по лучшей цене
        cheapest_buy = self.buy_factor * (100 - self.price_mod_cap_percent) / 100
        dearest_sell = max(self.sell_factor, self.attitude_good_sell_factor)
        if cheapest_buy < dearest_sell * self.min_margin:
            raise ValueError(
                f"арбитраж: покупка со скидкой {cheapest_buy:.3f} ниже продажи "
                f"{dearest_sell:.3f} * min_margin {self.min_margin}"
            )
        return self


class ServiceRisks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # СЛ спасброска от болезни и от кражи; 0 -- последствия нет
    disease_dc: int = Field(default=0, ge=0)
    theft_dc: int = Field(default=0, ge=0)


class ServiceKind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    # цена за единицу в меди (до отношения и торга)
    price_cp: int = Field(ge=0)
    unit: Literal["night", "meal", "hour", "once"]
    effect: Literal["lodging", "meal", "heal", "rest_short", "cure", "plain", "passage"]
    # род транспорта (ключ [time.transports]); обязателен при effect = passage
    transport: str = ""
    # кубики лечения; обязательны при effect = heal
    heal: str = ""
    # id состояний, которые снимает услуга; обязательны при effect = cure
    cures: list[str] = []
    # текст вида для мастера (класс комнаты и т.п.)
    description: str = ""
    # id бонуса герою после оплаты (rules/boons.py: BOONS); пусто -- без бонуса
    boon: str = ""
    # платная близость: память NPC и последствия (У1 П2, П3)
    intimate: bool = False
    risks: ServiceRisks = ServiceRisks()

    @model_validator(mode="after")
    def check_heal(self):
        if self.effect == "heal" and not self.heal:
            raise ValueError("услуга heal требует кубики в поле heal")
        if self.effect == "cure" and not self.cures:
            raise ValueError("услуга cure требует id состояний в поле cures")
        if self.effect == "passage" and not self.transport:
            raise ValueError("услуга passage требует род транспорта в поле transport")
        if self.heal:
            parse_dice(self.heal)
        if self.boon and self.boon not in BOON_IDS:
            raise ValueError(f"неизвестный boon {self.boon!r}: {list(BOON_IDS)}")
        return self


class ServicesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # долгий отдых там, где есть ночлег у NPC, только после оплаты (У0 П2)
    paid_rest: bool = True
    # ступень отношения NPC (id из attitude.tiers), с которой платная близость -- роман (У1 П2)
    romance_tier: str = "close"
    # ступень отношения NPC (id из attitude.tiers), с которой услуги даром раз в день на вид
    free_tier: str = "friend"
    # дней без мытья до состояния «вонь» (У1 П3); 0 -- гигиена выключена
    hygiene_days: int = Field(default=7, ge=0)
    kinds: dict[str, ServiceKind] = {}


class AgingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_percent: int = 10


class WorldConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mortality_presets: dict[str, int]
    max_tick_days: int = 400
    # как часто (в игровых днях) проверяются триггеры целей NPC (Ж2)
    goals_check_every_days: int = Field(default=1, ge=1)
    aging: AgingConfig = AgingConfig()
    # множитель смертности событий от модели по event_type; прочие типы -- 1
    event_multipliers: dict[str, int] = {"plague": 20, "war": 5, "famine": 5}


class RulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: TimeConfig
    combat: CombatConfig
    defeat: DefeatConfig
    xp: XpConfig
    saves: SavesConfig
    scene: SceneConfig
    season: SeasonConfig
    attitude: AttitudeConfig
    locations: LocationsConfig = LocationsConfig()
    npc_memory: NpcMemoryConfig = NpcMemoryConfig()
    knowledge: KnowledgeConfig = KnowledgeConfig()
    favor: FavorConfig = FavorConfig()
    parley: ParleyConfig = ParleyConfig()
    survivors: SurvivorsConfig = SurvivorsConfig()
    disarm: DisarmConfig = DisarmConfig()
    traps: TrapsConfig = TrapsConfig()
    tension: TensionConfig = TensionConfig()
    reprisal: ReprisalConfig = ReprisalConfig()
    limits: LimitsConfig
    custom_items: CustomItemsConfig = CustomItemsConfig()
    encounter: EncounterConfig = EncounterConfig()
    loot: LootConfig = LootConfig()
    trade: TradeConfig = TradeConfig()
    services: ServicesConfig = ServicesConfig()
    world: WorldConfig

    @model_validator(mode="after")
    def check_tier_keys(self):
        order = [t.id for t in self.attitude.tiers]
        keys = {
            "parley.friendly_tier": self.parley.friendly_tier,
            "parley.hostile_tier": self.parley.hostile_tier,
            "trade.good_tier": self.trade.good_tier,
            "trade.refuse_tier": self.trade.refuse_tier,
            "services.romance_tier": self.services.romance_tier,
            "services.free_tier": self.services.free_tier,
            "survivors.revenge_tier": self.survivors.revenge_tier,
        }
        for key, tier_id in keys.items():
            if tier_id not in order:
                raise ValueError(f"{key}: нет ступени {tier_id!r} в attitude.tiers: {order}")
        if order.index(self.trade.refuse_tier) >= order.index(self.trade.good_tier):
            raise ValueError("trade.refuse_tier должна быть ниже trade.good_tier")
        return self

    @model_validator(mode="after")
    def check_passage_transports(self):
        for kind_id, kind in self.services.kinds.items():
            if kind.effect == "passage" and kind.transport not in self.time.transports:
                raise ValueError(
                    f"services.kinds.{kind_id}: неизвестный транспорт {kind.transport!r}"
                )
        return self


def deep_merge(base: dict, override: dict) -> dict:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


# внутренний загрузчик для devtools; игра использует load_settings
def load_rules_config(toml_text: str | None = None, path: Path | None = None) -> RulesConfig:
    data = tomllib.loads(DEFAULTS_PATH.read_text(encoding="utf-8"))
    if toml_text is not None:
        data = deep_merge(data, tomllib.loads(toml_text))
    if path is not None:
        data = deep_merge(data, tomllib.loads(path.read_text(encoding="utf-8")))
    return RulesConfig.model_validate(data)
