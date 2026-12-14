// TripMate AI frontend.
// Streams agent progress (server-sent events) and prints the plan section by section as each agent finishes.
// Model and API text is only ever inserted as text (never innerHTML), so it cannot inject markup.
"use strict";

const $ = (sel) => document.querySelector(sel);
const AGENTS = ["supervisor", "destination", "transport", "stay", "itinerary", "budget"];
const MODES = { flight: "Flight", train: "Train", bus: "Bus" };
const SVG_NS = "http://www.w3.org/2000/svg";

const drawer = $("#drawer"),
  rail = $(".rail"),
  phone = matchMedia("(max-width: 860px)");
let landing = true,
  draft,
  requestVersion = 0;
function layout() {
  document.body.classList.toggle("home", landing);
  if (landing || phone.matches) {
    if (rail.parentNode !== drawer) drawer.append(rail);
  } else {
    drawer.close();
    if (rail.parentNode === drawer) $(".app").prepend(rail);
  }
}
function showPanel(tab) {
  selectTab(tab);
  if (tab === "runs") loadRuns();
  if (rail.parentNode === drawer && !drawer.open) drawer.showModal();
  $(tab === "chat" ? "#input" : "#tab-runs").focus();
  scrollChat();
}
phone.addEventListener("change", layout);
$("#saved").onclick = () => showPanel("runs");
$("#chat").onclick = () => showPanel("chat");
$("#restart").onclick = () => $("#new-run").click();
$("#close").onclick = () => drawer.close();
function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function save(key, value) {
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {}
}
let threadId = read("tripmate-thread");
let plan = null; // everything the agents have produced for the current run
let busy = false;
const printed = new Map(); // section -> signature already on the sheet (drives the impression animation)

// ---------- small helpers ----------
function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) node.append(kid);
  return node;
}
function icon(id, cls) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#${id}`);
  svg.append(use);
  return svg;
}
const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const rs = (n) => inr.format(Math.round(n || 0));
const asDate = (iso) => new Date(`${iso}T00:00:00`);
const fmtDay = (iso) =>
  asDate(iso).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
