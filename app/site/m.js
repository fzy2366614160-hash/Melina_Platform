const SESSION_KEY = "melina_mobile_session";
const TITLES = { speak: "口语", book: "单词书", words: "词表", read: "阅读", news: "洞察天下", butler: "管家", more: "更多" };
const SUMMARY_SECTIONS = [
  ["政治", "政治"],
  ["经济金融", "经济金融"],
  ["科技", "科技"],
  ["其他（环境、冲突、战争）", "其他"],
  ["小科技（订阅、开源项目、测评）", "小科技"]
];

let session = readSession();
let workspace = null;
let tab = "book";
let wordFilter = "";
let listKind = "words";
let wordBooks = [];
let bookId = "";
let bookWords = [];
let bookMode = "";
let bookIndex = 0;
let bookRevealed = false;
let bookMeaning = "";
let listenOn = false;
let listenIndex = 0;
let speakSceneId = "";
let drillMode = "recognize";
let drillIndex = 0;
let revealed = false;
let lookupText = "";
let lookupCard = null;
let readingId = "";
let statusText = "";
let statusBad = false;
let cursorStatus = null;
let cursorLog = [];
let cursorRunId = "";
let cursorPoll = 0;
let cursorDraft = "";
let newsData = { roots: [], items: [], synced_at: "" };
let newsCat = "";
let newsItemId = "";
let newsPane = "feed";
let newsSummary = null;
let newsSubs = [];
let butlerDraft = "";
let butlerLog = [];
let butlerListening = false;

function readSession() {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY) || "{}");
  } catch (err) {
    return {};
  }
}

function writeSession(next) {
  session = next || {};
  if (!session.token) localStorage.removeItem(SESSION_KEY);
  else localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}

function explain(error) {
  const text = String((error && error.message) || "请求失败");
  if (text.indexOf("tunnel agent offline") >= 0) return "家里的后端还没连上 Melina，英语数据暂时读不到。";
  if (text.indexOf("tunnel timeout") >= 0) return "后端应答超时。查词要连词典站，可以再试一次。";
  return text;
}

async function api(path, options) {
  const opts = options || {};
  const headers = Object.assign({}, opts.headers || {});
  if (session.token) headers.Authorization = "Bearer " + session.token;
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, { method: opts.method || "GET", headers, body });
  let data = {};
  try { data = await res.json(); } catch (err) { data = {}; }
  if (res.status === 401 && String(data.detail || "").indexOf("登录已过期") >= 0) {
    writeSession({});
    showGate();
    const msg = document.getElementById("login-msg");
    if (msg) {
      msg.textContent = "登录已过期，请重新输入密码。";
      msg.classList.add("bad");
    }
  }
  if (!res.ok) {
    const detail = data.detail || res.statusText || "请求失败";
    const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    error.status = res.status;
    throw error;
  }
  return data;
}

function glossOf(word) {
  const meanings = (word && word.meanings) || [];
  for (let i = 0; i < meanings.length; i += 1) {
    const item = meanings[i];
    if (!item) continue;
    const text = String(item.definition || item.zh || "").trim();
    if (!text) continue;
    const pos = String(item.pos || "").trim();
    return pos ? pos + " " + text : text;
  }
  return String((word && word.pos_summary) || "").trim();
}

function wordMap() {
  const map = {};
  (workspace && workspace.words || []).forEach(word => {
    if (!word || typeof word !== "object") return;
    const key = String(word.lemma || "").trim().toLowerCase();
    if (key) map[key] = word;
  });
  return map;
}

function planLemmas() {
  const plan = workspace && workspace.today_word_plan;
  if (!plan || !Array.isArray(plan.lemmas)) return [];
  return plan.lemmas.map(item => String(item || "").trim()).filter(Boolean);
}

function doneSet(field) {
  const plan = (workspace && workspace.today_word_plan) || {};
  const raw = Array.isArray(plan[field]) ? plan[field] : [];
  const out = {};
  raw.forEach(item => { out[String(item || "").trim().toLowerCase()] = true; });
  return out;
}

function remaining(field) {
  const done = doneSet(field);
  return planLemmas().filter(lemma => !done[lemma.toLowerCase()]);
}

function setStatus(text, bad) {
  statusText = text || "";
  statusBad = !!bad;
}

async function loadWorkspace() {
  workspace = await api("/api/english-learning-workspace");
  if (!workspace || typeof workspace !== "object") workspace = { words: [] };
  if (!Array.isArray(workspace.words)) workspace.words = [];
  try {
    const progress = await api("/api/english-progress");
    applyCloudProgress(progress);
  } catch (err) { /* 进度云端暂时读不到时，仍显示词库 */ }
}

function applyCloudProgress(progress) {
  if (!workspace || !progress || typeof progress !== "object") return;
  if (progress.wordbook_cursor && typeof progress.wordbook_cursor === "object") {
    workspace.wordbook_cursor = Object.assign({}, workspace.wordbook_cursor || {}, progress.wordbook_cursor);
  }
  if (progress.wordbook_ignore && typeof progress.wordbook_ignore === "object") {
    workspace.wordbook_ignore = Object.assign({}, workspace.wordbook_ignore || {}, progress.wordbook_ignore);
  }
  if (progress.wordbook_filter_today && progress.wordbook_filter_today.date) {
    workspace.wordbook_filter_today = progress.wordbook_filter_today;
  }
  (progress.favorites || []).forEach(fav => {
    if (!fav || !fav.lemma) return;
    const key = String(fav.lemma).toLowerCase();
    let word = (workspace.words || []).find(item => String(item.lemma || "").toLowerCase() === key);
    if (!word) {
      word = { lemma: key, favorited: true };
      workspace.words.push(word);
    }
    word.favorited = true;
    word.fav_type = fav.fav_type || "yellow";
    word.fav_source = fav.fav_source || "filter";
  });
}

async function reportEnglishProgress(payload) {
  return api("/api/english-progress", { method: "POST", json: payload || {} });
}

async function saveWorkspace() {
  const saved = await api("/api/english-learning-workspace", {
    method: "PUT",
    json: { data: workspace }
  });
  if (saved && Array.isArray(saved.words)) workspace = saved;
}

