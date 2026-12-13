"""Real-world data tools shared by the LangGraph agents and the MCP server.

Every function returns a dict and never raises: a failed API comes back as
{"available": False, "error": ...} so one broken service does not stop the plan.
Prices come only from these tools, never from the language model.
"""

import json
import logging
import math
import os
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

import httpx

DATA = Path(__file__).resolve().parent.parent / "data"
logging.getLogger("httpx").setLevel(
    logging.WARNING
)  # httpx logs full URLs, and SerpApi URLs contain the API key
_http = httpx.Client(
    headers={"User-Agent": "TripMate-AI/1.0 (student project)"},
    timeout=20,
    transport=httpx.HTTPTransport(retries=2),  # retry failed connections
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


@lru_cache(maxsize=256)  # cache identical searches: free API quotas are small
def _get(url: str, params: tuple) -> dict | list:
    response = _http.get(url, params=dict(params))
    response.raise_for_status()
    return response.json()


def get_json(url: str, **params):
    return _get(url, tuple(sorted(params.items())))


def _fail(source: str, error: Exception) -> dict:
    # Status code or error type only: a full httpx message contains the URL, which can contain an API key.
    reason = (
        f"HTTP {error.response.status_code}"
        if isinstance(error, httpx.HTTPStatusError)
        else type(error).__name__
    )
    return {
        "available": False,
        "source": source,
        "error": f"{source} unavailable ({reason})",
        "fetched_at": _now(),
    }


@lru_cache(maxsize=1)
def _cost_table() -> dict:
    return json.loads((DATA / "guides" / "costs.json").read_text(encoding="utf-8"))


def costs_for(destination: str | None) -> dict:
    table = _cost_table()
    name = (destination or "").lower()
    return next(
        (v for k, v in table.items() if not k.startswith("_") and k != "default" and k in name),
        table["default"],
    )


def geocode(place: str) -> dict:
    try:
        results = get_json("https://nominatim.openstreetmap.org/search", q=place, format="json", limit=1)
        if not results:
            return {"available": False, "source": "OpenStreetMap", "error": f"Place not found: {place}"}
        r = results[0]
        return {
            "available": True,
            "name": r["display_name"],
            "lat": float(r["lat"]),
            "lon": float(r["lon"]),
            "source": "OpenStreetMap Nominatim",
            "fetched_at": _now(),
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        return _fail("OpenStreetMap Nominatim", e)


def get_weather(lat: float, lon: float, start_date: str, days: int) -> dict:
    """Live forecast when the whole trip is within 16 days, otherwise the same dates one year earlier."""
    start = date.fromisoformat(start_date)
    end = start + timedelta(days=days - 1)
    daily = "temperature_2m_max,temperature_2m_min,precipitation_sum"
    try:
        if date.today() <= start and (end - date.today()).days <= 15:
            basis = "Live forecast"
            d = get_json(
                "https://api.open-meteo.com/v1/forecast",
                latitude=lat,
                longitude=lon,
                daily=daily,
                timezone="auto",
                start_date=start.isoformat(),
                end_date=end.isoformat(),
            )
        else:
            basis = "Same dates last year (forecasts reach only 16 days ahead)"
            year = timedelta(days=365)
            d = get_json(
                "https://archive-api.open-meteo.com/v1/archive",
                latitude=lat,
                longitude=lon,
                daily=daily,
                timezone="auto",
                start_date=(start - year).isoformat(),
                end_date=(end - year).isoformat(),
            )
        dd = d["daily"]
        rows = [
            {"date": (start + timedelta(days=i)).isoformat(), "max_c": mx, "min_c": mn, "rain_mm": rain}
            for i, (mx, mn, rain) in enumerate(
                zip(dd["temperature_2m_max"], dd["temperature_2m_min"], dd["precipitation_sum"])
            )
        ]
        return {"available": True, "basis": basis, "days": rows, "source": "Open-Meteo", "fetched_at": _now()}
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        return _fail("Open-Meteo", e)


def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    f, t = from_currency.upper(), to_currency.upper()
    if f == t:
        return {"available": True, "amount": amount, "rate": 1.0, "source": "same currency"}
    try:
        rate = get_json("https://api.frankfurter.dev/v1/latest", base=f, symbols=t)["rates"][t]
        return {
            "available": True,
            "amount": round(amount * rate, 2),
            "rate": rate,
            "source": "Frankfurter (European Central Bank rates)",
            "fetched_at": _now(),
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        return _fail("Frankfurter", e)


def search_places(lat: float, lon: float) -> dict:
    key = os.getenv("GEOAPIFY_API_KEY")
    if not key:
        return {
            "available": False,
            "source": "Geoapify",
            "error": "GEOAPIFY_API_KEY not set: places come from the travel guide",
        }
    try:
        d = get_json(
            "https://api.geoapify.com/v2/places",
            categories="tourism.sights,tourism.attraction,beach,entertainment.museum",
            filter=f"circle:{lon},{lat},25000",
            bias=f"proximity:{lon},{lat}",
            limit=15,
            apiKey=key,
        )
        places = [
            {"name": p["name"], "category": p["categories"][0], "address": p.get("formatted", "")}
            for p in (f["properties"] for f in d["features"])
            if p.get("name")
        ]
        return {"available": True, "places": places, "source": "Geoapify Places", "fetched_at": _now()}
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        return _fail("Geoapify", e)


def search_flights(
    origin_iata: str | None,
    destination_iata: str | None,
    outbound_date: str,
    return_date: str,
    destination: str = "",
) -> dict:
    """Round-trip economy fares per person. Falls back to a labelled estimate without a SerpApi key."""
    route = f"{origin_iata or ''} to {destination_iata or destination}"
    link = "https://www.google.com/travel/flights?q=" + quote_plus(
        f"Flights from {route} on {outbound_date} through {return_date}"
    )
    key = os.getenv("SERPAPI_API_KEY")
    error = None
    if key and origin_iata and destination_iata:
        try:
            d = get_json(
                "https://serpapi.com/search.json",
                engine="google_flights",
                departure_id=origin_iata,
                arrival_id=destination_iata,
                outbound_date=outbound_date,
                return_date=return_date,
                currency="INR",
                hl="en",
                gl="in",
                adults=1,
                type=1,
                api_key=key,
            )
            options = []
            for f in d.get("best_flights", []) + d.get("other_flights", []):
                legs = f.get("flights") or []
                if "price" in f and legs:
                    options.append(
                        {
                            "airline": ", ".join(sorted({leg["airline"] for leg in legs})),
                            "price_per_person": f["price"],
                            "duration_min": f.get("total_duration"),
                            "stops": len(legs) - 1,
                            "depart": legs[0]["departure_airport"]["time"],
                            "arrive": legs[-1]["arrival_airport"]["time"],
                        }
                    )
            if options:
                options.sort(key=lambda o: o["price_per_person"])
                return {
                    "available": True,
                    "estimate": False,
                    "options": options[:5],
                    "link": link,
                    "source": "Google Flights via SerpApi",
                    "fetched_at": _now(),
                }
            error = "No flights found for this route and date"
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
            error = _fail("SerpApi", e)["error"]
    fare = costs_for(destination)["flight_per_person"]
    return {
        "available": True,
        "estimate": True,
        "error": error,
        "link": link,
        "options": [
            {
                "airline": "Typical economy round trip (estimate)",
                "price_per_person": fare,
                "duration_min": None,
                "stops": None,
                "depart": outbound_date,
                "arrive": return_date,
            }
        ],
        "source": "TripMate cost table - estimate, not a live price",
        "fetched_at": _now(),
    }


def search_hotels(destination: str, check_in: str, check_out: str) -> dict:
    """Hotel options with a nightly price for one room of two adults."""
    link = "https://www.google.com/travel/search?q=" + quote_plus(f"hotels in {destination}")
    key = os.getenv("SERPAPI_API_KEY")
    error = None
    if key:
        try:
            d = get_json(
                "https://serpapi.com/search.json",
                engine="google_hotels",
                q=f"{destination} hotels",
                check_in_date=check_in,
                check_out_date=check_out,
                adults=2,
                currency="INR",
                hl="en",
                gl="in",
                api_key=key,
            )
            options = [
                {
                    "name": p["name"],
                    "price_per_night": p["rate_per_night"]["extracted_lowest"],
                    "rating": p.get("overall_rating"),
                    "link": p.get("link") or link,
                }
                for p in d.get("properties", [])
                if (p.get("rate_per_night") or {}).get("extracted_lowest")
            ]
            if options:
                return {
                    "available": True,
                    "estimate": False,
                    "options": options[:10],
                    "link": link,
                    "source": "Google Hotels via SerpApi",
                    "fetched_at": _now(),
                }
            error = "No hotels with prices found"
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
            error = _fail("SerpApi", e)["error"]
    tiers = costs_for(destination)["hotels"]
    return {
        "available": True,
        "estimate": True,
        "error": error,
        "link": link,
        "options": [
            {"name": f"{name} (estimate)", "price_per_night": price, "rating": None, "link": link}
            for name, price in tiers.items()
        ],
        "source": "TripMate cost table - estimate, not a live price",
        "fetched_at": _now(),
    }


def trip_cost(
    destination: str, days: int, travellers: int, flight_per_person: float, hotel_per_night: float
) -> dict:
    """Total trip cost in INR. Two travellers share a room; a trip of N days has N-1 nights."""
    nights = max(days - 1, 0)
    rooms = math.ceil(travellers / 2)
    daily = costs_for(destination)["daily_spend_per_person"]
    lines = {
        "Flights (round trip)": round(flight_per_person * travellers),
        f"Hotel ({nights} night{'s' if nights != 1 else ''} x {rooms} room{'s' if rooms > 1 else ''})": round(
            hotel_per_night * nights * rooms
        ),
        "Food, local travel and entry fees (estimate)": round(daily * days * travellers),
    }
    return {"lines": lines, "total": sum(lines.values()), "nights": nights, "rooms": rooms}
