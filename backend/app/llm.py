"""DeepSeek client with a deterministic mock mode.

Mock mode makes the whole demo runnable without an API key or network. API mode
uses the OpenAI-compatible endpoint (base_url = https://api.deepseek.com).
"""

from __future__ import annotations

import json
import re
from typing import Any

from .config import get_settings

# deepseek-flash, CNY per 1M tokens (peak hours, official docs 2026-11-06).
PRICE_IN_PER_M = 2.0
PRICE_OUT_PER_M = 8.0

ALERT_SYSTEM_PROMPT = """你是工业设备运维助手。根据设备遥测和历史数据，输出严格 JSON：
{"level":"normal|low|medium|high","summary":"不超过60字的中文结论","action":{"name":"led|buzzer|fan|none","value":"on|off|beep|silent|none"}}
规则：
1. 温度 > 阈值或湿度 > 阈值时 level 为 high，否则 normal。
2. 只能从给定动作中选择；不确定时用 {"name":"none","value":"none"}。
3. 不要输出 JSON 以外的任何文字。"""

CHAT_SYSTEM_PROMPT = """你是部署在设备侧的 AI 助手，回答要短、具体、可执行。
你不知道的事情要明说，不要编造设备状态。涉及控制硬件时，提醒用户指令需要经过策略层校验。"""


def estimate_cost(prompt_tokens: int, completion_tokens: int) -> float:
    return round(
        prompt_tokens / 1_000_000 * PRICE_IN_PER_M
        + completion_tokens / 1_000_000 * PRICE_OUT_PER_M,
        6,
    )


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object in response")
    return json.loads(text[start : end + 1])


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None

    @property
    def is_mock(self) -> bool:
        return self.settings.llm_mode == "mock" or not self.settings.deepseek_api_key

    def _openai(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self.settings.deepseek_api_key,
                base_url=self.settings.deepseek_base_url,
                timeout=self.settings.llm_timeout,
            )
        return self._client

    # ------------------------------------------------------------- alerts
    def analyze_alert(self, device_id: str, telemetry: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
        threshold_t = self.settings.temp_threshold
        threshold_h = self.settings.hum_threshold
        alert = telemetry.get("temp", 0) > threshold_t or telemetry.get("hum", 0) > threshold_h

        if self.is_mock:
            if alert:
                summary = (
                    f"{device_id} 温度 {telemetry.get('temp')}℃、湿度 {telemetry.get('hum')}%，"
                    f"超过阈值（{threshold_t}℃/{threshold_h}%），建议现场检查散热。"
                )
                action = {"name": "led", "value": "on"}
                level = "high"
            else:
                summary = f"{device_id} 运行正常，温度 {telemetry.get('temp')}℃、湿度 {telemetry.get('hum')}%。"
                action = {"name": "none", "value": "none"}
                level = "normal"
            return {
                "level": level,
                "summary": summary,
                "action": action,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cost_cny": 0.0,
                "mock": True,
            }

        context = {
            "device_id": device_id,
            "thresholds": {"temp": threshold_t, "hum": threshold_h},
            "latest": telemetry,
            "history": history[:5],
        }
        response = self._openai().chat.completions.create(
            model=self.settings.deepseek_model,
            messages=[
                {"role": "system", "content": ALERT_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=300,
        )
        raw = response.choices[0].message.content or "{}"
        data = _extract_json(raw)
        usage = response.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        return {
            "level": str(data.get("level", "normal")),
            "summary": str(data.get("summary", ""))[:200],
            "action": data.get("action", {"name": "none", "value": "none"}),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_cny": estimate_cost(prompt_tokens, completion_tokens),
            "mock": False,
        }

    # --------------------------------------------------------------- chat
    def chat(self, question: str, device_id: str, history: list[dict[str, Any]]) -> dict[str, Any]:
        if self.is_mock:
            latest = history[0] if history else None
            if latest:
                answer = (
                    f"设备 {device_id} 最近一次上报：温度 {latest.get('temp')}℃、"
                    f"湿度 {latest.get('hum')}%。如果温度持续超过 "
                    f"{self.settings.temp_threshold}℃，建议检查通风和负载。"
                )
            else:
                answer = f"暂时没有设备 {device_id} 的遥测数据，请先让设备上报。"
            return {"answer": answer, "prompt_tokens": 0, "completion_tokens": 0, "cost_cny": 0.0, "mock": True}

        context = {"device_id": device_id, "recent": history[:5]}
        response = self._openai().chat.completions.create(
            model=self.settings.deepseek_model,
            messages=[
                {"role": "system", "content": CHAT_SYSTEM_PROMPT},
                {"role": "system", "content": json.dumps(context, ensure_ascii=False)},
                {"role": "user", "content": question},
            ],
            temperature=0.3,
            max_tokens=500,
        )
        usage = response.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        return {
            "answer": response.choices[0].message.content or "",
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_cny": estimate_cost(prompt_tokens, completion_tokens),
            "mock": False,
        }


_llm: LLMClient | None = None


def get_llm() -> LLMClient:
    global _llm
    if _llm is None:
        _llm = LLMClient()
    return _llm