function showGate() {
  document.getElementById("gate").hidden = false;
  document.getElementById("app").hidden = true;
}

function showApp() {
  document.getElementById("gate").hidden = true;
  document.getElementById("app").hidden = false;
  const user = session.user || {};
  document.getElementById("who").textContent = user.display_name || user.username || "";
  render();
}

function render() {
  document.getElementById("title").textContent = TITLES[tab] || "英语";
  document.querySelectorAll(".tab").forEach(button => {
    button.classList.toggle("on", button.getAttribute("data-tab") === tab);
  });
  const view = document.getElementById("view");
  const painters = {
    speak: paintSpeak,
    book: paintBook,
    words: paintWords,
    read: paintRead,
    news: paintNews,
    butler: paintButler,
    more: paintMore
  };
  view.innerHTML = (painters[tab] || paintBook)();
  bindView(view);
}

function statusHtml() {
  if (!statusText) return "";
  return `<p class="msg${statusBad ? " bad" : ""}">${esc(statusText)}</p>`;
}

function paintToday() {
  const lemmas = planLemmas();
  const field = drillMode === "listen" ? "listenuse_done" : "recognize_done";
  const left = remaining(field);
  const current = left[drillIndex] || left[0] || "";
  const word = wordMap()[current.toLowerCase()] || { lemma: current };
  const gloss = glossOf(word);
  if (!lemmas.length) {
    return `<p class="empty">还没有今日计划。在桌面端生成之后，这里会按同一份词表复习。</p>${statusHtml()}`;
  }
  const shown = drillMode === "listen" ? (revealed ? current : "听写") : (revealed ? current : "先看释义");
  return `
    <div class="stat">
      <div><strong>${esc(String(lemmas.length))}</strong><span>今日词数</span></div>
      <div><strong>${esc(String(remaining("recognize_done").length))}</strong><span>认识剩余</span></div>
      <div><strong>${esc(String(remaining("listenuse_done").length))}</strong><span>听用剩余</span></div>
    </div>
    <div class="seg">
      <button class="ghost" type="button" data-act="mode" data-mode="recognize">认识</button>
      <button class="ghost" type="button" data-act="mode" data-mode="listen">听写</button>
    </div>
    <article class="card">
      <p class="phonetic">${esc(shown)}</p>
      <p>${esc(gloss || "这个词还没有释义")}</p>
      ${drillMode === "listen" ? `<label for="spell">拼写</label><input id="spell" type="text" autocomplete="off" autocapitalize="off">` : ""}
      <div class="row" style="margin-top:12px">
        <button class="ghost" type="button" data-act="reveal">看单词</button>
        <button class="go" type="button" data-act="done" style="flex:1">${drillMode === "listen" ? "核对" : "认识了"}</button>
      </div>
      ${left.length ? "" : `<p class="msg">这一阶段今天的词都过完了。</p>`}
    </article>
    ${statusHtml()}
  `;
}

function paintWords() {
  const data = workspace || { words: [], phrases: [] };
  const q = wordFilter.trim().toLowerCase();
  const rows = listKind === "phrases"
    ? (data.phrases || [])
    : (listKind === "sentences" ? ((data.sentences_v2 && data.sentences_v2.length) ? data.sentences_v2 : (data.sentences || [])) : (data.words || []));
  const filtered = rows.filter(item => {
    if (!item || typeof item !== "object") return false;
    const label = String(item.lemma || item.text || item.phrase || item.en || "");
    const extra = glossOf(item) + String(item.zh || item.meaning || "");
    if (!q) return true;
    return (label + " " + extra).toLowerCase().indexOf(q) >= 0;
  });
  const shown = filtered.slice(0, 80);
  const body = shown.map(item => {
    const label = item.lemma || item.text || item.phrase || item.en || "";
    const extra = listKind === "words"
      ? glossOf(item)
      : (item.zh || item.meaning || item.definition || item.translation || "");
    return `<div class="word"><b>${esc(label)}</b><p>${esc(extra)}</p></div>`;
  }).join("");
  const more = filtered.length > shown.length
    ? `<p class="empty">还有 ${filtered.length - shown.length} 条，缩小搜索后再看。</p>`
    : "";
  return `
    <div class="seg">
      <button class="ghost" type="button" data-act="kind" data-kind="words">单词 ${esc(String((data.words || []).length))}</button>
      <button class="ghost" type="button" data-act="kind" data-kind="phrases">短语 ${esc(String((data.phrases || []).length))}</button>
      <button class="ghost" type="button" data-act="kind" data-kind="sentences">句子 ${esc(String((((data.sentences_v2 && data.sentences_v2.length) ? data.sentences_v2 : data.sentences) || []).length))}</button>
    </div>
    <input id="filter" type="search" placeholder="搜索" value="${esc(wordFilter)}">
    ${shown.length ? body : `<p class="empty">没有匹配的条目。</p>`}
    ${more}
    ${statusHtml()}
  `;
}

function meaningHtml(card) {
  const meanings = (card && card.meanings) || [];
  if (!meanings.length) return `<p>${esc(card.notes || "没有查到释义")}</p>`;
  return meanings.slice(0, 6).map(item => {
    const pos = item.pos ? `<i>${esc(item.pos)}</i>` : "";
    const examples = (item.examples || []).slice(0, 2).map(ex => {
      const en = ex.en || ex.sentence || "";
      const zh = ex.zh || ex.translation || "";
      return `<p>${esc(en)}${zh ? `<br>${esc(zh)}` : ""}</p>`;
    }).join("");
    return `<div class="word"><b>${esc(item.definition || "")}</b> ${pos}${examples}</div>`;
  }).join("");
}

function paintLookup() {
  const card = lookupCard;
  const head = card ? `
    <article class="card">
      <b>${esc(card.lemma || lookupText)}</b>
      <p class="phonetic">${esc([card.phonetic_uk, card.phonetic_us].filter(Boolean).join("  "))}</p>
      ${meaningHtml(card)}
      <button class="go" type="button" data-act="keep">收入词表</button>
    </article>` : "";
  return `
    <form id="lookup-form">
      <input id="lookup" type="text" placeholder="输入单词" value="${esc(lookupText)}" autocapitalize="off">
      <button class="go" type="submit">查词</button>
    </form>
    <p class="note">查词请求会经 Melina 转到家里的后端，再由后端去词典站。慢的时候多半是词典站，不是页面本身。</p>
    ${head}
    ${statusHtml()}
  `;
}

