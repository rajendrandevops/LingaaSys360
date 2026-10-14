"""Read-only employee activity contract; ingestion is not active yet."""

import uuid
from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator


class ActivityIntervalRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    state: Literal["ACTIVE", "IDLE", "BREAK", "OFFLINE", "UNKNOWN"]
    started_at: AwareDatetime
    ended_at: AwareDatetime
    detail: str | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.ended_at <= self.started_at:
            raise ValueError("Interval end must follow start")
        return self


class EmployeeActivityRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    date: date
    time_zone: Literal["UTC"] = "UTC"
    collection_status: Literal["not_implemented", "available"] = "not_implemented"
    system_boot_at: AwareDatetime | None = None
    session_login_at: AwareDatetime | None = None
    first_activity_at: AwareDatetime | None = None
    last_activity_at: AwareDatetime | None = None
    intervals: list[ActivityIntervalRead]


class EmployeeActivityEnvelope(BaseModel):
    data: EmployeeActivityRead
