"""FastAPI service: chat endpoint that streams agent progress, approval, trip history and exports."""

import json
import logging
import os
import sqlite3
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # before importing modules that read keys

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from langchain_core.messages import HumanMessage  # noqa: E402
from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402
from langgraph.types import Command  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from app import exports, storage  # noqa: E402
from app.agents import PLAN_KEYS  # noqa: E402
from app.graph import build_graph  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("tripmate")

checkpoint_path = Path(os.getenv("CHECKPOINT_DB", ROOT / "data" / "checkpoints.db"))
checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
# The checkpointer saves TripState after every step, so a conversation survives restarts and can pause for approval.
graph = build_graph(SqliteSaver(sqlite3.connect(checkpoint_path, check_same_thread=False)))

app = FastAPI(title="TripMate AI", description="Multi-agent travel planning assistant", version="1.0.0")


@app.middleware("http")
async def browser_session(request: Request, call_next):
    """Keep graph checkpoints and saved plans in a separate namespace per browser."""
    raw = request.cookies.get("tripmate_session", "")
    try:
        owner = uuid.UUID(hex=raw).hex
    except ValueError:
        owner = uuid.uuid4().hex
    request.state.owner = owner
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path == "/" or request.url.path.endswith((".html", ".js", ".css")):
        # Ask the browser to recheck the page code (a cheap ETag check) so a deploy shows at once.
        response.headers["Cache-Control"] = "no-cache"
    if raw != owner and request.url.path in ("/", "/index.html", "/api/chat", "/api/travel"):
        response.set_cookie(
            "tripmate_session",
            owner,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            max_age=60 * 60 * 24 * 30,
        )
    return response


def thread_key(request: Request, thread_id: str) -> str:
    return f"{request.state.owner}:{thread_id}"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = Field(None, max_length=64)


class ApproveIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=64)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _rs(x) -> str:
    return f"Rs {x:,.0f}"


def describe(node: str, update: dict) -> str:
    """One line for the agent activity timeline."""
    if node == "supervisor":
        b = update.get("brief")
        if update.get("status") == "needs_info" or not b:
            return "Supervisor: some details are missing, asking you"
        return (
            f"Supervisor: brief ready - {b['days']} days in {b['destination']} from {b['origin']}, "
            f"{b['travellers']} traveller(s), budget {b['budget']:,.0f} {b['currency']}"
        )
    if node in ("destination", "transport", "stay") and update.get("research_errors"):
        return f"{node.title()} Agent failed: {update['research_errors'][0]['message']}"
    if node == "destination":
        info = update["destination_info"]
        w = info["weather"]
        return (
            f"Destination Agent: weather {'(' + w['basis'] + ')' if w['available'] else 'unavailable'}, "
            f"{len(info['guide'])} guide notes, {len(info['places'].get('places', []))} places"
        )
    if node == "transport":
        f = update["flights"]
        sel = f["selected"]
        modes = ", ".join(sorted({o.get("mode", "flight") for o in f["options"]})) or "none"
        if not sel:
            return f"Transport Agent: no fares found ({modes})"
        return (
            f"Transport Agent: compared {modes}; chose {sel.get('mode', 'flight')} at "
            f"{_rs(sel['price_per_person'])}/person" + (" (estimate)" if sel.get("estimate", f.get("estimate")) else "")
        )
    if node == "stay":
        if update["hotels"].get("day_trip"):
            return "Stay Agent: no overnight stay needed"
        h = update["hotels"]["selected"]
        return (
            f"Stay Agent: picked {h['name']} at {_rs(h['price_per_night'])}/night"
            if h
            else "Stay Agent: no hotel found"
        )
    if node == "research":
        errors = update.get("research_errors") or []
        failed = ", ".join(e["agent"] for e in errors)
        return f"Research subgraph: {3 - len(errors)} of 3 sections ready" + (f" ({failed} failed)" if failed else "")
    if node == "itinerary":
        return f"Itinerary Agent: {len(update['itinerary']['days'])}-day plan written"
    if node == "budget":
        r = update["budget_report"]
        return "Budget Agent: " + r.get(
            "action",
            f"total {_rs(r['total_inr'])} vs budget {_rs(r['budget_inr']) if r['budget_inr'] else 'unknown'}",
        )
    if node == "approval":
        return (
            "Plan approved and saved"
            if update.get("status") == "approved"
            else "Changes requested: re-planning"
        )
    return node


def public_state(thread_id: str) -> dict:
    values = graph.get_state(_config(thread_id)).values
    reply = next((m.content for m in reversed(values.get("messages", [])) if m.type == "ai"), "")
    return {
        "thread_id": thread_id.partition(":")[2],
        "status": values.get("status"),
        "reply": reply,
        "trip_id": values.get("trip_id"),
        "research_errors": values.get("research_errors", []),
        "llm_calls": values.get("llm_calls", 0),
        **{k: values.get(k) for k in PLAN_KEYS},
    }


