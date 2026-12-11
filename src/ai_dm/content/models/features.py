from typing import Literal

from ai_dm.content.models.common import Behavior


class Feature(Behavior):
    # умение с выбором: id умений-вариантов (Добыча охотника)
    options: list[str] = []
    # когда работает умение (для /abilities)
    activation: Literal["passive", "action", "bonus_action", "reaction"] = "passive"
    # сколько вариантов выбрано всего к уровню героя (ключ -- уровень): Метамагия, формы Дикого
    # облика, навыки Коллегии знаний; выбор копится, а не заменяется
    picks_by_level: dict[int, int] | None = None
    # предусловия варианта списка (воззвания колдуна): уровень класса, другие варианты,
    # известный заговор класса с уроном
    min_level: int | None = None
    requires: list[str] = []
    requires_cantrip: bool = False
