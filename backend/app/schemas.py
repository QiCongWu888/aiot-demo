"""Pydantic request/response models."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from .config import get_settings


class TelemetryIn(BaseModel):
    ts: int | None = None
    seq: int | None = None
    temp: float = Field(..., ge=-40, le=125)
    hum: float = Field(..., ge=0, le=100)
    rssi: int | None = Field(default=None, ge=-120, le=0)
    fw: str | None = Field(default=None, max_length=32)


class ChatIn(BaseModel):
    device_id: str = Field(default="dev-001", max_length=64)
    message: str

    @field_validator("message")
    @classmethod
    def _check_length(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message 不能为空")
        if len(value) > get_settings().max_input_chars:
            raise ValueError("message 过长")
        return value


class AgentIn(BaseModel):
    device_id: str = Field(default="dev-001", max_length=64)
    question: str = Field(default="最近设备怎么样？", max_length=500)


class ChatOut(BaseModel):
    answer: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_cny: float = 0.0


class TelemetryOut(BaseModel):
    accepted: bool
    alert: bool
    command_id: int | None = None
    summary: str | None = None
    action: dict[str, str] | None = None


class CommandOut(BaseModel):
    id: int
    action: str
    value: str
    reason: str | None = None
    status: str
    created_at: str