function novels() {
  const reading = (workspace && workspace.reading) || {};
  return Array.isArray(reading.novels) ? reading.novels : [];
}

function paintRead() {
  const reading = (workspace && workspace.reading) || {};
  const history = Array.isArray(reading.history_read) ? reading.history_read : [];
  const book = novels().filter(item => item && String(item.id) === readingId)[0];
  if (book) {
    const text = String(book.text || "").trim();
    const sentences = splitSentences(text);
    const current = sentences[listenIndex] || "";
    return `
      <button class="ghost" type="button" data-act="back-read">返回列表</button>
      <h2>${esc(book.title || "未命名")}</h2>
      <div class="row">
        <button class="ghost" type="button" data-act="listen-toggle">${listenOn ? "阅读模式" : "听力模式"}</button>
        <button class="ghost" type="button" data-act="listen-prev">上一句</button>
        <button class="ghost" type="button" data-act="listen-play">读这句</button>
        <button class="ghost" type="button" data-act="listen-next">下一句</button>
      </div>
      ${listenOn
        ? `<article class="reader">${esc(current || "没有可听的句子。")}</article>`
        : (text ? `<article class="reader">${esc(text)}</article>` : `<p class="empty">这篇没有存在词库里的正文，桌面端仍可打开原链接。</p>`)}
    `;
  }
  const bookRows = novels().map(item => `
    <button class="ghost" type="button" data-act="open-book" data-id="${esc(item.id || "")}" style="width:100%;margin-bottom:8px;text-align:left">
      ${esc(item.title || "未命名")}
    </button>`).join("");
  const hist = history.slice(0, 30).map(item => {
    const title = esc(item.title || item.url || "未命名");
    const url = String(item.url || "");
    const safe = /^https?:\/\//i.test(url) ? url : "";
    return `<div class="word">${safe ? `<a href="${esc(safe)}" target="_blank" rel="noopener">${title}</a>` : title}</div>`;
  }).join("");
  return `
    <h2 style="font-size:20px">已收藏的文本</h2>
    ${bookRows || `<p class="empty">还没有收进词库的正文。</p>`}
    <h2 style="font-size:20px">阅读记录</h2>
    ${hist || `<p class="empty">还没有阅读记录。新闻流仍在桌面端。</p>`}
  `;
}

function paintMore() {
  const blocks = [
    ["工作系统", "日程还在桌面端，手机上还没接。"],
    ["开支预算", "记账还在桌面端。"],
    ["对话", "Cursor 页可以给已配置的 Cloud Agent 发消息。其它模型对话还在桌面端。"],
    ["文档", "笔记本还在桌面端。"],
    ["洞察", "洞察页只读已经同步过来的新闻，手机不抓取。"]
  ].map(pair => `<article class="card place"><h2>${esc(pair[0])}</h2><p>${esc(pair[1])}</p></article>`).join("");
  return `
    ${blocks}
    <article class="card place">
      <h2>线路</h2>
      <p>登录在 Melina 完成。英语数据不在 Melina 上，是家里的后端主动连上来之后，由 Melina 把请求转回去。</p>
      <p>Melina 没有一份可以拨号的后端地址。手机在蜂窝网里也到不了 192.168 这类内网地址，所以这一版请求都走 Melina，不提供直连开关。</p>
    </article>
    ${statusHtml()}
  `;
}

function flattenCats(nodes, acc) {
  (nodes || []).forEach(node => {
    if (!node || typeof node !== "object") return;
    acc.push({ id: String(node.id || ""), name: String(node.name || "未命名") });
    flattenCats(node.children, acc);
  });
  return acc;
}

function descendantIds(nodes, selected) {
  const ids = [];
  function walk(list, take) {
    (list || []).forEach(node => {
      if (!node || typeof node !== "object") return;
      const id = String(node.id || "");
      const hit = take || id === selected;
      if (hit && id) ids.push(id);
      walk(node.children, hit);
    });
  }
  walk(nodes, false);
  return ids;
}

function stanceView(item) {
  const claims = Array.isArray(item.source_claims) ? item.source_claims : [];
  const sources = [];
  claims.forEach(claim => {
    if (!claim || typeof claim !== "object") return;
    const name = String(claim.source || "").trim();
    if (name && sources.indexOf(name) < 0) sources.push(name);
  });
  if (!sources.length) {
    const name = String(item.source || "").trim();
    if (name) sources.push(name);
  }
  const stored = {
    cross_check: String(item.cross_check || ""),
    common_facts: (item.common_facts || []).map(x => String(x)).filter(Boolean),
    disagreements: (item.disagreements || []).map(x => String(x)).filter(Boolean),
    single_source_claims: (item.single_source_claims || []).map(x => String(x)).filter(Boolean)
  };
  if (stored.cross_check || stored.common_facts.length || stored.disagreements.length || stored.single_source_claims.length) {
    if (sources.length <= 1 && !stored.cross_check) stored.cross_check = "单源，未交叉证实";
    return stored;
  }
  if (sources.length <= 1) {
    const only = [];
    claims.forEach(claim => {
      if (!claim || typeof claim !== "object") return;
      const text = String(claim.claim || claim.title || "").trim();
      if (text) only.push(text.slice(0, 180));
    });
    if (!only.length) {
      const text = String(item.summary || item.title || "").trim();
      if (text) only.push(text.slice(0, 180));
    }
    return { cross_check: "单源，未交叉证实", common_facts: [], disagreements: [], single_source_claims: only.slice(0, 6) };
  }
  return {
    cross_check: "",
    common_facts: [],
    disagreements: ["对照将在下次获取数据后按各来源摘要生成。"],
    single_source_claims: []
  };
}

function newsItems() {
  const items = Array.isArray(newsData.items) ? newsData.items.filter(item => item && typeof item === "object") : [];
  if (!newsCat) return items;
  const ids = descendantIds(newsData.roots, newsCat);
  return items.filter(item => ids.indexOf(String(item.category_id || "")) >= 0);
}

