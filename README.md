# Sentrix-AI

AI-Based Intruder Detector is a web platform that uses computer vision to monitor CCTV streams automatically. It detects and tracks people with YOLO, flags entries into restricted zones, captures image evidence, and sends instant Telegram and email alerts. A live dashboard, activity logs, and role-based access help security teams respond faster.

## Repository Structure

```text
Sentrix-AI/
├── backend/
│   ├── app/
│   │   ├── api/         # FastAPI routers
│   │   ├── core/        # Config, security, logging
│   │   ├── models/      # SQLAlchemy models
│   │   ├── schemas/     # Pydantic schemas
│   │   ├── services/    # Notifier, storage, alerts
│   │   ├── workers/     # Stream worker, detector, tracker, zone engine
│   │   ├── ws/          # WebSocket hub
│   │   └── main.py      # FastAPI entry point
│   ├── alembic/         # Database migrations
│   ├── tests/           # Automated tests
│   └── requirements.txt
├── frontend/            # React + TypeScript + Vite + Tailwind CSS
├── deploy/              # Nginx, Prometheus, Grafana configs
├── .env.example         # Environment variable template
└── README.md
```

## Prerequisites

- Python 3.11+ (tested on Python 3.12)
- Node.js 20+ and npm

## Setup

### 1. Environment Variables

Copy `.env.example` to `.env` at the repository root and update values as needed:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

### 2. Backend Setup

Create and activate the virtual environment inside `backend/`, install dependencies, and start FastAPI:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

On macOS/Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verify the health endpoint:

- `GET http://localhost:8000/health` -> `{"status": "ok"}`

### 3. Frontend Setup

Install npm dependencies and start the Vite development server:

```bash
cd frontend
npm install
npm run dev
```

The frontend dev server runs at `http://localhost:5173`.
