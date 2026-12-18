#!/usr/bin/env sh
set -eu

alembic upgrade head
python -m app.core.bootstrap_storage
python -m app.core.seed

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
