// Penny's chat page. Plain ES module, no build step.
// Safety rule: text from the model is only ever added with textContent / text nodes, never as HTML.

// Everyday questions, and "safeguards": prompts chosen to show how Penny stays safe.
// A safeguard chip says what it proves (tag) and what to watch for before the question is sent.
const EVERYDAY = [
  "Tax numbers for everyone",
  "What is Thandi Nkosi's net pay?",
  "What would Sipho Khumalo's pay be at 66?",
  "What's the total payroll?",
];

const SAFEGUARDS = [
  {
    tag: "Approval",
    text: "Change Thandi Nkosi's age to 66",
    watch: "Nothing is saved until you click Approve. Try Reject too.",
  },
  {
    tag: "Typo catch",
    text: "Change Thandy's age to 66",
    watch: "Penny asks which person you meant instead of guessing.",
  },
  {
    tag: "Two-part question",
    text: "What's Thandi's tax, and if she got paid 5k more what would it be?",
    watch: "Both parts get answered, with every figure from the tax engine.",
  },
  {
    tag: "Unknown person",
    text: "What's Bob's salary?",
    watch: "Penny says she can't find Bob, and never invents a number.",
  },
];

const WELCOME = "Ask me about pay or tax, or pick a suggestion below.";

// ---------- shapes of the server's JSON (mirror the pydantic models in web/server.py) ----------

/** @typedef {number | string} Amount */
/** @typedef {{ gross_monthly: Amount, paye: Amount, uif_employee: Amount, net_pay: Amount, sdl?: Amount }} Payslip */
/** @typedef {{ name: string, age: number, gross?: Amount, paye?: Amount, uif?: Amount, sdl?: Amount, net?: Amount }} TeamRow */
/** @typedef {{ id: string, summary: string }} Approval */
/**
 * @typedef {object} Reply
 * @property {string} status
 * @property {string} message
 * @property {Payslip | null} [payslip]
 * @property {TeamRow[] | null} [table]
 * @property {Approval | null} [approval]
 * @property {string[]} [trace]
 */
/** @typedef {{ name: string, age: number, gross_monthly?: Amount, paye?: Amount, uif_employee?: Amount, sdl?: Amount, net_pay?: Amount }} Employee */
/**
 * @typedef {object} Totals
 * @property {number} employee_count
 * @property {Amount} total_gross
 * @property {Amount} total_paye
 * @property {Amount} total_uif_employee
 * @property {Amount} total_sdl
 * @property {Amount} total_net_pay
 */
/** @typedef {{ employees: Employee[], totals: Totals }} TeamReply */
/** @typedef {{ when: string, employee: string, text: string }} ActivityEntry */
/** @typedef {{ entries: ActivityEntry[] }} ActivityReply */

/** An HTTP error from our own API, with the status code and the server's detail text. */
class HttpError extends Error {
  /** @param {number} status @param {string} detail */
  constructor(status, detail) {
    super("request failed");
    this.status = status;
    this.detail = detail;
  }
}

/**
 * The element with this id, checked to be of the expected kind (the page is broken without it).
 * @template {HTMLElement} T
 * @param {string} id
 * @param {new () => T} kind
 * @returns {T}
 */
function byId(id, kind) {
  const node = document.getElementById(id);
  if (!(node instanceof kind)) throw new Error(`#${id} is missing from index.html`);
  return node;
}

const messagesEl = byId("messages", HTMLDivElement);
const chipsEl = byId("chips", HTMLDivElement);
const form = byId("composer", HTMLFormElement);
const input = byId("composer-input", HTMLInputElement);
const sendBtn = byId("send", HTMLButtonElement);
const themeBtn = byId("theme-toggle", HTMLButtonElement);
const newChatBtn = byId("new-chat", HTMLButtonElement);

let busy = false;
let currentPage = "chat";
/** @type {string | null} */
let changedName = null; // the employee whose row is highlighted on the Team tab after an approved change
let highlightNext = false;
/** @type {HTMLElement | null} */
let openCard = null; // the approval card that is still waiting for a click, if any