const fmtShort = (iso) => asDate(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
function dateRange(start, days) {
  const a = asDate(start);
  const b = new Date(a);
  b.setDate(a.getDate() + days - 1);
  const year = b.getFullYear();
  if (a.getMonth() === b.getMonth())
    return `${a.getDate()}–${b.getDate()} ${b.toLocaleDateString("en-IN", { month: "short" })} ${year}`;
  return `${fmtShort(start)} – ${b.toLocaleDateString("en-IN", { day: "numeric", month: "short" })} ${year}`;
}
const runNo = (id) => `TM-${String(id).padStart(3, "0")}`;

// ---------- pass strip (one carved block per agent) ----------
const defaultPassText = Object.fromEntries(
  [...document.querySelectorAll(".pass")].map((li) => [
    li.dataset.agent,
    li.querySelector(".pass-state").textContent,
  ]),
);

function setPass(agent, state, text, again = false) {
  const li = document.querySelector(`.pass[data-agent="${agent}"]`);
  li.classList.remove("is-working", "is-done", "is-again");
  if (state) li.classList.add(`is-${state}`);
  if (again) li.classList.add("is-again");
  li.querySelector(".pass-state").textContent = text ?? defaultPassText[agent];
}
function resetPasses() {
  AGENTS.forEach((a) => setPass(a, null));
}
const isDone = (agent) => document.querySelector(`.pass[data-agent="${agent}"]`).classList.contains("is-done");

function passText(agent, p) {
  if (agent === "supervisor")
    return p.status === "needs_info" ? "Needs details" : `${p.brief.days} days · ${p.brief.travellers} pax`;
  if (agent === "destination") {
    const w = p.destination_info.weather;
    return !w.available
      ? "Weather unavailable"
      : w.basis.startsWith("Live")
        ? "Live forecast"
        : "Last year's weather";
  }
  if (["transport", "stay"].includes(agent) && p[agent === "transport" ? "flights" : "hotels"].available === false)
    return "Search failed";
  if (agent === "transport") {
    const s = p.flights.selected;
    const est = (s?.estimate ?? p.flights.estimate) ? " est." : "";
    return s ? `${MODES[s.mode || "flight"]} ${rs(s.price_per_person)}${est}` : "No fares found";
  }
  if (agent === "stay" && p.hotels.day_trip) return "Day trip";
  if (agent === "stay") {
    const h = p.hotels.selected;
    return h ? `${rs(h.price_per_night)} / night` : "No hotel found";
  }
  if (agent === "itinerary") return `${p.itinerary.days.length} days planned`;
  const r = p.budget_report;
  return r.within_budget === true ? "Within budget" : r.within_budget === false ? "Over budget" : "Not checked";
}

// Show a finished plan (restored or saved) with every block printed.
function passesFromPlan(p) {
  resetPasses();
  if (!p?.brief) return;
  setPass("supervisor", "done", passText("supervisor", p));
  for (const [agent, key] of [
    ["destination", "destination_info"],
    ["transport", "flights"],
    ["stay", "hotels"],
    ["itinerary", "itinerary"],
    ["budget", "budget_report"],
  ]) {
    if (p[key]) setPass(agent, "done", passText(agent, p), agent === "stay" && p.budget_report?.round > 0);
  }
}

function advancePasses(node, data) {
  if (node === "supervisor") {
    resetPasses();
    setPass("supervisor", "done", passText("supervisor", plan));
    if (plan.status !== "needs_info")
      ["destination", "transport", "stay"].forEach((a) => setPass(a, "working", "Working…"));
    return;
  }
  if (node === "stay") {
    const again = plan.budget_report?.retry === true;
    setPass("stay", "done", again ? `Cheaper: ${passText("stay", plan)}` : passText("stay", plan), again);
    if (again) setPass("budget", "working", "Re-checking…");
  } else if (["destination", "transport", "itinerary"].includes(node)) {
    setPass(node, "done", passText(node, plan));
  } else if (node === "budget") {
    const r = data.budget_report;
    if (r.retry) {
      setPass("budget", "done", `Over · retry ${r.round + 1} of 3`);
      setPass("stay", "working", "Finding a cheaper hotel…", true);
    } else setPass("budget", "done", passText("budget", plan));
  }
  if (["destination", "transport", "stay"].every(isDone) && !isDone("itinerary") && !plan.itinerary)
    setPass("itinerary", "working", "Writing the days…");
  if (node === "itinerary") setPass("budget", "working", "Adding it up…");
}

// ---------- conversation ----------
function scrollChat() {
  const m = $("#messages");
  m.scrollTop = m.scrollHeight;
}
function addUser(text) {
  $("#messages").append(el("li", { class: "msg msg-user", text }));
  scrollChat();
}
function addBot(text, error = false) {
  const body = el("div", { text });
  const li = el(
    "li",
    { class: `msg msg-bot${error ? " msg-error" : ""}` },
    icon(error ? "i-alert" : "b-supervisor"),
    body,
  );
  $("#messages").append(li);
  scrollChat();
  return { li, body };
}
function greet() {
  const { li } = addBot(
    "Hi! Fill in the form, or just tell me your trip here in your own words. I'll ask if anything is missing.",
  );
  li.append(
    el(
      "div",
      { class: "examples", style: "grid-column:2;margin-top:.6rem" },
      EXAMPLES.map((t) => el("button", { class: "example", type: "button", text: t, onclick: () => send(t) })),
    ),
  );
}
const EXAMPLES = [
  "Goa from Delhi, 5 days, 2 people, ₹50,000, beaches and local food",
  "4 friends, Mumbai to Jaipur, 3 days in February, ₹60k, forts and street food",
  "Solo trip to Rishikesh from Delhi next month, 2 days, under ₹15,000",
];

let log = null; // the run log of the turn in progress
function startLog() {
  const phone = matchMedia("(max-width: 860px)").matches;
  const { li, body } = addBot(`On it! Your plan is appearing ${phone ? "above" : "on the right"}.`);
  if (phone) $("#passes").scrollIntoView({ block: "start" });
  const list = el("ol");
  const details = el(
    "details",
    { class: "runlog", open: true },
    el("summary", {}, icon("i-plus"), el("span", { text: "Show steps" })),
    list,
  );
  li.append(details);
  log = { body, list, details, steps: 0 };
}
function logStep(ev) {
  if (!log) return;
  log.steps += 1;
  const again = ev.node === "budget" && ev.data?.budget_report?.retry;
  log.list.append(
    el(
      "li",
      { class: again ? "again" : "" },
      icon(`b-${AGENTS.includes(ev.node) ? ev.node : ev.node === "research" ? "destination" : "budget"}`),
      el("span", { text: ev.text }),
    ),
  );
  log.details.querySelector("summary span").textContent = `Show steps (${log.steps})`;
  scrollChat();
}

// ---------- streaming ----------
function setBusy(on) {
  busy = on;
  $("#new-run").disabled = on;
  $("#saved").disabled = on;
  $("#tab-runs").disabled = on;
  $("#send").disabled = on;
  $("#send-label").textContent = on ? "Planning" : "Send";
  if (draft) draft.querySelector(".btn-plan").disabled = on;
  document.querySelectorAll("[data-approve]").forEach((b) => (b.disabled = on));
}

async function stream(url, body) {
  requestVersion++;
  drawer.close();
  setBusy(true);
  renderPlan();
  startLog();
  $("#sheet").scrollTop = 0;
  window.scrollTo(0, 0);
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = Array.isArray(err.detail) ? "Please write between 1 and 2000 characters." : err.detail;
      throw new Error(detail || `The server answered ${res.status}.`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "",
      finished = false;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop();
      for (const chunk of chunks)
        if (chunk.startsWith("data: ")) {
          const event = JSON.parse(chunk.slice(6));
          if (["result", "error"].includes(event.type)) finished = true;
          onEvent(event);
        }
    }
    if (!finished) fail("Connection interrupted. Please try again.");
  } catch (e) {
    fail(e.message === "Failed to fetch" ? "Can't reach the TripMate server. Is it running?" : e.message);
  } finally {
    setBusy(false);
    if (log) log.details.open = false;
    const failed = log?.body.parentElement.classList.contains("msg-error");
    log = null;
    document.querySelectorAll(".pass.is-working").forEach((li) => setPass(li.dataset.agent, null, "Stopped"));
    renderPlan();
    if (failed) showPanel("chat");
  }
}

function fail(message) {
  if (plan?.status === "planning") plan = null;
  if (log) {
    log.body.textContent = message;
    log.body.parentElement.classList.add("msg-error");
  } else addBot(message, true);
}

