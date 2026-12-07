from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_dm.content.models.common import Ability, DcCategory
from ai_dm.content.models.complications import Complication
from ai_dm.core.clock import GameClock
from ai_dm.core.duration import Duration
from ai_dm.core.rng import RngState
from ai_dm.state.creature import CreatureState, Equipment
from ai_dm.state.death import DeathRecord
from ai_dm.state.gender import Gender
from ai_dm.state.hero import InventoryEntry, ItemMods
from ai_dm.state.relations import FamilyLink, NpcAim, NpcGoal, NpcSceneMemory
from ai_dm.state.season import Season
from ai_dm.state.triggers import Condition, Secret, Trigger


class Tone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "" = не задано
    mood: str = ""
    violence: Literal["", "мягко", "реалистично", "жестоко"] = ""
    horror: Literal["", "нет", "умеренно", "сильно"] = ""
    romance: Literal["", "нет", "намёки", "чувственно", "откровенно"] = ""
    language: Literal["", "сдержанно", "грубо"] = ""
    hard_limits: list[str] = Field(default_factory=list)
    soft_limits: list[str] = Field(default_factory=list)
    # свободный текст стиля
    notes: str = ""


class EventHazard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    save: Ability
    dc_category: DcCategory


class GlobalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    type: str
    regions: list[str] = Field(default_factory=list)
    affects: list[str] = Field(default_factory=list)
    mortality_multiplier: int = Field(default=1, ge=0)
    hazard: EventHazard | None = None
    started_s: int | None = None
    ends_at_s: int | None = None
    ends_when: Condition | None = None
    cause: str | None = None
    kind: Literal["natural", "caused"] = "caused"


class TradeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # пресет ассортимента из конфига ([trade.presets.<kind>])
    kind: str
    # деньги торговца на скупку; пополняются при restock_at_s <= now
    purse_cp: int = Field(default=0, ge=0)
    restock_at_s: int = 0
    # купленное у героя (перепродаётся по цене экземпляра); сюжетные -- только товар прилавка
    # на лету (give_custom_item npc_id), проданные героем сюжетные уходят в holder
    stock: list[InventoryEntry] = Field(default_factory=list)
    # торг Убеждением: поправка цены в процентах до конца игрового дня haggle_day
    haggle_percent: int = 0
    # номер игрового дня последнего торга; None -- не торговались
    haggle_day: int | None = None


class WorkHours(BaseModel):
    # часы работы: [open_hour, close_hour) по часам игрового дня; close < open -- через полночь
    model_config = ConfigDict(extra="forbid")
    open_hour: int = Field(ge=0, le=23)
    close_hour: int = Field(ge=0, le=24)

    @model_validator(mode="after")
    def check_hours(self):
        if self.open_hour == self.close_hour:
            raise ValueError("open_hour == close_hour")
        if self.close_hour == 24 and self.open_hour != 0:
            raise ValueError("close_hour 24 только при open_hour 0 (круглосуточно)")
        return self


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")
    until_s: int | None = None
    pay_cp_per_day: int = Field(default=0, ge=0)
    # id NPC-плательщика; None -- платит герой
    payer: str | None = None
    paid_until_s: int | None = None
    leaves_unpaid: bool = True
    # род транспорта, если договор -- корабль с командой
    transport: str | None = None