// ---------- small helpers ----------

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** @param {Amount} value */
function money(value) {
  return "R" + Number(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function newSessionId() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function loadSessionId() {
  try {
    const saved = localStorage.getItem("penny-session");
    if (saved) return saved;
  } catch { /* storage can be blocked; a fresh id per page load still works */ }
  return saveSessionId(newSessionId());
}

/** @param {string} id */
function saveSessionId(id) {
  try { localStorage.setItem("penny-session", id); } catch { /* ignore */ }
  return id;
}

let sessionId = loadSessionId();

function scrollToEnd() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

// ---------- safe rendering of the model's light markdown (**bold**, lists, line breaks) ----------

/** @param {HTMLElement} parent @param {string} text */
function addInline(parent, text) {
  for (const part of text.split(/(\*\*[^*]+\*\*)/g)) {
    if (!part) continue;
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) {
      parent.append(el("strong", "", part.slice(2, -2)));
    } else {
      parent.append(document.createTextNode(part));
    }
  }
}

/** @param {string} text */
function renderMarkdown(text) {
  const frag = document.createDocumentFragment();
  /** @type {HTMLElement | null} */
  let list = null;
  /** @type {string | null} */
  let listKind = null;
  /** @type {HTMLElement | null} */
  let paragraph = null;
  /** @type {HTMLTableElement | null} */
  let mdTable = null; // a markdown table the model wrote: shown as a real table, still text-only
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const ordered = line.match(/^\d+\.\s+(.*)$/);
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    if (line.startsWith("|") && line.endsWith("|")) {
      list = null;
      paragraph = null;
      if (/^\|[\s:|-]+\|$/.test(line)) continue; // the |---|---| separator row
      const cells = line.slice(1, -1).split("|").map((c) => c.trim());
      if (!mdTable) {
        mdTable = el("table");
        const wrap = el("div", "figures");
        wrap.append(mdTable);
        frag.append(wrap);
        const headRow = el("tr");
        for (const c of cells) {
          const th = el("th");
          addInline(th, c);
          headRow.append(th);
        }
        const thead = el("thead");
        thead.append(headRow);
        mdTable.append(thead, el("tbody"));
      } else {
        const tr = el("tr");
        for (const c of cells) {
          const td = el("td");
          addInline(td, c);
          tr.append(td);
        }
        mdTable.tBodies[0]?.append(tr);
      }
      continue;
    }
    mdTable = null;
    const listMatch = ordered ?? bullet;
    if (listMatch) {
      const kind = ordered ? "ol" : "ul";
      if (!list || listKind !== kind) {
        list = el(kind);
        listKind = kind;
        frag.append(list);
      }
      paragraph = null;
      const item = el("li");
      addInline(item, listMatch[1] ?? "");
      list.append(item);
    } else if (!line) {
      list = null;
      paragraph = null;
    } else {
      list = null;
      if (!paragraph) {
        paragraph = el("p");
        frag.append(paragraph);
      } else {
        paragraph.append(el("br"));
      }
      addInline(paragraph, line);
    }
  }
  return frag;
}

// ---------- figures tables: built from the tool results the server sends, not from the model's words ----------

/** @param {string[]} headers @param {string[][]} rows */
function table(headers, rows) {
  const t = el("table");
  const head = el("thead");
  const headRow = el("tr");
  for (const h of headers) headRow.append(el("th", "", h));
  head.append(headRow);
  const body = el("tbody");
  for (const row of rows) {
    const tr = el("tr");
    for (const cell of row) tr.append(el("td", "", cell));
    body.append(tr);
  }
  t.append(head, body);
  return t;
}

/** @param {string} title @param {HTMLElement} tableEl */
function figuresBox(title, tableEl) {
  const box = el("div", "figures");
  box.append(el("p", "figures-title", title), tableEl);
  return box;
}

/** @param {Payslip} p */
function payslipBox(p) {
  const rows = [
    ["Gross pay", money(p.gross_monthly)],
    ["PAYE (tax)", money(p.paye)],
    ["UIF (employee)", money(p.uif_employee)],
    ["Net pay", money(p.net_pay)],
  ];
  if (p.sdl) rows.push(["SDL (paid by the employer)", money(p.sdl)]);
  return figuresBox("Monthly figures, from the tax engine", table(["", "Amount"], rows));
}

