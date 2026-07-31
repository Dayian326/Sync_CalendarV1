#!/bin/bash
# See the display board working, right now, on any computer.
#
#   bash demo.sh
#
# Fills the board with realistic sample events and opens it in your browser.
# No Raspberry Pi, no SIM Center login, no internet needed.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8080}"
URL="http://localhost:$PORT"

echo "==> Generating sample events..."
python3 "$APP_DIR/scraper.py" --demo

echo "==> Serving the display at $URL"
echo "    Press Ctrl+C to stop."
echo ""

python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$APP_DIR/web" >/dev/null 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' EXIT

sleep 1

# Open the default browser (works on Linux and macOS; harmless elsewhere).
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 || true
elif command -v open >/dev/null 2>&1; then
  open "$URL" >/dev/null 2>&1 || true
else
  echo "    Open $URL in your browser."
fi

echo "    Tip: press F11 for fullscreen to see how it looks on the wall."
wait $SERVER_PID
