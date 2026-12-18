# Sentrix-AI

AI-Based Intruder Detector is a web platform that uses computer vision to monitor CCTV streams automatically. It detects and tracks people with YOLO, flags entries into restricted zones, captures image evidence, and sends instant Telegram and email alerts. A live dashboard, activity logs, and role-based access help security teams respond faster.

## Architecture

![Sentrix AI System Architecture](docs/architecture.png)

```text
RTSP / Sample Video Streams
     |
     v
[Stream Workers] -- OpenCV capture -> YOLOv8 person -> ByteTrack -> Shapely Zone Engine
     |                                                                      |
     | (Throttled live JPEG frames)                              (Intrusion events)
     v                                                                      v
[FastAPI Backend] <------------------------------------------------ [Internal Event Bus]
  |      |       \                                                          |
  |      |        \--> MinIO S3 (raw & annotated snapshots)                 v
  |      \-----------> PostgreSQL 16 (users, cameras, zones, events)  [Notifier: Telegram + SMTP]
  |
  +--> WebSocket Hub (/ws/alerts, /ws/camera/{id}) --> React + Tailwind Console
  +--> /metrics -------------------------------------> Prometheus (:9090) --> Grafana (:3000)

Nginx Reverse Proxy (:80 / :443) serves Frontend SPA + proxies /api/ and /ws/
```

## 5-Minute Quickstart (Demo Mode)

Sample assets are already included in `sample_videos/` (`demo.avi` and `zones.json`).

1. **Create `.env`:**

```bash
cp .env.example .env
```

2. **Start the entire stack with Docker Compose:**

```bash
docker compose up --build -d
```

3. **(Optional) Seed demo Operator, Viewer, and Restricted Zone:**

```bash
docker compose exec backend python -m app.core.demo_setup
```

This creates:
- **Admin:** `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env` (default `admin@sentrix.ai` / `ChangeMe123!`)
- **Operator:** `operator@sentrix.ai` / `DemoPass123!`
- **Viewer:** `viewer@sentrix.ai` / `DemoPass123!`
- **Sample Camera & Zone:** `Sample Entrance Cam` (`./sample_videos/demo.avi`) with `Restricted Loading Bay`

4. **Open the interfaces:**
- **Security Console (Nginx):** `http://localhost`
- **API Docs (Swagger):** `http://localhost/docs`
- **Grafana Metrics Dashboard:** `http://localhost:3000` (`admin` / `admin`, folder *Sentrix AI*)
- **Prometheus:** `http://localhost:9090`
- **MinIO Console:** `http://localhost:9001` (`MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`)

5. **Run standalone CLI detection demo (without web stack):**

```bash
cd backend
python -m app.workers.run_demo --source ../sample_videos/demo.avi --zones ../sample_videos/zones.json --no-display
```

6. **Run full-stack local demo without Docker (SQLite + OpenCV motion tracker + local snapshots + live AI Voice Narrator):**

```powershell
# Terminal 1 (Backend + looping sample camera worker)
cd backend
.\.venv\Scripts\python.exe -m app.core.local_demo

# Terminal 2 (Frontend UI)
cd frontend
npm run dev
```

Then open `http://localhost:5173` and sign in with `admin@sentrix.ai` / `ChangeMe123!`. Use the **Voice: EN + हिन्दी / English / हिन्दी / Off** selector in the top bar for live bilingual voice narration of each security operation.