function onEvent(ev) {
  if (ev.type === "step") {
    logStep(ev);
    plan ||= {};
    if (ev.node === "supervisor" && ev.data.status === "planning") {
      for (const k of ["destination_info", "flights", "hotels", "itinerary", "budget_report", "trip_id"])
        delete plan[k];
    }
    Object.assign(plan, ev.data);
    advancePasses(ev.node, ev.data);
    renderPlan();
  } else if (ev.type === "result") {
    threadId = ev.thread_id;
    save("tripmate-thread", threadId);
    plan = pick(ev);
    draft = null;
    if (ev.status === "needs_info") showPanel("chat");
    if (log && ev.reply) log.body.textContent = ev.reply;
    if (ev.status === "approved") loadRuns();
  } else if (ev.type === "error") {
    fail(ev.message);
  }
}
const PLAN_FIELDS = [
  "brief",
  "status",
  "destination_info",
  "flights",
  "hotels",
  "itinerary",
  "budget_report",
  "trip_id",
];
const pick = (s) => Object.fromEntries(PLAN_FIELDS.map((k) => [k, s[k]]).filter(([, v]) => v != null));

function send(text) {
  text = text.trim();
  if (!text || busy) return;
  addUser(text);
  $("#input").value = "";
  document.querySelectorAll(".examples").forEach((x) => x.remove());
  stream("/api/chat", { message: text, thread_id: threadId });
}

// ---------- the sheet ----------
function impress(key, signature, node) {
  if (printed.get(key) !== signature) {
    node.classList.add("impress");
    printed.set(key, signature);
  }
  return node;
}
function waiting(text, agent) {
  return el("p", { class: "waiting" }, icon(`b-${agent}`), text);
}
function title(text, small) {
  return el("h2", { class: "section-title" }, text, small ? el("small", {}, small) : null);
}

function renderPlan() {
  landing = !busy && !plan?.brief;
  layout();
  const root = $("#plan");
  if (!plan?.brief) {
    root.replaceChildren(busy ? waitingIntro() : (draft ||= intro()));
    return;
  }
  const p = plan,
    b = p.brief;
  const parts = [head(p)];
  if (p.status === "needs_info") parts.push(briefChecklist(b));
  else {
    parts.push(...sections(p));
    if (p.itinerary || p.destination_info) parts.push(lowerSection(p));
  }
  root.replaceChildren(...parts);
}

// The sheet's sections; any an agent has not delivered yet stay unprinted and name who prints them.
function sections(p) {
  return [
    p.budget_report
      ? impress("budget", `${p.budget_report.total_inr}|${p.budget_report.round}`, budgetSection(p.budget_report))
      : el(
          "section",
          {},
          title("Budget check"),
          el("div", { class: "budget-bar unprinted" }),
          waiting("Budget Agent: adds up every rupee once flights, hotel and days are in", "budget"),
        ),
    p.destination_info
      ? impress("weather", "w", weatherCol(p.destination_info.weather))
      : el(
          "section",
          {},
          title("Weather"),
          waiting("Destination Agent: forecast, places and guide notes", "destination"),
        ),
    el(
      "div",
      { class: "cols" },
      p.flights
        ? impress("flights", "f", flightsCol(p.flights))
        : el(
            "section",
            { class: "col" },
            title("Getting there"),
            waiting("Transport Agent: flight, train and bus fares", "transport"),
          ),
      p.hotels
        ? impress("stay", p.hotels.selected?.name || "-", stayCol(p.hotels))
        : el(
            "section",
            { class: "col" },
            title("Stay"),
            waiting("Stay Agent: a hotel that fits the budget", "stay"),
          ),
    ),
    p.itinerary
      ? impress("days", "d", daysSection(p.itinerary, p.brief))
      : el(
          "section",
          {},
          title("Day by day"),
          waiting("Itinerary Agent: morning, afternoon and evening for every day", "itinerary"),
        ),
  ];
}

// A border printed from the six agent blocks, as a dabu printer repeats a block along the cloth.
function printBand(fresh) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", `print-band${fresh ? " reveal" : ""}`);
  svg.setAttribute("aria-hidden", "true");
  const rect = document.createElementNS(SVG_NS, "rect");
  for (const [k, v] of Object.entries({ width: "100%", height: "100%", fill: "url(#p-band)" }))
    rect.setAttribute(k, v);
  svg.append(rect);
  return svg;
}