function paintNews() {
  if (newsPane === "detail") return paintNewsDetail();
  if (newsPane === "summary") return paintNewsSummary();
  if (newsPane === "subs") return paintNewsSubs();
  const cats = flattenCats(newsData.roots, []);
  const chips = [`<button class="chip${newsCat ? "" : " on"}" type="button" data-act="news-cat" data-id="">全部</button>`]
    .concat(cats.map(cat => `<button class="chip${newsCat === cat.id ? " on" : ""}" type="button" data-act="news-cat" data-id="${esc(cat.id)}">${esc(cat.name)}</button>`))
    .join("");
  const rows = newsItems().map(item => {
    const id = esc(item.id || item.title || "");
    return `<button class="news-item" type="button" data-act="news-open" data-id="${id}" style="width:100%;text-align:left;background:transparent;border:none;border-bottom:1px solid rgba(94,196,255,0.12);padding:12px 0;">
      <b>${esc(item.title || "无标题")}</b>
      <i>${esc([item.source, item.time_display || item.published_at].filter(Boolean).join(" · "))}</i>
    </button>`;
  }).join("");
  return `
    <p class="note">只读已同步数据。同步时间：${esc(newsData.synced_at || "还没有同步")}</p>
    <div class="row">
      <button class="ghost" type="button" data-act="news-summary">总结</button>
      <button class="ghost" type="button" data-act="news-subs">订阅状态</button>
    </div>
    <div class="chips">${chips}</div>
    ${rows || `<p class="empty">这一类还没有已同步的新闻。</p>`}
    ${statusHtml()}
  `;
}

function paintNewsDetail() {
  const item = (newsData.items || []).find(row => String(row.id || row.title || "") === newsItemId);
  if (!item) {
    return `<button class="ghost" type="button" data-act="news-back">返回</button><p class="empty">这条新闻不在已同步数据里。</p>`;
  }
  const summary = item.ai_summary || {};
  const combined = [summary.headline, summary.body].filter(Boolean).join("\n") || String(item.summary || "");
  const points = (item.key_points || []).filter(Boolean).map(text => `<p>• ${esc(text)}</p>`).join("");
  const impacts = (item.impact || []).filter(row => row && typeof row === "object").map(row => {
    const kind = String(row.type || "").trim();
    return `<p>• ${esc((kind ? kind + " — " : "") + String(row.impact || ""))}</p>`;
  }).join("");
  const claims = (item.source_claims || []).filter(row => row && typeof row === "object").map(row => (
    `<p>[${esc(row.source || "")}] ${esc(row.title || "")}<br>${esc(row.claim || "")}</p>`
  )).join("");
  const stance = stanceView(item);
  const stanceBlock = ["common_facts", "disagreements", "single_source_claims"].map((key, idx) => {
    const title = ["共同事实", "分歧", "单源说法"][idx];
    const rows = (stance[key] || []).filter(Boolean);
    const body = rows.length
      ? rows.map(text => `<p>• ${esc(text)}</p>`).join("")
      : `<p>${esc(stance.cross_check || "暂无")}</p>`;
    return `<h2 class="section-title">${title}</h2>${body}`;
  }).join("");
  const url = String(item.article_url || "").trim();
  const safe = /^https?:\/\//i.test(url) ? url : "";
  return `
    <button class="ghost" type="button" data-act="news-back">返回</button>
    <h2 class="section-title">${esc(item.title || "无标题")}</h2>
    <p class="note">${esc([item.source, item.time_display || item.published_at, item.category_id].filter(Boolean).join(" · "))}</p>
    ${combined ? `<h2 class="section-title">摘要</h2><p>${esc(combined)}</p>` : ""}
    ${points ? `<h2 class="section-title">关键信息</h2>${points}` : ""}
    ${impacts ? `<h2 class="section-title">影响分析</h2>${impacts}` : ""}
    ${safe ? `<p><a href="${esc(safe)}" target="_blank" rel="noopener">${esc(safe)}</a></p>` : ""}
    ${claims ? `<h2 class="section-title">多源宣称</h2>${claims}` : ""}
    ${stance.cross_check ? `<p>${esc(stance.cross_check)}</p>` : ""}
    ${stanceBlock}
  `;
}

function paintNewsSummary() {
  const sections = (newsSummary && newsSummary.sections) || [];
  const byName = {};
  sections.forEach(section => { if (section && section.name) byName[section.name] = section; });
  const blocks = SUMMARY_SECTIONS.map(pair => {
    const section = byName[pair[0]] || byName[pair[1]] || {};
    const text = String(section.text || "").trim() || "这一节暂无近几天的新闻。";
    return `<h2 class="section-title">${esc(pair[1])}</h2><p>${esc(text)}</p>`;
  }).join("");
  return `
    <button class="ghost" type="button" data-act="news-back">返回</button>
    <p class="note">总结只根据已经同步的新闻，不触发抓取。</p>
    ${blocks}
  `;
}

function paintNewsSubs() {
  const rows = (newsSubs || []).map(sub => {
    const state = sub.circuit_open ? "已熔断" : (sub.enabled ? "启用" : "停用");
    const err = sub.last_fetch_error ? " · " + sub.last_fetch_error : "";
    return `<article class="card place"><h2>${esc(sub.name || sub.id)}</h2><p>${esc(sub.source_kind || "news")} · ${esc(state)} · 连续失败 ${esc(sub.fail_streak || 0)}${esc(err)}</p></article>`;
  }).join("");
  return `
    <button class="ghost" type="button" data-act="news-back">返回</button>
    <p class="note">订阅状态来自已同步结果。手机不能改订阅，也不能抓取。</p>
    ${rows || `<p class="empty">还没有同步到订阅状态。</p>`}
  `;
}