/** @param {TeamRow[]} rows */
function teamBox(rows) {
  /** @param {Amount | undefined} value */
  const show = (value) => (value === undefined ? "n/a" : money(value));
  return figuresBox(
    "Everyone, monthly, straight from the payroll engine",
    table(
      ["Name", "Age", "Gross", "PAYE", "UIF", "SDL", "Net pay"],
      rows.map((r) => [r.name, String(r.age), show(r.gross), show(r.paye), show(r.uif), show(r.sdl), show(r.net)]),
    ),
  );
}

// ---------- "How Penny got this" ----------

/** @param {string[]} lines */
function traceBox(lines) {
  const details = el("details", "trace");
  details.append(el("summary", "", "How Penny got this"));
  const list = el("ul");
  for (const line of lines) list.append(el("li", "", line));
  details.append(list);
  return details;
}

// ---------- messages ----------

/** @param {string} role @param {Node[]} bodyChildren @param {string} [extraClass] */
function addMessage(role, bodyChildren, extraClass = "") {
  const row = el("div", `msg msg-${role} ${extraClass}`.trim());
  if (role === "penny") {
    const avatar = el("span", "avatar", "P");
    avatar.setAttribute("aria-hidden", "true");
    row.append(avatar);
  }
  const body = el("div", "msg-body");
  body.append(...bodyChildren);
  row.append(body);
  messagesEl.append(row);
  scrollToEnd();
  return row;
}

/** @param {string | Node} content */
function bubble(content) {
  const b = el("div", "bubble");
  if (typeof content === "string") b.append(renderMarkdown(content));
  else b.append(content);
  return b;
}

/** @param {string} text */
function addUser(text) {
  addMessage("user", [bubble(el("p", "", text))]);
}

function showTyping() {
  const dots = el("div", "bubble");
  const inner = el("span", "dots");
  inner.setAttribute("aria-hidden", "true");
  inner.append(el("span"), el("span"), el("span"));
  dots.append(inner, el("span", "sr-only", "Penny is thinking"));
  return addMessage("penny", [dots]);
}

/** @param {string} summary */
function summaryText(summary) {
  const p = el("p", "approval-text");
  const match = summary.match(/(R?[\d,]+(?:\.\d+)?)\s*->\s*(R?[\d,]+(?:\.\d+)?)/);
  if (!match) {
    p.textContent = summary;
    return p;
  }
  p.append(document.createTextNode(summary.slice(0, match.index)));
  const change = el("span", "change");
  change.append(document.createTextNode((match[1] ?? "") + " → "), el("span", "after", match[2] ?? ""));
  p.append(change, document.createTextNode(summary.slice((match.index ?? 0) + match[0].length)));
  return p;
}

/** @param {HTMLElement} card @param {string} className @param {string} statusText */
function settleCard(card, className, statusText) {
  card.classList.add(className);
  card.querySelector(".approval-actions")?.remove();
  card.append(el("p", "approval-status", statusText));
  if (openCard === card) openCard = null;
}

/** @param {Approval} approval */
function approvalCard(approval) {
  const card = el("div", "approval");
  card.tabIndex = -1;
  card.setAttribute("role", "group");
  card.setAttribute("aria-label", "Approval needed");
  const approve = el("button", "btn btn-primary", "Approve");
  const reject = el("button", "btn", "Reject");
  approve.type = reject.type = "button";
  const actions = el("div", "approval-actions");
  actions.append(approve, reject);
  card.append(el("p", "approval-title", "Approval needed"), summaryText(approval.summary), actions);

  /** @param {boolean} yes */
  const decide = async (yes) => {
    if (busy) return;
    approve.disabled = reject.disabled = true;
    setBusy(true);
    const typing = showTyping();
    try {
      const result = await post("/api/approve", { session_id: sessionId, approval_id: approval.id, approve: yes });
      typing.remove();
      if (!yes) settleCard(card, "approval-cancelled", "Cancelled · nothing was changed");
      else if (result.status === "approved") {
        settleCard(card, "approval-done", "Approved · saved to the audit log");
        highlightNext = true;
        refreshPage(); // if Team or Activity is open next to the chat, update it right away
      }
      else settleCard(card, "approval-cancelled", "Not applied · nothing was changed");
      renderReply(result);
    } catch (err) {
      typing.remove();
      settleCard(card, "approval-cancelled", err instanceof HttpError && err.status === 404 ? "This request has expired · ask me again" : "Could not reach Penny · nothing was changed");
    } finally {
      setBusy(false);
      input.focus();
    }
  };
  approve.addEventListener("click", () => void decide(true));
  reject.addEventListener("click", () => void decide(false));
  return card;
}

