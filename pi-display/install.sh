#!/bin/bash
# One-shot installer for the SimSync Pi display board.
# Run on a Raspberry Pi OS (with desktop) image, as the 'pi' user:
#   bash install.sh
set -e

INSTALL_DIR="/home/pi/simsync-pi-display"
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "==> Installing OS packages (Chromium, chromedriver, Python deps)..."
sudo apt-get update
sudo apt-get install -y \
  chromium-browser chromium-chromedriver \
  python3 python3-pip python3-requests python3-bs4 python3-selenium \
  unclutter curl

echo "==> Copying project to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
cp -r "$SRC_DIR/scraper.py" "$SRC_DIR/kiosk.sh" "$SRC_DIR/web" \
      "$SRC_DIR/requirements.txt" "$INSTALL_DIR/"
chmod +x "$INSTALL_DIR/kiosk.sh"

if [ ! -f "$INSTALL_DIR/config.json" ]; then
  cp "$SRC_DIR/config.example.json" "$INSTALL_DIR/config.json"
  chmod 600 "$INSTALL_DIR/config.json"
  echo ""
  echo "  *** EDIT $INSTALL_DIR/config.json and fill in your SIM Center"
  echo "  *** username and password before rebooting."
  echo ""
fi

echo "==> Installing systemd services..."
sudo cp "$SRC_DIR/systemd/"*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable simsync-scraper.service simsync-web.service simsync-kiosk.service

echo "==> Making sure the Pi boots to the desktop with autologin (needed for kiosk)..."
sudo raspi-config nonint do_boot_behaviour B4 || \
  echo "    (raspi-config not available — set 'Desktop Autologin' manually)"

echo ""
echo "Done. Edit $INSTALL_DIR/config.json with your credentials, then reboot:"
echo "  sudo reboot"
echo ""
echo "The Pi will boot straight into the fullscreen schedule display."
