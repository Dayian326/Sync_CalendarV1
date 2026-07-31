#!/bin/bash
# Installer for the SIM Center display board.
#
# Run this on a Raspberry Pi, from inside the cloned repo, as the normal
# desktop user (NOT with sudo -- it calls sudo itself where needed):
#
#   bash install.sh
#
# The project runs from wherever you cloned it; nothing is copied elsewhere.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="$(id -un)"
RUN_HOME="$HOME"

if [ "$RUN_USER" = "root" ]; then
  echo "Don't run this with sudo. Run it as your normal desktop user:"
  echo "  bash install.sh"
  exit 1
fi

echo "==> Installing to: $APP_DIR"
echo "==> Services will run as user: $RUN_USER"
echo ""

echo "==> Installing system packages..."
sudo apt-get update
# Chromium and its matching driver are named differently across Pi OS
# releases, so try the modern names first and fall back to the older ones.
sudo apt-get install -y python3 python3-pip curl unclutter
sudo apt-get install -y chromium chromium-driver \
  || sudo apt-get install -y chromium-browser chromium-chromedriver

echo "==> Installing Python packages..."
# Bookworm and newer mark the system Python as externally managed, so fall
# back to --break-system-packages (these are the same packages apt ships).
sudo apt-get install -y python3-requests python3-bs4 python3-selenium \
  || pip3 install --break-system-packages -r "$APP_DIR/requirements.txt"

chmod +x "$APP_DIR/kiosk.sh"

if [ ! -f "$APP_DIR/config.json" ]; then
  cp "$APP_DIR/config.example.json" "$APP_DIR/config.json"
  chmod 600 "$APP_DIR/config.json"
  echo "==> Created config.json (readable only by you)"
fi

# Point the config at whichever chromedriver actually got installed.
DRIVER_PATH="$(command -v chromedriver || true)"
if [ -n "$DRIVER_PATH" ]; then
  python3 - "$APP_DIR/config.json" "$DRIVER_PATH" <<'PY'
import json, sys
path, driver = sys.argv[1], sys.argv[2]
with open(path) as f:
    cfg = json.load(f)
cfg["chromedriver_path"] = driver
with open(path, "w") as f:
    json.dump(cfg, f, indent=2)
PY
  echo "==> Detected chromedriver at $DRIVER_PATH"
else
  echo "!!! chromedriver not found. Set chromedriver_path in config.json manually."
fi

echo "==> Installing systemd services..."
for template in "$APP_DIR"/systemd/*.service.template; do
  service_name="$(basename "$template" .template)"
  sed -e "s|__USER__|$RUN_USER|g" \
      -e "s|__APP_DIR__|$APP_DIR|g" \
      -e "s|__HOME__|$RUN_HOME|g" \
      "$template" | sudo tee "/etc/systemd/system/$service_name" >/dev/null
  echo "    installed $service_name"
done

sudo systemctl daemon-reload
sudo systemctl enable simsync-scraper.service simsync-web.service simsync-kiosk.service

echo "==> Setting the Pi to boot to desktop with autologin..."
sudo raspi-config nonint do_boot_behaviour B4 \
  || echo "    (raspi-config unavailable - set Desktop Autologin manually)"

cat <<EOF

============================================================
Install complete.

NEXT STEP - add your SIM Center login:

  nano $APP_DIR/config.json

Fill in "username" and "password", save (Ctrl+O, Enter, Ctrl+X),
then test the login before rebooting:

  python3 $APP_DIR/scraper.py --once

If that prints "Wrote N events", you're good:

  sudo reboot

The Pi will boot straight into the fullscreen schedule board.
============================================================
EOF