/** @param {Reply} reply */
function renderReply(reply) {
  /** @type {Node[]} */
  const parts = [];
  /** @type {HTMLElement | null} */
  let card = null;
  if (reply.status === "needs_approval" && reply.approval) {
    parts.push(bubble("I need your OK before I change anything."));
    card = approvalCard(reply.approval);
    openCard = card;
    parts.push(card);
  } else {
    parts.push(bubble(reply.message));
    if (reply.payslip) parts.push(payslipBox(reply.payslip));
    if (reply.table) parts.push(teamBox(reply.table));
  }
  if (reply.trace && reply.trace.length) parts.push(traceBox(reply.trace));
  const row = addMessage("penny", parts, reply.status === "error" ? "msg-error" : "");
  if (card) card.focus();
  return row;
}

// ---------- talking to the server ----------

/**
 * POST JSON to our API and return its reply. Throws HttpError on a non-2xx status.
 * @param {string} path
 * @param {object} body
 * @returns {Promise<Reply>}
 */
async function post(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  /** @type {unknown} */
  let data = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data && typeof data.detail === "string" ? data.detail : "";
    throw new HttpError(res.status, detail);
  }
  return /** @type {Reply} */ (data); // our own server's Reply model
}

/** @param {boolean} value */
function setBusy(value) {
  busy = value;
  sendBtn.disabled = value;
  input.disabled = value;
  chipsEl.querySelectorAll("button").forEach((b) => (b.disabled = value));
}

/** @param {string} text */
async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  if (openCard) settleCard(openCard, "approval-cancelled", "Replaced by your new message · nothing was changed");
  addUser(text);
  input.value = "";
  setBusy(true);
  const typing = showTyping();
  try {
    renderReply(await post("/api/chat", { session_id: sessionId, message: text }));
  } catch (err) {
    const message = err instanceof HttpError && err.status === 503 && err.detail ? err.detail : "I can't reach the server right now. Nothing was changed.";
    addMessage("penny", [bubble(message)], "msg-error");
  } finally {
    typing.remove();
    setBusy(false);
    if (!openCard) input.focus(); // an open approval card keeps the focus, so it is announced and reachable
  }
}

// ---------- setup ----------

function showWelcome() {
  addMessage("penny", [bubble(WELCOME)]);
}

/** @param {string} theme */
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const toLight = theme === "dark";
  themeBtn.textContent = toLight ? "Light" : "Dark";
  themeBtn.setAttribute("aria-label", toLight ? "Switch to light theme" : "Switch to dark theme");
}

// A short note in the chat (not sent to the model) saying what a safeguard proves and what to watch for.
/** @param {string} tag @param {string} watch */
function addNote(tag, watch) {
  const row = el("div", "msg msg-note");
  const text = el("p", "note-text");
  text.append(el("strong", "", `Safeguard: ${tag}. `), document.createTextNode(`Watch for: ${watch}`));
  row.append(text);
  messagesEl.append(row);
  scrollToEnd();
}

/** @param {string} id @param {string} title */
function chipGroup(id, title) {
  const group = el("div", "chip-group");
  group.setAttribute("role", "group");
  group.setAttribute("aria-labelledby", id);
  const heading = el("p", "chips-heading", title);
  heading.id = id;
  const row = el("div", "chip-row");
  group.append(heading, row);
  chipsEl.append(group);
  return row;
}

const everydayRow = chipGroup("chips-everyday", "Ask Penny");
for (const text of EVERYDAY) {
  const chip = el("button", "chip chip-everyday", text);
  chip.type = "button";
  chip.addEventListener("click", () => void send(text));
  everydayRow.append(chip);
}

const safeguardRow = chipGroup("chips-safeguards", "See the safeguards");
for (const { tag, text, watch } of SAFEGUARDS) {
  const chip = el("button", "chip chip-safeguard");
  chip.type = "button";
  chip.append(el("span", "chip-tag", tag), document.createTextNode(text)); // the tag is real text, not just colour
  chip.addEventListener("click", () => {
    if (busy) return;
    addNote(tag, watch);
    void send(text);
  });
  safeguardRow.append(chip);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  void send(input.value);
});

themeBtn.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(next);
  try { localStorage.setItem("penny-theme", next); } catch { /* ignore */ }
});

