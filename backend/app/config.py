"""Application settings loaded from environment variables / .env."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "DeepSeek × ESP32 AIoT Demo"
    llm_mode: Literal["mock", "api"] = "mock"
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    llm_timeout: float = 20.0

    device_keys: str = '{"dev-001":"dev-secret-001"}'
    temp_threshold: float = 30.0
    hum_threshold: float = 80.0

    mqtt_enabled: bool = False
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_tenant: str = "demo"

    db_path: str = "app.db"
    rate_limit_per_min: int = 30
    max_input_chars: int = 2000

    @property
    def device_key_map(self) -> dict[str, str]:
        try:
            data = json.loads(self.device_keys)
        except json.JSONDecodeError:
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


@lru_cache
def get_settings() -> Settings:
    return Settings()
