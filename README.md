# DeepSeek × ESP32 AIoT Demo

一个**没有硬件、没有 API Key 也能跑通**的最小可行业务系统骨架，配套《DeepSeek + 硬件接单实战蓝图》第 4、7 章。

链路：ESP32-S3（或模拟器）→ MQTT / HTTP → FastAPI → 规则引擎 → DeepSeek → 策略白名单 → 指令回传 → 审计。

## 这个 Demo 能证明什么

- 设备接入、鉴权、限流、审计不是 PPT，是代码。
- 大模型只“建议动作”，执行前必须过白名单：防提示词注入直接控制硬件。
- 没有 Key 时自动进入 mock 模式，可演示、可测试、可写进简历。
- 有 Key 时只改一行 `.env`，即可切到 `deepseek-flash` 真实调用。
- 附带一个 150 行的工具调用 Agent（查遥测 / 查档案 / 建工单）。

## 快速开始（Windows PowerShell）

最省事的方式：**双击 `启动.bat`**。它会建虚拟环境、装依赖、设好变量、起服务并自动打开浏览器。

手动版（Python 3.12 以上，本项目在 **3.14.7** 上实测通过）：

```powershell
cd demo
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy .env.example .env
uvicorn app.main:app --reload --app-dir backend
```

另开一个终端：

```powershell
cd demo
.\.venv\Scripts\Activate.ps1
python simulator\device_sim.py --transport http --once
python simulator\device_sim.py --transport http --interval 3
```

打开：

- 看板：<http://127.0.0.1:8000/>
- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/healthz>

> Linux/macOS 把 `copy` 换成 `cp`、`.venv\Scripts\Activate.ps1` 换成 `source .venv/bin/activate` 即可。

## 接真实模型

编辑 `.env`：

```dotenv
LLM_MODE=api
DEEPSEEK_API_KEY=sk-xxxxxxxx
DEEPSEEK_MODEL=deepseek-flash
```

重启服务。模型价格按官方文档在 `backend/app/llm.py` 里按 token 估算，返回体里带 `cost_cny`。

## 接口

| 方法 | 路径 | 说明 | 鉴权 |
|---|---|---|---|
| GET | `/healthz` | 健康检查 | 无 |
| POST | `/api/v1/telemetry` | 设备上报 | `X-Device-Id` + `X-Device-Key` |
| POST | `/api/v1/chat` | 设备问答 | 限流 |
| POST | `/api/v1/agent` | 工具调用 Agent | 限流 |
| GET | `/api/v1/devices/{id}/commands` | 拉取待执行指令 | 设备密钥 |
| GET | `/api/v1/telemetry/history` | 最近 N 条遥测，给看板画曲线 | 无（运营视图） |
| GET | `/api/v1/audit` | 最近审计日志 | 演示环境开放 |
| GET | `/docs` | OpenAPI 文档 | 无 |

示例：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/telemetry \
  -H "Content-Type: application/json" \
  -H "X-Device-Id: dev-001" \
  -H "X-Device-Key: dev-secret-001" \
  -d '{"temp":35.2,"hum":61,"rssi":-58,"fw":"1.0.0"}'
```

## 看板

打开 <http://127.0.0.1:8000/> 后从上到下是四块：

1. **实时曲线**：最近 60 条遥测。蓝实线=温度，青虚线=湿度，红虚线=温度阈值，红圈=超阈值告警点。每 5 秒自动拉一次 `history`，不用手动刷新。
2. **模拟设备上报**：填温度和湿度点「上报」，可以直接看到曲线末尾长出新点、超过 30℃ 时多一个红圈。
3. **问设备助手**：走 `/api/v1/chat`，mock 模式返回固定文案，接真 Key 后是模型回答。
4. **接口速查**：把常用 curl 都列在页面上，方便演示时直接复制。

> **看不到新卡片？** 浏览器缓存了旧页面。用 <http://127.0.0.1:8000/?v=4>（`?v=` 后面随便改一个数字）或者 `Ctrl+Shift+R` 强制刷新。

## 测试

```powershell
cd demo
.\.venv\Scripts\Activate.ps1
python -m pytest backend\tests -q
```

覆盖：鉴权失败、告警生成指令、正常数据不生成指令、chat、agent 工具调用、动作白名单、审计。

## 固件（ESP32-S3）

1. Arduino IDE 安装 ESP32 开发板包，库：`PubSubClient`、`DHT sensor library`、`ArduinoJson`（v7）。
2. 把 `firmware/esp32_s3_aiot/secrets.example.h` 复制为 `secrets.h`，填 WiFi / MQTT / 设备 ID。
3. 烧录后设备每 10 秒上报一次；订阅 `aiot/demo/dev-001/cmd` 执行 `led` / `buzzer` 指令。

没有硬件时用 `simulator/device_sim.py`，走 HTTP 或 MQTT 都可以。

## MQTT 模式（可选）

```powershell
docker compose up -d mosquitto
# .env 里设置 MQTT_ENABLED=true, MQTT_HOST=127.0.0.1
uvicorn app.main:app --reload --app-dir backend
python simulator\device_sim.py --transport mqtt --interval 3
```

`docker/mosquitto.conf` 为了演示允许匿名接入。**生产必须关掉匿名、按主题配 ACL、上 TLS。**

## 配置项

| 变量 | 默认 | 说明 |
|---|---|---|
| `LLM_MODE` | `mock` | `mock` 或 `api` |
| `DEEPSEEK_API_KEY` | 空 | API 模式必填 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 也可用 `deepseek-v4-pro` |
| `DEVICE_KEYS` | `{"dev-001":"dev-secret-001"}` | 一机一密 |
| `TEMP_THRESHOLD` / `HUM_THRESHOLD` | 30 / 80 | 告警阈值 |
| `MQTT_ENABLED` | `false` | 是否启动 MQTT 桥 |
| `DB_PATH` | `app.db` | SQLite 路径 |
| `RATE_LIMIT_PER_MIN` | 30 | 每 IP 每分钟请求数 |

## 目录

```text
demo/
├─ 启动.bat                一键启动（建 venv、起服务、开浏览器）
├─ backend/app/          FastAPI、LLM、策略、MQTT、Agent、SQLite
├─ backend/tests/        pytest 用例
├─ backend/static/       极简看板（含 SVG 实时曲线）
├─ firmware/esp32_s3_aiot/ Arduino 固件
├─ simulator/            无硬件模拟器
├─ docker/               Mosquitto 演示配置
└─ docker-compose.yml
```

## 已知边界（别拿 Demo 直接上线）

| 项 | Demo | 生产要求 |
|---|---|---|
| 设备鉴权 | 一机一密（HTTP） | mTLS / 动态密钥 / 轮换 |
| 传输 | 明文 HTTP/MQTT | HTTPS + MQTT over TLS 8883 |
| Broker | 允许匿名 | 关闭匿名、ACL、限流 |
| 多租户 | 单租户 | 租户隔离、独立密钥 |
| 存储 | SQLite | PostgreSQL + 备份 + 保留策略 |
| 可观测 | 日志 + 审计表 | Prometheus + 告警 + trace |
| 升级 | 无 OTA | 签名 OTA、灰度、防降级 |
| 合规 | 无 | 等保/数据安全评估 |

这些差距本身，就是第 5 章“安全评估”能收费的原因。

## 许可

仅用于学习与作品演示。第三方库遵循各自许可证；文档与图表为自制。
