"use strict";
const $ = (s, root = document) => root.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, { method = "GET", body } = {}) {
  const opts = { method, headers: {} };
  if (body !== undefined || method !== "GET") {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body ?? {});
  }
  const r = await fetch(path, opts);
  if (r.status === 401) { location.href = "/"; throw new Error("Not logged in"); }
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw new Error((data && data.error) || `HTTP ${r.status}`);
  return data;
}

let flashTimer;
function flash(msg, isError = false) {
  const el = $("#flash");
  el.textContent = msg;
  el.className = isError ? "error" : "";
  el.hidden = false;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => (el.hidden = true), isError ? 12000 : 4000);
}
const run = (fn) => async (...a) => { try { await fn(...a); } catch (e) { flash(e.message, true); } };

/* ---------------- 1. Facebook connection ---------------- */
async function loadStatus() {
  const s = await api("/api/facebook/status");
  const item = (cls, html) => `<div class="${cls}">${html}</div>`;
  const yes = (b) => (b ? "ok" : "bad");
  let h = "";
  h += item(yes(s.appIdSet), `App ID in .env (<code>META_APP_ID</code>)${s.appIdSet ? `: ${esc(s.appId)}` : ""}`);
  h += item(yes(s.appSecretSet), "App secret in .env (<code>META_APP_SECRET</code>)");
  h += item(yes(s.verifyTokenSet), "Webhook verify token in .env (<code>WEBHOOK_VERIFY_TOKEN</code>)");
  h += item(s.publicBaseUrl.startsWith("https://") ? "ok" : "warn",
    s.publicBaseUrl ? `Public URL: <code>${esc(s.publicBaseUrl)}</code>` : "Public https URL not set (<code>PUBLIC_BASE_URL</code>) — needed for webhooks");
  h += item("warn", `OAuth redirect URI to allow in the app: <code>${esc(s.redirectUri)}</code>`);
  h += item(s.page ? "ok" : "bad", s.page
    ? `Page: <b>${esc(s.page.name || s.page.id)}</b> (${esc(s.page.id)})${s.page.source === "env" ? " — from .env" : ""}${s.userName ? `, connected by ${esc(s.userName)}` : ""}`
    : "No page connected — click “Connect with Facebook”");
  if (s.page) h += item(s.pageSubscribed === null ? "warn" : yes(s.pageSubscribed),
    s.pageSubscribed ? "Page is subscribed to comment (feed) webhooks" : "Page is not subscribed to comments — click “Subscribe page to comments”");
  if (s.appWebhook) {
    const ok = s.appWebhook.active && s.appWebhook.fields.includes("feed");
    h += item(ok ? "ok" : "warn", `App webhook: <code>${esc(s.appWebhook.callbackUrl)}</code>, fields: ${esc(s.appWebhook.fields.join(", ") || "none")}`);
  } else if (s.appIdSet && s.appSecretSet) {
    h += item("bad", `App webhook for Page objects is not registered — click “Register webhook in the app” (callback <code>${esc(s.callbackUrl)}</code>)`);
  }
  s.errors.forEach((e) => (h += item("bad", esc(e))));
  $("#fb-status").innerHTML = h;

  $("#fb-dashboard").href = s.appIdSet ? `https://developers.facebook.com/apps/${encodeURIComponent(s.appId)}/` : "https://developers.facebook.com/apps/";
  $("#fb-subscribe").disabled = !s.page;
  $("#fb-disconnect").disabled = !s.page && !s.pendingPages.length;
  $("#fb-register").disabled = !(s.appIdSet && s.appSecretSet);

  const choose = s.pendingPages.length > 1 || (s.pendingPages.length && !s.page);
  $("#fb-choose").hidden = !choose;
  $("#fb-pages").innerHTML = s.pendingPages.map((p) =>
    `<option value="${esc(p.id)}" ${s.page && s.page.id === p.id ? "selected" : ""}>${esc(p.name)} (${esc(p.id)})</option>`).join("");
}