7. **Watch or regenerate the combined English + Hindi narrated walkthrough video (`sample_videos/sentrix_demo_narrated.mp4`):**

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.core.generate_narrated_demo --lang both
```

## Repository Structure

```text
Sentrix-AI/
├── backend/
│   ├── app/
│   │   ├── api/         # FastAPI routers (auth, users, cameras, zones, events, logs, settings)
│   │   ├── core/        # Config, security, crypto, database, metrics, rate limit, seed, demo_setup
│   │   ├── models/      # SQLAlchemy ORM models and enums
│   │   ├── schemas/     # Pydantic schemas
│   │   ├── services/    # Storage (MinIO), alerts, event bus, notifier, retention, activity
│   │   ├── workers/     # YOLO detector, ByteTrack tracker, zone engine, stream worker, camera manager
│   │   ├── ws/          # WebSocket hubs (/ws/alerts, /ws/camera/{id})
│   │   └── main.py      # FastAPI entry point (/health, /metrics, CORS, lifespan)
│   ├── alembic/         # Database migrations
│   ├── tests/           # Pytest suite (unit, API, WS, retention, E2E)
│   ├── Dockerfile
│   ├── entrypoint.sh
│   └── requirements.txt
├── frontend/            # React + TypeScript + Vite + Tailwind CSS + Nginx Dockerfile
├── deploy/
│   ├── nginx/           # Reverse proxy config (HTTP + TLS-ready)
│   ├── prometheus/      # Prometheus scrape config
│   └── grafana/         # Provisioned datasources & Sentrix AI dashboard JSON
├── sample_videos/       # Synthetic demo video & zones.json
├── docker-compose.yml
├── .env.example
└── README.md
```

## UI Walkthrough & Screenshots Guide

Once running at `http://localhost`, capture or verify each console screen:

1. **Login (`/login`):** Dark security-console sign-in with rate-limited JWT authentication.
2. **Dashboard (`/`):** Online/offline camera grid, today's alert counter, live WebSocket status badge, and real-time latest alerts.
3. **Live View (`/live`):** Single or multi-camera annotated `/ws/camera/{id}` feed (bounding boxes, track IDs, zone overlays), live alert side panel, visual toast, and toggleable Web Audio alert chime.
4. **Zone Editor (`/zones`):** Interactive HTML5 `<canvas>` over a live camera snapshot — click to draw normalized `[0..1]` polygons, drag vertex handles to edit, set severity (`low`/`medium`/`high`), schedule (`24/7` or `HH:MM`), and dwell threshold.
5. **Alerts (`/alerts`):** Filterable/paginated event table, snapshot preview modal, operator notes, `Acknowledge` / `Resolve` / `False Positive` actions, and CSV export.
6. **Activity Log (`/logs`):** Searchable audit trail with date range filters and CSV export.
7. **Cameras (`/cameras`):** Add/edit cameras (RTSP URLs encrypted at rest with Fernet), test OpenCV connection + resolution, and enable/disable workers.
8. **Admin (`/admin`):** Manage users & RBAC roles, Telegram/Email notification rules (`min_severity`), and snapshot retention days.

## Security & RBAC Summary

- **Authentication:** `bcrypt` password hashing + short-lived JWT access tokens + refresh token rotation (`/api/v1/auth/login`, `/refresh`, `/me`).
- **Login Rate Limiting:** In-memory sliding-window limiter (`429 Too Many Requests` after 5 failed attempts in 60s).
- **RBAC:**
  - `admin`: Full access to users, cameras, zones, settings, live feeds, alerts, and logs.
  - `security_operator`: View dashboard/live feeds, acknowledge/resolve/false-positive alerts, view/export logs.
  - `viewer`: Read-only access to dashboard, alerts, and logs (rejected `403` from admin/write endpoints and `WS /ws/camera/{id}`).
- **Data Protection:** Camera RTSP URLs encrypted at rest with `FERNET_KEY`; CORS restricted via `CORS_ORIGINS`; TLS-ready server block in `deploy/nginx/nginx.conf`.

## Performance & Tuning

Measured non-ML pipeline benchmark on `sample_videos/demo.avi` (640×360, 30 frames, `StreamWorker` + `ZoneEngine` + `annotate_frame` + `encode_jpeg(quality=75)` with stubbed tracker):
- **Throughput:** `467.23 FPS` (`0.0642s` total for 30 frames)
- **JPEG encode latency:** `0.64 ms` average per frame

