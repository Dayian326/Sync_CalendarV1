#!/bin/bash
# Launch Chromium fullscreen in kiosk mode pointed at the local display page.
# Run by simsync-kiosk.service once the graphical session is up.

URL="http://localhost:8080"

# Keep the screen awake — no blanking, no screensaver, no power-off.
xset s off || true
xset s noblank || true
xset -dpms || true

# Hide the mouse cursor immediately when idle (if unclutter is installed).
if command -v unclutter >/dev/null 2>&1; then
  unclutter -idle 0.5 -root &
fi

# Chromium complains after unclean shutdowns (i.e. every time the Pi is
# unplugged); scrub the flags so the restore bar never appears.
PROFILE_DIR="$HOME/.config/simsync-kiosk"
mkdir -p "$PROFILE_DIR"
if [ -f "$PROFILE_DIR/Default/Preferences" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/' "$PROFILE_DIR/Default/Preferences" || true
  sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/' "$PROFILE_DIR/Default/Preferences" || true
fi

# Raspberry Pi OS ships the browser as chromium-browser (older) or chromium.
BROWSER="$(command -v chromium-browser || command -v chromium)"

# Wait for the local web server to come up before launching the browser.
for _ in $(seq 1 60); do
  if curl -fsS "$URL" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

exec "$BROWSER" \
  --kiosk "$URL" \
  --user-data-dir="$PROFILE_DIR" \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --disable-features=TranslateUI \
  --disable-pinch \
  --overscroll-history-navigation=0 \
  --check-for-update-interval=31536000 \
  --autoplay-policy=no-user-gesture-required
