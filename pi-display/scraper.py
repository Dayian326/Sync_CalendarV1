#!/usr/bin/env python3
"""
SIM Center calendar scraper for the Raspberry Pi LED display board.

Derived from SimSync's sync_calendar.py, with the Outlook/win32com bridge
removed. Logs into the SIM Center website headlessly using stored
credentials, pulls ALL upcoming calendar events (not just one person's),
and writes them to a local JSON file that the display webpage reads.

Runs forever, re-scraping on a configurable interval.
"""

import argparse
import datetime
import json
import logging
import os
import re
import sys
import tempfile
import time

import requests
from bs4 import BeautifulSoup

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

log = logging.getLogger("simsync-scraper")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_CONFIG = {
    "login_url": "https://simcenter.uhmc.sunysb.edu/sims/htdocs/login.php",
    "calendar_base_url": "https://simcenter.uhmc.sunysb.edu/sims/htdocs/calendar.php",
    "site_root": "https://simcenter.uhmc.sunysb.edu/sims/htdocs/",
    "username": "",
    "password": "",
    # How often to re-scrape, in minutes.
    "scrape_interval_minutes": 15,
    # How many calendar months to pull, starting with the current one.
    "months_ahead": 2,
    # Fetch each event's detail page for contact/staff info. Slower but richer.
    "fetch_event_details": True,
    # Where the display webpage reads events from.
    "output_file": os.path.join(BASE_DIR, "web", "events.json"),
    # Path to chromedriver. On Raspberry Pi OS this comes from the
    # chromium-chromedriver package.
    "chromedriver_path": "/usr/bin/chromedriver",
    # Chromium binary. Raspberry Pi OS ships chromium-browser.
    "chromium_binary": "",
}


def load_config(path, require_credentials=True):
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(path):
        with open(path) as f:
            config.update(json.load(f))
    elif require_credentials:
        log.warning("Config file %s not found; using defaults.", path)

    # Environment variables win over the config file so credentials can be
    # kept out of it entirely (e.g. via a systemd EnvironmentFile).
    config["username"] = os.environ.get("SIMSYNC_USERNAME", config["username"])
    config["password"] = os.environ.get("SIMSYNC_PASSWORD", config["password"])

    if require_credentials and not (config["username"] and config["password"]):
        log.error(
            "No credentials. Set username/password in %s or export "
            "SIMSYNC_USERNAME / SIMSYNC_PASSWORD.", path
        )
        sys.exit(1)
    return config


def login_and_get_session(config):
    """Log in headlessly with stored credentials and hand the authenticated
    cookies to a requests.Session for fast scraping (same trick as SimSync,
    minus the human typing the password)."""
    log.info("Launching headless Chromium for login...")

    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_experimental_option("excludeSwitches", ["enable-logging"])
    if config["chromium_binary"]:
        options.binary_location = config["chromium_binary"]

    driver = webdriver.Chrome(
        service=Service(config["chromedriver_path"]), options=options
    )

    try:
        driver.set_page_load_timeout(60)
        driver.get(config["login_url"])

        wait = WebDriverWait(driver, 30)
        password_field = wait.until(
            lambda d: d.find_element(By.CSS_SELECTOR, "input[type='password']")
        )

        # The username field is the first visible text/email input on the form.
        username_field = None
        for selector in ("input[type='text']", "input[type='email']", "input:not([type])"):
            fields = driver.find_elements(By.CSS_SELECTOR, selector)
            visible = [f for f in fields if f.is_displayed()]
            if visible:
                username_field = visible[0]
                break
        if username_field is None:
            raise RuntimeError("Could not find a username field on the login page.")

        username_field.clear()
        username_field.send_keys(config["username"])
        password_field.clear()
        password_field.send_keys(config["password"])

        # Prefer an explicit submit button; fall back to submitting the form.
        submit = driver.find_elements(
            By.CSS_SELECTOR, "input[type='submit'], button[type='submit'], button"
        )
        if submit:
            submit[0].click()
        else:
            password_field.submit()

        # Successful login navigates away from login.php.
        WebDriverWait(driver, 30).until(
            lambda d: "login.php" not in d.current_url.lower()
        )
        log.info("Login succeeded; transferring cookies to requests session.")

        session = requests.Session()
        for cookie in driver.get_cookies():
            session.cookies.set(cookie["name"], cookie["value"])
        return session
    finally:
        driver.quit()