class Partner(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = Field(default=1, ge=1)
    xp: int = Field(default=0, ge=0)
    # доля добычи в процентах
    loot_share_percent: int = Field(default=0, ge=0, le=100)
    contract: Contract | None = None


class NpcLink(BaseModel):
    # связь NPC--NPC с текстом истории (родство -- FamilyLink)
    model_config = ConfigDict(extra="forbid")
    npc_id: str
    text: str = ""


class PendingEvent(BaseModel):
    # отложенное событие мира: когда, кому, что повесить
    model_config = ConfigDict(extra="forbid")
    at_s: int
    target: str
    kind: str
    ref: str = ""
    text: str = ""


class NPC(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    named: bool = False
    key: bool = False
    status: Literal["alive", "dead", "gone", "changed"] = "alive"
    death: DeathRecord | None = None
    motive: str = ""
    means: list[str] = Field(min_length=1, max_length=3)
    opportunity: list[Trigger] = Field(default_factory=list)
    attitude: int = Field(default=0, ge=-100, le=100)
    known_to_player: list[str] = Field(default_factory=list)
    secrets: list[Secret] = Field(default_factory=list)
    combat: dict | None = None
    creature: CreatureState | None = None
    location_id: str | None = None
    # id героя, с которым NPC идёт (путь героя переносит и его); None -- сам по себе
    follows: str | None = None
    species_id: str | None = None
    # None -- пол не известен; pronouns -- местоимения/обращение, если важны ("" = нет)
    gender: Gender | None = None
    pronouns: str = ""
    birth_s: int | None = None
    # группы для affects событий; боевая группа совпадает с группой мира
    groups: list[str] = Field(default_factory=list)
    aging_steps: int = 0
    favor: dict[str, int] = Field(default_factory=dict)
    # память о герое: сцены с событиями (до лимита, у каждой вес) и долгие цели
    memory: list[NpcSceneMemory] = Field(default_factory=list)
    goals: list[NpcGoal] = Field(default_factory=list)
    # мечта -- далёкая цель жизни; aims -- ближние цели на дни, не о герое (Р3, BACKLOG 222)
    dream: str = ""
    aims: list[NpcAim] = Field(default_factory=list)
    # имя, под которым NPC известен герою; None -- не представился
    known_name: str | None = None
    family: list[FamilyLink] = Field(default_factory=list)
    # заметки о NPC для рассказчика (свободный текст; бывший relations_text)
    notes: str = ""
    # id услуг (код -- У0)
    services: list[str] = Field(default_factory=list)
    # теги существа (mor -- тварь Мора)
    tags: list[str] = Field(default_factory=list)
    origin: Literal["pack", "ai", "engine"] = "pack"
    # торговец: None -- не торгует
    trade: TradeProfile | None = None
    # None -- не задано, по статблоку
    equipment: Equipment | None = None
    # часы работы; None -- открыт всегда
    hours: WorkHours | None = None
    # напарник героя (с follows); None -- не напарник
    partner: Partner | None = None
    links: list[NpcLink] = Field(default_factory=list)

    @field_validator("favor")
    @classmethod
    def check_favor(cls, value):
        for god, number in value.items():
            if not -10 <= number <= 10:
                raise ValueError(f"благосклонность {god!r}: {number} вне -10..10")
        return value


class Faction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    motive: str = ""
    means: list[str] = Field(default_factory=list)
    opportunity: list[Trigger] = Field(default_factory=list)
    members: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)


class God(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    domains: list[str] = Field(default_factory=list)
    role: str = ""
    motive: str = ""
    pleased_by: list[str] = Field(default_factory=list)
    angered_by: list[str] = Field(default_factory=list)
    rivals: list[str] = Field(default_factory=list)
    means: list[str] = Field(default_factory=list)
    opportunity: list[Trigger] = Field(default_factory=list)
    realm: str = ""
    # id NPC-слуг
    servants: list[str] = Field(default_factory=list)
    # как часто проверяются триггеры бога (ТЗ 4.2)
    check_every_days: int = Field(default=7, ge=1)
    # имя сезона календаря -> поправка шанса вмешательства в процентных пунктах
    season_power: dict[str, int] = Field(default_factory=dict)
    status: str = "alive"
    origin: Literal["pack", "ascended"] = "pack"


class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: str
    distance_m: int = Field(ge=0)
    # род пути (ключ config time.route_kinds)
    kind: str = "road"
    needs_transport: bool = False


class PlacedTrap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "t1", "t2"... в пределах локации
    id: str
    trap_id: str
    state: Literal["hidden", "found", "disarmed", "sprung"] = "hidden"


class Ambush(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # бросок Скрытности засады (становится СЛ для пассивной Внимательности героя)
    stealth: int
    noticed: bool = False
    # засада сыграна: бой с гарнизоном был, блок рассказчику убран
    played: bool = False


class Hidden(BaseModel):
    # скрытое в локации, расставленное движком при первом входе
    model_config = ConfigDict(extra="forbid")
    # уровень героя в момент расстановки
    level: int = Field(ge=1)
    traps: list[PlacedTrap] = Field(default_factory=list)
    ambush: Ambush | None = None
    # id локации, откуда герой вошёл (для ловушек «на пути»)
    entered_from: str | None = None


class GarrisonEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monster_id: str
    count: int = Field(ge=1)


class Tension(BaseModel):
    # пул напряжения зоны (шаг 266): кубики, метка роста, осложнения зоны, «гарнизон настороже»
    model_config = ConfigDict(extra="forbid")
    dice: int = Field(default=0, ge=0)
    # до какого времени мира рост посчитан; None -- героя в зоне нет
    since_s: int | None = None
    ticks: int = Field(default=0, ge=0)
    alert: bool = False


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    parent_id: str | None = None
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)
    visited: bool = False
    origin: str = "pack"
    # временная локация (дорога): заводит и удаляет движок
    temporary: bool = False
    # враждебная локация: ловушки и засаду ставит движок при первом входе
    hostile: bool = False
    # id ловушек реестра, заданные паком или рассказчиком
    traps: list[str] = Field(default_factory=list)
    # None -- ещё не расставлено
    hidden: Hidden | None = None
    garrison: list[GarrisonEntry] = Field(default_factory=list)
    # пул напряжения у верхней враждебной локации; None -- ещё не заведён
    tension: Tension | None = None
    # таблица осложнений места (пак); пусто -- общая таблица конфига
    complications: list[Complication] = Field(default_factory=list)
    # чьё логово: id фракции или NPC; None -- ничьё (шаг 267)
    owner: str | None = None
    # когда гарнизон побит героем (время мира); None -- не побит
    beaten_s: int | None = None


class Reprisal(BaseModel):
    # ответ хозяина логова на удар героя (шаг 267): запись зреет до ripe_s
    model_config = ConfigDict(extra="forbid")
    owner: str
    cause: Literal["garrison", "chief"]
    source_id: str
    troop: list[GarrisonEntry] = Field(default_factory=list)
    ripe_s: int
    kind: Literal["reinforce", "ambush"] | None = None
    target_id: str | None = None
    hinted: bool = False
    # срок ждущей засады; None -- не ждёт
    gone_s: int | None = None


class NaturalEventKind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str
    mortality_multiplier: int = Field(default=1, ge=0)
    hazard: EventHazard | None = None
    duration: str = "30d"
    # id локаций
    regions: list[str] = Field(default_factory=list)

    @field_validator("duration")
    @classmethod
    def check_duration(cls, value):
        Duration.parse(value)
        return value


class NaturalEventsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chance_percent_per_season: int = Field(default=5, ge=0, le=100)
    kinds: list[NaturalEventKind] = Field(default_factory=list)


class Lore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    world_text: str = ""
    truths: str = ""


class NudgeState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenes_off_main: int = 0
    stage: int = Field(default=0, ge=0, le=3)
    waiting: bool = True
    # NPC, который на ступени 2 выходит на героя (сигнал нарратору); пусто -- нет
    contact_npc: str = ""
    # значения флагов условий основной линии на прошлой границе (для касания по изменению флага)
    flags_seen: dict[str, bool | int | str | None] = Field(default_factory=dict)


class WorldSim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    last_day: int = 0
    last_season: str = ""
    last_year: int = 0
    nudge: NudgeState = Field(default_factory=NudgeState)
    world_calls_today: int = 0
    # игровой день (now_s // 86400), к которому относится world_calls_today; -1 -- счёта нет
    world_calls_day: int = -1
    # god_id -> время (с) последней проверки триггеров бога (ТЗ 4.2: боги проверяются реже)
    god_checked_s: dict[str, int] = Field(default_factory=dict)
    # действия мира, отложенные до границы (46)
    pending_acts: list[str] = Field(default_factory=list)
    # время (с) последней проверки триггеров целей NPC; None -- ещё не проверялись (Ж2)
    goals_checked_s: int | None = None


class DangerMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location_id: str
    text: str
    at_s: int


class Notice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    at_s: int
    deliver_at_s: int
    visibility: Literal["visible", "rumor", "hidden"]
    text: str
    refs: list[str] = Field(default_factory=list)


class FiredTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str
    at_s: int


class ItemHolder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["npc", "band", "faction", "location"]
    # id NPC / фракции / локации; для band -- id лидера группы боя
    ref: str
    # как держателя видит мастер
    label: str = Field(max_length=80)
    # где искать: логово группы или локация боя
    location_id: str | None = None
    since_s: int
    qty: int = 1
    # цена одной вещи: вернуть с той же ценой
    cost_cp: int = 0


class CustomItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    description: str = ""
    # вес в сотых долях фунта (в сейве нет float): 0.5 фнт = 50
    weight_centilb: int | None = None
    cost_cp: int = 0
    # основа из пака и поправки поверх неё; None -- предмет сам по себе
    base_id: str | None = None
    mods: ItemMods | None = None
    quest: bool = False
    created_s: int
    # None -- предмет у героя или в обороте
    holder: ItemHolder | None = None


class WorldState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    world_id: str
    rng: RngState
    campaign_id: str | None = None
    campaign_version: str | None = None
    clock: GameClock = Field(default_factory=GameClock)
    npcs: dict[str, NPC] = Field(default_factory=dict)
    factions: dict[str, Faction] = Field(default_factory=dict)
    pantheon: dict[str, God] = Field(default_factory=dict)
    locations: dict[str, Location] = Field(default_factory=dict)
    flags: dict[str, bool | int | str] = Field(default_factory=dict)
    events: list[GlobalEvent] = Field(default_factory=list)
    tone: Tone = Field(default_factory=Tone)
    settings: dict[str, int | str | bool] = Field(default_factory=dict)
    lore: Lore = Field(default_factory=Lore)
    sim: WorldSim = Field(default_factory=WorldSim)
    mortality_per_day: int = Field(default=20000, ge=1)
    natural: NaturalEventsSpec = Field(default_factory=NaturalEventsSpec)
    nudge_scenes: int = Field(default=8, ge=1)
    dangers: list[DangerMark] = Field(default_factory=list)
    notices: list[Notice] = Field(default_factory=list)
    fired: list[FiredTrigger] = Field(default_factory=list)
    custom_items: dict[str, CustomItem] = Field(default_factory=dict)
    custom_item_seq: int = 0
    # пресет мира при создании ("" -- пак без пресета) и веса сцен рядом с tone
    preset: str = ""
    scene_weights: dict[str, int] = Field(default_factory=dict)
    # отложенные события
    pending: list[PendingEvent] = Field(default_factory=list)
    # ответы хозяев логов на удары героя (шаг 267)
    reprisals: list[Reprisal] = Field(default_factory=list)
    # сезон -- арка главного НПС (Р3); season_seq -- номер последнего открытого сезона
    season: Season | None = None
    season_seq: int = 0

    @field_validator("npcs", "factions", "pantheon", "locations", "custom_items")
    @classmethod
    def check_keys(cls, value):
        for key, obj in value.items():
            if key != obj.id:
                raise ValueError(f"ключ {key!r} не совпадает с id {obj.id!r}")
        return value