// ---------- the trip form: the easy way in ----------
const PLACES = ["Goa", "Jaipur", "Manali", "Kerala", "Udaipur", "Rishikesh", "Varanasi", "Mumbai"];
const INTERESTS = [
  "Beaches",
  "Local food",
  "Forts & history",
  "Nature",
  "Adventure",
  "Temples",
  "Shopping",
  "Nightlife",
];
const isoDate = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function field(label, input, cls = "") {
  return el("label", { class: `field ${cls}` }, el("span", { class: "field-label", text: label }), input);
}
function stepper(name, value, min, max, label) {
  const input = el("input", {
    type: "number",
    "aria-label": label,
    name,
    value,
    min,
    max,
    required: true,
    inputmode: "numeric",
  });
  const step = (d) => {
    input.value = Math.min(max, Math.max(min, (Number(input.value) || min) + d));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  return el(
    "div",
    { class: "field stepper-field" },
    el("span", { class: "field-label", text: label }),
    el(
      "div",
      { class: "stepper" },
      el(
        "button",
        { type: "button", "aria-label": `Fewer ${label.toLowerCase()}`, onclick: () => step(-1) },
        icon("i-minus"),
      ),
      input,
      el(
        "button",
        { type: "button", "aria-label": `More ${label.toLowerCase()}`, onclick: () => step(1) },
        icon("i-plus"),
      ),
    ),
  );
}

function tripForm() {
  let last;
  try {
    last = JSON.parse(read("tripmate-form"));
  } catch {}
  last ||= {};
  const soon = new Date();
  soon.setDate(soon.getDate() + 30);
  const budget = el("input", {
    type: "number",
    name: "budget",
    min: 1000,
    step: 1,
    required: true,
    inputmode: "numeric",
    placeholder: "₹ Amount",
    value: last.budget || "",
  });
  const chosen = new Set(Array.isArray(last.interests) ? last.interests : []);
  const form = el(
    "form",
    { class: "trip-form", id: "trip-form", novalidate: true },
    field(
      "From",
      el("input", {
        name: "from",
        required: true,
        autocomplete: "address-level2",
        placeholder: "Start city",
        value: last.from || "",
      }),
      "half",
    ),
    field(
      "To",
      el("input", { name: "to", required: true, list: "places", placeholder: "Destination", value: "" }),
      "half",
    ),
    el(
      "datalist",
      { id: "places" },
      PLACES.map((p) => el("option", { value: p })),
    ),
    field(
      "Start date",
      el("input", { type: "date", name: "date", required: true, min: isoDate(new Date()), value: isoDate(soon) }),
      "third",
    ),
    stepper("days", last.days || 4, 1, 30, "Days"),
    stepper("people", last.people || 2, 1, 20, "Travellers"),
    el(
      "div",
      { class: "field full" },
      el("label", { class: "field-label", for: "f-budget", text: "Total budget (₹)" }),
      Object.assign(budget, { id: "f-budget" }),
    ),
    el(
      "details",
      { class: "options" },
      el("summary", {}, icon("i-tune"), "Preferences", icon("i-plus")),
      el(
        "div",
        { class: "budget-row" },
        "Quick budget",
        [
          ["₹25k", 25000],
          ["₹50k", 50000],
          ["₹1 lakh", 100000],
        ].map(([t, v]) =>
          el("button", {
            type: "button",
            class: "chip",
            text: t,
            onclick: () => {
              budget.value = v;
              updateCost();
            },
          }),
        ),
      ),
      el(
        "fieldset",
        { class: "field full" },
        el("legend", { class: "field-label", text: "What do you enjoy? (optional)" }),
        el(
          "div",
          { class: "chips" },
          INTERESTS.map((i) =>
            el("button", {
              type: "button",
              class: "chip",
              "aria-pressed": String(chosen.has(i)),
              text: i,
              onclick: (e) => {
                const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
                e.currentTarget.setAttribute("aria-pressed", on);
                on ? chosen.add(i) : chosen.delete(i);
              },
            }),
          ),
        ),
      ),
      el(
        "fieldset",
        { class: "field full" },
        el("legend", { class: "field-label", text: "How do you want to travel?" }),
        el(
          "div",
          { class: "chips", role: "radiogroup" },
          [["any", "Flight"], ["train", "Train"], ["bus", "Bus"]].map(([k, t]) =>
            el("button", {
              type: "button",
              class: "chip",
              role: "radio",
              "aria-checked": String((last.mode || "any") === k),
              "aria-pressed": String((last.mode || "any") === k),
              "data-mode": k,
              text: t,
              onclick: (e) => {
                e.currentTarget.parentElement.querySelectorAll(".chip").forEach((c) => {
                  c.setAttribute("aria-pressed", String(c === e.currentTarget));
                  c.setAttribute("aria-checked", String(c === e.currentTarget));
                });
              },
            }),
          ),
        ),
      ),
      field(
        "Anything else? (optional)",
        el("input", {
          name: "notes",
          placeholder: "e.g. vegetarian food, travelling with parents",
          maxlength: 1000,
        }),
        "full",
      ),
    ),
    el("p", { class: "form-error full", id: "form-error", role: "alert" }),
    el(
      "div",
      { class: "form-actions full" },
      el("button", { class: "btn-plan", type: "submit" }, icon("i-spark"), "Plan my trip"),
      el("span", { class: "form-note", text: "Budget covers everyone. Nothing is booked." }),
    ),
  );

  const names = ["origin", "pin", "calendar", "clock", "people", "wallet"];
  form.querySelectorAll(":scope > .field .field-label").forEach((l, i) => l.prepend(icon("i-" + names[i])));
  function updateCost() {
    const n = Number(form.elements.people.value);
    form.querySelector(".form-note").textContent =
      budget.value >= 1000 && n > 0
        ? rs(Math.floor(budget.value / n)) + " per traveller · Nothing is booked."
        : "Budget covers everyone. Nothing is booked.";
  }
  updateCost();
  form.addEventListener("input", updateCost);
  form.addEventListener("click", updateCost);
  form.addEventListener("input", () => {
    $("#form-error").textContent = "";
  });
  form.addEventListener("click", (e) => {
    if (e.target.closest(".chip")) $("#form-error").textContent = "";
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    const missing = [
      ["from", "where you start"],
      ["to", "where you want to go"],
      ["date", "a start date"],
      ["budget", "your budget"],
    ]
      .filter(([k]) => !String(f[k] || "").trim())
      .map(([, t]) => t);
    if (missing.length) {
      $("#form-error").textContent = `Please add ${missing.join(", ")}.`;
      form
        .querySelector(`[name="${["from", "to", "date", "budget"].find((k) => !String(f[k] || "").trim())}"]`)
        .focus();
      return;
    }
    const invalid = form.querySelector("input:invalid");
    if (invalid || f.from.trim().toLowerCase() === f.to.trim().toLowerCase()) {
      const target = invalid || form.elements.to;
      $("#form-error").textContent = invalid
        ? {
            date: "Choose today or a future date.",
            days: "Enter 1 to 30 whole days.",
            people: "Enter 1 to 20 travellers.",
            budget: "Enter at least ₹1,000 in whole rupees.",
          }[target.name]
        : "Choose a destination different from your start city.";
      target.focus();
      return;
    }
    const interests = [...chosen];
    const mode = form.querySelector("[data-mode][aria-pressed=true]")?.dataset.mode || "any";
    save(
      "tripmate-form",
      JSON.stringify({ from: f.from, days: f.days, people: f.people, budget: f.budget, interests, mode }),
    );
    const people = Number(f.people);
    const text =
      `Plan a ${f.days}-day trip from ${f.from.trim()} to ${f.to.trim()} starting ${f.date} for ${people} ${people > 1 ? "people" : "person"}. ` +
      `Total budget ₹${Number(f.budget).toLocaleString("en-IN")}.` +
      (interests.length ? ` We enjoy ${interests.join(", ").toLowerCase()}.` : "") +
      (mode !== "any" ? ` We want to travel by ${mode}.` : "") +
      (f.notes.trim() ? ` ${f.notes.trim()}` : "");
    threadId = null; // a form always starts a fresh trip
    save("tripmate-thread", null);
    send(text);
  });
  return form;
}

function artPosition(i) {
  return "--x:" + ((i % 4) * 100) / 3 + "%;--y:" + (i < 4 ? 0 : 100) + "%";
}
function intro() {
  const form = tripForm();
  const themes = [
    "Beaches & nightlife",
    "Forts & bazaars",
    "Mountain escapes",
    "Tea hills & backwaters",
    "Lakes & palaces",
    "Yoga & rafting",
    "Ghats & temples",
    "Seafront & street food",
  ];
  const list = el(
    "div",
    { class: "postcards" },
    PLACES.map((place, i) =>
      el(
        "button",
        {
          type: "button",
          "aria-label": "Plan a trip to " + place,
          onclick: () => {
            form.elements.to.value = place;
            if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
              form.elements.to.animate([{ background: "#bbe7d6" }, { background: "transparent" }], {
                duration: 1100,
              });
            }
            form.elements.to.dispatchEvent(new Event("input", { bubbles: true }));
            form.scrollIntoView({ block: "center" });
            (form.elements.from.value ? form.elements.to : form.elements.from).focus({ preventScroll: true });
          },
        },
        el("span", { class: "art", style: artPosition(i) }),
        el("strong", {}, place, icon("i-out")),
        el("span", { text: themes[i] }),
      ),
    ),
  );
  const arrow = (n) =>
    el(
      "button",
      {
        type: "button",
        "aria-label": n < 0 ? "Previous destinations" : "Next destinations",
        onclick: () => {
          const end = list.scrollWidth - list.clientWidth;
          const left = list.scrollLeft;
          list.scrollTo({
            left:
              n > 0 && left >= end - 2
                ? 0
                : n < 0 && left < 2
                  ? end
                  : left + n * (list.children[1].offsetLeft - list.children[0].offsetLeft),
          });
        },
      },
      icon("i-send"),
    );
  return el(
    "section",
    { class: "welcome" },
    el(
      "div",
      { class: "hero" },
      el("img", { src: "/india.webp", alt: "", fetchpriority: "high" }),
      el("h1", {}, "Where to ", el("em", { text: "next?" })),
      el("p", { text: "Your AI travel planner for India. Daily itineraries and budget checks." }),
    ),
    form,
    el(
      "section",
      { id: "discover", "aria-label": "Explore India" },
      el("div", { class: "gallery-title" }, el("h2", { text: "Explore India" }), arrow(-1), arrow(1)),
      list,
    ),
  );
}
function waitingIntro() {
  return el(
    "section",
    { class: "intro" },
    el("h1", { text: "Planning your trip…" }),
    el("p", { text: "Reading your request. The plan appears here piece by piece as each agent finishes." }),
  );
}

