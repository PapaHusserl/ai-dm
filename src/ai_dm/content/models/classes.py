from typing import Literal

from ai_dm.content.models.common import Ability, ContentModel, ContentObject, FeatureRef, Skill


class SkillChoices(ContentModel):
    count: int
    options: list[Skill]


class MulticlassTraining(ContentModel):
    # владения при входе в класс не первым (SRD 5.2, мультикласс): урезанный набор
    armor: list[Literal["light", "medium", "heavy", "shield"]] = []
    weapons: list[Literal["simple", "martial"]] = []
    tools: list[str] = []
    # навыков из списка класса (skill_choices.options) и музыкальных инструментов на выбор
    skills: int = 0
    instruments: int = 0


class Spellcasting(ContentModel):
    ability: Ability
    # pact -- магия договора колдуна: ячейки одного круга по таблице pact_slots
    progression: Literal["full", "half", "pact"]
    # при создании героя; None = без ограничения
    cantrips: int | None = None
    spells: int | None = None
    prepared: int | None = None
    # сколько заклинаний подготовлено на уровне героя (ключ -- уровень); None = только prepared
    prepared_by_level: dict[int, int] | None = None
    # сколько подготовленных можно заменить после длинного отдыха; None = нельзя
    prepared_swap: int | Literal["all"] | None = None
    # сколько заговоров знает герой на уровне (ключ -- уровень); None = только cantrips
    cantrips_by_level: dict[int, int] | None = None
    # книга волшебника: подготовка и смена только из книги, +spellbook_per_level за уровень
    spellbook: bool = False
    spellbook_per_level: int = 0


class StartingKit(ContentModel):
    id: str
    # повтор id = количество
    items: list[str]
    equip: list[str] = []
    gold_cp: int = 0


class CharacterClass(ContentObject):
    hit_die: int
    saving_throws: list[Ability]
    # мультикласс (SRD 5.2): 13+ в каждой группе, в группе -- любая из; пусто = без требований
    multiclass_requires: list[list[Ability]] = []
    multiclass_training: MulticlassTraining = MulticlassTraining()
    skill_choices: SkillChoices = SkillChoices(count=0, options=[])
    armor_training: list[Literal["light", "medium", "heavy", "shield"]] = []
    weapon_training: list[Literal["simple", "martial"]] = []
    # воинское оружие с любым из этих свойств (плут)
    weapon_training_properties: list[Literal["finesse", "light"]] = []
    # владение инструментами класса (id предметов-инструментов): набор травника друида
    tool_training: list[str] = []
    weapon_mastery_count: int = 0
    # видов оружия с мастерством на уровне героя (ключ -- уровень); None = weapon_mastery_count
    weapon_mastery_by_level: dict[int, int] | None = None
    spellcasting: Spellcasting | None = None
    features: list[FeatureRef] = []
    # стартовые наборы класса (SRD 5.2: варианты A/B/C); пусто = нет
    starting_kits: list[StartingKit] = []


class Subclass(ContentObject):
    class_id: str
    features: list[FeatureRef] = []
