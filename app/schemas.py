from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.probe import validate_target

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class ServiceCreate(Strict):
    name: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=8, max_length=1000)
    interval_seconds: int = Field(default=15, ge=5, le=3600)
    timeout_seconds: int = Field(default=3, ge=1, le=10)
    latency_threshold_ms: int = Field(default=1000, ge=50, le=10000)
    failure_threshold: int = Field(default=2, ge=1, le=10)

    @field_validator("url")
    @classmethod
    def validate_url(cls, url):
        validate_target(url)
        return url

    @model_validator(mode="after")
    def sensible_threshold(self):
        if self.latency_threshold_ms > self.timeout_seconds * 1000:
            raise ValueError("Latency threshold must not exceed timeout")
        return self

class ServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    interval_seconds: int
    timeout_seconds: int
    latency_threshold_ms: int
    failure_threshold: int
    enabled: bool
    status: str
    consecutive_failures: int
    last_checked_at: datetime | None
    last_latency_ms: int | None
    last_http_status: int | None
    next_check_at: datetime

class CheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    service_id: int
    checked_at: datetime
    status: str
    latency_ms: int
    http_status: int | None
    error: str | None

class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    service_id: int
    status: str
    title: str
    opened_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: int | None
    note: str | None
    resolved_at: datetime | None

class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    kind: str
    message: str
    created_at: datetime

class EnabledInput(Strict):
    enabled: bool

class AckInput(Strict):
    note: str = Field(default="", max_length=1000)

class DemoInput(Strict):
    mode: Literal["healthy", "slow", "down"]