function head(p) {
  const b = p.brief;
  const city = PLACES.findIndex((name) => name.toLowerCase() === b.destination?.toLowerCase());
  const facts = [
    p.status === "approved" && p.trip_id ? runNo(p.trip_id) : null,
    b.origin && b.destination ? `${b.origin} → ${b.destination}` : null,
    b.start_date && b.days ? dateRange(b.start_date, b.days) : null,
    `${b.travellers} traveller${b.travellers > 1 ? "s" : ""}`,
    b.interests?.length ? b.interests.join(", ") : null,
  ].filter(Boolean);
  return el(
    "header",
    { class: "trip-head" },
    city >= 0 && el("span", { class: "art stamp-art", "aria-hidden": "true", style: artPosition(city) }),
    el(
      "div",
      {},
      el("h1", {
        text: b.destination
          ? b.days
            ? `${b.days} days in ${b.destination}`
            : `Trip to ${b.destination}`
          : "Your trip",
      }),
      el(
        "p",
        { class: "facts" },
        facts.map((f, i) =>
          el("span", { class: i === 0 && p.status === "approved" ? "run-no-mark" : "", text: f }),
        ),
      ),
    ),
    band(p),
    printBand(
      printed.get("head") !== `${b.destination}|${b.days}` && printed.set("head", `${b.destination}|${b.days}`),
    ),
  );
}