def is_logged_out(response):
    """Detect the session having expired: the site bounces us back to the
    login form."""
    return (
        "login.php" in response.url.lower()
        or 'type="password"' in response.text.lower()
    )


def month_strings(months_ahead):
    """Yield 'YYYY-MM' for the current month and the next months_ahead-1."""
    today = datetime.date.today()
    year, month = today.year, today.month
    for _ in range(max(1, months_ahead)):
        yield f"{year}-{month:02d}"
        month += 1
        if month > 12:
            month = 1
            year += 1


def parse_event_details(html):
    """Pull contact and staff assignments off an event detail page.
    Same sequential-text-walk approach as SimSync."""
    soup = BeautifulSoup(html, "html.parser")
    text_parts = list(soup.stripped_strings)

    contact = ""
    primary = ""
    secondary = ""
    for i, part in enumerate(text_parts):
        clean = part.strip()
        if clean == "Contact" and i + 1 < len(text_parts):
            contact = text_parts[i + 1].strip()
        elif clean.lower().startswith("primary -"):
            primary = clean.split("-", 1)[1].strip()
        elif clean.lower().startswith("secondary -"):
            secondary = clean.split("-", 1)[1].strip()
    return contact, primary, secondary


def parse_times(date_str, time_str):
    """Turn '8:30am - 12:00pm' on date_str into ISO start/end strings.
    Returns (start_iso, end_iso), either may be None if unparseable."""
    parts = time_str.split("-")
    if len(parts) != 2:
        return None, None
    try:
        start = datetime.datetime.strptime(
            f"{date_str} {parts[0].strip().upper()}", "%Y-%m-%d %I:%M%p"
        )
        end = datetime.datetime.strptime(
            f"{date_str} {parts[1].strip().upper()}", "%Y-%m-%d %I:%M%p"
        )
        return start.isoformat(), end.isoformat()
    except ValueError:
        log.warning("Could not parse time '%s' on %s", time_str, date_str)
        return None, None


def scrape_events(session, config):
    """Scrape all upcoming events across the configured month range."""
    today = datetime.date.today()
    site_root = config["site_root"]
    events = []
    seen_days = set()

    for ym in month_strings(config["months_ahead"]):
        calendar_url = f"{config['calendar_base_url']}?ym={ym}"
        log.info("Fetching calendar month %s", ym)
        cal_response = session.get(calendar_url, timeout=30)
        if is_logged_out(cal_response):
            raise PermissionError("Session expired while fetching calendar.")

        soup = BeautifulSoup(cal_response.text, "html.parser")
        day_links = soup.find_all("a", href=re.compile(r"detail\.php\?ymd="))
        day_urls = sorted(set(a.get("href") for a in day_links))

        for day_link in day_urls:
            date_match = re.search(r"ymd=(\d{4}-\d{2}-\d{2})", day_link)
            if not date_match:
                continue
            date_str = date_match.group(1)
            if date_str in seen_days:
                continue
            seen_days.add(date_str)

            # Only today and future days matter for the display board.
            if datetime.date.fromisoformat(date_str) < today:
                continue

            day_response = session.get(site_root + day_link, timeout=30)
            day_soup = BeautifulSoup(day_response.text, "html.parser")
            rows = day_soup.select("table.table-striped tbody tr")

            for row in rows:
                cols = row.find_all("td")
                if len(cols) < 6:
                    continue

                time_str = cols[0].get_text(strip=True)
                event_name = cols[1].get_text(strip=True)
                rooms = cols[2].get_text(separator=", ", strip=True)
                event_type = cols[3].get_text(strip=True)

                start_iso, end_iso = parse_times(date_str, time_str)

                event = {
                    "name": event_name,
                    "date": date_str,
                    "time": time_str,
                    "start": start_iso,
                    "end": end_iso,
                    "rooms": rooms,
                    "type": event_type,
                    "contact": "",
                    "primary": "",
                    "secondary": "",
                }

                details_link = cols[5].find(
                    "a", href=re.compile(r"view_event\.php\?eid=")
                )
                if details_link and config["fetch_event_details"]:
                    event_url = site_root + details_link["href"]
                    try:
                        event_response = session.get(event_url, timeout=30)
                        contact, primary, secondary = parse_event_details(
                            event_response.text
                        )
                        event["contact"] = contact
                        event["primary"] = primary
                        event["secondary"] = secondary
                    except requests.RequestException as exc:
                        log.warning("Detail fetch failed for %s: %s", event_name, exc)

                events.append(event)

    events.sort(key=lambda e: (e["date"], e["start"] or "9999"))
    return events