function paintButler() {
  const bubbles = butlerLog.map(item => `<div class="bubble ${item.role === "me" ? "me" : "agent"}">${esc(item.text)}</div>`).join("");
  return `
    <p class="note">说出或写下项目名。语音可以说「让某个项目执行某个计划」。密钥留在后端，不进手机。</p>
    <div class="chat-log">${bubbles || `<p class="empty">还没有对话。</p>`}</div>
    <form id="butler-form">
      <textarea class="draft" id="butler-draft">${esc(butlerDraft)}</textarea>
      <div class="row" style="margin-top:8px">
        <button class="go" type="submit">发送</button>
        <button class="ghost" type="button" data-act="butler-voice">${butlerListening ? "正在听" : "语音"}</button>
      </div>
    </form>
    ${statusHtml()}
  `;
}

async function loadNews() {
  try {
    newsData = await api("/api/mobile/news");
    setStatus("");
  } catch (error) {
    newsData = { roots: [], items: [], synced_at: "" };
    setStatus(explain(error), true);
  }
  if (tab === "news") render();
}

async function loadNewsSummary() {
  newsSummary = await api("/api/mobile/news/summary");
}

async function loadNewsSubs() {
  const data = await api("/api/mobile/news/subscriptions");
  newsSubs = data.subscriptions || [];
}

function wantsPlan(text) {
  return /执行|运行|去做/.test(text);
}

async function sendButler(fromVoice) {
  const box = document.getElementById("butler-draft");
  if (box) butlerDraft = box.value;
  const text = butlerDraft.trim();
  if (!text) return;
  butlerDraft = "";
  butlerLog.push({ role: "me", text: text });
  render();
  try {
    const result = await api("/api/cursor/butler", {
      method: "POST",
      json: { text: text, run_plan: !!(fromVoice || wantsPlan(text)) }
    });
    butlerLog.push({ role: "agent", text: result.detail || "已处理。" });
    setStatus("");
  } catch (error) {
    butlerLog.push({ role: "agent", text: explain(error) });
    setStatus(explain(error), true);
  }
  render();
}

function startButlerVoice() {
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) {
    setStatus("这台设备的浏览器不能语音输入。", true);
    render();
    return;
  }
  const rec = new Speech();
  rec.lang = "zh-CN";
  rec.onresult = event => {
    const said = event.results && event.results[0] && event.results[0][0] ? event.results[0][0].transcript : "";
    butlerDraft = String(said || "").trim();
    butlerListening = false;
    sendButler(true);
  };
  rec.onerror = () => {
    butlerListening = false;
    setStatus("没有听清，请再试一次。", true);
    render();
  };
  rec.onend = () => { butlerListening = false; };
  butlerListening = true;
  render();
  rec.start();
}

function splitSentences(text) {
  return String(text || "").split(/(?<=[。！？.!?])\s+/).map(item => item.trim()).filter(Boolean);
}

function speakText(text) {
  if (!window.speechSynthesis || !text) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = "en-US";
  window.speechSynthesis.speak(utter);
}

function ignoredSet(bid) {
  const raw = ((workspace && workspace.wordbook_ignore) || {})[bid];
  const out = {};
  (Array.isArray(raw) ? raw : []).forEach(item => { out[String(item || "").toLowerCase()] = true; });
  return out;
}

function favoritedLemma(lemma) {
  const key = String(lemma || "").toLowerCase();
  return (workspace && workspace.words || []).some(word => word && word.favorited && String(word.lemma || "").toLowerCase() === key);
}

function filterPool() {
  const ignored = ignoredSet(bookId);
  return bookWords.filter(lemma => lemma && !ignored[lemma] && !favoritedLemma(lemma));
}

function studyPool() {
  return bookWords.filter(lemma => favoritedLemma(lemma));
}

function currentBookLemma() {
  const pool = bookMode === "study" ? studyPool() : filterPool();
  return pool[bookIndex] || "";
}

function paintSpeak() {
  const scenes = (workspace && workspace.spoken_scenes) || [];
  const usages = (workspace && workspace.spoken_usage) || [];
  if (speakSceneId) {
    const scene = scenes.find(item => item && String(item.id) === speakSceneId) || {};
    const ids = scene.usage_ids || [];
    const rows = usages.filter(item => item && (!ids.length || ids.indexOf(String(item.id)) >= 0) && (!scene.title || String(item.scenario || "") === String(scene.title) || ids.indexOf(String(item.id)) >= 0));
    const body = (rows.length ? rows : usages).slice(0, 40).map(item => `
      <article class="card place">
        <h2>${esc(item.en || "")}</h2>
        <p>${esc(item.zh || item.scenario || "")}</p>
        <button class="ghost" type="button" data-act="speak-play" data-text="${esc(item.en || "")}">朗读</button>
      </article>`).join("");
    return `<button class="ghost" type="button" data-act="speak-back">返回场景</button>${body || `<p class="empty">这个场景还没有句子。</p>`}${statusHtml()}`;
  }
  const cards = scenes.map(scene => `
    <button class="ghost" type="button" data-act="speak-open" data-id="${esc(scene.id || "")}" style="width:100%;margin-bottom:8px;text-align:left">
      ${esc(scene.title || "未命名场景")}
    </button>`).join("");
  const loose = usages.slice(0, 20).map(item => `
    <article class="card place">
      <h2>${esc(item.en || "")}</h2>
      <p>${esc(item.zh || "")}</p>
      <button class="ghost" type="button" data-act="speak-play" data-text="${esc(item.en || "")}">朗读</button>
    </article>`).join("");
  return `${cards || loose || `<p class="empty">还没有口语材料。桌面端收录之后，这里会显示。</p>`}${statusHtml()}`;
}

function paintBook() {
  if (bookMode === "filter" || bookMode === "study") return paintBookSession();
  if (bookId) {
    const meta = wordBooks.find(item => item.id === bookId) || { name: bookId, count: bookWords.length };
    return `
      <button class="ghost" type="button" data-act="book-back">返回词书</button>
      <h2 class="section-title">${esc(meta.name || bookId)}</h2>
      <p class="note">已过滤进度会在每处理一个词、以及离开过滤模式时立刻报到云端。</p>
      <div class="row">
        <button class="go" type="button" data-act="book-filter">过滤模式</button>
        <button class="ghost" type="button" data-act="book-study">学习模式</button>
      </div>
      ${statusHtml()}
    `;
  }
  const rows = wordBooks.map(book => `
    <button class="ghost" type="button" data-act="book-open" data-id="${esc(book.id || "")}" style="width:100%;margin-bottom:8px;text-align:left">
      ${esc(book.name || book.id)} · ${esc(String(book.count || 0))}
    </button>`).join("");
  return `${rows || `<p class="empty">还没有读到单词书。</p>`}${statusHtml()}`;
}