function band(p) {
  if (p.status === "needs_info") return null;
  const r = p.budget_report;
  if (p.status === "approved" && p.trip_id) {
    return el(
      "div",
      { class: "band" },
      el(
        "div",
        { class: "band-text" },
        el("small", { text: `${runNo(p.trip_id)} · saved to your trips` }),
        el("b", { text: "Approved" }),
      ),
      el(
        "div",
        { class: "band-actions" },
        el(
          "a",
          { class: "btn-primary", href: `/api/trips/${p.trip_id}/pdf`, download: `tripmate-${p.trip_id}.pdf` },
          icon("i-download"),
          "PDF",
        ),
        el(
          "a",
          { class: "btn-quiet", href: `/api/trips/${p.trip_id}/ics`, download: `tripmate-${p.trip_id}.ics` },
          icon("i-calendar"),
          "Calendar",
        ),
      ),
    );
  }
  if (p.status === "awaiting_approval" && r && !busy) {
    const verdict =
      r.within_budget === true
        ? "Within budget"
        : r.within_budget === false
          ? `Over by ${rs(r.total_inr - r.budget_inr)}`
          : "Budget not checked";
    return el(
      "div",
      { class: `band${r.within_budget === false ? " over" : ""}` },
      el(
        "div",
        { class: "band-text" },
        el("small", {
          text: r.budget_inr ? `Total ${rs(r.total_inr)} of your ${rs(r.budget_inr)}` : `Total ${rs(r.total_inr)}`,
        }),
        el("b", { text: verdict }),
      ),
      el(
        "div",
        { class: "band-actions" },
        el("button", { class: "btn-quiet", type: "button", onclick: askChange }, icon("i-edit"), "Change"),
        el(
          "button",
          { class: "btn-primary", type: "button", "data-approve": true, onclick: approve },
          icon("i-check"),
          "Approve & save",
        ),
      ),
    );
  }
  if (busy) {
    return el(
      "div",
      { class: "band" },
      el(
        "div",
        { class: "band-text" },
        el("small", { text: "Usually 10–30 seconds" }),
        el("b", { text: "Planning your trip" }),
      ),
    );
  }
  return null;
}

function askChange() {
  showPanel("chat");
  const input = $("#input");
  input.placeholder = "What should change? e.g. make it 3 days, cheaper hotel, add a beach day";
  input.focus();
  input.scrollIntoView({ block: "center" });
}

function approve() {
  if (busy || !threadId) return;
  addUser("Approve this plan");
  stream("/api/approve", { thread_id: threadId });
}

function briefChecklist(b) {
  const rows = [
    ["From", b.origin],
    ["To", b.destination],
    ["Starts", b.start_date && fmtDay(b.start_date)],
    ["Days", b.days],
    ["Travellers", b.travellers],
    ["Budget", b.budget && `${Number(b.budget).toLocaleString("en-IN")} ${b.currency}`],
  ];
  return el(
    "section",
    {},
    title("What the Supervisor has so far", "Reply in the chat to fill the gaps"),
    el(
      "ul",
      { class: "brief-list" },
      rows.map(([k, v]) =>
        el(
          "li",
          { class: v ? "" : "missing" },
          el("small", { text: k }),
          el("b", { text: v ? String(v) : "Missing" }),
        ),
      ),
    ),
  );
}

function budgetSection(r) {
  const entries = Object.entries(r.lines);
  const scale = Math.max(r.total_inr, r.budget_inr || 0) || 1;
  const pct = (v) => `${(v / scale) * 100}%`;
  const bar = el(
    "div",
    {
      class: "budget-bar",
      role: "img",
      "aria-label": `Total ${rs(r.total_inr)}${r.budget_inr ? ` against a budget of ${rs(r.budget_inr)}` : ""}`,
    },
    entries.map(([, v], i) => el("span", { class: `seg seg-${i}`, style: `width:${pct(v)}` })),
  );
  if (r.budget_inr) {
    if (r.total_inr > r.budget_inr)
      bar.append(
        el("span", {
          class: "seg-over",
          style: `position:absolute;top:0;bottom:0;left:${pct(r.budget_inr)};width:${pct(r.total_inr - r.budget_inr)};opacity:.9`,
        }),
      );
    bar.append(
      el("span", {
        class: "limit",
        style: `left:calc(${pct(r.budget_inr)} - 1px)`,
        title: `Budget ${rs(r.budget_inr)}`,
      }),
    );
  }
  const legend = el(
    "ul",
    { class: "legend" },
    entries.map(([k, v], i) =>
      el(
        "li",
        {},
        el("i", { class: `seg-${i}` }),
        el("b", { text: rs(v) }),
        k.replace(/\s*\(.*\)/, "").toLowerCase(),
      ),
    ),
    r.within_budget === true
      ? el(
          "li",
          {},
          el("i", { style: "background:var(--wash-300)" }),
          el("b", { text: rs(r.budget_inr - r.total_inr) }),
          "left over",
        )
      : null,
  );
  const notes = el(
    "div",
    { class: "notes" },
    r.round > 0 && !r.retry
      ? el(
          "p",
          { class: "note retry" },
          icon("b-stay"),
          `The Budget Agent sent the Stay Agent back ${r.round} time${r.round > 1 ? "s" : ""} for a cheaper hotel.`,
        )
      : null,
    r.action
      ? el("p", { class: `note ${r.retry ? "retry" : "bad"}` }, icon(r.retry ? "b-stay" : "i-alert"), r.action)
      : null,
    r.notes.map((n) => el("p", { class: "note" }, icon("i-alert"), n)),
  );
  return el(
    "section",
    {},
    title(
      "Budget check",
      r.budget_inr ? `Total ${rs(r.total_inr)} of ${rs(r.budget_inr)} budget` : `Total ${rs(r.total_inr)}`,
    ),
    bar,
    legend,
    notes,
  );
}

function source(d) {
  return el("p", { class: "source", text: d.source || "" });
}

