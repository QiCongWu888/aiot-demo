"""End-to-end API tests for the demo (mock LLM, no broker, no API key)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.policy import validate_action

HEADERS = {"X-Device-Id": "dev-001", "X-Device-Key": "dev-secret-001"}


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["llm_mode"] == "mock"


def test_telemetry_requires_key(client):
    response = client.post(
        "/api/v1/telemetry",
        json={"temp": 27, "hum": 50},
        headers={"X-Device-Id": "dev-001", "X-Device-Key": "wrong"},
    )
    assert response.status_code == 401


def test_telemetry_alert_creates_command(client):
    response = client.post(
        "/api/v1/telemetry",
        json={"temp": 35.2, "hum": 61, "rssi": -58, "fw": "1.0.0"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["alert"] is True
    assert data["command_id"] is not None
    assert data["action"] == {"name": "led", "value": "on"}

    commands = client.get("/api/v1/devices/dev-001/commands", headers=HEADERS)
    assert commands.status_code == 200
    assert any(item["action"] == "led" for item in commands.json())


def test_telemetry_normal_does_not_command(client):
    response = client.post(
        "/api/v1/telemetry", json={"temp": 24.0, "hum": 45.0}, headers=HEADERS
    )
    assert response.status_code == 200
    assert response.json()["alert"] is False
    assert response.json()["command_id"] is None


def test_commands_require_key(client):
    assert client.get("/api/v1/devices/dev-001/commands").status_code == 401


def test_chat_mock(client):
    response = client.post("/api/v1/chat", json={"device_id": "dev-001", "message": "现在设备怎么样？"})
    assert response.status_code == 200
    answer = response.json()["answer"]
    assert "dev-001" in answer or "温度" in answer


def test_agent_mock_uses_a_tool(client):
    response = client.post("/api/v1/agent", json={"device_id": "dev-001", "question": "最近有告警吗？"})
    assert response.status_code == 200
    data = response.json()
    assert data["steps"]
    assert data["steps"][0]["tool"] == "query_telemetry"


def test_policy_rejects_unknown_action():
    ok, _ = validate_action({"name": "gpio", "value": "high"})
    assert ok is False
    ok, _ = validate_action({"name": "led", "value": "on"})
    assert ok is True


def test_audit_is_persisted(client):
    rows = db.recent_audit(10)
    assert rows
    response = client.get("/api/v1/audit")
    assert response.status_code == 200
    assert isinstance(response.json(), list)