function paintBookSession() {
  const lemma = currentBookLemma();
  const pool = bookMode === "study" ? studyPool() : filterPool();
  if (!lemma) {
    return `<button class="ghost" type="button" data-act="book-leave">返回</button><p class="empty">这一模式没有待处理的单词。</p>`;
  }
  const actions = bookMode === "study"
    ? `<button class="ghost" type="button" data-act="book-unknown">不会</button><button class="go" type="button" data-act="book-known">会</button>`
    : `<button class="ghost" type="button" data-act="book-ignore">不考虑</button>
       <button class="ghost" type="button" data-act="book-fav">收藏</button>
       <button class="go" type="button" data-act="book-review">加入复习</button>`;
  return `
    <button class="ghost" type="button" data-act="book-leave">离开</button>
    <p class="note">${bookMode === "study" ? "学习模式" : "过滤模式"} · ${esc(String(bookIndex + 1))} / ${esc(String(pool.length))}</p>
    <article class="card">
      <p class="phonetic">${esc(lemma)}</p>
      ${bookRevealed ? `<p>${esc(bookMeaning || "还没有释义")}</p>` : `<button class="ghost" type="button" data-act="book-reveal">显示释义</button>`}
      <div class="row" style="margin-top:12px">${actions}</div>
    </article>
    ${statusHtml()}
  `;
}

async function loadWordBooks() {
  try {
    const data = await api("/api/english-wordbooks");
    wordBooks = data.books || [];
  } catch (error) {
    wordBooks = [];
    setStatus(explain(error), true);
  }
  if (tab === "book") render();
}

async function openWordBook(id) {
  bookId = id;
  bookMode = "";
  const data = await api("/api/english-wordbooks/" + encodeURIComponent(id));
  bookWords = data.words || [];
  render();
}

async function revealBookWord() {
  const lemma = currentBookLemma();
  bookRevealed = true;
  bookMeaning = "";
  render();
  try {
    const card = await api("/api/english-crawler/word", { method: "POST", json: { word: lemma } });
    bookMeaning = glossOf(card) || String(card.pos_summary || "");
  } catch (error) {
    bookMeaning = explain(error);
  }
  render();
}

async function finishFilterWord(action) {
  const lemma = currentBookLemma();
  if (!lemma) return;
  if (action === "ignore") {
    const store = workspace.wordbook_ignore || {};
    const list = Array.isArray(store[bookId]) ? store[bookId].slice() : [];
    if (list.indexOf(lemma) < 0) list.push(lemma);
    store[bookId] = list;
    workspace.wordbook_ignore = store;
  } else if (action === "yellow" || action === "red") {
    let word = (workspace.words || []).find(item => String(item.lemma || "").toLowerCase() === lemma);
    if (!word) {
      word = { lemma: lemma };
      workspace.words.push(word);
    }
    word.favorited = true;
    word.fav_type = action === "red" ? "red" : "yellow";
    word.fav_source = "filter";
  }
  const today = workspace.wordbook_filter_today && workspace.wordbook_filter_today.date === new Date().toISOString().slice(0, 10)
    ? workspace.wordbook_filter_today
    : { date: new Date().toISOString().slice(0, 10), books: {} };
  today.books = today.books || {};
  today.books[bookId] = Number(today.books[bookId] || 0) + 1;
  workspace.wordbook_filter_today = today;
  const pool = filterPool();
  const next = pool[0] || lemma;
  workspace.wordbook_cursor = workspace.wordbook_cursor || {};
  workspace.wordbook_cursor[bookId] = Object.assign({}, workspace.wordbook_cursor[bookId] || {}, { filter: next });
  bookIndex = 0;
  bookRevealed = false;
  bookMeaning = "";
  try {
    await reportEnglishProgress({
      book_id: bookId,
      mode: "filter",
      cursor: next,
      lemma: lemma,
      action: action,
      left_filter: false,
      wordbook_ignore: workspace.wordbook_ignore || {},
      wordbook_filter_today: workspace.wordbook_filter_today || {}
    });
    setStatus("已报到云端。");
  } catch (error) {
    setStatus(explain(error), true);
  }
  render();
}

async function leaveBookMode() {
  if (bookMode === "filter") {
    try {
      await reportEnglishProgress({
        book_id: bookId,
        mode: "filter",
        cursor: currentBookLemma(),
        lemma: currentBookLemma(),
        action: "leave",
        left_filter: true,
        wordbook_ignore: (workspace && workspace.wordbook_ignore) || {},
        wordbook_filter_today: (workspace && workspace.wordbook_filter_today) || {}
      });
      setStatus("离开过滤模式，进度已报到云端。");
    } catch (error) {
      setStatus(explain(error), true);
    }
  }
  bookMode = "";
  bookIndex = 0;
  bookRevealed = false;
  render();
}

function paintCursor() {
  const info = cursorStatus || {};
  const state = info.ready
    ? (info.name || info.agent_id || "已连接") + " · " + (info.status || "未知状态")
    : (info.detail || "正在读取后端配置…");
  const bubbles = cursorLog.map(item => (
    `<article class="bubble ${item.role === "me" ? "me" : "agent"}">${esc(item.text)}</article>`
  )).join("");
  return `
    <p class="note">${esc(state)} 密钥留在后端，手机只通过 Melina 转发。回复用轮询读取，因为隧道会把整段流攒完才送出来。</p>
    <div class="chat-log">${bubbles || `<p class="empty">还没有消息。</p>`}</div>
    <form id="cursor-form">
      <textarea class="draft" id="cursor-draft">${esc(cursorDraft)}</textarea>
      <div class="row" style="margin-top:12px">
        <button class="go" type="submit" style="flex:1">发送</button>
        <button class="ghost" type="button" data-act="cursor-steer">插话</button>
        <button class="ghost" type="button" data-act="cursor-cancel">停止</button>
      </div>
    </form>
    ${statusHtml()}
  `;
}