function weatherCol(w) {
  if (!w.available)
    return el(
      "section",
      {},
      title("Weather"),
      el("p", { class: "err", text: w.error || "Weather is unavailable right now." }),
    );
  return el(
    "section",
    {},
    title("Weather", w.basis.startsWith("Live") ? "Live forecast" : "Same dates last year"),
    el(
      "ul",
      { class: "wx" },
      w.days.map((d) =>
        el(
          "li",
          {},
          el("span", { text: fmtShort(d.date) }),
          el("b", { text: `${Math.round(d.max_c)}° / ${Math.round(d.min_c)}°` }),
          el("span", { text: `${d.rain_mm ?? 0} mm rain` }),
          el(
            "span",
            { class: "rain", "aria-hidden": "true" },
            el("span", { style: `width:${Math.min(100, ((d.rain_mm || 0) / 20) * 100)}%` }),
          ),
        ),
      ),
    ),
    source(w),
  );
}

function priceTag(d) {
  if (d.available === false) return el("span", { class: "tag", text: "Unavailable" });
  return el("span", { class: `tag${d.estimate ? "" : " live"}`, text: d.estimate ? "Estimate" : "Live" });
}

const hours = (m) => (m == null ? "–" : `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}`);

function flightsCol(f) {
  const s = f.selected;
  const g = f.ground || {};
  return el(
    "section",
    { class: "col" },
    title("Getting there", f.available === false ? priceTag(f) : "Round trip, per person"),
    el(
      "table",
      { class: "table" },
      el(
        "thead",
        {},
        el(
          "tr",
          {},
          el("th", { text: "How" }),
          el("th", { text: "Time" }),
          el("th", { class: "num", text: "Fare" }),
        ),
      ),
      el(
        "tbody",
        {},
        f.options.map((o) => {
          const chosen = o === s || (s && o.mode === s.mode && (o.airline || o.name) === (s.airline || s.name) && o.price_per_person === s.price_per_person);
          const est = o.estimate ?? f.estimate;
          return el(
            "tr",
            { class: chosen ? "chosen" : "" },
            el(
              "td",
              {},
              chosen ? el("span", { class: "chosen-mark", title: "Chosen" }) : null,
              el("b", { text: MODES[o.mode || "flight"] }),
              el("span", { class: "sub", text: (o.airline || o.name || "").replace(/\s*\(estimate\)/i, "") }),
            ),
            el("td", { text: hours(o.duration_min) + (o.timing === "estimate" ? " approx." : "") }),
            el("td", { class: "num" }, rs(o.price_per_person), est ? el("span", { class: "sub", text: "estimate" }) : null),
          );
        }),
      ),
    ),
    el(
      "p",
      { class: "links" },
      el("a", { class: "out", href: f.link, target: "_blank", rel: "noopener" }, "Flights on Google", icon("i-out")),
      g.link
        ? el("a", { class: "out", href: g.link, target: "_blank", rel: "noopener" }, "Trains and buses on Google Maps", icon("i-out"))
        : null,
    ),
    f.error ? el("p", { class: "err", text: f.error }) : null,
    g.error ? el("p", { class: "err", text: g.error }) : null,
    source(f),
    g.source ? el("p", { class: "source", text: g.source }) : null,
  );
}

function stayCol(h) {
  if (h.day_trip) return el("section", { class: "col" }, title("Stay"), el("p", { text: h.source }));
  const s = h.selected;
  return el(
    "section",
    { class: "col" },
    title("Stay", el("span", {}, "Per night", priceTag(h))),
    el(
      "table",
      { class: "table" },
      el(
        "thead",
        {},
        el(
          "tr",
          {},
          el("th", { text: "Hotel" }),
          el("th", { text: "Rating" }),
          el("th", { class: "num", text: "Night" }),
        ),
      ),
      el(
        "tbody",
        {},
        h.options.map((o) => {
          const chosen = s && o.name === s.name;
          return el(
            "tr",
            { class: chosen ? "chosen" : "" },
            el(
              "td",
              {},
              chosen ? el("span", { class: "chosen-mark", title: "Chosen" }) : null,
              el("a", {
                href: o.link,
                target: "_blank",
                rel: "noopener",
                text: o.name.replace(" (estimate)", ""),
              }),
            ),
            el("td", { text: o.rating ? `${o.rating}` : "–" }),
            el("td", { class: "num", text: rs(o.price_per_night) }),
          );
        }),
      ),
    ),
    h.error ? el("p", { class: "err", text: h.error }) : null,
    source(h),
  );
}

function daysSection(it, b) {
  return el(
    "section",
    {},
    title("Day by day", `${it.days.length} days from ${fmtDay(b.start_date)}`),
    el(
      "div",
      { class: "days" },
      it.days.map((d) =>
        el(
          "article",
          { class: "day" },
          el("p", { class: "day-date", text: `Day ${d.day} · ${fmtDay(d.date)}` }),
          el("h3", { text: d.title }),
          el(
            "dl",
            {},
            ["morning", "afternoon", "evening"].flatMap((part) => [
              el("dt", { text: part[0].toUpperCase() + part.slice(1) }),
              el("dd", { text: d[part] }),
            ]),
          ),
        ),
      ),
    ),
  );
}

