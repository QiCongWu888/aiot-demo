"""Safety layer: action allow-list, input validation, rate limiting.

The LLM may *suggest* an action; only values listed here are ever sent to a
device. This is the last line of defence against prompt injection.
"""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque

ALLOWED_ACTIONS: dict[str, set[str]] = {
    "led": {"on", "off"},
    "buzzer": {"beep", "silent"},
    "fan": {"on", "off"},
}

ACTION_LABELS = {
    "led": "指示灯",
    "buzzer": "蜂鸣器",
    "fan": "风扇",
}


def validate_action(action: object) -> tuple[bool, str]:
    """Return (ok, reason). Reject anything not explicitly allowed."""
    if not isinstance(action, dict):
        return False, "动作不是对象"
    name = str(action.get("name", "")).strip().lower()
    value = str(action.get("value", "")).strip().lower()
    if name in ("", "none"):
        return False, "无动作"
    if name not in ALLOWED_ACTIONS:
        return False, f"动作 {name!r} 不在白名单"
    if value not in ALLOWED_ACTIONS[name]:
        return False, f"{name} 的值 {value!r} 不在白名单"
    return True, "ok"


def clean_action(action: object) -> dict[str, str] | None:
    ok, _ = validate_action(action)
    if not ok:
        return None
    assert isinstance(action, dict)
    return {"name": str(action["name"]).lower(), "value": str(action["value"]).lower()}


def check_device_key(device_id: str, provided: str | None, keys: dict[str, str]) -> bool:
    expected = keys.get(device_id)
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def text_within(text: str, limit: int) -> tuple[bool, str]:
    text = text.strip()
    if not text:
        return False, "内容为空"
    if len(text) > limit:
        return False, f"内容超过 {limit} 字"
    return True, "ok"


class RateLimiter:
    """Simple per-key sliding window, fine for a single-process demo."""

    def __init__(self, per_minute: int = 30) -> None:
        self.per_minute = max(1, per_minute)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window = self._hits[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.per_minute:
            return False
        window.append(now)
        return True

    def remaining(self, key: str) -> int:
        return max(0, self.per_minute - len(self._hits[key]))