def _stream(graph_input, thread_id: str):
    def event(data: dict) -> str:
        return f"data: {json.dumps(data)}\n\n"

    try:
        # subgraphs=True also streams the agents inside the research subgraph as each one finishes.
        for _namespace, chunk in graph.stream(
            graph_input, _config(thread_id), stream_mode="updates", subgraphs=True
        ):
            for node, update in chunk.items():
                if node != "__interrupt__":
                    update = update or {}
                    # The plan keys this agent produced, so the page can fill its section live.
                    data = {k: update[k] for k in (*PLAN_KEYS, "status", "research_errors") if k in update}
                    yield event({"type": "step", "node": node, "text": describe(node, update), "data": data})
        yield event({"type": "result", **public_state(thread_id)})
    except Exception as exc:
        log.error("Planning failed (%s)", type(exc).__name__)
        message = "The planner could not finish. Please retry or simplify your request."
        if not os.getenv("LLM_API_KEY"):
            message = "AI is not configured. Set LLM_API_KEY on the server and restart it."
        yield event({"type": "error", "message": message})


def _waiting_for_approval(thread_id: str) -> bool:
    return bool(graph.get_state(_config(thread_id)).interrupts)


def _chat_input(body: ChatIn, thread_id: str):
    if _waiting_for_approval(thread_id):  # a message while a plan waits = "changes requested"
        return Command(resume={"approved": False, "feedback": body.message})
    return {"messages": [HumanMessage(content=body.message)]}


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):
    thread_id = thread_key(request, body.thread_id or uuid.uuid4().hex)
    return StreamingResponse(_stream(_chat_input(body, thread_id), thread_id), media_type="text/event-stream")


@app.post("/api/travel")
def travel(body: ChatIn, request: Request):
    """The same planner as /api/chat as one JSON reply, with the field names JSON clients use."""
    thread_id = thread_key(request, body.thread_id or uuid.uuid4().hex)
    try:
        graph.invoke(_chat_input(body, thread_id), _config(thread_id))  # runs until approval or a question
    except Exception as exc:
        log.error("Planning failed (%s)", type(exc).__name__)
        raise HTTPException(502, "The planner could not finish. Please retry or simplify your request.")
    s = public_state(thread_id)
    return {
        "thread_id": s["thread_id"],
        "status": s["status"],
        "answer": s["reply"],
        "flight_results": s["flights"],
        "hotel_results": s["hotels"],
        "itinerary": s["itinerary"],
        "budget_report": s["budget_report"],
        "research_errors": s["research_errors"],
        "llm_calls": s["llm_calls"],
    }


@app.post("/api/approve")
def approve(body: ApproveIn, request: Request):
    thread_id = thread_key(request, body.thread_id)
    if not _waiting_for_approval(thread_id):
        raise HTTPException(409, "No plan is waiting for approval in this conversation.")
    return StreamingResponse(
        _stream(Command(resume={"approved": True}), thread_id), media_type="text/event-stream"
    )


@app.get("/api/state/{thread_id}")
def state(thread_id: str, request: Request):
    return public_state(thread_key(request, thread_id))


@app.get("/api/trips")
def trips(request: Request):
    return storage.list_trips(request.state.owner)


def _trip(trip_id: int, request: Request) -> dict:
    plan = storage.get_trip(trip_id, request.state.owner)
    if not plan:
        raise HTTPException(404, "Trip not found.")
    return plan


@app.get("/api/trips/{trip_id}")
def trip(trip_id: int, request: Request):
    return _trip(trip_id, request)


@app.get("/api/trips/{trip_id}/pdf")
def trip_pdf(trip_id: int, request: Request):
    return Response(
        exports.plan_pdf(_trip(trip_id, request)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="tripmate-{trip_id}.pdf"'},
    )


@app.get("/api/trips/{trip_id}/ics")
def trip_ics(trip_id: int, request: Request):
    return Response(
        exports.plan_ics(_trip(trip_id, request), trip_id),
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="tripmate-{trip_id}.ics"'},
    )


@app.get("/api/health")
def health():
    """Which services are configured (never the key values)."""
    return {
        "status": "ok",
        "llm": bool(os.getenv("LLM_API_KEY")),
        "model": os.getenv("LLM_MODEL", "openai/gpt-4o-mini"),
        "live_prices": bool(os.getenv("SERPAPI_API_KEY")),
        "places": bool(os.getenv("GEOAPIFY_API_KEY")),
        "tracing": os.getenv("LANGSMITH_TRACING", "").lower() == "true",
    }


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
