#!/usr/bin/env bash
set -euo pipefail

APP_USER="deploy"
SERVICE="campus-assistant"
PORT=8000
ROOT="$(cd "$(dirname "$0")" && pwd)"          # .../sfsu-ai-campus-assistant
REPO="$(cd "$ROOT/.." && pwd)"                 # .../potential-succotash
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
UNIT_SRC="$ROOT/deploy/$SERVICE.service"
UNIT_DST="/etc/systemd/system/$SERVICE.service"
HEALTH_URL="http://127.0.0.1:$PORT/api/health"

step() { printf '\n==> %s\n' "$*"; }
as_app() { sudo -u "$APP_USER" -H "$@"; }
logs() { journalctl -u "$SERVICE" -n "${1:-40}" --no-pager; }

[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo bash run.sh $*"; exit 1; }

case "${1:-}" in
  --status) systemctl status "$SERVICE" --no-pager || true; logs 40; exit 0 ;;
  --no-pull) PULL=false ;;
  "") PULL=true ;;
  *) echo "Unknown option: $1"; exit 1 ;;
esac

if $PULL; then
  step "Pulling latest code"
  before="$(as_app git -C "$REPO" rev-parse HEAD)"
  as_app git -C "$REPO" pull --ff-only
  after="$(as_app git -C "$REPO" rev-parse HEAD)"
  if [[ "$before" == "$after" ]]; then
    echo "Already up to date ($after)"
  else
    as_app git -C "$REPO" log --oneline "$before..$after"
  fi
fi

step "Updating venv + Python dependencies"
if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Creating $VENV"
  as_app python3 -m venv "$VENV"
fi
as_app "$VENV/bin/pip" install --quiet --upgrade pip
# llama-cpp-python compiles from source: GGML_NATIVE builds it for this CPU (AVX2/FMA).
# A generic build ran embeddings ~6x slower (320 ms vs 50 ms per question).
as_app env CMAKE_ARGS="-DGGML_NATIVE=ON" "$VENV/bin/pip" install --quiet \
  -r "$BACKEND/requirements.txt" -r "$BACKEND/requirements-ml.txt"

step "Installing headless Chromium (live page lookups)"
# System libraries need root; the browser itself goes in the app user's cache.
# A failure here only disables the browser fallback, so it must not stop the deploy.
"$VENV/bin/playwright" install-deps chromium >/dev/null || echo "WARN: Chromium system libraries not installed"
as_app "$VENV/bin/playwright" install chromium >/dev/null || echo "WARN: Chromium not installed"
echo "Python deps up to date ($(as_app "$VENV/bin/python" --version))"

step "Building frontend"
command -v npm >/dev/null || { echo "npm not found: sudo apt install nodejs npm"; exit 1; }
if [[ -f "$FRONTEND/package-lock.json" ]]; then
  as_app npm --prefix "$FRONTEND" ci --no-audit --no-fund
else
  as_app npm --prefix "$FRONTEND" install --no-audit --no-fund --package-lock=false
fi
as_app npm --prefix "$FRONTEND" run build
echo "Frontend built into $FRONTEND/dist"

step "Installing systemd unit"
if ! cmp -s "$UNIT_SRC" "$UNIT_DST" 2>/dev/null; then
  install -m 644 "$UNIT_SRC" "$UNIT_DST"
  systemctl daemon-reload
  echo "Unit updated"
fi
systemctl enable "$SERVICE" >/dev/null 2>&1

step "Restarting $SERVICE"
systemctl restart "$SERVICE"

step "Waiting for $HEALTH_URL"
for _ in $(seq 1 150); do   # up to 5 min (first start downloads the model)
  if curl -fsS --max-time 2 "$HEALTH_URL" >/dev/null 2>&1; then
    echo "Healthy: $(curl -fsS "$HEALTH_URL")"
    exit 0
  fi
  if ! systemctl is-active --quiet "$SERVICE"; then
    echo "Service exited during startup:"
    logs 60
    exit 1
  fi
  sleep 2
done
echo "Timed out waiting for health check:"
logs 60
exit 1
