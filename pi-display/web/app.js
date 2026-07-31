/* SIM Center display board.
   Reads events.json (written by scraper.py) and re-fetches it on an
   interval, so new data appears without ever reloading the page. */

const REFRESH_SECONDS = 60;       // how often to re-read events.json
const STALE_AFTER_MINUTES = 60;   // warn if the scraper hasn't written lately
const MAX_UPCOMING_EVENTS = 10;   // keep the upcoming column on-screen
const MAX_TODAY_EVENTS = 8;       // keep today's column on-screen

function pad(n) {
  return String(n).padStart(2, "0");
}

function todayISO() {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function formatDayHeader(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  return d.toLocaleDateString(undefined, {
    weekday: "long",
    month: "short",
    day: "numeric",
  });
}

function eventStatus(event) {
  // "now" while in progress, "done" once over, "future" otherwise.
  if (!event.start || !event.end) return "future";
  const now = new Date();
  const start = new Date(event.start);
  const end = new Date(event.end);
  if (now >= start && now <= end) return "now";
  if (now > end) return "done";
  return "future";
}

function renderEvent(event, { compact = false } = {}) {
  const status = eventStatus(event);
  const card = document.createElement("div");
  card.className = "event" + (compact ? " upcoming" : "");
  if (status === "now") card.classList.add("now");
  if (status === "done") card.classList.add("done");

  const top = document.createElement("div");
  top.className = "event-top";

  const name = document.createElement("div");
  name.className = "event-name";
  if (status === "now") {
    const badge = document.createElement("span");
    badge.className = "now-badge";
    badge.textContent = "NOW";
    name.appendChild(badge);
  }
  name.appendChild(document.createTextNode(event.name || "Untitled event"));

  const time = document.createElement("div");
  time.className = "event-time";
  time.textContent = event.time || "";

  top.appendChild(name);
  top.appendChild(time);
  card.appendChild(top);

  const meta = document.createElement("div");
  meta.className = "event-meta";
  const parts = [];
  if (event.rooms) parts.push({ text: event.rooms, cls: "rooms" });
  if (event.type) parts.push({ text: event.type });
  if (event.primary) parts.push({ text: "Staff: " + event.primary });
  if (event.contact) parts.push({ text: "Contact: " + event.contact });
  for (const part of parts) {
    const span = document.createElement("span");
    if (part.cls) span.className = part.cls;
    span.textContent = part.text;
    meta.appendChild(span);
  }
  if (parts.length) card.appendChild(meta);

  return card;
}

function renderOverflowNote(container, hiddenCount) {
  if (hiddenCount <= 0) return;
  const note = document.createElement("div");
  note.className = "overflow-note";
  note.textContent = `+ ${hiddenCount} more`;
  container.appendChild(note);
}

function renderEmpty(container, message) {
  const div = document.createElement("div");
  div.className = "empty";
  div.textContent = message;
  container.appendChild(div);
}

function render(data) {
  const today = todayISO();
  const events = (data.events || []).filter((e) => e.date >= today);

  const todayContainer = document.getElementById("today-events");
  const upcomingContainer = document.getElementById("upcoming-events");
  todayContainer.replaceChildren();
  upcomingContainer.replaceChildren();

  const allToday = events.filter((e) => e.date === today);
  // On a busy day, drop events that already finished before dropping
  // anything still to come.
  const todaysEvents =
    allToday.length > MAX_TODAY_EVENTS
      ? allToday
          .filter((e) => eventStatus(e) !== "done")
          .slice(0, MAX_TODAY_EVENTS)
      : allToday;

  const allUpcoming = events.filter((e) => e.date > today);
  const upcomingEvents = allUpcoming.slice(0, MAX_UPCOMING_EVENTS);

  if (todaysEvents.length === 0) {
    renderEmpty(todayContainer, "No simulations scheduled today");
  } else {
    for (const event of todaysEvents) {
      todayContainer.appendChild(renderEvent(event));
    }
    renderOverflowNote(todayContainer, allToday.length - todaysEvents.length);
  }

  if (upcomingEvents.length === 0) {
    renderEmpty(upcomingContainer, "No upcoming events");
  } else {
    let currentDay = null;
    for (const event of upcomingEvents) {
      if (event.date !== currentDay) {
        currentDay = event.date;
        const header = document.createElement("div");
        header.className = "day-header";
        header.textContent = formatDayHeader(event.date);
        upcomingContainer.appendChild(header);
      }
      upcomingContainer.appendChild(renderEvent(event, { compact: true }));
    }
    renderOverflowNote(
      upcomingContainer,
      allUpcoming.length - upcomingEvents.length
    );
  }

  // Freshness indicator
  const updated = document.getElementById("last-updated");
  const stale = document.getElementById("stale-warning");
  if (data.generated_at) {
    const generated = new Date(data.generated_at);
    updated.textContent =
      "Updated " +
      generated.toLocaleTimeString(undefined, {
        hour: "numeric",
        minute: "2-digit",
      });
    const ageMinutes = (Date.now() - generated.getTime()) / 60000;
    stale.classList.toggle("hidden", ageMinutes < STALE_AFTER_MINUTES);
  } else {
    updated.textContent = "";
  }
}

let lastGoodData = null;

async function refresh() {
  try {
    // Cache-buster so Chromium always reads the newest file.
    const response = await fetch("events.json?t=" + Date.now(), {
      cache: "no-store",
    });
    if (!response.ok) throw new Error("HTTP " + response.status);
    lastGoodData = await response.json();
    render(lastGoodData);
  } catch (err) {
    console.error("Failed to load events.json:", err);
    if (lastGoodData) {
      // Keep showing the last good data, but flag it as stale.
      document.getElementById("stale-warning").classList.remove("hidden");
    } else {
      document.getElementById("last-updated").textContent =
        "Waiting for first scrape…";
    }
  }
}

function tickClock() {
  const now = new Date();
  document.getElementById("clock").textContent = now.toLocaleTimeString(
    undefined,
    { hour: "numeric", minute: "2-digit" }
  );
  document.getElementById("date-line").textContent = now.toLocaleDateString(
    undefined,
    { weekday: "long", month: "long", day: "numeric", year: "numeric" }
  );
}

// Re-render every minute even without new data so NOW/done states and the
// day rollover at midnight stay correct.
setInterval(() => {
  tickClock();
  if (lastGoodData) render(lastGoodData);
}, 30 * 1000);

setInterval(refresh, REFRESH_SECONDS * 1000);

tickClock();
refresh();
