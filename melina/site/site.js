const SESSION_KEY = "melina_session";

function readSession() {
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY) || "{}");
  } catch (err) {
    return {};
  }
}

function saveSession(token, user) {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify({ token: token || "", user: user || null }));
}

function clearSession() {
  sessionStorage.removeItem(SESSION_KEY);
}

function authHeaders(extra) {
  const headers = Object.assign({}, extra || {});
  const token = readSession().token;
  if (token) headers.Authorization = "Bearer " + token;
  return headers;
}

async function api(path, options) {
  const opts = options || {};
  const headers = authHeaders(opts.headers);
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, { method: opts.method || "GET", headers, body });
  let data = {};
  try { data = await res.json(); } catch (err) { data = {}; }
  if (!res.ok) {
    const detail = data.detail || res.statusText || "请求失败";
    const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    error.status = res.status;
    throw error;
  }
  return data;
}

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}

function showMessage(id, text, bad) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("bad", !!bad);
}

document.querySelectorAll("[data-session-pill]").forEach(el => {
  const user = readSession().user;
  if (!user) return;
  el.textContent = user.display_name || user.username || "账号";
});