$("#fb-pick").onclick = run(async () => {
  const p = await api("/api/facebook/page", { method: "POST", body: { pageId: $("#fb-pages").value } });
  flash(`Connected to ${p.name}`);
  await loadStatus();
});
$("#fb-subscribe").onclick = run(async () => {
  await api("/api/facebook/subscribe", { method: "POST" });
  flash("Page subscribed to comment webhooks");
  await loadStatus();
});
$("#fb-register").onclick = run(async () => {
  await api("/api/facebook/register-webhook", { method: "POST" });
  flash("Webhook registered in the app");
  await loadStatus();
});
$("#fb-disconnect").onclick = run(async () => {
  if (!confirm("Disconnect the page from the bot?")) return;
  const unsubscribe = confirm("Also remove the app from the page on Facebook (stop webhooks)?");
  await api("/api/facebook/disconnect", { method: "POST", body: { unsubscribe } });
  flash("Disconnected");
  await loadStatus();
});

/* ---------------- 2. Mode / settings ---------------- */
let settings = {};
async function loadSettings() {
  settings = await api("/api/bot/settings");
  document.querySelectorAll("input[name=mode]").forEach((r) => (r.checked = r.value === settings.mode));
  $("#ai-enabled").checked = settings.aiEnabled;
}
document.querySelectorAll("input[name=mode]").forEach((r) => (r.onchange = run(async () => {
  if (r.value === "live" && !confirm("Live mode sends Messenger messages to people who comment. Continue?")) { await loadSettings(); return; }
  settings = await api("/api/bot/settings", { method: "PUT", body: { mode: r.value } });
  flash(`Mode: ${settings.mode}`);
})));
$("#ai-enabled").onchange = run(async () => {
  settings = await api("/api/bot/settings", { method: "PUT", body: { aiEnabled: $("#ai-enabled").checked } });
  flash(settings.aiEnabled ? "AI fallback on" : "AI fallback off");
});
$("#ai-active").onchange = run(async () => {
  settings = await api("/api/bot/settings", { method: "PUT", body: { aiProfileId: $("#ai-active").value || null } });
  flash("AI connection selected");
});

/* ---------------- 3. Rules ---------------- */
let rules = [];
function ruleRow(r) {
  const tr = document.createElement("tr");
  tr.dataset.id = r.id ?? "";
  tr.innerHTML = `
    <td class="move"><button class="up" title="Up">↑</button><button class="down" title="Down">↓</button></td>
    <td><textarea name="include_words" placeholder="price, cost, how much">${esc(r.include_words)}</textarea></td>
    <td><select name="include_mode"><option value="any">Any</option><option value="all">All</option></select></td>
    <td><textarea name="exclude_words" placeholder="spam, job">${esc(r.exclude_words)}</textarea></td>
    <td><textarea name="response" placeholder="Hi {first_name}! …" required>${esc(r.response)}</textarea></td>
    <td><input type="checkbox" name="enabled" ${r.enabled ? "checked" : ""}></td>
    <td><button class="save primary small" hidden>Save</button> <button class="del small danger" title="Delete">✕</button></td>`;
  $("select", tr).value = r.include_mode || "any";
  const dirty = () => { tr.classList.add("dirty"); $(".save", tr).hidden = false; };
  tr.querySelectorAll("textarea, select").forEach((el) => (el.oninput = dirty));
  $("input[name=enabled]", tr).onchange = r.id ? run(async () => { await saveRule(tr); }) : dirty;
  $(".save", tr).onclick = run(() => saveRule(tr));
  $(".del", tr).onclick = run(async () => {
    if (tr.dataset.id) {
      if (!confirm("Delete this rule?")) return;
      await api(`/api/bot/rules/${tr.dataset.id}`, { method: "DELETE" });
    }
    tr.remove();
  });
  $(".up", tr).onclick = run(() => move(tr, -1));
  $(".down", tr).onclick = run(() => move(tr, 1));
  return tr;
}
async function saveRule(tr) {
  const body = {
    include_words: $("[name=include_words]", tr).value,
    include_mode: $("[name=include_mode]", tr).value,
    exclude_words: $("[name=exclude_words]", tr).value,
    response: $("[name=response]", tr).value,
    enabled: $("[name=enabled]", tr).checked,
  };
  if (!body.response.trim()) throw new Error("Response is required");
  const saved = tr.dataset.id
    ? await api(`/api/bot/rules/${tr.dataset.id}`, { method: "PUT", body })
    : await api("/api/bot/rules", { method: "POST", body });
  tr.dataset.id = saved.id;
  tr.classList.remove("dirty");
  $(".save", tr).hidden = true;
  $("input[name=enabled]", tr).onchange = run(() => saveRule(tr));
  flash("Rule saved");
}
async function move(tr, dir) {
  const sib = dir < 0 ? tr.previousElementSibling : tr.nextElementSibling;
  if (!sib) return;
  dir < 0 ? sib.before(tr) : sib.after(tr);
  const ids = [...$("#rules tbody").children].map((r) => r.dataset.id).filter(Boolean);
  await api("/api/bot/rules/reorder", { method: "POST", body: { ids } });
}
async function loadRules() {
  rules = await api("/api/bot/rules");
  const tb = $("#rules tbody");
  tb.innerHTML = "";
  rules.forEach((r) => tb.append(ruleRow(r)));
}
$("#rule-add").onclick = () => {
  const tr = ruleRow({ include_words: "", include_mode: "any", exclude_words: "", response: "", enabled: 1 });
  $("#rules tbody").append(tr);
  tr.classList.add("dirty");
  $(".save", tr).hidden = false;
  $("textarea", tr).focus();
};

