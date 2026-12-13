from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_dm.state.creature import CreatureState
from ai_dm.state.death import DeathRecord
from ai_dm.state.gender import Gender
from ai_dm.state.knowledge import KnowledgeEntry
from ai_dm.state.relations import FamilyLink
from ai_dm.state.triggers import Trigger


class BackgroundSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    abilities: list[str]
    skills: list[str]
    tool: str
    feat: str
    equipment: list[str] = Field(default_factory=list)
    gold_cp: int = 0
    gold_option_cp: int = 5000
    description: str = ""


class ClassLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_id: str
    level: int = Field(default=1, ge=1)
    subclass_id: str | None = None


class GrantedSpell(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spell_id: str
    source: str
    class_id: str | None = None
    ability: str | None = None
    pool: str | None = None


class CharacterSheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    species_id: str
    # первый класс -- стартовый
    classes: list[ClassLevel] = Field(min_length=1)
    # class_id на каждом уровне персонажа
    level_history: list[str]
    background: BackgroundSpec
    abilities: dict[str, int]
    skill_proficiencies: list[str] = Field(default_factory=list)
    tool_proficiencies: list[str] = Field(default_factory=list)
    feats: list[str] = Field(default_factory=list)
    weapon_masteries: list[str] = Field(default_factory=list)
    # class_id -> заклинания
    spells_known: dict[str, list[str]] = Field(default_factory=dict)
    spells_prepared: dict[str, list[str]] = Field(default_factory=dict)
    spells_always_prepared: list[GrantedSpell] = Field(default_factory=list)
    xp: int = 0
    # навыки с экспертизой (бонус мастерства удваивается)
    skill_expertise: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    # выбор умения с вариантами: id умения -> id вариантов (hunters_prey -> [colossus_slayer])
    feature_choices: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_classes(self):
        # проверка только при создании и загрузке: validate_assignment не включать --
        # apply_level меняет level и level_history по очереди
        ids = [c.class_id for c in self.classes]
        if len(set(ids)) != len(ids):
            raise ValueError("классы героя повторяются")
        if len(self.level_history) != self.level:
            raise ValueError("level_history не равна уровню")
        return self

    @property
    def primary(self) -> ClassLevel:
        # стартовый класс -- первая запись classes
        return self.classes[0]

    @property
    def class_id(self) -> str:
        return self.primary.class_id

    @property
    def subclass_id(self) -> str | None:
        return self.primary.subclass_id

    @property
    def level(self) -> int:
        return sum(c.level for c in self.classes)

    @property
    def leveled(self) -> ClassLevel:
        # запись класса последнего уровня -- поднимаемого (К-мульти, КМ4)
        class_id = self.level_history[-1] if self.level_history else self.class_id
        return next((c for c in self.classes if c.class_id == class_id), self.primary)

    def class_level(self, class_id: str) -> int:
        for entry in self.classes:
            if entry.class_id == class_id:
                return entry.level
        return 0

    def has_class(self, class_id: str) -> bool:
        return self.class_level(class_id) > 0

    def subclass_of(self, class_id: str) -> str | None:
        # подкласс записи класса (К-мульти, КМ7); класса нет -- None
        for entry in self.classes:
            if entry.class_id == class_id:
                return entry.subclass_id
        return None

    def prepared_of(self, class_id: str | None = None) -> list[str]:
        return self.spells_prepared.setdefault(class_id or self.class_id, [])

    def known_of(self, class_id: str | None = None) -> list[str]:
        return self.spells_known.setdefault(class_id or self.class_id, [])

    def all_prepared(self) -> list[str]:
        # подготовленные всех классов героя, без повторов (К-мульти, КМ12)
        return merged(self.spells_prepared, self.classes)

    def all_known(self) -> list[str]:
        # известные всех классов героя, без повторов (К-мульти, КМ12)
        return merged(self.spells_known, self.classes)


def merged(table: dict[str, list[str]], classes) -> list[str]:
    # списки заклинаний классов героя по порядку классов, без повторов
    result: list[str] = []
    for entry in classes:
        result += [s for s in table.get(entry.class_id, []) if s not in result]
    return result


class LevelChoices(BaseModel):
    # выборы героя на одном уровне; пустые поля -- «не выбирается»
    model_config = ConfigDict(extra="forbid")
    level: int
    # класс, в который берётся уровень (К-мульти); None -- стартовый
    class_id: str | None = None
    fighting_style: str | None = None
    expertise: list[str] = Field(default_factory=list)
    subclass_id: str | None = None
    # id умения с вариантами -> id вариантов (hunters_prey -> [colossus_slayer])
    feature_choices: dict[str, list[str]] = Field(default_factory=dict)
    # повышение характеристик: {"dex": 2} или {"dex": 1, "wis": 1}
    asi: dict[str, int] | None = None
    feat: str | None = None
    spells_add: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)

    @field_validator("expertise", "languages", mode="before")
    @classmethod
    def one_to_list(cls, value):
        if isinstance(value, str):
            return [value]
        return value


class PendingLevel(BaseModel):
    # уровень, начатый в меню, но ещё не применённый (уровень и HP меняются при commit)
    model_config = ConfigDict(extra="forbid")
    class_id: str
    hp_gain: int = Field(ge=1)
    draft: LevelChoices


class Companion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    kind: str
    notes: str = ""


class ItemMods(BaseModel):
    # закрытый набор поправок экземпляра предмета; None -- поправки нет (в сейве нет float)
    model_config = ConfigDict(extra="forbid")
    damage_bonus: int | None = None
    range_normal_ft: int | None = None
    range_long_ft: int | None = None
    ac_bonus: int | None = None
    weight_centilb: int | None = None
    cost_cp: int | None = None
    label: str = ""


class InventoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str
    qty: int = 1
    # цена одной вещи этого стека; стек = одинаковые (item_id, cost_cp, quality)
    cost_cp: int
    quality: Literal["junk", "worn", "used"] | None = None
    # поправки экземпляра; в ключ стека войдут в шаге, который их создаёт (М0п/М3)
    mods: ItemMods | None = None


class Equipped(BaseModel):
    model_config = ConfigDict(extra="forbid")
    armor: str | None = None
    shield: str | None = None
    main_hand: str | None = None
    off_hand: str | None = None
    # слоты одежды и украшений (в /sheet не показываются до М0п)
    clothing: str | None = None
    neck: str | None = None
    ring_1: str | None = None
    ring_2: str | None = None
    wrists: str | None = None
    head: str | None = None


class DivineState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # боги, чья благосклонность заморожена до выплаты долга
    frozen: list[str] = Field(default_factory=list)
    debts: list[str] = Field(default_factory=list)
    # id главы, где бог уже вмешался (раз за главу), и бог, который вмешался последним
    intervention_chapter: str | None = None
    intervention_god: str | None = None
    # id долга -> id сцены вмешательства: в ней долг снять нельзя
    debt_scene: dict[str, str] = Field(default_factory=dict)
    # бог, которому герой молился (преимущество только от него)
    prayer_god: str | None = None
    prayer_day: int | None = None
    prayer_used_day: int | None = None
    curse_day_used: int | None = None


class Minion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monster_id: str
    spell_id: str
    hp_current: int
    # игровое время (с) конца службы; None -- бессрочно (фамильяр)
    until_s: int | None = None


class Transport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # род транспорта (water, ...) и название ("ялик")
    kind: str
    name: str = ""
    # NPC-владелец (перевозчик); None -- свой
    owner_npc: str | None = None
    # игровое время (с) конца; None -- бессрочно
    until_s: int | None = None


class Journey(BaseModel):
    # путь героя отрезками (М0 П3)
    model_config = ConfigDict(extra="forbid")
    # id цели
    to: str
    pace: str
    # откуда начат путь
    start_id: str
    # временная локация пути; пусто до первой остановки между узлами
    road_id: str = ""
    # узел, из которого герой вышел на ребро, и дальний конец ребра
    from_id: str = ""
    edge_to: str = ""
    # пройдено по ребру, секунд
    edge_done_s: int = 0
    # секунд пройдено с начала пути (привал и ход без travel_to не входят)
    walked_s: int = 0


class GrowthMark(BaseModel):
    # отметка мастера об отыгранном без броска (шаг 150): характеристика, навык, черта, заклинание
    model_config = ConfigDict(extra="forbid")
    kind: Literal["ability", "skill", "feat", "spell"]
    id: str
    reason: str


class LearnedSpell(BaseModel):
    # заклинание, узнанное героем в сюжете (шаг 150)
    model_config = ConfigDict(extra="forbid")
    spell_id: str
    source: str


class GrowthState(BaseModel):
    # рост по отыгранному за текущий уровень (шаг 150, docs/plan-150.md)
    model_config = ConfigDict(extra="forbid")
    # check:<хар>:<навык> / save:<хар> / attack:<хар> -> число бросков
    rolls: dict[str, int] = Field(default_factory=dict)
    marks: list[GrowthMark] = Field(default_factory=list)
    learned: list[LearnedSpell] = Field(default_factory=list)
    # неотыгранные выборы повышения, ждущие обоснования мастера
    owed: list[str] = Field(default_factory=list)
    # сводка для сцены повышения
    scene: str = ""


class HeroState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    ordinal: int
    name: str
    gender: Gender | None = None
    pronouns: str = ""
    sheet: CharacterSheet
    creature: CreatureState
    status: Literal["active", "dead", "retired", "in_afterlife", "ascended", "gone"] = "active"
    fate: str | None = None
    death: DeathRecord | None = None
    inventory: list[InventoryEntry] = Field(default_factory=list)
    equipped: Equipped = Field(default_factory=Equipped)
    money_cp: int = 0
    motive: str = ""
    means: list[str] = Field(default_factory=list)
    opportunity: list[Trigger] = Field(default_factory=list)
    favor: dict[str, int] = Field(default_factory=dict)
    deity_id: str | None = None
    divine: DivineState = Field(default_factory=DivineState)
    birth_s: int | None = None
    scars: list[str] = Field(default_factory=list)
    heroic_inspiration: bool = False
    location_id: str | None = None
    afterlife: dict | None = None
    legacy_links: list[str] = Field(default_factory=list)
    # звери-спутники (Повелитель зверей)
    companions: list[Companion] = Field(default_factory=list)
    # призванные заклинаниями существа (Оживление мертвецов, Поиск фамильяра); не combat/summons.py
    minions: list[Minion] = Field(default_factory=list)
    attuned: list[str] = Field(default_factory=list)
    pending_level: PendingLevel | None = None
    # игровое время (с) конца последнего длинного отдыха: кулдаун повторного отдыха
    long_rest_end_s: int | None = None
    family: list[FamilyLink] = Field(default_factory=list)
    # журнал знаний героя (наполнение -- Ж3)
    knowledge: list[KnowledgeEntry] = Field(default_factory=list)
    transport: Transport | None = None
    journey: Journey | None = None
    growth: GrowthState = Field(default_factory=GrowthState)
    # внешность, дописанная мастером (сцена повышения, шаг 150)
    appearance: str = ""

    @field_validator("favor")
    @classmethod
    def check_favor(cls, value):
        for god, number in value.items():
            if not -10 <= number <= 10:
                raise ValueError(f"благосклонность {god!r}: {number} вне -10..10")
        return value