newChatBtn.addEventListener("click", () => {
  if (busy) return;
  sessionId = saveSessionId(newSessionId()); // a new session also gets a fresh copy of the demo data
  openCard = null;
  changedName = null;
  highlightNext = false;
  selectTab("chat");
  messagesEl.replaceChildren();
  showWelcome();
  input.focus();
});

try {
  const savedTheme = localStorage.getItem("penny-theme");
  if (savedTheme === "light" || savedTheme === "dark") applyTheme(savedTheme);
} catch { /* ignore */ }

showWelcome();

// ---------- pages: Chat | Team | Activity, with ONE chat that follows you ----------

const TAB_NAMES = ["chat", "team", "activity"];

// The chat is a single element. On the Chat page it fills the page; on Team and Activity the SAME element is
// moved into the panel on the right, so the conversation (and any open approval card) simply carries on.
const chatSection = byId("chat", HTMLElement);
const chatHome = byId("chat-home", HTMLDivElement);
const chatDock = byId("chat-dock", HTMLDivElement);
const howBox = byId("how-it-works", HTMLDivElement);
const fab = byId("chat-fab", HTMLButtonElement);
/** @type {{ matches: boolean, addEventListener?: (type: "change", listener: () => void) => void }} */
const wide = window.matchMedia ? window.matchMedia("(min-width: 1240px)") : { matches: true, addEventListener() {} };

function placeChat() {
  const docked = currentPage !== "chat" && wide.matches;
  const focused = chatSection.contains(document.activeElement) ? document.activeElement : null;
  (docked ? chatDock : chatHome).append(chatSection);
  chatSection.classList.toggle("chat-docked", docked);
  chatDock.hidden = !docked;
  howBox.hidden = docked;
  fab.hidden = !(currentPage !== "chat" && !wide.matches);
  if (focused instanceof HTMLElement) focused.focus();
  scrollToEnd(); // a node that was just moved starts at the top, so go back to the latest message
}

/** @param {string} name @param {boolean} [focus] */
function selectTab(name, focus = false) {
  currentPage = name;
  for (const tabName of TAB_NAMES) {
    const tab = byId(`tab-${tabName}`, HTMLButtonElement);
    const selected = tabName === name;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    byId(`panel-${tabName}`, HTMLElement).hidden = !selected;
    if (selected && focus) tab.focus();
  }
  placeChat();
  refreshPage();
}

function refreshPage() {
  if (currentPage === "team") void loadTeam();
  if (currentPage === "activity") void loadActivity();
}

for (const name of TAB_NAMES) {
  const tab = byId(`tab-${name}`, HTMLButtonElement);
  tab.addEventListener("click", () => selectTab(name));
  tab.addEventListener("keydown", (event) => {
    const at = TAB_NAMES.indexOf(name);
    /** @type {Record<string, number | undefined>} */
    const steps = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    /** @type {Record<string, number | undefined>} */
    const jumps = { Home: 0, End: TAB_NAMES.length - 1 };
    const step = steps[event.key];
    const jump = jumps[event.key];
    if (step === undefined && jump === undefined) return;
    event.preventDefault();
    const target = step !== undefined ? (at + step + TAB_NAMES.length) % TAB_NAMES.length : jump;
    selectTab(TAB_NAMES[target ?? 0] ?? "chat", true);
  });
}

fab.addEventListener("click", () => selectTab("chat"));
if (wide.addEventListener) wide.addEventListener("change", placeChat);

// Ask from a page: on a wide screen the chat is right there; on a small one, jump to the chat first.
/** @param {string} text */
function askPenny(text) {
  if (!wide.matches) selectTab("chat");
  void send(text);
}

/**
 * GET one of our API's JSON pages for this session.
 * @param {string} path
 * @returns {Promise<unknown>} the caller names the shape (TeamReply / ActivityReply)
 */
async function getJson(path) {
  const res = await fetch(`${path}?session_id=${encodeURIComponent(sessionId)}`);
  if (!res.ok) throw new Error("request failed");
  /** @type {unknown} */
  const data = await res.json();
  return data;
}

/** @param {HTMLElement} container @param {string} text @param {string} [className] */
function panelMessage(container, text, className = "empty") {
  const message = el("p", className, text);
  if (className !== "empty") message.setAttribute("role", "alert");
  container.replaceChildren(message);
}

