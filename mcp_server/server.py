"""TripMate MCP server: exposes the same travel tools the agents use to any MCP client
(Claude Desktop, Cursor, VS Code, MCP Inspector) through the Model Context Protocol.

It offers all three MCP primitives:
  tools     - actions a model can call (weather, currency, flights, hotels, guide search, cost)
  resources - read-only data a client can load (the travel guides)
  prompts   - a reusable trip-planning prompt

Run:  python -m mcp_server.server          (stdio, for desktop clients)
      python -m mcp_server.server --http   (streamable HTTP on http://127.0.0.1:8001/mcp)
"""

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)  # lets "python mcp_server/server.py" import app

from dotenv import load_dotenv  # noqa: E402
from mcp.server.fastmcp import FastMCP  # noqa: E402

from app import rag, tools  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

mcp = FastMCP("TripMate Travel Tools", host="127.0.0.1", port=8001)


@mcp.tool()
def get_weather(destination: str, start_date: str, days: int) -> dict:
    """Daily max/min temperature (°C) and rain (mm) for a trip. Uses the live forecast when the trip
    is within 16 days, otherwise the same dates last year. start_date is YYYY-MM-DD."""
    if not 1 <= days <= 30:
        return {"available": False, "error": "days must be between 1 and 30"}
    location = tools.geocode(destination)
    if not location["available"]:
        return location
    return {
        "location": location["name"],
        **tools.get_weather(location["lat"], location["lon"], start_date, days),
    }


@mcp.tool()
def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    """Convert money with European Central Bank rates, e.g. 500 USD to INR."""
    return tools.convert_currency(amount, from_currency, to_currency)


@mcp.tool()
def search_flights(origin_iata: str, destination_iata: str, outbound_date: str, return_date: str) -> dict:
    """Round-trip economy fares per person in INR between two airports (IATA codes such as DEL, GOI).
    Live prices need SERPAPI_API_KEY; otherwise a clearly labelled estimate is returned."""
    return tools.search_flights(origin_iata.upper(), destination_iata.upper(), outbound_date, return_date)


@mcp.tool()
def search_hotels(destination: str, check_in: str, check_out: str) -> dict:
    """Hotels with a nightly price in INR for one room of two adults. Dates are YYYY-MM-DD."""
    return tools.search_hotels(destination, check_in, check_out)


@mcp.tool()
def search_travel_guide(query: str, destination: str | None = None, k: int = 4) -> list[dict]:
    """Search TripMate's travel guides (FAISS vector search) for seasons, places, food and tips."""
    return rag.search(query, k=max(1, min(k, 10)), destination=destination)


@mcp.tool()
def estimate_trip_cost(
    destination: str, days: int, travellers: int, flight_per_person: float, hotel_per_night: float
) -> dict:
    """Total trip cost in INR: flights + hotel (two people share a room) + daily spend estimate."""
    return tools.trip_cost(destination, days, travellers, flight_per_person, hotel_per_night)


@mcp.resource("guide://destinations")
def list_guides() -> str:
    """Destinations that have a travel guide."""
    return "\n".join(rag.destinations())


@mcp.resource("guide://{destination}")
def read_guide(destination: str) -> str:
    """The full travel guide for one destination, e.g. guide://goa."""
    return (
        rag.guide_text(destination)
        or f"No guide for {destination}. Available: {', '.join(rag.destinations())}"
    )


@mcp.prompt()
def plan_trip(origin: str, destination: str, days: int, travellers: int, budget_inr: int) -> str:
    """A step-by-step trip-planning prompt that uses the tools above."""
    start = (date.today() + timedelta(days=30)).isoformat()
    return (
        f"Plan a {days}-day trip from {origin} to {destination} for {travellers} people with a total budget of "
        f"Rs {budget_inr}, starting {start} unless I say otherwise.\n"
        "1. Read the travel guide (search_travel_guide) and the weather (get_weather).\n"
        "2. Find flights (search_flights) and hotels (search_hotels).\n"
        "3. Check the total with estimate_trip_cost; if it is over budget, pick a cheaper hotel and check again.\n"
        "4. Give a day-by-day itinerary and a cost table. Use only prices returned by the tools."
    )


if __name__ == "__main__":
    mcp.run(transport="streamable-http" if "--http" in sys.argv else "stdio")
