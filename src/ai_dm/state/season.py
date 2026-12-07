from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Gun(BaseModel):
    # ружьё сезона: заряжено в одной серии, стреляет в другой (Р3, docs/plan-r3.md)
    model_config = ConfigDict(extra="forbid")
    id: str
    text: str
    state: Literal["loaded", "fired", "dropped"] = "loaded"


class Season(BaseModel):
    # сезон -- путь главного НПС к желанию; финал -- разрешение желания
    model_config = ConfigDict(extra="forbid")
    number: int
    lead_npc_id: str
    desire: str
    obstacles: list[str] = Field(default_factory=list)
    endings: list[str] = Field(default_factory=list)
    guns: list[Gun] = Field(default_factory=list)
    progress: int = 0
    episodes: int = 0
    started_at_s: int = 0
    outcome: Literal["achieved", "abandoned", "changed"] | None = None


class EpisodeBrief(BaseModel):
    # бриф серии (главы): нить A закрывается в серии, нить B двигает сезон
    model_config = ConfigDict(extra="forbid")
    kind: Literal["story", "respite"]
    hook: str = ""
    goal: str = ""
    done_when: str = ""
    tone: str = ""
    npc_ids: list[str] = Field(default_factory=list)
    a_thread: str = ""
    b_thread: str = ""
    gun_ids: list[str] = Field(default_factory=list)
