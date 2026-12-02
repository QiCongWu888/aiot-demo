"""Test bootstrap: point the app at a throwaway SQLite file before import."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

DB = Path(tempfile.gettempdir()) / "aiot_demo_test.db"
for suffix in ("", "-wal", "-shm"):
    try:
        Path(str(DB) + suffix).unlink()
    except FileNotFoundError:
        pass

os.environ["LLM_MODE"] = "mock"
os.environ["MQTT_ENABLED"] = "false"
os.environ["DB_PATH"] = str(DB)
os.environ["DEVICE_KEYS"] = '{"dev-001":"dev-secret-001"}'
os.environ["RATE_LIMIT_PER_MIN"] = "100"
