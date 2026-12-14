"""Research subgraph: the Destination, Transport and Stay agents run in parallel inside their own LangGraph.

    research (subgraph)
      START -> destination --+
      START -> transport   --+--> END
      START -> stay        --+

It reads only `brief` and `hotel_cap` from TripState and hands back only `destination_info`, `flights`,
`hotels` and `research_errors`. A failed or malformed agent never stops the other two: its section becomes
an empty placeholder marked `available: False`, and the reason goes into `research_errors`, so the
itinerary is still written from what did arrive and the budget notes say what is missing.
"""

import logging
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app import agents
from app.state import DestinationInfo, FlightResults, HotelResults, ResearchError

log = logging.getLogger("tripmate")


class ResearchInput(TypedDict):
    brief: dict
    hotel_cap: float | None


class ResearchOutput(TypedDict):
    destination_info: dict
    flights: dict
    hotels: dict
    research_errors: list[ResearchError]


class ResearchState(TypedDict, total=False):
    brief: dict
    hotel_cap: float | None
    destination_info: dict
    flights: dict
    hotels: dict
    research_errors: Annotated[list[ResearchError], operator.add]  # the three agents may report at once


# agent -> (state key it fills, schema its output must match, message shown if it fails)
SECTIONS: dict[str, tuple[str, type[BaseModel], str]] = {
    "destination": (
        "destination_info",
        DestinationInfo,
        "Destination research failed: weather, places and guide notes are unavailable.",
    ),
    "transport": ("flights", FlightResults, "Flight search failed."),
    "stay": ("hotels", HotelResults, "Hotel search failed: the total excludes the hotel."),
}


def placeholder(key: str, message: str) -> dict:
    """An empty section in the same shape the later agents and the page already read."""
    gone = {"available": False, "error": message}
    if key == "destination_info":
        return {"location": gone, "weather": gone, "places": {**gone, "places": []}, "guide": []}
    return {**gone, "estimate": False, "options": [], "selected": None}


def guarded(name: str):
    key, schema, message = SECTIONS[name]
    work = getattr(agents, name)

    def node(state: ResearchState) -> dict:
        try:
            if any(not state.get("brief", {}).get(field) for field in agents.REQUIRED):
                raise ValueError("incomplete brief")  # never research a trip nobody described
            section = work(state)[key]
            schema.model_validate(section)
            return {key: section}
        except Exception as exc:  # one broken agent must not sink the whole plan
            log.warning("%s agent failed (%s)", name, type(exc).__name__)
            error: ResearchError = {"agent": name, "message": message}
            return {key: placeholder(key, message), "research_errors": [error]}

    node.__name__ = name
    return node


def build_research_graph():
    graph = StateGraph(ResearchState, input_schema=ResearchInput, output_schema=ResearchOutput)
    for name in SECTIONS:
        graph.add_node(name, guarded(name))
        graph.add_edge(START, name)
        graph.add_edge(name, END)
    return graph.compile()
