# SIM Center Event Display

A Raspberry Pi plugged into a TV or monitor that shows the SIM Center's
schedule — today's sessions and what's coming up — updating itself all day
with nobody touching it. Power it on and it works; power it off and back on
and it works again.

Built from the calendar-reading logic in
[SimSync](https://github.com/Dayian326/SimSync), with the Windows-only
Outlook integration removed since a Pi runs Linux.

---

## See it working in 30 seconds

You don't need a Raspberry Pi, the SIM Center login, or even internet to see
what this looks like. On any computer with Python 3:

```bash
git clone -b main https://github.com/Dayian326/EventDisplay.git
cd EventDisplay
bash demo.sh
```

Your browser opens with the board filled with realistic sample events. Press
**F11** for fullscreen to see it the way it would look on the wall.

> **Note on `-b main`:** this repo's default branch is currently an unrelated
> leftover branch (`claude/excel-text-transfer-b3123l`), so `-b main` is what
> gets you this project. To drop it, set the default branch to `main` under
> **Settings → Branches** on GitHub, and plain `git clone` will work.

The sample data is fake, generated fresh each run so the dates always look
current, and one session is always shown in progress so you can see the live
green **NOW** highlight.

---

## What it actually does

```
   SIM Center website
          │
          │  logs in and reads the calendar every 15 minutes
          ▼
     scraper.py
          │
          │  writes what it found to a file
          ▼
   web/events.json  ──────►  the display page  ──────►  TV over HDMI
                              (re-reads the file
                               once a minute)
```

The design point worth knowing: **the scraper and the display don't talk to
each other.** The scraper's only job is to keep one file up to date. The
display's only job is to read that file. They're completely independent.

That's what makes it reliable. If the SIM Center site goes down, or the
network drops, or the login breaks, the scraper fails quietly and the board
keeps showing the last schedule it successfully retrieved. It never goes
blank and it never shows half-written data. When the site comes back, the
next cycle picks up where it left off — no one has to restart anything.

### What's on screen

- **Today** — every session scheduled today, with the one happening right now
  highlighted in green and labeled **NOW**. Finished sessions dim out.
- **Upcoming** — the next couple weeks, grouped by day.
- Each session shows its time, rooms, type, assigned staff, and contact.
- A live clock and date in the header.
- A quiet "updated at" stamp, which turns into a visible warning if the data
  ever gets more than an hour stale — so a silent failure can't masquerade as
  a normal day.
- If a day is busier than fits on screen, it shows the sessions still to come
  and notes "+ 6 more" rather than silently cutting them off.

---

## The files

| File | What it's for |
|---|---|
| `scraper.py` | Logs into the SIM Center site and reads the calendar. Runs forever, re-checking every 15 minutes. |
| `web/index.html`, `style.css`, `app.js` | The display page itself. |
| `demo.sh` | Runs the whole thing with fake data so you can see it. |
| `install.sh` | Sets everything up on the Pi. Run once. |
| `kiosk.sh` | Launches the browser fullscreen with no browser UI showing. |
| `systemd/*.template` | Tells the Pi to start everything automatically at boot. |
| `config.example.json` | Template for settings. Copied to `config.json` on install. |

---

## Setting it up on the Pi

**You need:** a Raspberry Pi (3 or newer; a 4 is smoother), a microSD card
with **Raspberry Pi OS with desktop**, and an HDMI display.

```bash
git clone -b main https://github.com/Dayian326/EventDisplay.git
cd EventDisplay
bash install.sh
```

The installer handles the software (browser, driver, Python packages), sets
up the three background services, and turns on auto-login so the Pi boots
straight to the desktop without anyone typing a password.

Then add the SIM Center login:

```bash
nano config.json
```

Fill in `username` and `password`, save with `Ctrl+O` → `Enter` → `Ctrl+X`.

Test it before rebooting:

```bash
python3 scraper.py --once
```

If that prints `Wrote 23 events to ...`, the login works. Then:

```bash
sudo reboot
```

From now on the Pi boots straight into the fullscreen board. Nothing to click.

---

## Settings

Everything lives in `config.json`:

| Setting | Default | What it does |
|---|---|---|
| `username` / `password` | — | SIM Center login |
| `scrape_interval_minutes` | `15` | How often to re-check the calendar |
| `months_ahead` | `2` | How far ahead to read (this month + next) |
| `fetch_event_details` | `true` | Also pull staff/contact names. Slower but more useful on screen. |
| `chromedriver_path` | auto-detected | Set for you by the installer |

Display settings are at the top of `web/app.js` — how often it re-reads the
file, how many events each column shows, when to warn about stale data.

---

## Keeping the password safe

- `config.json` is **not** in git and never will be — it's in `.gitignore`,
  along with `credentials.env` and the scraped `events.json`. Nothing with
  real names, schedules, or credentials gets published to GitHub.
- The installer sets `config.json` to `chmod 600`, so only your user account
  on the Pi can read it.
- If you'd rather not keep the password in a config file at all, put it in
  `credentials.env` instead and uncomment the `EnvironmentFile=` line in
  `systemd/simsync-scraper.service.template`:
  ```
  SIMSYNC_USERNAME=yourname
  SIMSYNC_PASSWORD=yourpassword
  ```
- The web server binds to `127.0.0.1` only — the schedule is served to the
  Pi's own browser and is **not reachable from anywhere else on the network**.
- Worth asking about before rollout: use a dedicated low-privilege SIM Center
  account for the board rather than a personal one, so a wall display isn't
  tied to any individual's credentials.

---

## Running it day to day

```bash
# is everything alive?
sudo systemctl status simsync-scraper simsync-web simsync-kiosk

# watch the scraper work in real time
journalctl -u simsync-scraper -f

# force a refresh right now
sudo systemctl restart simsync-scraper

# restart just the browser (e.g. screen looks wrong)
sudo systemctl restart simsync-kiosk
```

## If something's wrong

| What you see | What to do |
|---|---|
| Screen stuck on "Waiting for first scrape…" | `journalctl -u simsync-scraper -f` — almost always wrong credentials or no network |
| Yellow "data may be out of date" warning | The scraper hasn't succeeded in over an hour; check its log |
| Black screen after boot | Needs the **desktop** version of Pi OS with auto-login: `sudo raspi-config` → System Options → Boot / Auto Login → Desktop Autologin |
| Login fails | Confirm the same username/password works by logging into the SIM Center site by hand in a browser |
| Screen goes to sleep | `kiosk.sh` disables blanking; also check `sudo raspi-config` → Display Options → Screen Blanking → off |
| Browser shows a "restore pages" bar | `kiosk.sh` clears this automatically; if it sticks, delete `~/.config/simsync-kiosk` |

---

## Status

The calendar reading, the display, the kiosk browser, and the boot-time
startup are all built and working. The one piece not yet verified against
the real site is the automatic login — it was written from SimSync's existing
login code but hasn't been run against the live SIM Center site with real
credentials. Run `python3 scraper.py --once` as the first step on the Pi to
confirm it; if the site's login form is laid out unusually, that's the only
part likely to need a small adjustment.
