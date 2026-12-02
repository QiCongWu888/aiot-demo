"""A deliberately small tool-calling agent (the chapter 7 example).

The loop is: model -> tool calls -> tool results -> model ... with a hard step
limit, a tool allow-list and truncated tool output. Mock mode runs a
deterministic single-tool path so the demo works without an API key.
"""

from __future__ import annotations

import json
from typing import Any

from . import db
from .llm import estimate_cost, get_llm

MAX_STEPS = 5
MAX_TOOL_CHARS = 4000

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "query_telemetry",
            "description": "查询某台设备最近的遥测记录（温度、湿度、告警标记）",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_id": {"type": "string", "description": "设备 ID，例如 dev-001"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["device_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_device_profile",
            "description": "查询设备档案（位置、型号、负责人）",
            "parameters": {
                "type": "object",
                "properties": {"device_id": {"type": "string"}},
                "required": ["device_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": "创建一条运维工单，返回工单号",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "level": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": ["title", "level"],
            },
        },
    },
]

DEVICE_PROFILES: dict[str, dict[str, str]] = {
    "dev-001": {"location": "佛山展厅", "model": "ESP32-S3 N16R8", "owner": "演示账号"},
}


def _dispatch(name: str, args: dict[str, Any], default_device: str) -> dict[str, Any]:
    """Execute exactly one of the three allowed tools."""
    if name == "query_telemetry":
        device_id = str(args.get("device_id") or default_device)
        limit = int(args.get("limit") or 5)
        limit = max(1, min(limit, 20))
        rows = db.recent_telemetry(device_id, limit)
        return {"device_id": device_id, "count": len(rows), "rows": rows[:5]}
    if name == "get_device_profile":
        device_id = str(args.get("device_id") or default_device)
        return DEVICE_PROFILES.get(device_id, {"device_id": device_id, "note": "未登记"})
    if name == "create_ticket":
        title = str(args.get("title") or "设备告警")[:80]
        level = str(args.get("level") or "medium")
        db.audit("ticket_created", json.dumps({"title": title, "level": level}, ensure_ascii=False))
        return {"ticket_id": 1, "title": title, "level": level, "status": "open"}
    raise ValueError(f"tool {name!r} is not allowed")


def run_agent(question: str, device_id: str) -> dict[str, Any]:
    llm = get_llm()
    if llm.is_mock:
        rows = db.recent_telemetry(device_id, 5)
        latest = rows[0] if rows else None
        steps: list[dict[str, Any]] = [
            {"tool": "query_telemetry", "args": {"device_id": device_id, "limit": 5}, "count": len(rows)}
        ]
        if latest and latest.get("alert"):
            steps.append(
                {
                    "tool": "create_ticket",
                    "args": {"title": f"{device_id} 高温告警", "level": "high"},
                    "result": "ticket_id=1",
                }
            )
            answer = (
                f"{device_id} 最近 5 条记录里有告警，最新温度 {latest.get('temp')}℃。"
                "已建一条高优先级工单，建议先检查散热和风扇供电。"
            )
        else:
            answer = (
                f"{device_id} 最近 5 条记录未见告警。"
                "如果现场温度仍在上升，可以让我再查一次或创建工单。"
            )
        return {"answer": answer, "steps": steps, "cost_cny": 0.0, "mock": True}

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "你是设备运维助手。先查数据再下结论；需要建工单时调用工具。"
                "不要编造不存在的设备或数据，回答控制在 120 字以内。"
            ),
        },
        {"role": "user", "content": f"设备 {device_id}：{question}"},
    ]
    cost = 0.0
    steps = []
    for _ in range(MAX_STEPS):
        response = llm._openai().chat.completions.create(  # noqa: SLF001 - demo simplicity
            model=llm.settings.deepseek_model,
            messages=messages,
            tools=TOOLS,
            temperature=0.2,
            max_tokens=500,
        )
        usage = response.usage
        cost += estimate_cost(
            getattr(usage, "prompt_tokens", 0) or 0,
            getattr(usage, "completion_tokens", 0) or 0,
        )
        message = response.choices[0].message
        if not message.tool_calls:
            return {
                "answer": message.content or "",
                "steps": steps,
                "cost_cny": round(cost, 6),
                "mock": False,
            }
        messages.append(message.model_dump(exclude_none=True))
        for call in message.tool_calls:
            try:
                args = json.loads(call.function.arguments or "{}")
                result = _dispatch(call.function.name, args, device_id)
            except Exception as exc:  # noqa: BLE001 - surface errors to the model
                result = {"error": str(exc)}
            steps.append({"tool": call.function.name, "args": args, "result": str(result)[:200]})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False)[:MAX_TOOL_CHARS],
                }
            )
    return {"answer": "步骤过多，已停止，请人工接管。", "steps": steps, "cost_cny": round(cost, 6), "mock": False}
