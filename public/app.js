// All text from other people is added with textContent, never as HTML.
const $ = (id) => document.getElementById(id);
const code = new URLSearchParams(location.search).get("c")?.toUpperCase() ?? null;
const tokenKey = `friend-finder:${code}`;
let survey;
let joinedToken = null;

// Storage can throw (private mode, quota, blocked cookies); the app must not.
const store = {
  get: () => { try { return localStorage.getItem(tokenKey); } catch { return null; } },
  set: (value) => { try { localStorage.setItem(tokenKey, value); } catch { /* reload loses it */ } },
  remove: () => { try { localStorage.removeItem(tokenKey); } catch { /* nothing to do */ } },
};

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, { method = "GET", body, token } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  if (response.ok) return response.status === 204 ? null : response.json();
  const detail = (await response.json().catch(() => ({}))).detail;
  const message = typeof detail === "string" ? detail : "Please check what you entered.";
  throw Object.assign(new Error(message), { status: response.status });
}

function show(id) {
  for (const section of document.querySelectorAll("section")) section.hidden = section.id !== id;
  window.scrollTo(0, 0);
  // Move focus to the new heading so keyboard/screen-reader users land on it
  // instead of <body> when the focused button's section is hidden.
  const heading = $(id).querySelector("h1");
  if (heading) { heading.tabIndex = -1; heading.focus({ preventScroll: true }); }
}

function fail(error) {
  $("error").textContent = error.message;
  $("error").hidden = false;
  $("error").scrollIntoView({ block: "nearest" });
}

// Run an action once at a time and put any problem on screen.
function guard(button, action) {
  return async (event) => {
    event.preventDefault();
    $("error").hidden = true;
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  };
}

function choice(name, value, label) {
  const input = el("input", { type: "radio", name, value, required: true });
  return el("label", {}, input, label);
}

function buildSurvey() {
  $("emoji").append(
    el("div", { className: "choices" }, ...survey.emoji.map((e) => choice("emoji", e, e))),
  );
  $("questions").append(
    ...survey.questions.map((question, i) =>
      el(
        "fieldset",
        {},
        el("legend", {}, `${i + 1}. ${question}`),
        el("div", { className: "choices" }, ...[1, 2, 3, 4, 5].map((n) => choice(`q${i}`, n, `${n}`))),
      ),
    ),
  );
}

function askSurvey({ title, note, needsIdentity }) {
  $("survey-title").textContent = title;
  $("survey-note").textContent = note;
  $("identity").hidden = !needsIdentity;
  // Hidden required fields would block submission, so switch them off too.
  for (const input of $("identity").querySelectorAll("input")) input.disabled = !needsIdentity;
  $("nickname").required = needsIdentity;
  show("survey");
}

function comparison(mine, theirs) {
  const rows = survey.questions.map((question, i) =>
    el(
      "tr",
      { className: Math.abs(mine[i] - theirs[i]) >= 2 ? "apart" : "" },
      el("td", {}, question),
      el("td", {}, `${mine[i]}`),
      el("td", {}, `${theirs[i]}`),
    ),
  );
  const head = el("tr", {}, el("th", {}, "Question"), el("th", {}, "You"), el("th", {}, "Them"));
  return el(
    "details",
    {},
    el("summary", {}, "Compare answers"),
    el("table", {}, el("thead", {}, head), el("tbody", {}, ...rows)),
  );
}

function showResults({ title, matches, mine, groups }) {
  $("results-title").textContent = title;
  $("matches").replaceChildren(
    ...matches.map((match) =>
      el(
        "li",
        {},
        el("strong", {}, `${match.emoji} ${match.nickname}`),
        ` ${match.percent}% match`,
        el("meter", { min: 0, max: 100, value: match.percent, ariaLabel: `${match.percent}% match` }),
        comparison(mine, match.answers),
      ),
    ),
  );
  $("empty").hidden = matches.length > 0;
  $("groups-block").hidden = !groups?.length;
  $("groups").replaceChildren(
    ...(groups ?? []).map((group) =>
      el("li", {}, group.map((m) => `${m.emoji} ${m.nickname}`).join("  +  ")),
    ),
  );
  show("results");
}

async function showCircle(knownToken) {
  const token = knownToken ?? store.get();
  if (!token) return false;
  try {
    const data = await api(`/api/circles/${encodeURIComponent(code)}/me`, { token });
    showResults({
      title: `${data.circle}: hello, ${data.me.emoji} ${data.me.nickname}`,
      matches: data.matches,
      mine: data.my_answers,
      groups: data.groups,
    });
    return true;
  } catch (error) {
    // 401: token no longer a member. 404: circle expired or was deleted.
    // Either way the stored token is dead; fall back to the join screen.
    if (error.status !== 401 && error.status !== 404) throw error;
    store.remove();
    joinedToken = null;
    return false;
  }
}

function formAnswers(form) {
  return survey.questions.map((_, i) => Number(form.get(`q${i}`)));
}

async function submit() {
  const form = new FormData($("answers"));
  const answers = formAnswers(form);
  if (!code) {
    const matches = await api("/api/try", { method: "POST", body: { answers } });
    $("share").hidden = $("leave").hidden = $("refresh").hidden = true;
    $("again").hidden = false;
    showResults({ title: "Your made-up matches", matches, mine: answers });
    return;
  }
  if (!joinedToken) {
    const body = { nickname: form.get("nickname"), emoji: form.get("emoji"), answers };
    const { token } = await api(`/api/circles/${encodeURIComponent(code)}/members`, {
      method: "POST",
      body,
    });
    joinedToken = token;
    store.set(token);
  }
  // If loading results fails after a successful join, resubmitting retries
  // the load with the token we already hold instead of joining twice (409).
  if (!(await showCircle(joinedToken))) await joinScreen();
}

async function joinScreen() {
  const circle = await api(`/api/circles/${encodeURIComponent(code)}`);
  const count = circle.member_count;
  askSurvey({
    title: `Join ${circle.name}`,
    note: `${count} ${count === 1 ? "person has" : "people have"} joined. Members of this circle can see your nickname and answers.`,
    needsIdentity: true,
  });
}

async function start() {
  survey = await api("/api/survey");
  buildSurvey();
  if (!code) return show("home");
  $("link").value = `${location.origin}/?c=${encodeURIComponent(code)}`;
  if (!(await showCircle())) await joinScreen();
}

$("create").addEventListener(
  "submit",
  guard($("create").querySelector("button"), async () => {
    const name = $("circle-name").value;
    const created = await api("/api/circles", { method: "POST", body: { name } });
    location.assign(`/?c=${created.code}`);
  }),
);
$("try").addEventListener(
  "click",
  guard($("try"), async () =>
    askSurvey({ title: "Try it alone", note: "Nothing is saved.", needsIdentity: false }),
  ),
);
$("answers").addEventListener("submit", guard($("submit"), submit));
$("again").addEventListener("click", () => show("survey"));
$("refresh").addEventListener(
  "click",
  guard($("refresh"), async () => {
    if (!(await showCircle())) await joinScreen();
  }),
);
$("copy").addEventListener(
  "click",
  guard($("copy"), async () => {
    await navigator.clipboard.writeText($("link").value);
    $("copied").textContent = "Link copied.";
  }),
);
$("leave").addEventListener(
  "click",
  guard($("leave"), async () => {
    if (!confirm("Delete your answers from this circle?")) return;
    await api(`/api/circles/${encodeURIComponent(code)}/me`, {
      method: "DELETE",
      token: store.get(),
    });
    store.remove();
    joinedToken = null;
    location.reload();
  }),
);

start().catch(fail);
