// TripMate AI frontend: sends chat messages, streams agent progress (server-sent events) and renders the plan.
// All model and API text is inserted with textContent, never innerHTML, so it cannot inject HTML.
const $ = (sel) => document.querySelector(sel);
let threadId = localStorage.getItem("tripmate-thread");
let busy = false;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of children.flat()) if (child != null) node.append(child);
  return node;
}
const rs = (n) => "₹" + Math.round(n).toLocaleString("en-IN");
const NAMES = { supervisor: "Supervisor", destination: "Destination", transport: "Transport", stay: "Stay",
                itinerary: "Itinerary", budget: "Budget", approval: "Approval" };

function addMessage(kind, text) {
  $("#messages").append(el("div", { className: `msg ${kind}`, textContent: text }));
  $("#messages").lastChild.scrollIntoView({ block: "nearest" });
}

function setBusy(on) {
  busy = on;
  $("#send").disabled = on;
  $("#send").replaceChildren(on ? el("span", { className: "spinner" }) : "Send", on ? " Working" : "");
  document.querySelectorAll(".approve").forEach((b) => (b.disabled = on));
}

async function streamPost(url, body) {
  setBusy(true);
  $("#timeline").replaceChildren(el("li", { className: "working", textContent: "Supervisor is reading your request..." }));
  try {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : `Request failed (${res.status})`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop();
      for (const raw of events) if (raw.startsWith("data: ")) handleEvent(JSON.parse(raw.slice(6)));
    }
  } catch (e) {
    addMessage("error", e.message);
  } finally {
    $("#timeline .working")?.remove();
    setBusy(false);
  }
}

function handleEvent(ev) {
  if (ev.type === "step") {
    $("#timeline .working")?.remove();
    $("#timeline").append(el("li", { textContent: ev.text }));
  } else if (ev.type === "result") {
    threadId = ev.thread_id;
    localStorage.setItem("tripmate-thread", threadId);
    if (ev.reply) addMessage("bot", ev.reply);
    if (ev.itinerary && ev.budget_report && ev.status !== "needs_info") renderPlan(ev);
    if (ev.status === "approved") loadTrips();
  } else if (ev.type === "error") {
    addMessage("error", ev.message);
  }
}

function budgetBadge(r) {
  if (r.within_budget === true) return el("span", { className: "badge good", textContent: "Within budget" });
  if (r.within_budget === false) return el("span", { className: "badge bad", textContent: "Over budget" });
  return el("span", { className: "badge warn", textContent: "Budget not checked" });
}

function source(data) {
  return el("p", { className: "source", textContent: `Source: ${data.source || "n/a"}${data.fetched_at ? " · fetched " + data.fetched_at : ""}` });
}