/* ---------------- 4. AI ---------------- */
let aiData = { profiles: [], presets: {} };
let selectedProfile = null;
const form = $("#ai-form");
const F = form.elements; // form fields by name

async function loadAI() {
  aiData = await api("/api/bot/ai");
  $("#ai-preset").innerHTML = Object.entries(aiData.presets).map(([k, p]) => `<option value="${esc(k)}">${esc(p.label)}</option>`).join("");
  $("#ai-list").innerHTML = aiData.profiles.length
    ? aiData.profiles.map((p) => `<li data-id="${p.id}" class="${selectedProfile === p.id ? "sel" : ""}">
        <span>${esc(p.name)}</span><span class="meta">${esc(p.config.engine)} · ${esc(p.config.model || "")}</span></li>`).join("")
    : `<li class="empty">No connections yet</li>`;
  $("#ai-list").querySelectorAll("li[data-id]").forEach((li) => (li.onclick = () => editProfile(+li.dataset.id)));
  $("#ai-active").innerHTML = `<option value="">(none)</option>` + aiData.profiles
    .map((p) => `<option value="${p.id}" ${String(settings.aiProfileId) === String(p.id) ? "selected" : ""}>${esc(p.name)}</option>`).join("");
}

function fillForm(id, name, cfg) {
  form.hidden = false;
  F.id.value = id ?? "";
  F.name.value = name;
  F.engine.value = cfg.engine || "http";
  F.model.value = cfg.model || "";
  F.api_key.value = cfg.api_key || "";
  $("#key-hint").textContent = cfg.api_key_set ? "A key is stored. Leave empty to keep it, or type a new one." :
    "Tip: write ${ANTHROPIC_API_KEY} (or another variable name) to read the key from .env.";
  F.effort.value = cfg.effort || "";
  F.max_tokens.value = cfg.max_tokens || "";
  F.fallback.checked = cfg.fallback !== false;
  F.url.value = cfg.url || "";
  F.headers.value = JSON.stringify(cfg.headers || {}, null, 2);
  F.body.value = JSON.stringify(cfg.body || {}, null, 2);
  F.response_path.value = cfg.response_path || "";
  F.timeout.value = cfg.timeout || 60;
  $("#ai-delete").hidden = !id;
  $("#ai-test").hidden = !id;
  $("#ai-test-out").hidden = true;
  showEngine();
}
function showEngine() {
  form.querySelectorAll(".eng").forEach((d) => (d.hidden = !d.classList.contains(F.engine.value)));
}
F.engine.onchange = showEngine;

function editProfile(id) {
  const p = aiData.profiles.find((x) => x.id === id);
  if (!p) return;
  selectedProfile = id;
  $("#ai-list").querySelectorAll("li").forEach((li) => li.classList.toggle("sel", +li.dataset.id === id));
  fillForm(p.id, p.name, p.config);
}
$("#ai-new").onclick = () => {
  const key = $("#ai-preset").value;
  const preset = aiData.presets[key];
  selectedProfile = null;
  $("#ai-list").querySelectorAll("li").forEach((li) => li.classList.remove("sel"));
  fillForm(null, preset.label.split(" (")[0], structuredClone(preset.config));
  F.name.focus();
};