Total multi-camera capacity is therefore governed by YOLO inference latency. Tuning recommendations:
- **Model size:** Start with `yolov8n.pt` (nano) for CPU or 4+ cameras on a mid-range GPU; upgrade to `yolov8s.pt` only when GPU headroom allows and small/distant people require higher recall.
- **Inference FPS & frame skipping:** Set per-camera `inference_fps` to `5`–`8` FPS (sufficient for `dwell_seconds >= 2`). `StreamWorker` automatically skips excess frames on file sources and drains stale buffered frames on live RTSP streams.
- **Live streaming overhead:** `LIVE_STREAM_FPS` (default `8.0`) and `LIVE_JPEG_QUALITY` (default `75`) throttle WebSocket bandwidth; JPEG encoding is skipped completely when zero viewers are watching a camera.
- **GPU Docker setup:** Switch `backend/Dockerfile` to an NVIDIA CUDA base image with CUDA PyTorch wheels and add `deploy.resources.reservations.devices` (`driver: nvidia`, `capabilities: [gpu]`) in `docker-compose.yml`.

## Environment Variables

| Variable | Description | Default / Example |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL credentials | `sentrix` / `sentrix_password` / `sentrix_db` |
| `DATABASE_URL` | SQLAlchemy Postgres connection string (overridden inside Docker) | `postgresql://sentrix:sentrix_password@localhost:5432/sentrix_db` |
| `JWT_SECRET`, `JWT_ALGORITHM` | JWT signing secret and algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | Token lifetimes | `30` / `7` |
| `FERNET_KEY` | 32-byte URL-safe base64 key encrypting camera URLs at rest | generated Fernet key |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://localhost,http://127.0.0.1:5173` |
| `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET` | MinIO S3 endpoint, credentials, bucket | `localhost:9000`, `intruder-snapshots` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram Bot API token and target chat | optional |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO` | SMTP settings for email alerts | optional |
| `DEFAULT_CONFIDENCE`, `DEFAULT_COOLDOWN_SECONDS` | Default YOLO confidence and alert cooldown | `0.5` / `60` |
| `RETENTION_DAYS` | Days before old events & snapshots are deleted | `30` |
| `LIVE_STREAM_FPS`, `LIVE_JPEG_QUALITY` | WebSocket live feed throttle FPS and JPEG quality | `8.0` / `75` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial seeded Admin credentials | `admin@sentrix.ai` / `ChangeMe123!` |
| `SAMPLE_CAMERA_NAME`, `SAMPLE_CAMERA_LOCATION`, `SAMPLE_VIDEO_PATH` | Initial seeded camera | `Sample Entrance Cam` / `./sample_videos/demo.avi` |

## PRD Acceptance Criteria Checklist (v1)

- [x] Admin can add a camera, draw a normalized zone on a snapshot, and see overlays on the live feed
- [x] Dwell threshold + one-alert-per-entry + cooldown logic verified by automated tests
- [x] Real-time alerts pushed over `WS /ws/alerts` and dispatched to Telegram & SMTP email with snapshot evidence
- [x] Operators/Admins can acknowledge, resolve, or mark false positive; all actions recorded in `ActivityLog`
- [x] Events filterable by date, camera, zone, severity, and status, with CSV export
- [x] Strict RBAC enforced across REST routes and WebSockets (Viewer blocked from mutations and camera streams)
- [x] `docker compose up --build` starts the full stack (`postgres`, `minio`, `backend`, `frontend`, `nginx`, `prometheus`, `grafana`) with provisioned Grafana metrics

## Troubleshooting

- **Camera connection test fails:** Confirm the RTSP URL credentials and network reachability from the `backend` container, or test with `./sample_videos/demo.avi` first.
- **No snapshots in Alerts:** Check `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, and verify bucket creation (`python -m app.core.bootstrap_storage`).
- **Telegram / Email not delivered:** Check `ActivityLog` for `notification.failed` details, verify `NotificationSetting` rules in `/admin` (`is_enabled` and `min_severity`), and confirm `TELEGRAM_BOT_TOKEN` / `SMTP_*` env vars.
- **High CPU usage on inference:** Lower per-camera `inference_fps` (e.g. `3`–`5`) and ensure `yolov8n.pt` is used.
- **Windows Smart App Control blocking local `.pyd`/`.node` binaries:** Prefer running via `docker compose up --build -d` (Linux containers) on Windows hosts with Smart App Control enabled.

## Running Automated Tests

```bash
cd backend
pytest -v
```

```bash
cd frontend
npm run build
```