def write_events(events, output_file):
    """Write JSON atomically so the webpage never reads a half-written file."""
    payload = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "event_count": len(events),
        "events": events,
    }
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(output_file), suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, output_file)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    log.info("Wrote %d events to %s", len(events), output_file)


def sample_events():
    """Fake but realistic events for demoing the display without credentials
    or network access. Dates are generated relative to today so the board
    always looks current."""
    today = datetime.date.today()

    def at(day_offset, hour, minute):
        day = today + datetime.timedelta(days=day_offset)
        return datetime.datetime(day.year, day.month, day.day, hour, minute)

    def label(dt):
        return dt.strftime("%-I:%M%p").lower() if os.name != "nt" else dt.strftime("%I:%M%p").lower()

    # One event is deliberately in progress right now so the live "NOW"
    # highlight is visible whenever the demo is run.
    now = datetime.datetime.now()
    in_progress_start = now - datetime.timedelta(minutes=45)
    in_progress_end = now + datetime.timedelta(hours=2)

    raw = [
        (0, at(0, 8, 30), at(0, 12, 0), "SHH Ultrasound Skills", "Exam 13, Exam 14",
         "Hybrid Skills", "Dr. Patel", "Dayian Nadeem", "Jodi Mardenfeld"),
        (0, in_progress_start, in_progress_end, "Central Line Placement Sim", "Sim OR 2",
         "Simulation", "Dr. Lee", "A. Rivera", ""),
        (0, at(0, 15, 0), at(0, 17, 30), "Nursing Orientation Skills Lab", "Task Room 1, Task Room 2",
         "Skills Lab", "K. Moore", "Dayian Nadeem", ""),
        (1, at(1, 9, 0), at(1, 13, 0), "Airway Management Workshop", "Task Room 1",
         "Workshop", "Dr. Nguyen", "J. Chen", ""),
        (1, at(1, 14, 0), at(1, 16, 0), "PA Student OSCE", "Exam 1-8",
         "OSCE", "Dr. Alvarez", "M. Douglas", "S. Whitfield"),
        (3, at(3, 14, 0), at(3, 17, 0), "OB Emergency Drill", "L&D Sim Suite",
         "Team Training", "Dr. Okafor", "R. Feldman", ""),
        (5, at(5, 7, 30), at(5, 11, 30), "Code Blue Mock Response", "Sim Ward A",
         "Simulation", "Dr. Grant", "Dayian Nadeem", "T. Alvarez"),
    ]

    events = []
    for _, start, end, name, rooms, etype, contact, primary, secondary in raw:
        events.append({
            "name": name,
            "date": start.date().isoformat(),
            "time": f"{label(start)} - {label(end)}",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "rooms": rooms,
            "type": etype,
            "contact": contact,
            "primary": primary,
            "secondary": secondary,
        })
    events.sort(key=lambda e: (e["date"], e["start"] or "9999"))
    return events


def run_once(config, session=None):
    """One scrape cycle. Returns the (possibly new) session for reuse."""
    if session is None:
        session = login_and_get_session(config)
    try:
        events = scrape_events(session, config)
    except PermissionError:
        log.info("Session expired; logging in again.")
        session = login_and_get_session(config)
        events = scrape_events(session, config)
    write_events(events, config["output_file"])
    return session


def main():
    parser = argparse.ArgumentParser(description="SIM Center calendar scraper")
    parser.add_argument(
        "--config",
        default=os.path.join(BASE_DIR, "config.json"),
        help="Path to config JSON (default: config.json next to this script)",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Scrape once and exit instead of looping (useful for testing)",
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Write realistic sample events instead of scraping. No credentials "
             "or network needed - use this to preview the display.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    config = load_config(args.config, require_credentials=not args.demo)

    if args.demo:
        write_events(sample_events(), config["output_file"])
        log.info("Demo data written. To view the board: bash demo.sh")
        return

    interval = max(1, int(config["scrape_interval_minutes"])) * 60
    session = None

    while True:
        try:
            session = run_once(config, session)
        except Exception:
            log.exception("Scrape cycle failed; keeping last good events.json.")
            session = None  # force a fresh login next cycle
        if args.once:
            break
        log.info("Sleeping %d minutes.", interval // 60)
        time.sleep(interval)


if __name__ == "__main__":
    main()
