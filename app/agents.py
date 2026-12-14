"""The six TripMate agents. Each is a LangGraph node: it reads TripState and returns only the keys it changes.

The language model is used only where language reasoning is needed (Supervisor, Itinerary).
Weather, places, flights, hotels, currency and costs come from tools, so numbers are never invented.
"""

import json
from datetime import date, timedelta

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import interrupt
from pydantic import BaseModel, ValidationError

from app import llm, rag, storage, tools
from app.state import TripBrief, TripState

MAX_BUDGET_ROUNDS = 3
REQUIRED = {
    "origin": "your departure city",
    "destination": "where you want to go",
    "start_date": "your travel dates",
    "days": "how many days",
    "budget": "your total budget",
}


def _brief(state: TripState) -> TripBrief:
    return TripBrief(**state["brief"])


def _end_date(b: TripBrief) -> str:
    return (date.fromisoformat(b.start_date) + timedelta(days=b.days - 1)).isoformat()


# ---------------------------------------------------------------- 1. Supervisor

SUPERVISOR_SYSTEM = (
    "You are the Supervisor of TripMate AI, a travel planning team. Reply with valid JSON only."
)
SUPERVISOR_PROMPT = """Today is {today}. Read the conversation and the current trip brief, then return the UPDATED trip brief.

Current brief: {brief}

Conversation (oldest first):
{conversation}

Rules:
- Keep values from the current brief unless the user changed them.
- Use null for anything the user has not said. Never guess origin, destination, start date, days or budget.
- start_date: YYYY-MM-DD. If only a month is given, use the 15th of its next occurrence (not in the past).
- origin_iata / destination_iata: IATA code of the main airport (Delhi -> DEL, Goa -> GOI), null if none.
- destination_country: ISO 3166 two-letter country code.
- budget: total for the whole trip as a number ("50k" -> 50000, "1.5 lakh" -> 150000).
- currency: ISO code of the budget (Rs or rupees -> INR, $ -> USD). Default INR.
- interests: short keywords such as "beaches", "local food".
- hotel_max_per_night: a number only if the user gave a hotel price limit.
- hotel_style: "budget" if they want a cheap/sasta stay or a hostel, "luxury" for premium/5-star, "mid" if asked for mid-range, else null.
- travel_mode: "train" or "bus" if they want to go by train/rail or bus (incl. "volvo", "sleeper bus"), "flight" if they want to fly, else null.
- notes: other wishes or requested changes, in a few words.

Return JSON with exactly these keys: origin, origin_iata, destination, destination_country, destination_iata,
start_date, days, travellers, budget, currency, interests, hotel_max_per_night, hotel_style, travel_mode, notes"""


def supervisor(state: TripState) -> dict:
    """Builds the trip brief from the conversation and asks for anything missing."""
    conversation = "\n".join(
        f"{'User' if m.type == 'human' else 'TripMate'}: {m.content}" for m in state["messages"][-12:]
    )
    data = llm.ask_json(
        SUPERVISOR_SYSTEM,
        SUPERVISOR_PROMPT.format(
            today=date.today().isoformat(),
            brief=json.dumps(state.get("brief") or {}),
            conversation=conversation,
        ),
    )
    try:
        brief = TripBrief(**{k: v for k, v in data.items() if v is not None and k in TripBrief.model_fields})
    except ValidationError as e:
        fields = ", ".join(str(err["loc"][0]) for err in e.errors())
        return {
            "brief": {},
            "status": "needs_info",
            "llm_calls": 1,
            "messages": [AIMessage(content=f"Some details look invalid ({fields}). Could you restate them?")],
        }
    missing = [label for field, label in REQUIRED.items() if not getattr(brief, field)]
    if (
        brief.origin
        and brief.destination
        and brief.origin.strip().casefold() == brief.destination.strip().casefold()
    ):
        missing.append("a destination different from your departure city")
    if missing:
        return {
            "brief": brief.model_dump(),
            "status": "needs_info",
            "llm_calls": 1,
            "messages": [AIMessage(content="To plan this trip I still need " + ", ".join(missing) + ".")],
        }
    return {
        "brief": brief.model_dump(),
        "status": "planning",
        "budget_round": 0,
        "hotel_cap": brief.hotel_max_per_night,
        "trip_id": None,
        "research_errors": [],
        "llm_calls": 1,
    }


def route_after_supervisor(state: TripState):
    return "end" if state["status"] == "needs_info" else "research"


# ---------------------------------------------------------------- 2. Destination Agent


def destination(state: TripState) -> dict:
    """Location, weather, nearby places and travel-guide notes (RAG) for the destination."""
    b = _brief(state)
    location = tools.geocode(", ".join(filter(None, [b.destination, b.destination_country])))
    if location["available"]:
        weather = tools.get_weather(location["lat"], location["lon"], b.start_date, b.days)
        places = tools.search_places(location["lat"], location["lon"])
    else:
        weather = places = {"available": False, "error": location["error"]}
    guide = rag.search(
        f"{b.destination} best time top places local food getting around tips {' '.join(b.interests)}",
        k=5,
        destination=b.destination,
    )
    return {"destination_info": {"location": location, "weather": weather, "places": places, "guide": guide}}


