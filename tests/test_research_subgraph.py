"""The research subgraph: normal, partial, malformed, missing-input and concurrent cases, plus the JSON API.

No network and no real model: the fake LLM from conftest answers, and every HTTP tool call fails offline.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app import agents, llm
from app.graph import build_graph
from app.research import build_research_graph
from tests.conftest import GOA_BRIEF

CFG = {"configurable": {"thread_id": "r1"}}
PLAN = {"messages": [HumanMessage("Plan 5 days in Goa for 2 from Delhi, budget Rs 50,000")]}


def research(brief=GOA_BRIEF):
    return build_research_graph().invoke({"brief": dict(brief), "hotel_cap": None})


def test_normal_run_returns_exactly_the_output_schema():
    out = research()
    # Input-only keys (brief, hotel_cap) never leak back into TripState.
    assert set(out) == {"destination_info", "flights", "hotels", "research_errors"}
    assert out["research_errors"] == []
    assert out["flights"]["selected"]["price_per_person"] == 9500  # offline estimate for Goa
    assert out["hotels"]["selected"] and out["destination_info"]["guide"]


def test_one_failed_agent_leaves_a_marked_gap_and_the_plan_continues(fake_llm, monkeypatch):
    def broken(state):
        raise RuntimeError("secret-token-in-traceback")

    monkeypatch.setattr(agents, "transport", broken)
    graph = build_graph(InMemorySaver())
    graph.invoke(PLAN, CFG)
    v = graph.get_state(CFG).values

    assert v["research_errors"] == [{"agent": "transport", "message": "Flight search failed."}]
    assert v["flights"] == {
        "available": False,
        "error": "Flight search failed.",
        "estimate": False,  # the page reads available: False first, so this never shows as "Live"
        "options": [],
        "selected": None,
    }
    # The other two agents still delivered, and the plan still reached approval.
    assert v["hotels"]["options"] and v["destination_info"]["guide"]
    assert v["status"] == "awaiting_approval" and len(v["itinerary"]["days"]) == 5
    # The gap is said out loud in the budget, and the total really leaves flights out.
    notes = v["budget_report"]["notes"]
    assert "Flight search failed." in notes and any("excludes getting there" in n for n in notes)
    assert "Flights (round trip)" not in v["budget_report"]["lines"] or v["budget_report"]["lines"][
        "Flights (round trip)"
    ] == 0
    assert v["budget_report"]["within_budget"] is None  # "not checked", never "within budget" without flights
    assert "secret-token" not in json.dumps(v, default=str)  # internals stay in the server log


def test_malformed_output_is_rejected_not_passed_on(monkeypatch):
    bad = {"hotels": {"options": [{"name": "No price"}], "selected": {"name": "No price"}}}
    monkeypatch.setattr(agents, "stay", lambda state: bad)
    out = research()
    assert out["research_errors"] == [
        {"agent": "stay", "message": "Hotel search failed: the total excludes the hotel."}
    ]
    assert out["hotels"]["available"] is False and out["hotels"]["options"] == []
    assert out["flights"]["selected"]  # the healthy agents are untouched


def test_missing_output_key_counts_as_a_failure(monkeypatch):
    monkeypatch.setattr(agents, "destination", lambda state: {})  # forgot destination_info
    out = research()
    assert [e["agent"] for e in out["research_errors"]] == ["destination"]
    assert out["destination_info"]["weather"]["available"] is False
    assert out["destination_info"]["places"]["places"] == []


def test_empty_brief_fails_all_three_without_crashing():
    out = research(brief={})
    assert sorted(e["agent"] for e in out["research_errors"]) == ["destination", "stay", "transport"]
    assert out["flights"]["selected"] is None and out["hotels"]["selected"] is None


def test_the_three_agents_really_run_at_the_same_time(monkeypatch):
    # Each agent waits until all three have started. Run one after another, they would time out.
    barrier = threading.Barrier(3, timeout=5)
    for name in ("destination", "transport", "stay"):
        real = getattr(agents, name)

        def waiting(state, real=real):
            barrier.wait()
            return real(state)

        monkeypatch.setattr(agents, name, waiting)
    out = research()
    assert out["research_errors"] == []


def test_all_three_failing_at_once_are_all_kept(monkeypatch):
    def broken(state):
        raise ValueError("boom")

    for name in ("destination", "transport", "stay"):
        monkeypatch.setattr(agents, name, broken)
    out = research()
    # The reducer adds the three same-step reports together; none overwrites another.
    assert len(out["research_errors"]) == 3


def test_errors_from_an_old_plan_are_cleared_on_replanning(fake_llm, monkeypatch):
    real = agents.transport
    calls = {"n": 0}

    def flaky(state):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first try fails")
        return real(state)

    monkeypatch.setattr(agents, "transport", flaky)
    graph = build_graph(InMemorySaver())
    graph.invoke(PLAN, CFG)
    assert graph.get_state(CFG).values["research_errors"][0]["agent"] == "transport"

    from langgraph.types import Command

    graph.invoke(Command(resume={"approved": False, "feedback": "same trip, try again"}), CFG)
    v = graph.get_state(CFG).values
    assert v["research_errors"] == [] and v["flights"]["selected"]


# ---------------------------------------------------------------- API


@pytest.fixture
def client(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "graph", build_graph(InMemorySaver()))
    return TestClient(main.app)


def _events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_stream_shows_the_subgraph_agents_and_the_join(client, fake_llm):
    events = _events(client.post("/api/chat", json={"message": "Goa 5 days for 2 from Delhi, Rs 50k"}))
    steps = [e for e in events if e["type"] == "step"]
    names = [e["node"] for e in steps]
    assert set(names[1:4]) == {"destination", "transport", "stay"} and names[4] == "research"
    assert steps[4]["text"] == "Research subgraph: 3 of 3 sections ready"
    assert events[-1]["type"] == "result" and events[-1]["research_errors"] == []


def test_tokyo_request_still_works(client, fake_llm):
    # Turn 1: the exact sentence. No departure city or date, so the Supervisor asks instead of guessing.
    fake_llm.brief = {"destination": "Tokyo", "days": 3, "budget": 1200, "currency": "USD", "travellers": 1}
    first = client.post("/api/travel", json={"message": "Plan a 3-day trip to Tokyo with a budget of $1200"})
    body = first.json()
    assert first.status_code == 200 and body["status"] == "needs_info"
    assert "your departure city" in body["answer"] and "your travel dates" in body["answer"]
    assert body["flight_results"] is None and body["itinerary"] is None and body["llm_calls"] == 1

    # Turn 2: the user answers; the same thread now runs the subgraph and stops for approval.
    fake_llm.brief.update(
        origin="Delhi",
        origin_iata="DEL",
        destination_iata="NRT",
        destination_country="JP",
        start_date="2027-03-10",
    )
    second = client.post(
        "/api/travel", json={"message": "From Delhi, starting 10 March 2027", "thread_id": body["thread_id"]}
    ).json()
    assert second["thread_id"] == body["thread_id"] and second["status"] == "awaiting_approval"
    assert second["flight_results"]["selected"] and second["hotel_results"]["selected"]
    assert [d["day"] for d in second["itinerary"]["days"]] == [1, 2, 3]
    assert second["research_errors"] == [] and second["llm_calls"] == 3  # 2 supervisor + 1 itinerary
    # Offline, USD cannot be converted, so the budget is reported as not checked instead of guessed.
    assert second["budget_report"]["within_budget"] is None
    assert "Currency conversion failed" in " ".join(second["budget_report"]["notes"])


def test_stream_says_which_agent_failed(client, fake_llm, monkeypatch):
    def broken(state):
        raise RuntimeError("provider down")

    monkeypatch.setattr(agents, "transport", broken)
    from app import main

    monkeypatch.setattr(main, "graph", build_graph(InMemorySaver()))  # rebuilt with the broken agent
    events = _events(client.post("/api/chat", json={"message": "Goa 5 days for 2 from Delhi, Rs 50k"}))
    text = {e["node"]: e["text"] for e in events if e["type"] == "step"}
    assert text["transport"] == "Transport Agent failed: Flight search failed."
    assert text["research"] == "Research subgraph: 2 of 3 sections ready (transport failed)"
    result = events[-1]
    assert result["research_errors"] == [{"agent": "transport", "message": "Flight search failed."}]
    assert result["flights"]["available"] is False and result["budget_report"]["within_budget"] is None


def test_travel_rejects_bad_input(client):
    assert client.post("/api/travel", json={"message": ""}).status_code == 422
    assert client.post("/api/travel", json={"message": "x" * 2001}).status_code == 422
    assert client.post("/api/travel", json={"message": "Goa", "thread_id": "t" * 65}).status_code == 422
    assert client.post("/api/travel", json={}).status_code == 422


def test_travel_hides_provider_errors(client, monkeypatch):
    def broken(*args):
        raise RuntimeError("private-provider-detail")

    monkeypatch.setattr(llm, "ask_json", broken)
    res = client.post("/api/travel", json={"message": "Goa"})
    assert res.status_code == 502 and "private-provider-detail" not in res.text


def test_parallel_requests_from_two_browsers_stay_separate(client, fake_llm):
    from app import main

    browsers = [TestClient(main.app), TestClient(main.app)]
    for b in browsers:
        b.get("/")  # each gets its own session cookie

    def plan(b):
        return b.post("/api/travel", json={"message": "Goa 5 days", "thread_id": "same-id"}).json()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(plan, browsers)
    for r in (first, second):
        assert r["status"] == "awaiting_approval" and r["research_errors"] == [] and r["llm_calls"] == 2
