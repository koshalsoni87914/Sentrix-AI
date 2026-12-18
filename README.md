# Sentrix-AI

AI-Based Intruder Detector is a web platform that uses computer vision to monitor CCTV streams automatically. It detects and tracks people with YOLO, flags entries into restricted zones, captures image evidence, and sends instant Telegram and email alerts. A live dashboard, activity logs, and role-based access help security teams respond faster.

## Repository Structure

```text
Sentrix-AI/
├── backend/
│   ├── app/
│   │   ├── api/         # FastAPI routers (auth, users, cameras, zones, events, logs, settings)
│   │   ├── core/        # Config, security, crypto, database, metrics, rate limit, seed
│   │   ├── models/      # SQLAlchemy ORM models and enums
│   │   ├── schemas/     # Pydantic schemas
│   │   ├── services/    # Storage (MinIO), alerts, event bus, notifier, retention, activity
│   │   ├── workers/     # YOLO detector, ByteTrack tracker, zone engine, stream worker, camera manager
│   │   ├── ws/          # WebSocket hubs (/ws/alerts, /ws/camera/{id})
│   │   └── main.py      # FastAPI entry point (/health, /metrics, lifespan)
│   ├── alembic/         # Database migrations
│   ├── tests/           # Pytest suite
│   ├── Dockerfile
│   ├── entrypoint.sh
│   └── requirements.txt
├── frontend/            # React + TypeScript + Vite + Tailwind CSS + Nginx Dockerfile
├── deploy/
│   ├── nginx/           # Reverse proxy config (HTTP + TLS-ready)
│   ├── prometheus/      # Prometheus scrape config
│   └── grafana/         # Provisioned datasources & Sentrix AI dashboard JSON
├── docker-compose.yml
├── .env.example
└── README.md
```

## Prerequisites

- Docker and Docker Compose (recommended for one-command deployment)
- For local development without Docker: Python 3.11+ and Node.js 20+

## One-Command Deployment (Docker Compose)

1. Copy `.env.example` to `.env` and update secrets (`JWT_SECRET`, `FERNET_KEY`, `POSTGRES_PASSWORD`, Telegram/SMTP credentials, `ADMIN_PASSWORD`):

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

2. Build and start all services (PostgreSQL, MinIO, FastAPI backend, React frontend, Nginx reverse proxy, Prometheus, and Grafana):

```bash
docker compose up --build -d
```

The backend entrypoint automatically applies Alembic migrations, creates the MinIO bucket, and seeds the default Admin account (`ADMIN_EMAIL` / `ADMIN_PASSWORD`) plus a sample camera.

3. Access the platform:

- **Web Console (via Nginx):** `http://localhost`
- **API Docs (Swagger UI):** `http://localhost/docs`
- **Prometheus Metrics:** `http://localhost/metrics` (and Prometheus UI at `http://localhost:9090`)
- **Grafana Dashboard:** `http://localhost:3000` (default login `admin` / `admin`; pre-provisioned under folder *Sentrix AI*)
- **MinIO Console:** `http://localhost:9001` (credentials `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`)

### Optional GPU Acceleration (Docker)

By default `backend/Dockerfile` runs on CPU (`yolov8n.pt` pre-downloaded at build time). To enable NVIDIA GPU inference:
- Use an NVIDIA CUDA Python base image (or install CUDA-enabled PyTorch wheels) in `backend/Dockerfile`.
- Add `deploy.resources.reservations.devices` with `driver: nvidia` and `capabilities: [gpu]` under the `backend` service in `docker-compose.yml`, and run with the NVIDIA Container Toolkit installed on the host.

### Enabling TLS in Nginx

Mount your certificate files (`fullchain.pem` and `privkey.pem`) into `/etc/nginx/certs` on the `nginx` service and uncomment the port `443 ssl http2` server block in `deploy/nginx/nginx.conf`.

## Environment Variables

| Variable | Description | Default / Example |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL credentials | `sentrix` / `sentrix_password` / `sentrix_db` |
| `DATABASE_URL` | SQLAlchemy Postgres connection string (overridden inside Docker) | `postgresql://sentrix:sentrix_password@localhost:5432/sentrix_db` |
| `JWT_SECRET`, `JWT_ALGORITHM` | JWT signing secret and algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | Token lifetimes | `30` / `7` |
| `FERNET_KEY` | 32-byte URL-safe base64 key encrypting camera URLs at rest | generated Fernet key |
| `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET` | MinIO S3 endpoint, credentials, bucket | `localhost:9000`, `intruder-snapshots` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram Bot API token and target chat | optional |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO` | SMTP settings for email alerts | optional |
| `DEFAULT_CONFIDENCE`, `DEFAULT_COOLDOWN_SECONDS` | Default YOLO confidence and alert cooldown | `0.5` / `60` |
| `RETENTION_DAYS` | Days before old events & snapshots are deleted | `30` |
| `LIVE_STREAM_FPS`, `LIVE_JPEG_QUALITY` | WebSocket live feed throttle FPS and JPEG quality | `8.0` / `75` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial seeded Admin credentials | `admin@sentrix.ai` / `ChangeMe123!` |
| `SAMPLE_CAMERA_NAME`, `SAMPLE_CAMERA_LOCATION`, `SAMPLE_VIDEO_PATH` | Initial seeded camera | `Sample Entrance Cam` |

## Adding a Camera & Zone

1. Sign in at `http://localhost` using your Admin credentials (`ADMIN_EMAIL` / `ADMIN_PASSWORD`).
2. Open **Cameras** in the sidebar, enter a name, RTSP URL (e.g. `rtsp://user:pass@camera-ip:554/stream1`) or local video file path, configure FPS/confidence, and click **Create Camera**.
3. Click **Test Connection** to verify OpenCV stream connectivity and resolution.
4. Open **Zones**, select the camera, click **Refresh Snapshot**, click on the canvas to draw a polygon (at least 3 vertices), set severity/schedule/dwell threshold, and click **Save Zone**.
5. Open **Live View** to monitor the annotated WebSocket feed and live alerts, **Alerts** to acknowledge/resolve/export CSV, and **Admin** to manage users, notification rules, and retention days.

## Local Development (Without Docker)

1. Start PostgreSQL & MinIO (`docker compose up -d postgres minio`) and bootstrap MinIO:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m app.core.bootstrap_storage
python -m app.core.seed
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

2. Start the frontend dev server:

```bash
cd frontend
npm install
npm run dev
```

3. Run backend tests:

```bash
cd backend
pytest -v
```
