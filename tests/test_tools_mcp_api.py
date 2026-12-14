"""Tools, RAG, MCP server, exports and the HTTP API."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import exports, rag, tools
from app.agents import pick_hotel
from app.llm import extract_json


def test_extract_json_handles_fenced_and_wrapped_replies():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('Sure!\n```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json('Here it is: {"a": {"b": 3}} done') == {"a": {"b": 3}}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_rag_returns_only_the_requested_destination_ranked_by_score():
    hits = rag.search("beaches seafood", k=3, destination="North Goa")
    assert hits and all(h["destination"] == "Goa" for h in hits)
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
    assert rag.search("houseboat backwaters", k=1)[0]["destination"] == "Kerala"
    assert rag.search("unknown place", destination="Atlantis") == []


def test_guide_resource_blocks_path_traversal():
    assert rag.guide_text("goa").startswith("# Goa")
    assert rag.guide_text("../.env") is None


def test_trip_cost_rooms_nights_and_total():
    cost = tools.trip_cost("Goa", days=5, travellers=3, flight_per_person=10000, hotel_per_night=3000)
    assert cost["nights"] == 4 and cost["rooms"] == 2  # three people need two rooms
    assert cost["total"] == 30000 + 3000 * 4 * 2 + 2200 * 5 * 3
    one_day = tools.trip_cost("Goa", days=1, travellers=1, flight_per_person=0, hotel_per_night=1000)
    assert one_day["nights"] == 0 and one_day["total"] == 2200


def test_pick_hotel_prefers_rating_within_cap():
    options = [
        {"name": "A", "price_per_night": 5000, "rating": 4.6},
        {"name": "B", "price_per_night": 2500, "rating": 4.2},
        {"name": "C", "price_per_night": 1800, "rating": 3.9},
    ]
    assert pick_hotel(options, None)["name"] == "A"
    assert pick_hotel(options, 3000)["name"] == "B"
    assert pick_hotel(options, 1000)["name"] == "C"  # nothing fits: cheapest
    assert pick_hotel([], None) is None
    assert pick_hotel(options, None, "budget")["name"] == "C"  # "sasta hotel" means the cheapest
    assert pick_hotel(options, 3000, "luxury")["name"] == "B"  # the dearest that still fits the cap


def test_failed_api_hides_the_key(monkeypatch):
    def server_error(url, params):
        request = httpx.Request("GET", "https://serpapi.com/search.json?api_key=SECRET123")
        raise httpx.HTTPStatusError(
            "boom https://serpapi.com/search.json?api_key=SECRET123",
            request=request,
            response=httpx.Response(401, request=request),
        )

    monkeypatch.setattr(tools, "_get", server_error)
    monkeypatch.setenv("SERPAPI_API_KEY", "SECRET123")
    result = tools.search_flights("DEL", "GOI", "2027-01-15", "2027-01-19", "Goa")
    assert result["estimate"] is True and result["error"] == "SerpApi unavailable (HTTP 401)"
    assert "SECRET123" not in json.dumps(result)


def test_live_flight_parsing_sorts_by_price(monkeypatch):
    def leg(airline):
        return {
            "airline": airline,
            "departure_airport": {"time": "2027-01-15 06:00"},
            "arrival_airport": {"time": "2027-01-15 08:30"},
        }

    fake = {
        "best_flights": [{"price": 12000, "total_duration": 150, "flights": [leg("IndiGo")]}],
        "other_flights": [
            {"price": 9800, "total_duration": 300, "flights": [leg("Air India"), leg("Air India")]},
            {"total_duration": 100, "flights": [leg("No price")]},
        ],
    }
    monkeypatch.setattr(tools, "_get", lambda url, params: fake)
    monkeypatch.setenv("SERPAPI_API_KEY", "k")
    result = tools.search_flights("DEL", "GOI", "2027-01-15", "2027-01-19", "Goa")
    assert result["estimate"] is False
    assert [o["price_per_person"] for o in result["options"]] == [9800, 12000]
    assert result["options"][0]["stops"] == 1


def test_mcp_server_lists_and_calls_tools():
    from mcp_server.server import mcp

    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {
        "get_weather",
        "convert_currency",
        "search_flights",
        "search_hotels",
        "search_travel_guide",
        "estimate_trip_cost",
    }
    content = asyncio.run(
        mcp.call_tool(
            "estimate_trip_cost",
            {
                "destination": "Goa",
                "days": 5,
                "travellers": 2,
                "flight_per_person": 9500,
                "hotel_per_night": 2000,
            },
        )
    )
    assert json.loads(content[0].text)["total"] == 49000
    content = asyncio.run(
        mcp.call_tool("get_weather", {"destination": "Goa", "start_date": "2027-01-15", "days": 99})
    )
    assert json.loads(content[0].text)["available"] is False
    guide = asyncio.run(mcp.read_resource("guide://kerala"))
    assert list(guide)[0].content.startswith("# Kerala")


def _events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_api_full_flow_with_exports(fake_llm, tmp_path, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    from app import main
    from app.graph import build_graph

    monkeypatch.setattr(main, "graph", build_graph(InMemorySaver()))
    client = TestClient(main.app)

    assert client.post("/api/chat", json={"message": ""}).status_code == 422  # validation
    assert client.get("/api/health").json()["status"] == "ok"
    assert "TripMate" in client.get("/").text

    events = _events(
        client.post("/api/chat", json={"message": "Goa 5 days for 2 from Delhi, Rs 50k", "thread_id": "x"})
    )
    steps = [e["node"] for e in events if e["type"] == "step"]
    result = events[-1]
    assert steps[0] == "supervisor" and steps[-1] == "budget"
    by_node = {e["node"]: e["data"] for e in events if e["type"] == "step"}
    assert by_node["transport"]["flights"]["selected"]["price_per_person"] == 9500  # sections stream live
    assert "messages" not in by_node["supervisor"]  # only plain plan data is sent
    assert result["type"] == "result" and result["status"] == "awaiting_approval"
    assert result["budget_report"]["total_inr"] == 49000

    assert client.post("/api/approve", json={"thread_id": "nothing-pending"}).status_code == 409
    final = _events(client.post("/api/approve", json={"thread_id": "x"}))[-1]
    assert final["status"] == "approved" and final["trip_id"]

    trip_id = final["trip_id"]
    assert client.get("/api/trips").json()[0]["id"] == trip_id
    pdf = client.get(f"/api/trips/{trip_id}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    ics = client.get(f"/api/trips/{trip_id}/ics").text
    assert ics.count("BEGIN:VEVENT") == 5 and "DTSTART;VALUE=DATE:20270115" in ics
    assert client.get("/api/trips/999/pdf").status_code == 404


def test_ics_escapes_special_characters():
    plan = {
        "brief": {"destination": "Goa, India"},
        "itinerary": {
            "days": [
                {
                    "day": 1,
                    "date": "2027-01-15",
                    "title": "Forts; beaches",
                    "morning": "a",
                    "afternoon": "b",
                    "evening": "c",
                }
            ]
        },
    }
    ics = exports.plan_ics(plan, 1)
    assert "SUMMARY:Day 1: Forts\\; beaches" in ics and "LOCATION:Goa\\, India" in ics
    assert "DTEND;VALUE=DATE:20270116" in ics


def test_browser_sessions_keep_drafts_history_and_exports_separate(fake_llm, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    from app import main
    from app.graph import build_graph

    monkeypatch.setattr(main, "graph", build_graph(InMemorySaver()))
    first, second = TestClient(main.app), TestClient(main.app)
    first.get("/")
    second.get("/")
    body = {"thread_id": "demo"}
    draft = _events(first.post("/api/chat", json={**body, "message": "Goa"}))[-1]
    assert draft["thread_id"] == "demo"
    assert second.get("/api/state/demo").json()["status"] is None
    assert second.post("/api/approve", json=body).status_code == 409
    trip_id = _events(first.post("/api/approve", json=body))[-1]["trip_id"]
    assert first.get("/api/trips").json()[0]["id"] == trip_id
    assert second.get("/api/trips").json() == []
    for suffix in ("", "/pdf", "/ics"):
        assert second.get(f"/api/trips/{trip_id}{suffix}").status_code == 404


def test_provider_details_are_not_streamed(monkeypatch):
    from app import llm, main

    def broken(*args):
        raise RuntimeError("private-provider-detail")

    monkeypatch.setattr(llm, "ask_json", broken)
    event = _events(TestClient(main.app).post("/api/chat", json={"message": "Goa"}))[-1]
    assert event["type"] == "error"
    assert "private-provider-detail" not in event["message"]


# ---------------------------------------------------------------- trains and buses

PLACES = {"Delhi": (28.61, 77.21), "Jaipur": (26.91, 75.79), "Goa": (15.49, 73.83)}


def _fake_geocode(place):
    lat, lon = PLACES[place.split(",")[0]]
    return {"available": True, "lat": lat, "lon": lon}


def test_ground_options_are_distance_estimates_without_a_key(monkeypatch):
    monkeypatch.setattr(tools, "geocode", _fake_geocode)
    r = tools.search_ground("Delhi", "Jaipur", "2027-01-15", "IN")
    km = tools._distance_km(_fake_geocode("Delhi"), _fake_geocode("Jaipur")) * 1.25
    train, bus = r["options"]
    assert (train["mode"], bus["mode"]) == ("train", "bus")
    # One way = base + km x rate, round trip = 2x (Delhi-Jaipur 3AC is about Rs 700 one way)
    assert train["price_per_person"] == round(2 * (250 + km * 1.5)) and bus["price_per_person"] == round(2 * (300 + km * 2.0))
    assert 600 < train["price_per_person"] / 2 < 900
    assert train["duration_min"] == round(km / 55 * 60) and train["timing"] == "estimate"
    assert all(o["estimate"] for o in r["options"]) and "not a quote" in r["source"]


def test_ground_takes_journey_times_from_google_transit(monkeypatch):
    monkeypatch.setattr(tools, "geocode", _fake_geocode)
    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")
    routes = {
        "directions": [
            {"duration": 16200, "trips": [{"travel_mode": "Walking"}, {"travel_mode": "Train", "title": "Ajmer Shatabdi"}]},
            {"duration": 99999, "trips": [{"travel_mode": "Train", "title": "Slower train"}]},  # first route wins
        ]
    }
    monkeypatch.setattr(tools, "_get", lambda url, params: routes)
    train, bus = tools.search_ground("Delhi", "Jaipur", "2027-01-15")["options"]
    assert (train["name"], train["duration_min"], train["timing"]) == ("Ajmer Shatabdi", 270, "Google Maps")
    assert train["estimate"] is True  # Google gives times, never fares
    assert bus["timing"] == "estimate"  # no bus route in the reply


def test_no_long_bus_and_no_ground_abroad(monkeypatch):
    monkeypatch.setattr(tools, "geocode", _fake_geocode)
    assert [o["mode"] for o in tools.search_ground("Delhi", "Goa", "2027-01-15")["options"]] == ["train"]
    abroad = tools.search_ground("Delhi", "Tokyo", "2027-01-15", "JP")
    assert abroad["available"] is False and abroad["options"] == []


def test_traveller_who_wants_the_train_gets_it_in_the_budget(fake_llm, monkeypatch):
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from app.graph import build_graph

    monkeypatch.setattr(tools, "geocode", _fake_geocode)
    fake_llm.brief.update(travel_mode="by train")  # the brief validator turns this into "train"
    graph = build_graph(InMemorySaver())
    cfg = {"configurable": {"thread_id": "rail"}}
    graph.invoke({"messages": [HumanMessage("Goa by train")]}, cfg)
    v = graph.get_state(cfg).values
    assert v["brief"]["travel_mode"] == "train"
    assert {o["mode"] for o in v["flights"]["options"]} == {"flight", "train"}
    assert v["flights"]["selected"]["mode"] == "train"
    lines = v["budget_report"]["lines"]
    assert "Train (round trip)" in lines and "Flights (round trip)" not in lines
    assert lines["Train (round trip)"] == v["flights"]["selected"]["price_per_person"] * 2  # 2 travellers
