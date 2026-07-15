# SimSync Pi Display — SIM Center Calendar on an LED Board

Turns a Raspberry Pi into a hands-free, wall-mounted schedule display for the
Stony Brook SIM Center. The Pi scrapes the SIM Center calendar on a loop and
shows today's and upcoming simulation events fullscreen over HDMI — no
keyboard, no mouse, no manual steps after power-on.

Based on [SimSync](https://github.com/Dayian326/SimSync)'s login and scraping
logic, with the Windows-only Outlook bridge (`win32com`) removed.

## How it works

```
┌─────────────────────────────── Raspberry Pi ───────────────────────────────┐
│                                                                            │
│  scraper.py ──(headless Chromium login + requests)──> SIM Center website   │
│      │  every 15 min                                                       │
│      ▼                                                                     │
│  web/events.json                                                           │
│      ▲                                                                     │
│      │  fetch every 60 s                                                   │
│  python3 -m http.server 8080  <── Chromium (kiosk mode) ──> HDMI display   │
│                                                                            │
│  all three started on boot by systemd                                      │
└────────────────────────────────────────────────────────────────────────────┘
```

| Piece | File(s) | What it does |
|---|---|---|
| Scraper | `scraper.py` | Logs into the SIM Center site headlessly with stored credentials, scrapes **all** upcoming events (current + next month), writes `web/events.json`. Loops forever on a configurable interval. |
| Display page | `web/` | Fullscreen dark-theme page: today's events (with a live **NOW** highlight), upcoming events grouped by day, clock, and a staleness warning. Re-fetches the JSON every 60 s — no page reloads. |
| Web server | `simsync-web.service` | `python3 -m http.server` on `localhost:8080` (browsers won't `fetch()` from `file://`). |
| Kiosk | `kiosk.sh` + `simsync-kiosk.service` | Chromium fullscreen kiosk: no UI, no crash bubbles, screen blanking off, cursor hidden. |
| Boot | `systemd/*.service` | Everything starts automatically on power-on. |

## Hardware / OS

- Raspberry Pi 3 or newer (4 recommended for Chromium)
- Raspberry Pi OS **with desktop** (the kiosk needs an X session)
- HDMI display

## Install

```bash
git clone <this repo>
cd <this repo>/pi-display   # or the repo root if this is the standalone repo
bash install.sh
```

The installer:

1. Installs Chromium, chromedriver, Python dependencies, and `unclutter`
2. Copies the project to `/home/pi/simsync-pi-display`
3. Installs and enables the three systemd services
4. Sets the Pi to boot to desktop with autologin

Then **edit your credentials** (the config file is `chmod 600`):

```bash
nano /home/pi/simsync-pi-display/config.json
```

```json
{
  "username": "YOUR_SIM_CENTER_USERNAME",
  "password": "YOUR_SIM_CENTER_PASSWORD",
  "scrape_interval_minutes": 15,
  "months_ahead": 2
}
```

Prefer not to keep the password in `config.json`? Put it in an env file
instead and uncomment the `EnvironmentFile=` line in
`simsync-scraper.service`:

```bash
# /home/pi/simsync-pi-display/credentials.env  (chmod 600)
SIMSYNC_USERNAME=yourname
SIMSYNC_PASSWORD=yourpassword
```

Finally:

```bash
sudo reboot
```

The Pi boots straight into the fullscreen schedule.

## Configuration reference (`config.json`)

| Key | Default | Meaning |
|---|---|---|
| `scrape_interval_minutes` | `15` | Minutes between scrapes |
| `months_ahead` | `2` | Calendar months to pull, starting with the current one |
| `fetch_event_details` | `true` | Also fetch each event's page for contact/staff names (slower) |
| `output_file` | `web/events.json` | Where the JSON lands |
| `chromedriver_path` | `/usr/bin/chromedriver` | From the `chromium-chromedriver` apt package |

Display tuning lives at the top of `web/app.js` (`REFRESH_SECONDS`,
`MAX_UPCOMING_EVENTS`, `STALE_AFTER_MINUTES`).

## Testing without a Pi / without credentials

Run one scrape cycle in the foreground:

```bash
python3 scraper.py --once
```

Preview the display page with sample data:

```bash
cd web && python3 -m http.server 8080
# open http://localhost:8080 — it renders whatever is in events.json
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Black screen on boot | Make sure the OS image includes the desktop and autologin is on (`sudo raspi-config` → Boot Options → Desktop Autologin) |
| "Waiting for first scrape…" forever | `journalctl -u simsync-scraper -f` — usually bad credentials or no network |
| Login fails | Check the credentials by logging into the SIM Center site manually in a browser |
| Chromium restore bar / crash bubble | Handled by `kiosk.sh`; if it persists, delete `~/.config/simsync-kiosk` |
| Screen goes to sleep | `kiosk.sh` disables DPMS; on newer Pi OS also check **Screen Blanking** in `raspi-config` |
| Stale-data warning on screen | The scraper hasn't written in over an hour — check its journal |

## Service management

```bash
sudo systemctl status simsync-scraper simsync-web simsync-kiosk
journalctl -u simsync-scraper -f     # live scraper logs
sudo systemctl restart simsync-kiosk # restart just the browser
```

## Security notes

- The web server binds to `127.0.0.1` only — the schedule is not exposed on
  the network.
- `config.json` / `credentials.env` are `chmod 600`; use a dedicated SIM
  Center account for the board if possible.