function renderPlan(s) {
  const b = s.brief, r = s.budget_report, info = s.destination_info, approved = s.status === "approved";
  $("#examples").hidden = true;

  const actions = approved && s.trip_id
    ? el("div", { className: "actions" },
        el("a", { className: "secondary", href: `/api/trips/${s.trip_id}/pdf`, textContent: "Download PDF" }),
        el("a", { className: "secondary", href: `/api/trips/${s.trip_id}/ics`, textContent: "Add to calendar" }))
    : s.status === "awaiting_approval"
      ? el("div", { className: "actions" },
          el("button", { className: "primary approve", type: "button", textContent: "Approve plan",
                         onclick: () => { addMessage("user", "Approve"); streamPost("/api/approve", { thread_id: threadId }); } }),
          el("span", { className: "hint", textContent: "or type the changes you want in the chat" }))
      : null;

  const head = el("div", { className: "plan-head" },
    el("div", {},
      el("h2", { textContent: `${b.days} days in ${b.destination}` }),
      el("p", { textContent: `From ${b.origin} · starts ${b.start_date} · ${b.travellers} traveller(s) · interests: ${b.interests.join(", ") || "general"}` })),
    el("div", { className: "actions" }, budgetBadge(r), approved ? el("span", { className: "badge good", textContent: "Approved" }) : null),
    actions);

  // Budget
  const pct = r.budget_inr ? Math.min(100, (r.total_inr / r.budget_inr) * 100) : 0;
  const budgetCard = el("div", { className: "card" },
    el("h3", { textContent: "Budget check" }),
    el("table", {},
      Object.entries(r.lines).map(([k, v]) => el("tr", {}, el("td", { textContent: k }), el("td", { className: "num", textContent: rs(v) }))),
      el("tr", { className: "total" }, el("td", { textContent: "Total" }), el("td", { className: "num", textContent: rs(r.total_inr) })),
      el("tr", {}, el("td", { textContent: `Your budget (${r.budget.toLocaleString("en-IN")} ${r.currency})` }),
         el("td", { className: "num", textContent: r.budget_inr ? rs(r.budget_inr) : "n/a" }))),
    el("div", { className: "meter", role: "img", ariaLabel: `${Math.round(pct)}% of budget` },
      el("span", { className: r.within_budget === false ? "over" : "", style: `width:${pct}%` })),
    r.action ? el("p", { className: "note", textContent: r.action }) : null,
    r.round ? el("p", { className: "note", textContent: `Budget Agent sent the Stay Agent back ${r.round} time(s) to find a cheaper hotel.` }) : null,
    r.notes.map((n) => el("p", { className: "note", textContent: n })));

  // Weather
  const w = info.weather;
  const weatherCard = el("div", { className: "card" },
    el("h3", { textContent: "Weather" }),
    w.available
      ? [el("p", { className: "hint", textContent: w.basis }),
         el("div", { className: "weather" }, w.days.map((d) => el("div", { className: "wday" },
           el("span", { textContent: d.date.slice(5) }), el("b", { textContent: `${Math.round(d.max_c)}° / ${Math.round(d.min_c)}°` }),
           el("span", { textContent: `${d.rain_mm ?? 0} mm rain` })))),
         source(w)]
      : el("p", { className: "note", textContent: w.error || "Weather unavailable" }));

  // Flights and hotels
  const f = s.flights, h = s.hotels;
  const flightCard = el("div", { className: "card" },
    el("h3", { textContent: "Flights (round trip)" }),
    el("table", {}, el("tr", {}, el("th", { textContent: "Airline" }), el("th", { textContent: "Stops" }), el("th", { className: "num", textContent: "Per person" })),
      f.options.map((o) => el("tr", { className: f.selected && o.airline === f.selected.airline && o.price_per_person === f.selected.price_per_person ? "selected" : "" },
        el("td", { textContent: o.airline }), el("td", { textContent: o.stops ?? "-" }), el("td", { className: "num", textContent: rs(o.price_per_person) })))),
    el("p", {}, el("a", { href: f.link, target: "_blank", rel: "noopener", textContent: "Check and book on Google Flights ↗" })),
    f.error ? el("p", { className: "note", textContent: f.error }) : null, source(f));

  const hotelCard = el("div", { className: "card" },
    el("h3", { textContent: "Stay" }),
    el("table", {}, el("tr", {}, el("th", { textContent: "Hotel" }), el("th", { textContent: "Rating" }), el("th", { className: "num", textContent: "Per night" })),
      h.options.map((o) => el("tr", { className: h.selected && o.name === h.selected.name ? "selected" : "" },
        el("td", {}, el("a", { href: o.link, target: "_blank", rel: "noopener", textContent: o.name })),
        el("td", { textContent: o.rating ?? "-" }), el("td", { className: "num", textContent: rs(o.price_per_night) })))),
    h.error ? el("p", { className: "note", textContent: h.error }) : null, source(h));

  // Itinerary
  const days = el("div", { className: "days" }, s.itinerary.days.map((d) => el("article", { className: "day" },
    el("h4", {}, `Day ${d.day}: ${d.title} `, el("small", { textContent: d.date })),
    el("dl", {}, ["morning", "afternoon", "evening"].flatMap((p) => [el("dt", { textContent: p[0].toUpperCase() + p.slice(1) }), el("dd", { textContent: d[p] })])))));

  const extras = el("div", { className: "cards" },
    s.itinerary.tips?.length ? el("div", { className: "card" }, el("h3", { textContent: "Tips" }), el("ul", { className: "tight" }, s.itinerary.tips.map((t) => el("li", { textContent: t })))) : null,
    el("div", { className: "card" }, el("h3", { textContent: "Travel guide notes used (RAG)" }),
      info.guide.length
        ? el("ul", { className: "tight" }, info.guide.map((g) => el("li", { textContent: `${g.destination} · ${g.section} (score ${g.score})` })))
        : el("p", { className: "hint", textContent: "No local guide for this destination; the itinerary uses general knowledge." })));

  $("#plan").replaceChildren(head,
    el("div", { className: "cards" }, budgetCard, weatherCard, flightCard, hotelCard),
    el("h3", { textContent: "Day-by-day itinerary" }), days, extras);
}

async function loadTrips() {
  const trips = await fetch("/api/trips").then((r) => r.json()).catch(() => []);
  $("#trips").replaceChildren(...(trips.length ? trips.map((t) => el("li", {}, el("button", {
    type: "button", textContent: `${t.destination} · ${t.days} days from ${t.start_date} · ${rs(t.total_inr)}`,
    onclick: async () => {
      const plan = await fetch(`/api/trips/${t.id}`).then((r) => r.json());
      renderPlan({ ...plan, status: "approved", trip_id: t.id });
    } }))) : [el("li", { className: "muted", textContent: "Approved plans are saved here." })]));
}

async function loadHealth() {
  const h = await fetch("/api/health").then((r) => r.json()).catch(() => null);
  if (!h) return;
  const chip = (on, yes, no) => el("span", { className: `chip ${on ? "" : "off"}`, textContent: on ? yes : no });
  $("#health").replaceChildren(chip(h.llm, `Model: ${h.model}`, "No LLM key"), chip(h.live_prices, "Live prices", "Estimated prices"),
    chip(h.places, "Places API", "Guide places"), chip(h.tracing, "LangSmith tracing", "Tracing off"));
}

async function restore() {
  if (!threadId) return;
  const s = await fetch(`/api/state/${threadId}`).then((r) => r.json()).catch(() => null);
  if (!s || !s.status) return;
  if (s.reply) addMessage("bot", s.reply);
  if (s.itinerary && s.budget_report && s.status !== "needs_info") renderPlan(s);
}

$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("#input").value.trim();
  if (!text || busy) return;
  addMessage("user", text);
  $("#input").value = "";
  $("#examples").hidden = true;
  streamPost("/api/chat", { message: text, thread_id: threadId });
});
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});
$("#examples").addEventListener("click", (e) => {
  if (e.target.tagName === "BUTTON") { $("#input").value = e.target.textContent; $("#input").focus(); }
});
$("#new-chat").addEventListener("click", () => {
  threadId = null;
  localStorage.removeItem("tripmate-thread");
  location.reload();
});

addMessage("bot", "Hi! Tell me where you want to go, from where, when, for how many days and people, and your total budget.");
loadHealth();
loadTrips();
restore();