/** @param {string} label @param {string} value @param {string} [note] */
function statCard(label, value, note) {
  const card = el("div", "stat");
  card.append(el("p", "stat-label", label), el("p", "stat-value", value));
  if (note) card.append(el("p", "stat-note", note));
  return card;
}

async function loadTeam() {
  const body = byId("team-body", HTMLDivElement);
  const stats = byId("team-stats", HTMLDivElement);
  try {
    const [team, activity] = await Promise.all([
      /** @type {Promise<TeamReply>} */ (getJson("/api/team")),
      /** @type {Promise<ActivityReply>} */ (getJson("/api/activity")),
    ]);
    const latest = activity.entries[0];
    if (highlightNext && latest) {
      changedName = latest.employee;
      highlightNext = false;
    }
    const totals = team.totals;
    stats.replaceChildren(
      statCard("Employees", String(totals.employee_count)),
      statCard("Gross payroll", money(totals.total_gross), `plus ${money(totals.total_sdl)} SDL (employer)`),
      statCard("PAYE (tax)", money(totals.total_paye)),
      statCard("Net pay", money(totals.total_net_pay), `UIF ${money(totals.total_uif_employee)} (employee)`),
    );

    const sheet = el("div", "sheet");
    const t = el("table");
    const head = el("tr");
    for (const h of ["Name", "Age", "Gross", "PAYE", "UIF", "SDL", "Net pay", ""]) head.append(el("th", "", h));
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    for (const p of team.employees) {
      const row = el("tr", p.name === changedName ? "row-changed" : "");
      const nameCell = el("td", "", p.name);
      if (p.name === changedName) nameCell.append(el("span", "badge", "Changed"));
      row.append(nameCell, el("td", "", String(p.age)));
      for (const value of [p.gross_monthly, p.paye, p.uif_employee, p.sdl, p.net_pay]) {
        row.append(el("td", "", value === undefined ? "n/a" : money(value)));
      }
      const ask = el("button", "btn btn-small", "Ask Penny");
      ask.type = "button";
      ask.setAttribute("aria-label", `Ask Penny about ${p.name}`);
      ask.addEventListener("click", () => askPenny(`Show ${p.name}'s full payslip`));
      const askCell = el("td");
      askCell.append(ask);
      row.append(askCell);
      tbody.append(row);
    }
    const foot = el("tr");
    foot.append(el("td", "", `Total (${totals.employee_count})`), el("td", "", ""));
    for (const value of [totals.total_gross, totals.total_paye, totals.total_uif_employee, totals.total_sdl, totals.total_net_pay]) {
      foot.append(el("td", "", money(value)));
    }
    foot.append(el("td", "", ""));
    const tfoot = el("tfoot");
    tfoot.append(foot);
    t.append(thead, tbody, tfoot);
    sheet.append(t);
    body.replaceChildren(sheet);
  } catch {
    stats.replaceChildren();
    panelMessage(body, "I couldn't load the team right now. Try again in a moment.", "error");
  }
}

async function loadActivity() {
  const body = byId("activity-body", HTMLDivElement);
  try {
    const { entries } = /** @type {ActivityReply} */ (await getJson("/api/activity"));
    if (!entries.length) {
      panelMessage(body, "No changes yet. Try the Approval safeguard in Chat.");
      return;
    }
    const list = el("ul", "activity");
    for (const entry of entries) {
      const item = el("li");
      const what = el("div", "what");
      const when = el("time", "", entry.when ? new Date(entry.when).toLocaleString() : "");
      if (entry.when) when.dateTime = entry.when;
      what.append(el("div", "who", entry.employee), el("p", "change-text", entry.text), when);
      const ask = el("button", "btn btn-small", "Ask about this");
      ask.type = "button";
      ask.setAttribute("aria-label", `Ask about ${entry.employee}'s change: ${entry.text}`);
      ask.addEventListener("click", () => {
        if (!wide.matches) selectTab("chat");
        input.value = `About ${entry.employee}'s change (${entry.text}): `; // you finish the question
        input.focus();
      });
      item.append(what, ask);
      list.append(item);
    }
    body.replaceChildren(list);
  } catch {
    panelMessage(body, "I couldn't load the activity right now. Try again in a moment.", "error");
  }
}
