#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_PID=""
WEB_PID=""

cleanup() {
  for pid in "$WEB_PID" "$API_PID"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  for pid in "$WEB_PID" "$API_PID"; do
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
    fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

require_free_port() {
  local port="$1"
  local service="$2"

  if ss -ltn "sport = :$port" | tail -n +2 | grep -q .; then
    echo "$service port $port is already in use." >&2
    echo "Stop the existing local dev server, then run npm run dev:fullstack again." >&2
    exit 1
  fi
}

cd "$ROOT_DIR"

if ! command -v pg_isready >/dev/null 2>&1; then
  echo "PostgreSQL client tools are missing. Install PostgreSQL locally, then run this command again." >&2
  exit 1
fi
if ! pg_isready -h 127.0.0.1 -p 5432 -q; then
  echo "Local PostgreSQL is not accepting connections on 127.0.0.1:5432." >&2
  echo "Start it with: sudo systemctl start postgresql" >&2
  exit 1
fi
if [[ ! -f apps/api/.env ]]; then
  echo "Missing apps/api/.env. Copy apps/api/.env.example and set your local database URL first." >&2
  exit 1
fi
if [[ ! -x .venv/bin/python || ! -x .venv/bin/uvicorn ]]; then
  echo "Repository Python environment is incomplete. See README.md for setup." >&2
  exit 1
fi
if [[ ! -x node_modules/.bin/vite ]]; then
  echo "Frontend dependencies are missing. Run npm install from the repository root." >&2
  exit 1
fi
require_free_port 8000 "FastAPI"
require_free_port 5173 "Vite"

printf 'Checking local PostgreSQL migration compatibility (read-only)...\n'
.venv/bin/python -B scripts/check_db_revision.py
printf 'Starting FastAPI at http://127.0.0.1:8000...\n'
cd apps/api
../../.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 &
API_PID=$!
cd "$ROOT_DIR"

.venv/bin/python - <<'PY'
import time
import urllib.error
import urllib.request

url = "http://127.0.0.1:8000/api/v1/health"
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            if response.status == 200:
                print("FastAPI health check passed.")
                break
    except (OSError, urllib.error.URLError):
        time.sleep(0.25)
else:
    raise SystemExit("FastAPI did not become healthy within 30 seconds.")
PY

printf 'Starting Vite at http://127.0.0.1:5173...\n'
(cd apps/web && ../../node_modules/.bin/vite --host 127.0.0.1) &
WEB_PID=$!
wait -n "$API_PID" "$WEB_PID"