async function loadCursorStatus() {
  try {
    cursorStatus = await api("/api/cursor/status");
    setStatus("");
  } catch (error) {
    cursorStatus = { ready: false, detail: explain(error) };
    setStatus(explain(error), true);
  }
  if (tab === "cursor") render();
}

function rememberDraft() {
  const box = document.getElementById("cursor-draft");
  if (box) cursorDraft = box.value;
}

async function sendCursor(steer) {
  rememberDraft();
  const text = cursorDraft.trim();
  if (!text) return;
  cursorDraft = "";
  cursorLog.push({ role: "me", text: text });
  setStatus(steer ? "正在插话…" : "已交给 Cursor…");
  render();
  try {
    const sent = await api("/api/cursor/messages", { method: "POST", json: { text: text, steer: !!steer } });
    if (sent.run_id) {
      cursorRunId = sent.run_id;
      pollCursorRun();
    } else {
      setStatus(sent.delivery ? "已收下：" + sent.delivery : "没有返回 run id", !sent.delivery);
      render();
    }
  } catch (error) {
    const busy = error.status === 409;
    setStatus(busy ? "它正在跑。可以用「插话」把这句话送进当前这一轮。" : explain(error), true);
    render();
  }
}

function pollCursorRun() {
  const ticket = ++cursorPoll;
  const runId = cursorRunId;
  async function once() {
    if (ticket !== cursorPoll || !runId) return;
    try {
      const run = await api("/api/cursor/runs/" + encodeURIComponent(runId));
      const status = String(run.status || "");
      if (status === "FINISHED" || status === "ERROR" || status === "CANCELLED") {
        if (run.result) cursorLog.push({ role: "agent", text: run.result });
        setStatus(status === "FINISHED" ? "" : status, status !== "FINISHED");
        if (tab === "cursor") render();
        return;
      }
      setStatus("Cursor：" + (status || "进行中"));
      if (tab === "cursor") render();
      setTimeout(once, 2500);
    } catch (error) {
      setStatus(explain(error), true);
      if (tab === "cursor") render();
    }
  }
  once();
}

async function cancelCursor() {
  if (!cursorRunId) {
    setStatus("还没有可以停止的一轮。", true);
    render();
    return;
  }
  try {
    await api("/api/cursor/runs/" + encodeURIComponent(cursorRunId) + "/cancel", { method: "POST" });
    cursorPoll += 1;
    setStatus("已请求停止。");
  } catch (error) {
    setStatus(explain(error), true);
  }
  render();
}

function bindView(view) {
  const filter = view.querySelector("#filter");
  if (filter) {
    filter.addEventListener("input", () => {
      wordFilter = filter.value;
      const start = filter.selectionStart;
      render();
      const again = document.getElementById("filter");
      if (again) {
        again.focus();
        if (start != null) again.setSelectionRange(start, start);
      }
    });
  }
  const butlerForm = view.querySelector("#butler-form");
  if (butlerForm) {
    const draft = view.querySelector("#butler-draft");
    if (draft) draft.addEventListener("input", () => { butlerDraft = draft.value; });
    butlerForm.addEventListener("submit", event => {
      event.preventDefault();
      sendButler(false);
    });
  }
  const cursorForm = view.querySelector("#cursor-form");
  if (cursorForm) {
    const draft = view.querySelector("#cursor-draft");
    if (draft) draft.addEventListener("input", () => { cursorDraft = draft.value; });
    cursorForm.addEventListener("submit", event => {
      event.preventDefault();
      sendCursor(false);
    });
  }
  const form = view.querySelector("#lookup-form");
  if (form) {
    form.addEventListener("submit", event => {
      event.preventDefault();
      const input = document.getElementById("lookup");
      lookupText = input ? input.value.trim() : "";
      runLookup();
    });
  }
  view.querySelectorAll("[data-act]").forEach(button => {
    button.addEventListener("click", () => onAct(button));
  });
}

async function onAct(button) {
  const act = button.getAttribute("data-act");
  if (act === "mode") {
    drillMode = button.getAttribute("data-mode") || "recognize";
    drillIndex = 0;
    revealed = false;
    setStatus("");
    render();
    return;
  }
  if (act === "kind") {
    listKind = button.getAttribute("data-kind") || "words";
    render();
    return;
  }
  if (act === "reveal") {
    revealed = true;
    render();
    return;
  }
  if (act === "done") {
    await markCurrent();
    return;
  }
  if (act === "keep") {
    await keepLookup();
    return;
  }
  if (act === "open-book") {
    readingId = button.getAttribute("data-id") || "";
    render();
    return;
  }
  if (act === "back-read") {
    readingId = "";
    render();
  }
  if (act === "speak-open") {
    speakSceneId = button.getAttribute("data-id") || "";
    render();
    return;
  }
  if (act === "speak-back") {
    speakSceneId = "";
    render();
    return;
  }
  if (act === "speak-play") {
    speakText(button.getAttribute("data-text") || "");
    return;
  }
  if (act === "book-open") {
    try { await openWordBook(button.getAttribute("data-id") || ""); }
    catch (error) { setStatus(explain(error), true); render(); }
    return;
  }
  if (act === "book-back") {
    bookId = "";
    bookWords = [];
    bookMode = "";
    render();
    return;
  }
  if (act === "book-filter" || act === "book-study") {
    bookMode = act === "book-study" ? "study" : "filter";
    const pool = bookMode === "study" ? studyPool() : filterPool();
    const cursor = String((((workspace && workspace.wordbook_cursor) || {})[bookId] || {})[bookMode === "study" ? "study" : "filter"] || "").toLowerCase();
    const found = pool.indexOf(cursor);
    bookIndex = found >= 0 ? found : 0;
    bookRevealed = false;
    render();
    return;
  }
  if (act === "book-reveal") {
    await revealBookWord();
    return;
  }
  if (act === "book-ignore") {
    await finishFilterWord("ignore");
    return;
  }
  if (act === "book-fav") {
    await finishFilterWord("yellow");
    return;
  }
  if (act === "book-review") {
    await finishFilterWord("red");
    return;
  }
  if (act === "book-known" || act === "book-unknown") {
    bookIndex += 1;
    bookRevealed = false;
    render();
    return;
  }
  if (act === "book-leave") {
    await leaveBookMode();
    return;
  }
  if (act === "listen-toggle") {
    listenOn = !listenOn;
    render();
    return;
  }
  if (act === "listen-prev") {
    listenIndex = Math.max(0, listenIndex - 1);
    render();
    return;
  }
  if (act === "listen-next") {
    listenIndex += 1;
    render();
    return;
  }
  if (act === "listen-play") {
    const book = novels().filter(item => item && String(item.id) === readingId)[0] || {};
    speakText(splitSentences(book.text || "")[listenIndex] || "");
    return;
  }
  if (act === "news-cat") {
    newsCat = button.getAttribute("data-id") || "";
    newsPane = "feed";
    newsItemId = "";
    render();
    return;
  }
  if (act === "news-open") {
    newsItemId = button.getAttribute("data-id") || "";
    newsPane = "detail";
    render();
    return;
  }
  if (act === "news-summary") {
    newsPane = "summary";
    try { await loadNewsSummary(); setStatus(""); }
    catch (error) { setStatus(explain(error), true); }
    render();
    return;
  }
  if (act === "news-subs") {
    newsPane = "subs";
    try { await loadNewsSubs(); setStatus(""); }
    catch (error) { setStatus(explain(error), true); }
    render();
    return;
  }
  if (act === "news-back") {
    newsPane = "feed";
    newsItemId = "";
    render();
    return;
  }
  if (act === "butler-voice") {
    startButlerVoice();
    return;
  }
  if (act === "cursor-steer") {
    sendCursor(true);
  }
  if (act === "cursor-cancel") {
    cancelCursor();
  }
}