# ---------------------------------------------------------------- 3. Transport Agent


def transport(state: TripState) -> dict:
    """Round-trip flight, train and bus options. The cheapest one in the traveller's chosen mode is selected
    (flights when they did not choose). The state key stays "flights" so older clients keep working."""
    b = _brief(state)
    air = tools.search_flights(b.origin_iata, b.destination_iata, b.start_date, _end_date(b), b.destination)
    ground = tools.search_ground(b.origin, b.destination, b.start_date, b.destination_country)
    options = [{"mode": "flight", "estimate": air.get("estimate", False), **o} for o in air["options"]]
    options += ground["options"]
    wanted = b.travel_mode or "flight"
    pool = [o for o in options if o["mode"] == wanted] or options
    selected = min(pool, key=lambda o: o["price_per_person"]) if pool else None
    ground_info = {k: ground.get(k) for k in ("available", "error", "link", "source", "distance_km")}
    return {"flights": {**air, "options": options, "selected": selected, "ground": ground_info}}


# ---------------------------------------------------------------- 4. Stay Agent


def pick_hotel(options: list[dict], cap: float | None, style: str | None = None) -> dict | None:
    """Best-rated hotel within the nightly cap; the cheapest one if none fits.
    A stated style wins: "budget" takes the cheapest that fits, "luxury" the dearest."""
    if not options:
        return None
    fits = [o for o in options if cap is None or o["price_per_night"] <= cap]
    if not fits:
        return min(options, key=lambda o: o["price_per_night"])
    if style == "budget":
        return min(fits, key=lambda o: o["price_per_night"])
    if style == "luxury":
        return max(fits, key=lambda o: o["price_per_night"])
    rated = [o for o in fits if o.get("rating")]
    if rated:
        return max(rated, key=lambda o: (o["rating"], -o["price_per_night"]))
    return sorted(fits, key=lambda o: o["price_per_night"])[len(fits) // 2]  # no ratings: middle price


def stay(state: TripState) -> dict:
    """Hotel shortlist. On a budget retry it re-picks from the saved list, so no extra API call is spent."""
    b = _brief(state)
    if b.days == 1:
        return {
            "hotels": {
                "options": [],
                "selected": None,
                "day_trip": True,
                "source": "Day trip without an overnight stay",
            }
        }
    retry = state.get("budget_round", 0) > 0 and state.get("hotels")
    result = state["hotels"] if retry else tools.search_hotels(b.destination, b.start_date, _end_date(b))
    return {
        "hotels": {**result, "selected": pick_hotel(result["options"], state.get("hotel_cap"), b.hotel_style)}
    }


# ---------------------------------------------------------------- 5. Itinerary Agent


class DayPlan(BaseModel):
    day: int
    title: str
    morning: str
    afternoon: str
    evening: str
    date: str = ""


class Itinerary(BaseModel):
    days: list[DayPlan]
    tips: list[str] = []


ITINERARY_SYSTEM = "You are the Itinerary Agent of TripMate AI. Reply with valid JSON only."
ITINERARY_PROMPT = """Plan {days} days in {destination} for {travellers} traveller(s), starting {start_date}.
Interests: {interests}. Extra wishes: {notes}

Weather ({weather_basis}): {weather}

Travel guide notes (prefer these places):
{guide}

Places found nearby: {places}

Rules: day 1 includes arrival and the last day includes departure; group nearby places on the same day;
keep outdoor plans for dry days; do not mention prices.
Return JSON: {{"days": [{{"day": 1, "title": "...", "morning": "...", "afternoon": "...", "evening": "..."}}], "tips": ["..."]}}"""


def validated_itinerary(prompt: str, days: int) -> tuple[Itinerary, int]:
    """Retry one malformed schedule before allowing approval or calendar export. Returns (plan, model calls)."""
    for attempt in range(2):
        try:
            plan = Itinerary.model_validate(llm.ask_json(ITINERARY_SYSTEM, prompt))
            if [item.day for item in plan.days] == list(range(1, days + 1)):
                return plan, attempt + 1
        except ValueError:
            pass  # Bad JSON or an incomplete day. Provider errors propagate immediately.
        prompt += f"\nReturn exactly {days} complete days numbered 1 through {days} in ascending order."
    raise ValueError("Incomplete itinerary")


def itinerary(state: TripState) -> dict:
    """Day-by-day plan written by the language model from tool data and guide notes."""
    b = _brief(state)
    info = state["destination_info"]
    weather = info["weather"]
    prompt = ITINERARY_PROMPT.format(
        days=b.days,
        destination=b.destination,
        travellers=b.travellers,
        start_date=b.start_date,
        interests=", ".join(b.interests) or "general sightseeing",
        notes=b.notes or "none",
        weather_basis=weather.get("basis", "unavailable"),
        weather=json.dumps(weather.get("days", [])) if weather["available"] else "unavailable",
        guide="\n".join(f"- [{g['section']}] {g['text']}" for g in info["guide"]) or "No guide available.",
        places=", ".join(p["name"] for p in info["places"].get("places", [])[:12]) or "none",
    )
    plan, calls = validated_itinerary(prompt, b.days)
    for d in plan.days:  # dates are computed, not trusted from the model
        d.date = (date.fromisoformat(b.start_date) + timedelta(days=d.day - 1)).isoformat()
    return {"itinerary": plan.model_dump(), "llm_calls": calls}


# ---------------------------------------------------------------- 6. Budget Agent


def budget(state: TripState) -> dict:
    """Adds up the costs, compares them with the budget and sends the Stay Agent back for a cheaper hotel."""
    b = _brief(state)
    flight, hotel = state["flights"]["selected"], state["hotels"]["selected"]
    travel = {"train": "Train", "bus": "Bus"}.get((flight or {}).get("mode"), "Flights")
    cost = tools.trip_cost(
        b.destination,
        b.days,
        b.travellers,
        flight["price_per_person"] if flight else 0,
        hotel["price_per_night"] if hotel else 0,
        travel,
    )
    conversion = tools.convert_currency(b.budget, b.currency, "INR")
    budget_inr = conversion["amount"] if conversion["available"] else None
    # A total without the flight or the hotel cannot honestly be called "within budget".
    incomplete = any(e["agent"] in ("transport", "stay") for e in state.get("research_errors", []))
    within = None if budget_inr is None or incomplete else cost["total"] <= budget_inr
    notes = []
    if (flight or {}).get("estimate", state["flights"].get("estimate")) or state["hotels"].get("estimate"):
        notes.append("Some prices are estimates because live price search is not configured or failed.")
    if not flight:
        notes.append("No travel price found: the total excludes getting there.")
    if budget_inr is None:
        notes.append("Currency conversion failed, so the budget could not be checked.")
    notes.extend(e["message"] for e in state.get("research_errors", []))
    report = {
        "lines": cost["lines"],
        "total_inr": cost["total"],
        "budget_inr": budget_inr,
        "within_budget": within,
        "budget": b.budget,
        "currency": b.currency,
        "round": state.get("budget_round", 0),
        "notes": notes,
        "retry": False,
    }

    rnd = state.get("budget_round", 0)
    unit = cost["nights"] * cost["rooms"]
    if within is False and unit and hotel and rnd < MAX_BUDGET_ROUNDS:
        cap = max((budget_inr - (cost["total"] - hotel["price_per_night"] * unit)) / unit, 0)
        if any(o["price_per_night"] < hotel["price_per_night"] for o in state["hotels"]["options"]):
            report.update(
                retry=True,
                action=f"Over budget by Rs {cost['total'] - budget_inr:,.0f}: Stay Agent, find a hotel "
                + (f"under Rs {cap:,.0f}/night" if cap > 0 else "as cheap as possible")
                + f" (round {rnd + 1} of {MAX_BUDGET_ROUNDS}).",
            )
            return {"budget_report": report, "budget_round": rnd + 1, "hotel_cap": cap}

    if within is False:
        report["action"] = (
            f"Still over budget by Rs {cost['total'] - budget_inr:,.0f}; no cheaper option is left. Consider fewer days or a higher budget."
        )
    verdict = {True: "within your budget", False: "over your budget", None: "not checked against the budget"}[
        within
    ]
    summary = (
        f"Your draft plan for {b.destination} is ready: total about Rs {cost['total']:,.0f}, {verdict}. "
        "Approve it, or tell me what to change."
    )
    return {"budget_report": report, "status": "awaiting_approval", "messages": [AIMessage(content=summary)]}


def route_after_budget(state: TripState) -> str:
    return "stay" if state["budget_report"]["retry"] else "approval"


# ---------------------------------------------------------------- Human approval

PLAN_KEYS = ("brief", "destination_info", "flights", "hotels", "itinerary", "budget_report")


def approval(state: TripState, config) -> dict:
    """Pauses the graph until the user approves or asks for changes (human in the loop)."""
    decision = interrupt({"question": "Approve this plan, or tell me what to change."})
    if decision.get("approved"):
        trip_id = storage.save_trip(config["configurable"]["thread_id"], {k: state[k] for k in PLAN_KEYS})
        return {
            "status": "approved",
            "trip_id": trip_id,
            "messages": [
                AIMessage(content="Plan approved and saved. You can now download the PDF and calendar file.")
            ],
        }
    return {"status": "revising", "messages": [HumanMessage(content=decision.get("feedback", ""))]}


def route_after_approval(state: TripState) -> str:
    return "end" if state["status"] == "approved" else "supervisor"