function lowerSection(p) {
  const tips = p.itinerary?.tips || [];
  const guide = p.destination_info?.guide || [];
  const places = p.destination_info?.places?.places || [];
  return el(
    "div",
    { class: "lower" },
    el(
      "section",
      {},
      title("Tips"),
      tips.length
        ? el(
            "ul",
            { class: "bullets" },
            tips.map((t) => el("li", { text: t })),
          )
        : el("p", { class: "waiting", text: "Tips arrive with the itinerary." }),
    ),
    el(
      "section",
      {},
      title("Sources"),
      el(
        "ul",
        { class: "bullets" },
        guide.length
          ? el("li", {
              text: `TripMate's ${guide[0].destination} guide: ${[...new Set(guide.map((g) => g.section.toLowerCase()))].join(", ")}`,
            })
          : null,
        places.length
          ? el("li", {
              text: `Nearby: ${places
                .slice(0, 6)
                .map((x) => x.name)
                .join(", ")} (Geoapify)`,
            })
          : null,
        !guide.length
          ? el("li", {
              text: "No local guide for this destination yet; the itinerary uses the model's general knowledge.",
            })
          : null,
      ),
    ),
  );
}

// ---------- saved runs, status, tabs ----------
async function loadRuns() {
  const runs = await fetch("/api/trips")
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  if (!Array.isArray(runs)) {
    $("#runs").replaceChildren(
      el(
        "li",
        { class: "runs-empty", role: "alert" },
        "Could not load trips. ",
        el("button", { class: "ghost-btn", onclick: loadRuns }, "Try again"),
      ),
    );
    return;
  }
  $("#run-count").textContent = runs.length || "";
  $("#runs").replaceChildren(
    ...(runs.length
      ? runs.map((t) =>
          el(
            "li",
            {},
            el(
              "button",
              { class: "run-btn", type: "button", onclick: () => openRun(t.id) },
              el("span", { class: "run-no", text: runNo(t.id) }),
              el("span", { class: "run-dest", text: t.destination }),
              el("span", { class: "run-total", text: rs(t.total_inr) }),
              el("span", { class: "run-meta", text: `${t.days} days from ${fmtShort(t.start_date)}` }),
            ),
          ),
        )
      : [
          el("li", {
            class: "runs-empty",
            text: "Trips you approve are saved here. Open one any time to download its PDF or add it to your calendar.",
          }),
        ]),
  );
}

async function openRun(id) {
  if (busy) return;
  const version = ++requestVersion;
  const saved = await fetch(`/api/trips/${id}`)
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  if (version !== requestVersion) return;
  if (!saved) {
    $("#runs").prepend(el("li", { role: "alert", text: "Could not open this trip. Try again." }));
    return;
  }
  drawer.close();
  draft = null;
  threadId = null;
  save("tripmate-thread", null);
  $("#messages").replaceChildren();
  addBot("Viewing a saved trip. Send a new request to start another plan.");
  window.scrollTo(0, 0);
  $("#sheet").scrollTop = 0;
  plan = { ...saved, status: "approved", trip_id: id };
  printed.clear();
  passesFromPlan(plan);
  renderPlan();
  selectTab("chat");
  $("#sheet").focus();
}

async function loadStatus() {
  const h = await fetch("/api/health")
    .then((r) => r.json())
    .catch(() => null);
  if (!h) {
    $("#status").replaceChildren(el("span", { class: "off" }, el("i"), "Server unreachable"));
    return;
  }
  $("#status").replaceChildren(
    el(
      "span",
      { class: h.llm ? "on" : "off", title: h.model || "" },
      el("i"),
      h.llm ? "AI ready" : "AI key missing",
    ),
    el(
      "span",
      { class: h.live_prices ? "on" : "est" },
      el("i"),
      h.live_prices ? "Live prices" : "Prices are estimates",
    ),
    ...(h.tracing ? [el("span", { class: "on" }, el("i"), "LangSmith tracing")] : []),
  );
}

function selectTab(name) {
  for (const t of ["chat", "runs"]) {
    const on = t === name;
    $(`#tab-${t}`).setAttribute("aria-selected", on);
    $(`#tab-${t}`).tabIndex = on ? 0 : -1;
    $(`#panel-${t}`).hidden = !on;
  }
}
$("#tab-chat").addEventListener("click", () => selectTab("chat"));
$("#tab-runs").addEventListener("click", () => {
  selectTab("runs");
  loadRuns();
});
$(".tabs").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  if (busy) return;
  const next = $("#tab-chat").getAttribute("aria-selected") === "true" ? "runs" : "chat";
  selectTab(next);
  $(`#tab-${next}`).focus();
});

// ---------- composer ----------
$("#input").dataset.original = $("#input").placeholder;
$("#composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send($("#input").value);
});
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("#composer").requestSubmit();
  }
});
$("#new-run").addEventListener("click", () => {
  if (busy) return;
  drawer.close();
  requestVersion++;
  draft = null;
  threadId = null;
  save("tripmate-thread", null);
  plan = null;
  printed.clear();
  $("#messages").replaceChildren();
  $("#input").value = "";
  $("#input").placeholder = $("#input").dataset.original;
  resetPasses();
  greet();
  renderPlan();
  selectTab("chat");
  window.scrollTo(0, 0);
  $("#trip-form").elements.from.focus({ preventScroll: true });
});

// ---------- start ----------
async function restore() {
  if (!threadId) return;
  const version = requestVersion;
  const s = await fetch(`/api/state/${threadId}`)
    .then((r) => r.json())
    .catch(() => null);
  if (!s?.status || version !== requestVersion || drawer.open || document.activeElement.closest(".trip-form"))
    return;
  if (s.status === "planning" || s.status === "revising") return;
  plan = pick(s);
  document.querySelectorAll(".examples").forEach((x) => x.remove());
  if (s.reply) addBot(s.reply);
  passesFromPlan(plan);
  renderPlan();
}

greet();
renderPlan();
loadStatus();
loadRuns();
restore();
