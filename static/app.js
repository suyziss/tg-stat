const $ = (id) => document.getElementById(id);
let selectedDays = 30;

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Request failed.");
  return data;
}
function message(text, error = false) {
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
}
function showAuth(stage) {
  $("auth-panel").classList.remove("hidden");
  $("dashboard").classList.add("hidden");
  $("phone-form").classList.toggle("hidden", stage !== "phone");
  $("code-form").classList.toggle("hidden", stage !== "code");
  $("password-form").classList.toggle("hidden", stage !== "password");
  $("auth-step").textContent = stage === "phone" ? "STEP 01 / 02" : "STEP 02 / 02";
}
function number(value) { return new Intl.NumberFormat().format(value || 0); }
function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}
function setBusy(form, busy) {
  const button = form.querySelector("button[type=submit]");
  if (button) { button.disabled = busy; button.setAttribute("aria-busy", String(busy)); }
}
async function withBusy(form, task) {
  setBusy(form, true);
  try { await task(); } finally { setBusy(form, false); }
}
async function loadStats() {
  const data = await api("/api/stats?days=" + selectedDays);
  $("welcome").textContent = "Activity overview";
  $("account-label").textContent = (data.profile.name || "Telegram account") + (data.profile.username ? " · @" + data.profile.username : "");
  $("total-messages").textContent = number(data.summary.messages);
  $("sent-messages").textContent = number(data.summary.outgoing);
  $("received-messages").textContent = number(data.summary.incoming);
  $("active-chats").textContent = number(data.summary.active_chats);
  const max = Math.max(1, ...data.activity.map(x => x.count));
  $("chart").innerHTML = data.activity.map(item => {
    const height = item.count ? Math.max(3, item.count / max * 100) : 1;
    const label = new Date(item.date + "T12:00:00").toLocaleDateString(undefined, {month:"short",day:"numeric"});
    return '<div class="bar-wrap" data-tip="' + label + ': ' + number(item.count) + '" style="--bar-height:' + height + '%" aria-label="' + label + ': ' + item.count + ' messages"><div class="bar" style="height:' + height + '%"></div></div>';
  }).join("");
  const chats = data.top_chats || [];
  const maxChat = Math.max(1, ...chats.map(x => x.count));
  $("top-chats").innerHTML = chats.length ? chats.map(chat =>
    '<div class="chat-row"><span class="chat-name" title="' + escapeHtml(chat.title) + '">' + escapeHtml(chat.title) + '</span><span class="chat-count">' + number(chat.count) + '</span><div class="track"><span style="width:' + (chat.count / maxChat * 100) + '%"></span></div></div>'
  ).join("") : '<p class="muted">No messages were found in this period.</p>';
  $("updated-at").textContent = "Updated " + new Date(data.generated_at).toLocaleString() + " · " + selectedDays + "-day period";
}
async function refreshStatus() {
  try {
    const data = await api("/api/status");
    $("connection").textContent = data.authorized ? "Telegram connected" : (data.configured ? "Not connected" : "Setup required");
    if (data.authorized) {
      $("auth-panel").classList.add("hidden");
      $("dashboard").classList.remove("hidden");
      await loadStats();
    } else {
      showAuth("phone");
      if (!data.configured) message("Add TG_API_ID and TG_API_HASH to .env, then restart the server.", true);
    }
  } catch (error) { message(error.message, true); }
}
$("phone-form").addEventListener("submit", event => {
  event.preventDefault();
  withBusy(event.currentTarget, async () => {
    try {
      await api("/api/auth/send-code", {method:"POST",body:JSON.stringify({phone:$("phone").value})});
      showAuth("code"); message("Code requested. Check Telegram or SMS.");
    } catch (error) { message(error.message, true); }
  });
});
$("code-form").addEventListener("submit", event => {
  event.preventDefault();
  withBusy(event.currentTarget, async () => {
    try {
      const data = await api("/api/auth/verify", {method:"POST",body:JSON.stringify({code:$("code").value})});
      if (data.password_required) { showAuth("password"); message("Enter your Telegram 2-step verification password."); }
      else await refreshStatus();
    } catch (error) { message(error.message, true); }
  });
});
$("password-form").addEventListener("submit", event => {
  event.preventDefault();
  withBusy(event.currentTarget, async () => {
    try {
      await api("/api/auth/password", {method:"POST",body:JSON.stringify({password:$("password").value})});
      $("password").value = "";
      await refreshStatus();
    } catch (error) { message(error.message, true); }
  });
});
document.querySelectorAll("[data-days]").forEach(button => button.addEventListener("click", async () => {
  selectedDays = Number(button.dataset.days);
  document.querySelectorAll("[data-days]").forEach(item => item.classList.toggle("selected", item === button));
  try { await loadStats(); } catch (error) { message(error.message, true); }
}));
$("logout").addEventListener("click", async () => {
  if (!confirm("Disconnect this Telegram session on this device?")) return;
  try { await api("/api/logout", {method:"POST"}); $("connection").textContent = "Not connected"; showAuth("phone"); }
  catch (error) { message(error.message, true); }
});
const savedTheme = (() => { try { return localStorage.getItem("tg-stats-theme"); } catch { return null; } })();
if (savedTheme === "dark" || (!savedTheme && window.matchMedia?.("(prefers-color-scheme: dark)").matches)) document.body.classList.add("dark");
$("theme-toggle").addEventListener("click", () => {
  document.body.classList.toggle("dark");
  try { localStorage.setItem("tg-stats-theme", document.body.classList.contains("dark") ? "dark" : "light"); } catch {}
});
refreshStatus();
