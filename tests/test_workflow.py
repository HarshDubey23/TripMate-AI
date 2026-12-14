"""End-to-end tests of the LangGraph workflow with a fake model and offline tools."""

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app import storage
from app.graph import build_graph

CFG = {"configurable": {"thread_id": "t1"}}


def run(graph, graph_input):
    # subgraphs=True: the agents inside the research subgraph are listed too, before the "research" node itself.
    stream = graph.stream(graph_input, CFG, stream_mode="updates", subgraphs=True)
    nodes = [node for _namespace, chunk in stream for node in chunk]
    return nodes, graph.get_state(CFG)


def test_budget_loop_finds_cheaper_hotel_then_waits_for_approval(fake_llm):
    graph = build_graph(InMemorySaver())
    nodes, snap = run(
        graph, {"messages": [HumanMessage("Plan 5 days in Goa for 2 from Delhi, budget Rs 50,000")]}
    )
    v = snap.values

    # Research subgraph (3 agents in parallel), itinerary, one budget retry, then a pause for approval.
    assert nodes[0] == "supervisor"
    assert set(nodes[1:4]) == {"destination", "transport", "stay"}
    assert nodes[4:] == ["research", "itinerary", "budget", "stay", "budget", "__interrupt__"]
    assert v["research_errors"] == [] and v["llm_calls"] == 2  # supervisor + itinerary
    assert snap.interrupts and v["status"] == "awaiting_approval"

    # Goa estimates: flights 9,500 x 2 + daily 2,200 x 5 x 2 = 41,000, so the hotel must cost <= 2,250/night.
    # Mid-range (5,000 x 4 nights) = 61,000 is over budget; Budget stay (2,000 x 4) = 49,000 fits.
    assert v["budget_round"] == 1
    assert v["hotel_cap"] == 2250
    assert v["hotels"]["selected"]["price_per_night"] == 2000
    report = v["budget_report"]
    assert report["total_inr"] == 49000 and report["within_budget"] is True
    assert sum(report["lines"].values()) == report["total_inr"]
    assert any("estimate" in n for n in report["notes"])  # offline: prices are labelled as estimates

    # Itinerary dates are computed from the brief, one per day, in order.
    assert [d["date"] for d in v["itinerary"]["days"]] == [
        "2027-01-15",
        "2027-01-16",
        "2027-01-17",
        "2027-01-18",
        "2027-01-19",
    ]
    # Failed APIs are reported, not hidden.
    assert v["destination_info"]["weather"]["available"] is False
    # RAG notes are only about the destination.
    assert v["destination_info"]["guide"] and {g["destination"] for g in v["destination_info"]["guide"]} == {
        "Goa"
    }


def test_approval_saves_trip(fake_llm):
    graph = build_graph(InMemorySaver())
    run(graph, {"messages": [HumanMessage("Plan 5 days in Goa for 2 from Delhi, budget Rs 50,000")]})
    nodes, snap = run(graph, Command(resume={"approved": True}))
    assert nodes == ["approval"]
    assert snap.values["status"] == "approved" and not snap.next
    trips = storage.list_trips()
    assert len(trips) == 1 and trips[0]["destination"] == "Goa" and trips[0]["total_inr"] == 49000
    assert storage.get_trip(snap.values["trip_id"])["budget_report"]["total_inr"] == 49000


def test_change_request_replans_from_supervisor(fake_llm):
    graph = build_graph(InMemorySaver())
    run(graph, {"messages": [HumanMessage("Plan 5 days in Goa for 2 from Delhi, budget Rs 50,000")]})
    fake_llm.brief.update(days=3, notes="shorter trip")
    nodes, snap = run(graph, Command(resume={"approved": False, "feedback": "Make it 3 days"}))
    assert nodes[:2] == ["approval", "supervisor"]
    assert snap.values["brief"]["days"] == 3 and len(snap.values["itinerary"]["days"]) == 3
    assert snap.interrupts  # waiting for approval again
    assert "Make it 3 days" in fake_llm.prompts[-2]  # the Supervisor saw the feedback
    assert storage.list_trips() == []  # nothing saved until approved


def test_missing_details_are_asked_for(fake_llm):
    fake_llm.brief.update(budget=None, origin=None)
    graph = build_graph(InMemorySaver())
    nodes, snap = run(graph, {"messages": [HumanMessage("Plan a trip to Goa")]})
    assert nodes == ["supervisor"]
    assert snap.values["status"] == "needs_info" and not snap.next
    reply = snap.values["messages"][-1].content
    assert "departure city" in reply and "budget" in reply


def test_budget_stops_after_three_rounds_when_nothing_fits(fake_llm):
    fake_llm.brief.update(budget=10000)  # impossible: flights alone cost 19,000
    graph = build_graph(InMemorySaver())
    nodes, snap = run(graph, {"messages": [HumanMessage("Goa, 5 days, 2 people, Rs 10,000")]})
    report = snap.values["budget_report"]
    assert nodes.count("budget") <= 4  # first check + at most 3 retries
    assert report["within_budget"] is False and "Still over budget" in report["action"]
    assert snap.values["hotels"]["selected"]["price_per_night"] == 2000  # cheapest option left
    assert snap.interrupts


def test_brief_accepts_interests_as_text():
    # Real models (e.g. gpt-oss on Groq) sometimes send interests as one string.
    from app.state import TripBrief

    assert TripBrief(interests="forts, street food and shopping").interests == [
        "forts",
        "street food",
        "shopping",
    ]
    assert TripBrief(interests=["beaches"]).interests == ["beaches"]


def test_day_trip_skips_hotel_search_and_retry(fake_llm, monkeypatch):
    from app import tools

    fake_llm.brief.update(days=1, budget=1000)
    monkeypatch.setattr(tools, "search_hotels", lambda *args: pytest.fail("Unexpected hotel lookup"))
    nodes, snap = run(build_graph(InMemorySaver()), {"messages": [HumanMessage("One day in Goa")]})
    assert nodes.count("stay") == 1
    assert snap.values["hotels"]["day_trip"]
    assert snap.values["budget_report"]["total_inr"] == 23400
    assert snap.interrupts


def test_invalid_calendar_date_stops_before_research(fake_llm):
    fake_llm.brief.update(start_date="2027-02-30")
    nodes, snap = run(build_graph(InMemorySaver()), {"messages": [HumanMessage("Goa in February")]})
    assert nodes == ["supervisor"]
    assert snap.values["status"] == "needs_info"


def test_duplicate_days_are_repaired_once(monkeypatch):
    from app import agents, llm

    def day(number):
        return dict(day=number, title="Goa", morning="Beach", afternoon="Fort", evening="Dinner")

    replies = iter([{"days": [day(1), day(1)]}, {"days": [day(1), day(2)]}])
    monkeypatch.setattr(llm, "ask_json", lambda *args: next(replies))
    plan, calls = agents.validated_itinerary("Two days", 2)
    assert [item.day for item in plan.days] == [1, 2] and calls == 2  # one repair = two model calls


def test_incomplete_schedule_cannot_be_approved(monkeypatch):
    from app import agents, llm

    replies = iter([{"days": []}, {"days": []}])
    monkeypatch.setattr(llm, "ask_json", lambda *args: next(replies))
    with pytest.raises(ValueError, match="Incomplete itinerary"):
        agents.validated_itinerary("Two days", 2)
