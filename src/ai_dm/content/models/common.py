from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

Ability = Literal["str", "dex", "con", "int", "wis", "cha"]

# типы урона -> слово для лога
DAMAGE_TYPE_WORDS = {
    "bludgeoning": "дробящий", "piercing": "колющий", "slashing": "рубящий",
    "fire": "огненный", "cold": "холодный", "lightning": "электрический",
    "thunder": "звуковой", "acid": "кислотный", "poison": "ядовитый",
    "necrotic": "некротический", "radiant": "излучением", "psychic": "психический",
    "force": "силовой", "falling": "падение",
}

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")

DcCategory = Literal["very_easy", "easy", "medium", "hard", "very_hard", "nearly_impossible"]

# навык -> характеристика
SKILLS = {
    "acrobatics": "dex",
    "animal_handling": "wis",
    "arcana": "int",
    "athletics": "str",
    "deception": "cha",
    "history": "int",
    "insight": "wis",
    "intimidation": "cha",
    "investigation": "int",
    "medicine": "wis",
    "nature": "int",
    "perception": "wis",
    "performance": "cha",
    "persuasion": "cha",
    "religion": "int",
    "sleight_of_hand": "dex",
    "stealth": "dex",
    "survival": "wis",
}

Skill = Literal[
    "acrobatics",
    "animal_handling",
    "arcana",
    "athletics",
    "deception",
    "history",
    "insight",
    "intimidation",
    "investigation",
    "medicine",
    "nature",
    "perception",
    "performance",
    "persuasion",
    "religion",
    "sleight_of_hand",
    "stealth",
    "survival",
]

EffectType = Literal[
    "modifier",
    "resource",
    "action",
    "damage",
    "heal",
    "save_effect",
    "apply_condition",
    "area",
    "crit_range",
    "extra_damage",
    "proficiency",
    "spell_access",
    "reroll",
    "feat_choice",
    # особые стрелы, клинок, эликсир (пак Дракона)
    "burn",
    "slow",
    "sleep",
    "pierce_armor",
    "silvered",
    "ignore_magic_ac",
    "ac_bonus",
    "resist",
    # заряд на следующее попадание оружием (Опутывающий удар)
    "rider",
    # заклинания жреца и волшебника (К3)
    "remove_condition",
    "temp_hp",
    "max_hp",
    "push",
    "invisible",
    "blur",
    "summon",
    "aura",
    "hazard",
    "create_item",
    "heal_half",
    "guided",
    "utility",
    "ward",
    "heal_max",
    "languages",
    "teleport",
    "stabilize",
    "fog",
    # зоны и защита (К3б): mode зоны -- EffectMode, conditions -- теги Магического круга
    "zone",
    "sanctuary",
    "bond",
    "see_invisible",
    # темп, образы, движение (К3б П2): mode темпа и полёта -- EffectMode, variants у size
    "tempo",
    "mirror_image",
    "blink",
    "feather_fall",
    "flight",
    "size",
    # состояния, дыхание, развеивание (К3б П3): variants у breath
    "breath",
    "true_strike",
    "dispel",
    "calm",
    # существа и воскрешение (К3б П4): resource у conjure -- id монстра, variants -- на выбор
    "conjure",
    "revive",
    # кара после попадания (vs -- доп. кости по тегам) и скакун-спутник паладина (К6, бой -- П3)
    "smite",
    "steed",
    # заклинания 4-5 круга (К9.4а): ответный урон (Огненный щит), свобода от состояний и
    # труднопроходимой местности, аура жизни, изгнание и снятие чар (Развеивание добра и зла)
    "retaliate",
    "free_movement",
    "life_aura",
    "dismiss",
    # К9.4б: отложенный урон (Едкая сфера), доп. урон по эманации (Малые элементали), страж в зоне
    # (Верный пёс, Страж веры, Призыв элементаля, Чёрные щупальца), Заражение
    "delayed",
    "elemental_strike",
    "sentry",
    "contagion",
    # К9.5: изгнание на время концентрации, облик зверя, метка «1 HP вместо 0»
    "banish",
    "polymorph",
    "death_ward",
    # К9.6а: контроль (Принуждение, Смятение, Подчинение, Телекинез) и преграды (Упругая сфера,
    # стены и Отталкивающая жизнь оболочка -- barrier с mode)
    "compel",
    "confuse",
    "dominate",
    "telekinesis",
    "sphere",
    "barrier",
]