async function markCurrent() {
  const field = drillMode === "listen" ? "listenuse_done" : "recognize_done";
  const left = remaining(field);
  const lemma = left[drillIndex] || left[0] || "";
  if (!lemma) return;
  if (drillMode === "listen") {
    const typed = String((document.getElementById("spell") || {}).value || "").trim().toLowerCase();
    if (typed !== lemma.toLowerCase()) {
      revealed = true;
      setStatus("拼写还不一致，单词已经显示出来。", true);
      render();
      return;
    }
  }
  const plan = workspace && workspace.today_word_plan;
  if (!plan || typeof plan !== "object") {
    setStatus("今日计划不存在，没有写回。", true);
    render();
    return;
  }
  const key = lemma.toLowerCase();
  const previous = plan[field];
  const done = Array.isArray(previous) ? previous.slice() : [];
  if (!done.some(item => String(item).toLowerCase() === key)) done.push(key);
  plan[field] = done;
  try {
    await saveWorkspace();
    revealed = false;
    setStatus("已记上一笔。");
  } catch (error) {
    plan[field] = previous;
    setStatus(explain(error), true);
  }
  render();
}

async function runLookup() {
  if (!lookupText) return;
  setStatus("正在查…");
  render();
  try {
    const payload = await api("/api/english-crawler/word", {
      method: "POST",
      json: { lemma: lookupText, use_cache: true }
    });
    lookupCard = (payload && payload.data) || { lemma: lookupText, notes: "没有返回释义" };
    setStatus("");
  } catch (error) {
    lookupCard = null;
    setStatus(explain(error), true);
  }
  render();
}

async function keepLookup() {
  if (!lookupCard) return;
  if (!workspace || !Array.isArray(workspace.words)) {
    setStatus("词库还没读到，先等后端连上再收入。", true);
    render();
    return;
  }
  const lemma = String(lookupCard.lemma || lookupText || "").trim();
  if (!lemma) return;
  const exists = wordMap()[lemma.toLowerCase()];
  if (exists) {
    setStatus("词表里已经有这个词。");
    render();
    return;
  }
  workspace.words.push({
    id: "w_" + Date.now().toString(36) + "_" + Math.random().toString(16).slice(2, 8),
    lemma: lemma,
    phonetic_uk: lookupCard.phonetic_uk || "",
    phonetic_us: lookupCard.phonetic_us || "",
    pos_summary: lookupCard.pos_summary || "",
    meanings: Array.isArray(lookupCard.meanings) ? lookupCard.meanings : [],
    synonym_refs: [],
    confusing_refs: [],
    writing_replacements: [],
    audio_path: "",
    notes: "",
    custom_definition: false,
    favorited: false,
    source: "crawler",
    created_at: new Date().toISOString().slice(0, 19)
  });
  try {
    await saveWorkspace();
    setStatus("已收入词表。和桌面同时改词库时，后保存的一份会盖住先保存的。");
  } catch (error) {
    workspace.words.pop();
    setStatus(explain(error), true);
  }
  render();
}

document.getElementById("tabs").addEventListener("click", event => {
  const button = event.target.closest(".tab");
  if (!button) return;
  tab = button.getAttribute("data-tab") || "book";
  setStatus("");
  render();
  if (tab === "cursor") loadCursorStatus();
  if (tab === "news") {
    newsPane = "feed";
    loadNews();
  }
  if (tab === "book" && !wordBooks.length) loadWordBooks();
});

document.getElementById("logout").addEventListener("click", async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (err) { /* 本地会话照样清掉 */ }
  writeSession({});
  workspace = null;
  showGate();
});

document.getElementById("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const msg = document.getElementById("login-msg");
  msg.textContent = "";
  msg.classList.remove("bad");
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      json: {
        username: document.getElementById("user").value.trim(),
        password: document.getElementById("pass").value
      }
    });
    writeSession({ token: data.token, user: data.user || {} });
    msg.textContent = "正在读取词库…";
    await loadWorkspace();
    await loadWordBooks();
    showApp();
  } catch (error) {
    msg.textContent = explain(error);
    msg.classList.add("bad");
  }
});

async function boot() {
  if (!session.token) {
    showGate();
    return;
  }
  showApp();
  setStatus("正在读取词库…");
  render();
  try {
    await loadWorkspace();
    await loadWordBooks();
    setStatus("");
  } catch (error) {
    if (!session.token) return;
    setStatus(explain(error), true);
  }
  render();
}

boot();
