from typing import Literal

from pydantic import Field, model_validator

from ai_dm.content.models.common import ContentModel


class Complication(ContentModel):
    # запись таблицы осложнений пула напряжения (шаг 266): текст и необязательный эффект движка
    text: str = Field(max_length=160)
    # time -- потерянное время, damage -- урон «досада» не ниже 1 хита, alert -- гарнизон настороже
    effect: Literal["time", "damage", "alert"] | None = None
    # тип урона: обязателен при effect damage, без него запрещён
    damage_type: str | None = None

    @model_validator(mode="after")
    def check_effect(self):
        if (self.effect == "damage") != (self.damage_type is not None):
            raise ValueError("complication: damage_type задаётся только с effect damage")
        return self
