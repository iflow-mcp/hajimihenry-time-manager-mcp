from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .utils import ensure_yyyy_mm_dd


class TaskInput(BaseModel):
    task_id: str | None = None
    title: str
    category: str = Field("general", min_length=1)
    course_minutes: int = Field(..., ge=0)
    estimate_factor: float = Field(1.0)
    archived: bool = False


class TaskLogInput(BaseModel):
    ts: str | None = None
    task_id: str
    minutes_done: int = Field(..., ge=0)
    note: str | None = None
    raw_input: str | None = None


class DebtLogInput(BaseModel):
    ts: str | None = None
    delta_minutes: int
    project_tag: str | None = None
    note: str | None = None
    raw_input: str | None = None


class AvailabilitySlot(BaseModel):
    start: str
    end: str


class PlanItem(BaseModel):
    start: str
    end: str
    task_id: str
    minutes: int = Field(..., ge=0)
    note: str | None = None
    video_from: str | None = None
    video_to: str | None = None

    @model_validator(mode="after")
    def _validate_video_range(self) -> "PlanItem":
        if (self.video_from is None) != (self.video_to is None):
            raise ValueError("video_from and video_to must be provided together")
        return self


class PlanDay(BaseModel):
    date: str
    energy: Literal["low", "mid", "high"]
    availability_slots: list[AvailabilitySlot]
    items: list[PlanItem]

    @field_validator("date")
    @classmethod
    def _validate_date(cls, value: str) -> str:
        ensure_yyyy_mm_dd(value)
        return value
