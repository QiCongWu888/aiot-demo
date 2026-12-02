"""FastAPI entrypoint: devices, chat, agent, commands and audit.

Run from the demo/ directory:
    uvicorn app.main:app --reload --app-dir backend
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse

from . import db
from .agent import run_agent
from .config import get_settings
from .llm import get_llm
from .mqtt_bridge import bridge
from .policy import RateLimiter, check_device_key, clean_action, text_within
from .schemas import AgentIn, ChatIn, ChatOut, TelemetryIn, TelemetryOut

log = logging.getLogger("api")
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
limiter = RateLimiter(get_settings().rate_limit_per_min)


def process_telemetry(
    device_id: str,
    payload: dict[str, Any],
    provided_key: str | None = None,
    require_key: bool = True,
) -> TelemetryOut:
    """Validate, persist, analyse and (maybe) command a device.

    Shared by the HTTP endpoint and the MQTT bridge. Authentication is done by
    the broker ACL in the MQTT path, so require_key is False there.
    """
    settings = get_settings()
    if require_key and not check_device_key(device_id, provided_key, settings.device_key_map):
        db.audit("auth_failed", f"device={device_id}")
        raise HTTPException(status_code=401, detail="设备密钥无效")

    try:
        temp = float(payload.get("temp"))
        hum = float(payload.get("hum"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="遥测缺少 temp/hum") from None

    alert = temp > settings.temp_threshold or hum > settings.hum_threshold
    db.insert_telemetry(
        device_id,
        {"ts": payload.get("ts"), "seq": payload.get("seq"), "temp": temp,
         "hum": hum, "rssi": payload.get("rssi"), "fw": payload.get("fw")},
        alert,
    )
    if not alert:
        return TelemetryOut(accepted=True, alert=False, summary="指标正常")

    history = db.recent_telemetry(device_id, 5)
    result = get_llm().analyze_alert(device_id, {"temp": temp, "hum": hum}, history)
    action = clean_action(result.get("action"))
    command_id = None
    if action is not None:
        command_id = db.insert_command(
            device_id, action["name"], action["value"], str(result.get("summary", ""))[:200]
        )
        sent = bridge.publish_command(
            device_id,
            {
                "id": f"cmd_{command_id}",
                "action": action["name"],
                "value": action["value"],
                "reason": str(result.get("summary", ""))[:120],
                "ttl": 30,
            },
        )
        if sent:
            db.mark_command_sent(command_id)
        db.audit("command_created", f"device={device_id} id={command_id} action={action}")
    db.audit(
        "alert",
        json.dumps(
            {"device": device_id, "temp": temp, "hum": hum, "level": result.get("level"),
             "summary": result.get("summary"), "cost_cny": result.get("cost_cny")},
            ensure_ascii=False,
        ),
    )
    return TelemetryOut(
        accepted=True,
        alert=True,
        command_id=command_id,
        summary=str(result.get("summary", "")),
        action=action,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    db.init_db()
    bridge.start(lambda device, payload: process_telemetry(device, payload, require_key=False))
    log.info("demo started: llm_mode=%s mqtt=%s db=%s", settings.llm_mode, bridge.started, settings.db_path)
    yield
    bridge.stop()


app = FastAPI(
    title="DeepSeek × ESP32 AIoT Demo",
    version="1.0.0",
    description="最小可行业务系统骨架：遥测 → 规则 → 大模型 → 策略白名单 → 指令。",
    lifespan=lifespan,
)


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return {"status": "ok", "llm_mode": get_settings().llm_mode, "mqtt": bridge.started}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/v1/telemetry", response_model=TelemetryOut)
def ingest_telemetry(
    body: TelemetryIn,
    device_id: str = Header(..., alias="X-Device-Id"),
    device_key: str | None = Header(default=None, alias="X-Device-Key"),
) -> TelemetryOut:
    return process_telemetry(device_id, body.model_dump(), provided_key=device_key)


@app.get("/api/v1/telemetry/history")
def telemetry_history(device_id: str = "dev-001", limit: int = 60) -> dict[str, Any]:
    """Recent telemetry in chronological order, for dashboards.

    Read-only and key-free on purpose: it is an operator view, not a device
    endpoint. Write access still requires X-Device-Key.
    """
    limit = max(1, min(limit, 200))
    rows = db.recent_telemetry(device_id, limit)
    rows.reverse()
    settings = get_settings()
    return {
        "device_id": device_id,
        "count": len(rows),
        "thresholds": {"temp": settings.temp_threshold, "hum": settings.hum_threshold},
        "points": [
            {
                "id": row["id"],
                "temp": row["temp"],
                "hum": row["hum"],
                "alert": bool(row["alert"]),
                "at": row["created_at"],
            }
            for row in rows
        ],
    }


@app.post("/api/v1/chat", response_model=ChatOut)
def chat(body: ChatIn, request: Request) -> ChatOut:
    client = request.client.host if request.client else "unknown"
    if not limiter.allow(client):
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
    ok, reason = text_within(body.message, get_settings().max_input_chars)
    if not ok:
        raise HTTPException(status_code=422, detail=reason)
    history = db.recent_telemetry(body.device_id, 5)
    result = get_llm().chat(body.message, body.device_id, history)
    db.insert_chat(
        body.device_id,
        body.message,
        result["answer"],
        result["prompt_tokens"],
        result["completion_tokens"],
        result["cost_cny"],
    )
    return ChatOut(
        answer=result["answer"],
        prompt_tokens=result["prompt_tokens"],
        completion_tokens=result["completion_tokens"],
        cost_cny=result["cost_cny"],
    )


@app.post("/api/v1/agent")
def agent(body: AgentIn, request: Request) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    if not limiter.allow(client):
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
    ok, reason = text_within(body.question, 500)
    if not ok:
        raise HTTPException(status_code=422, detail=reason)
    result = run_agent(body.question, body.device_id)
    db.audit("agent_run", json.dumps({"device": body.device_id, "steps": len(result["steps"])}, ensure_ascii=False))
    return result


@app.get("/api/v1/devices/{device_id}/commands")
def commands(
    device_id: str,
    after_id: int = 0,
    device_key: str | None = Header(default=None, alias="X-Device-Key"),
) -> list[dict[str, Any]]:
    if not check_device_key(device_id, device_key, get_settings().device_key_map):
        raise HTTPException(status_code=401, detail="设备密钥无效")
    return db.list_commands(device_id, after_id)


@app.get("/api/v1/audit")
def audit(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 200))
    return db.recent_audit(limit)