# Закрытые значения полей эффектов: то, что читает движок. Новое значение = правка Literal.
EffectAdd = Literal[
    "proficiency_bonus", "spellcasting_modifier", "class_level", "weapon_ability", "wisdom_modifier"
]
EffectTarget = Literal[
    "saving_throw",
    "damage",
    "d20_test",
    "bonus_action",
    "weapon_damage",
    "skill",
    "skill_or_tool",
    "initiative",
    "ac",
    "attack_roll",
    "origin_feat",
    "martial_weapons",
    "heavy_armor",
    "cantrips",
    "ability_check",
    "speed",
    # максимум хитов за уровень героя (Драконья устойчивость), владение средними доспехами (Страж)
    "hit_points",
    "medium_armor",
]
EffectWhen = Literal[
    "natural_1", "once_per_turn", "wearing_armor", "long_rest", "ranged_weapon", "target_wounded",
    "on_weapon_hit", "two_handed", "off_hand",
    # без доспеха (щит можно) и без доспеха и щита (Защита без доспехов варвара и монаха)
    "no_armor", "unarmored",
    # страж в зоне (sentry, К9.4б): начало хода заклинателя, начало и конец хода существа в зоне
    "caster_turn", "start_of_turn", "end_of_turn",
    # стена (Стена огня, К9.5): как end_of_turn, но спасбросок только при появлении
    "wall",
]
EffectMode = Literal[
    "advantage", "resistance", "half", "floor", "expertise", "attack_roll", "penalty",
    "disadvantage", "none",
    # вид зоны (type zone)
    "darkness", "light", "silence", "sleet", "circle",
    # вид темпа (tempo), полёта (flight) и размера (size)
    "haste", "slow", "fly", "levitate", "gaseous", "enlarge", "reduce",
    # преграда (barrier, К9.6а): оболочка вокруг заклинателя, стена-зона
    "shell", "wall",
]
EffectShape = Literal["cone", "sphere", "cube", "line", "emanation"]


class ContentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContentObject(ContentModel):
    id: str
    name: str
    description: str = ""
    source: str = "custom"
    license: str = ""

    @field_validator("id")
    @classmethod
    def check_id(cls, value):
        if not value.isidentifier() or value != value.lower():
            raise ValueError("id: только строчные буквы, цифры и _, без пробелов")
        return value


class Recover(ContentModel):
    on: Literal["short_rest", "long_rest"]
    amount: int | Literal["all"]

    @model_validator(mode="before")
    @classmethod
    def yaml_on_key(cls, data):
        # в YAML 1.1 неквотированный ключ on читается как True
        if isinstance(data, dict) and True in data and "on" not in data:
            data = {("on" if k is True else k): v for k, v in data.items()}
        return data


class EffectSpec(ContentModel):
    type: EffectType
    dice: str | None = None
    value: int | None = None
    # количество (дротики, выборы)
    count: int | None = None
    # число целей (Благословение)
    targets: int | None = None
    add: EffectAdd | None = None
    # для add / max_add == "class_level"
    class_id: str | None = None
    target: EffectTarget | None = None
    mode: EffectMode | None = None
    ability: Ability | None = None
    skill: Skill | None = None
    damage_type: str | None = None
    condition: str | None = None
    resource: str | None = None
    amount: int | None = None
    shape: EffectShape | None = None
    size_ft: int | None = None
    when: EffectWhen | None = None
    # ресурс-пул (kind resource)
    pool: str | None = None
    max: int | None = None
    max_add: EffectAdd | None = None
    # максимум пула по уровню героя (ключ -- уровень); перекрывает max
    max_by_level: dict[int, int] | None = None
    # value по уровню источника (Движение без доспехов монаха); перекрывает value
    value_by_level: dict[int, int] | None = None
    # id заклинания (spell_access: всегда подготовлено, бесплатные касты из pool)
    spell: str | None = None
    # spell_access: на себя без ячейки сколько угодно (Доспехи теней колдуна)
    at_will: bool = False
    # spell_access: с какого уровня героя действует (заклинания Круга земли 5 уровня); None = сразу
    level: int | None = None
    recover: list[Recover] = []
    # доп. урон только по целям с одним из этих тегов (undead, mor)
    vs: list[str] = []
    # длительность эффекта в секундах мира (эликсир)
    duration_s: int | None = None
    # СЛ спасброска (sleep)
    dc: int | None = None
    # навыки на выбор (Учёный)
    skills: list[Skill] = []
    # состояния на снятие по порядку (Малое восстановление)
    conditions: list[str] = []
    # повтор спасброска в конце хода цели
    repeat: bool = False
    # значения damage_type или ability на выбор игрока (Хроматический шар)
    variants: list[str] = []
    # id предмета (create_item)
    item: str | None = None
    # revive: окно от смерти до возвращения в секундах мира (Оживление мёртвых -- 10 дней);
    # None -- минута (Оживление)
    window_s: int | None = None
    # revive: штраф к d20 вернувшегося, снижается на 1 в сутки (Оживление мёртвых)
    penalty: int | None = None
    # модификатор на цели: чей бросок (actor -- её атаки, target -- атаки по ней, Огонь фей)
    side: Literal["actor", "target"] | None = None
    # модификатор снимается после первого броска (Злая насмешка)
    consume: bool = False

    @model_validator(mode="after")
    def check_variants(self):
        kinds = ("damage", "resist", "modifier", "size", "breath", "conjure", "retaliate", "sentry")
        if self.variants and self.type not in kinds:
            raise ValueError("variants: только для " + ", ".join(kinds))
        return self

    @model_validator(mode="after")
    def check_class_id(self):
        if "class_level" in (self.add, self.max_add) and self.class_id is None:
            raise ValueError("class_id обязателен при add/max_add == class_level")
        return self

    @model_validator(mode="after")
    def check_sleep(self):
        if self.type == "sleep" and (self.dc is None or self.duration_s is None):
            raise ValueError("sleep: нужны dc и duration_s")
        return self


class HandlerSpec(ContentModel):
    name: str
    params: dict = {}


class Behavior(ContentObject):
    effects: list[EffectSpec] = []
    handler: HandlerSpec | None = None


class FeatureRef(ContentModel):
    level: int
    feature: str
