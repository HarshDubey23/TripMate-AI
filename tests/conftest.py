"""Test setup: a scripted fake language model and no network, so tests are fast, free and repeatable."""

import json
import sys
from pathlib import Path

import httpx
import pytest
from langchain_core.messages import AIMessage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GOA_BRIEF = {
    "origin": "Delhi",
    "origin_iata": "DEL",
    "destination": "Goa",
    "destination_country": "IN",
    "destination_iata": "GOI",
    "start_date": "2027-01-15",
    "days": 5,
    "travellers": 2,
    "budget": 50000,
    "currency": "INR",
    "interests": ["beaches", "local food"],
    "hotel_max_per_night": None,
    "notes": "",
}


class FakeLLM:
    """Returns the brief for Supervisor prompts and a day plan for Itinerary prompts."""

    def __init__(self, brief):
        self.brief = brief
        self.prompts = []

    def invoke(self, messages):
        prompt = messages[-1].content
        self.prompts.append(prompt)
        if "UPDATED trip brief" in prompt:
            return AIMessage(content="```json\n" + json.dumps(self.brief) + "\n```")
        days = [
            {
                "day": i,
                "title": f"Day {i} in Goa",
                "morning": "Beach walk",
                "afternoon": "Fort Aguada",
                "evening": "Goan fish curry dinner",
            }
            for i in range(1, self.brief["days"] + 1)
        ]
        return AIMessage(content=json.dumps({"days": days, "tips": ["Rent a scooter"]}))


@pytest.fixture
def fake_llm(monkeypatch):
    from app import llm

    fake = FakeLLM(dict(GOA_BRIEF))
    monkeypatch.setattr(llm, "get_llm", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Every external API call fails, which also tests the fallback paths."""
    from app import storage, tools

    def no_network(url, params):
        raise httpx.ConnectError("offline in tests")

    monkeypatch.setattr(tools, "_get", no_network)
    for key in ("SERPAPI_API_KEY", "GEOAPIFY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "trips.db")
