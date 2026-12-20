#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cleanup() {
  echo ""
  echo "Остановка сервисов..."
  kill "${BACK_PID:-}" "${WEB_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "▶ Запуск FastAPI голосового ядра на http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
) &
BACK_PID=$!

echo "▶ Запуск браузерного WebRTC-стенда на http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/web"
  npm run dev -- --host 127.0.0.1 --port 5173
) &
WEB_PID=$!

echo ""
echo "✅ Готово! Откройте в браузере: http://127.0.0.1:5173"
echo "   Swagger/OpenAPI бэкенда:    http://127.0.0.1:8000/docs"
echo ""

wait
