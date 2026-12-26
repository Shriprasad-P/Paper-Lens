#!/usr/bin/env bash
# Start the PaperLens backend (:8000) and frontend (:3000) together; Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || cp .env.example .env
.venv/bin/uvicorn app.main:app --app-dir backend --env-file .env --reload --port 8000 &
BACK=$!
trap 'kill "$BACK" 2>/dev/null || true' EXIT INT TERM
cd frontend && npm run dev -- --hostname 127.0.0.1
