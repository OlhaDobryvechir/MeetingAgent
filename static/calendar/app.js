const $ = (s) => document.querySelector(s);
const monthSel = $("#month"), yearInp = $("#year"), calSel = $("#calendar");
const grid = $("#grid"), statusEl = $("#status"), tpl = $("#day-tpl");
let calendars = [];

const MONTHS = Array.from({ length: 12 }, (_, i) =>
  new Date(2000, i, 1).toLocaleString(undefined, { month: "long" }));
MONTHS.forEach((m, i) => monthSel.add(new Option(m, i + 1)));

function setStatus(msg, isError = false) {
  statusEl.textContent = msg || "";
  statusEl.className = isError ? "error" : "";
}

async function api(url, opts = {}) {
  const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  if (res.status === 401) { location.href = "/"; throw new Error("Not logged in"); }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function setMonth(y, m) {
  if (m < 1) { m = 12; y--; } else if (m > 12) { m = 1; y++; }
  monthSel.value = m; yearInp.value = y;
  load();
}

function currentCal() { return calendars.find((c) => c.id === calSel.value); }

async function loadCalendars() {
  calendars = await api("/api/calendars");
  calSel.innerHTML = "";
  calendars.forEach((c) => calSel.add(new Option(c.summary + (c.primary ? " (primary)" : ""), c.id)));
}

async function load() {
  const y = +yearInp.value, m = +monthSel.value;
  if (!y || !m) return;
  setStatus("Loading…");
  try {
    const data = await api(`/api/events?year=${y}&month=${m}&calendarId=${encodeURIComponent(calSel.value)}`);
    render(data);
    setStatus(`Time zone: ${data.timeZone}`);
  } catch (e) {
    setStatus("Error: " + e.message, true);
  }
}

function render(data) {
  const cal = currentCal();
  const writable = !cal || ["owner", "writer"].includes(cal.accessRole);
  grid.className = writable ? "" : "readonly";
  grid.style.setProperty("--cal-color", cal?.color || "");
  grid.innerHTML = "";
  const todayIso = new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD local

  for (const [iso, events] of Object.entries(data.days)) {
    const node = tpl.content.firstElementChild.cloneNode(true);
    const d = new Date(iso + "T00:00:00");
    node.querySelector(".num").textContent = d.getDate();
    node.querySelector(".wd").textContent = d.toLocaleString(undefined, { weekday: "short" });
    if (iso === todayIso) node.classList.add("today");
    if (d.getDay() === 0 || d.getDay() === 6) node.classList.add("weekend");

    const ul = node.querySelector(".events");
    if (!events.length) {
      ul.innerHTML = '<li class="empty">No events</li>';
    }
    for (const ev of events) {
      const li = document.createElement("li");
      const txt = document.createElement("div");
      txt.className = "txt";
      const time = document.createElement("span");
      time.className = "time";
      time.textContent = ev.allDay ? "All day" : `${ev.start} – ${ev.end}`;
      const title = ev.htmlLink ? Object.assign(document.createElement("a"), { href: ev.htmlLink, target: "_blank" }) : document.createElement("span");
      title.textContent = ev.summary;
      title.title = ev.description || "";
      txt.append(time, title);
      const del = document.createElement("button");
      del.className = "del"; del.textContent = "×"; del.title = "Delete event";
      del.onclick = () => removeEvent(ev, del);
      li.append(txt, del);
      ul.append(li);
    }

    node.querySelector(".add").onsubmit = (e) => addEvent(e, iso);
    grid.append(node);
  }
}

async function addEvent(e, iso) {
  e.preventDefault();
  const f = e.target;
  const body = {
    calendarId: calSel.value, date: iso,
    summary: f.summary.value.trim(),
    start: f.start.value || null, end: f.end.value || null,
  };
  if (!body.summary) return;
  f.querySelector("button").disabled = true;
  try {
    await api("/api/events", { method: "POST", body: JSON.stringify(body) });
    await load();
  } catch (err) {
    setStatus("Could not add event: " + err.message, true);
    f.querySelector("button").disabled = false;
  }
}

async function removeEvent(ev, btn) {
  const what = ev.recurring ? `this occurrence of "${ev.summary}"` : `"${ev.summary}"`;
  if (btn.dataset.confirm !== "1") {          // two-click confirmation
    btn.dataset.confirm = "1"; btn.textContent = "Delete?";
    setTimeout(() => { btn.dataset.confirm = ""; btn.textContent = "×"; }, 3000);
    setStatus(`Click again to delete ${what}`);
    return;
  }
  btn.disabled = true;
  try {
    await api(`/api/events/${encodeURIComponent(ev.id)}?calendarId=${encodeURIComponent(calSel.value)}`, { method: "DELETE" });
    await load();
  } catch (err) {
    setStatus("Could not delete event: " + err.message, true);
    btn.disabled = false;
  }
}

$("#prev").onclick = () => setMonth(+yearInp.value, +monthSel.value - 1);
$("#next").onclick = () => setMonth(+yearInp.value, +monthSel.value + 1);
$("#today").onclick = () => { const t = new Date(); setMonth(t.getFullYear(), t.getMonth() + 1); };
monthSel.onchange = load;
yearInp.onchange = load;
calSel.onchange = load;

(async () => {
  const t = new Date();
  monthSel.value = t.getMonth() + 1; yearInp.value = t.getFullYear();
  try { await loadCalendars(); } catch (e) { setStatus("Could not load calendars: " + e.message, true); }
  load();
})();