form.onsubmit = run(async (e) => {
  e.preventDefault();
  const engine = F.engine.value;
  const config = { engine, model: F.model.value.trim(), api_key: F.api_key.value.trim(), timeout: +F.timeout.value || 60 };
  if (engine === "anthropic") {
    Object.assign(config, { effort: F.effort.value, max_tokens: +F.max_tokens.value || 16000, fallback: F.fallback.checked });
  } else {
    let headers, body;
    try { headers = JSON.parse(F.headers.value || "{}"); } catch { throw new Error("Headers: invalid JSON"); }
    try { body = JSON.parse(F.body.value || "{}"); } catch { throw new Error("Body: invalid JSON"); }
    Object.assign(config, { url: F.url.value.trim(), headers, body, response_path: F.response_path.value.trim(),
      max_tokens: +F.max_tokens.value || 1024 });
  }
  const saved = await api("/api/bot/ai/profiles", { method: "POST", body: { id: F.id.value ? +F.id.value : null, name: F.name.value.trim(), config } });
  selectedProfile = saved.id;
  if (!settings.aiProfileId) settings = await api("/api/bot/settings", { method: "PUT", body: { aiProfileId: saved.id } });
  await loadAI();
  editProfile(saved.id);
  flash("AI connection saved");
});
$("#ai-delete").onclick = run(async () => {
  if (!confirm("Delete this AI connection?")) return;
  await api(`/api/bot/ai/profiles/${F.id.value}`, { method: "DELETE" });
  form.hidden = true;
  selectedProfile = null;
  settings = await api("/api/bot/settings");
  await loadAI();
});
$("#ai-test").onclick = run(async () => {
  const out = $("#ai-test-out");
  const message = prompt("Test comment:", "Hello! How much does it cost?");
  if (message === null) return;
  out.hidden = false;
  out.textContent = "Asking the AI…";
  try {
    const r = await api(`/api/bot/ai/profiles/${F.id.value}/test`, { method: "POST", body: { message } });
    out.textContent = r.noReply ? "(AI answered NO_REPLY — nothing would be sent)" : r.reply;
  } catch (e) {
    out.textContent = "Error: " + e.message;
  }
});

async function loadAIRules() {
  const r = await api("/api/bot/ai/rules");
  $("#ai-rules").value = r.text;
  $("#rules-file").textContent = r.file.split(/[\\/]/).pop();
}
$("#ai-rules-save").onclick = run(async () => {
  await api("/api/bot/ai/rules", { method: "PUT", body: { text: $("#ai-rules").value } });
  flash("AI rules saved");
});

/* ---------------- 5. Test ---------------- */
$("#test-run").onclick = run(async () => {
  const out = $("#test-out");
  out.hidden = false;
  out.textContent = "Checking…";
  const r = await api("/api/bot/test", { method: "POST", body: { message: $("#test-msg").value, userName: $("#test-name").value } });
  const src = r.source === "rule" ? `Rule #${r.rule_id}` : r.source === "ai" ? "AI" : "Nothing matched";
  out.textContent = `${src}\n\n${r.reply ?? "(no reply)"}${r.error ? `\n\n${r.error}` : ""}`;
});
$("#test-msg").onkeydown = (e) => { if (e.key === "Enter") $("#test-run").click(); };

/* ---------------- 6. Log ---------------- */
async function loadLog() {
  const rows = await api("/api/bot/log");
  $("#log tbody").innerHTML = rows.length ? rows.map((r) => `<tr>
      <td>${esc((r.created_at || "").replace("T", " ").replace("+00:00", ""))}</td>
      <td>${esc(r.from_name || r.from_id || "")}</td>
      <td>${esc(r.message)}</td>
      <td>${esc(r.source === "rule" ? `rule #${r.rule_id}` : r.source || "")}</td>
      <td>${esc(r.reply || "")}</td>
      <td class="status-${esc(r.status)}" title="${esc(r.detail || "")}">${esc(r.status)}${r.detail ? `<br><small>${esc(r.detail)}</small>` : ""}</td>
    </tr>`).join("") : `<tr><td colspan="6" class="hint">No comments yet</td></tr>`;
}
$("#log-refresh").onclick = run(loadLog);

/* ---------------- init ---------------- */
(async () => {
  const q = new URLSearchParams(location.search);
  if (q.get("error")) flash("Facebook: " + q.get("error"), true);
  else if (q.has("connected")) flash("Facebook page connected and subscribed");
  else if (q.has("choose")) flash("Choose the page below");
  if ([...q.keys()].length) history.replaceState(null, "", location.pathname);
  await run(loadSettings)();
  await Promise.all([run(loadStatus)(), run(loadRules)(), run(loadAI)(), run(loadAIRules)(), run(loadLog)()]);
})();
