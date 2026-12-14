"""Shared data shapes: the trip brief the Supervisor builds and the TripState every agent reads and writes."""

import operator
from datetime import date
from typing import Annotated, Literal, TypedDict

from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, field_validator


class TripBrief(BaseModel):
    origin: str | None = None
    origin_iata: str | None = None
    destination: str | None = None
    destination_country: str | None = None
    destination_iata: str | None = None
    start_date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    days: int | None = Field(None, ge=1, le=30)
    travellers: int = Field(1, ge=1, le=20)
    budget: float | None = Field(None, gt=0)
    currency: str = "INR"
    interests: list[str] = []
    hotel_max_per_night: float | None = Field(None, gt=0)
    hotel_style: Literal["budget", "mid", "luxury"] | None = None
    travel_mode: Literal["flight", "train", "bus"] | None = None  # None = fly if possible
    notes: str = ""

    @field_validator("start_date")
    @classmethod
    def calendar_date(cls, value):
        if value:
            date.fromisoformat(value)  # Reject impossible dates before starting research.
        return value

    @field_validator("interests", mode="before")
    @classmethod
    def _split_interests(cls, v):
        # Some models send "forts, street food" instead of a list.
        if isinstance(v, str):
            return [x.strip() for x in v.replace(" and ", ",").split(",") if x.strip()]
        return v

    @field_validator("hotel_style", mode="before")
    @classmethod
    def _known_style(cls, v):
        # An unexpected word from the model should not block the whole brief.
        v = str(v).strip().lower() if v else None
        return v if v in ("budget", "mid", "luxury") else None

    @field_validator("travel_mode", mode="before")
    @classmethod
    def _known_mode(cls, v):
        # The model may answer "by train", "Rail" or "volvo bus"; anything else means no preference.
        words = str(v or "").lower()
        for mode, hints in (("train", ("train", "rail")), ("bus", ("bus", "volvo")), ("flight", ("fl", "plane", "air"))):
            if any(h in words for h in hints):
                return mode
        return None


# ---- What each research agent must hand back. Extra keys are kept; only what later agents read is checked.


class Section(BaseModel):
    available: bool


class DestinationInfo(BaseModel):
    location: dict
    weather: Section
    places: Section
    guide: list[dict]


class FlightOption(BaseModel):
    price_per_person: float = Field(ge=0)


class FlightResults(BaseModel):
    options: list[FlightOption]
    selected: FlightOption | None = None


class HotelOption(BaseModel):
    name: str
    price_per_night: float = Field(ge=0)


class HotelResults(BaseModel):
    options: list[HotelOption]
    selected: HotelOption | None = None


class ResearchError(TypedDict):
    agent: Literal["destination", "transport", "stay"]
    message: str  # safe to show the user; exception details stay in the server log


class TripState(TypedDict, total=False):
    messages: Annotated[list, add_messages]  # the whole conversation, kept by the checkpointer
    brief: dict
    status: str  # needs_info | planning | awaiting_approval | approved | revising
    destination_info: dict
    flights: dict
    hotels: dict
    itinerary: dict
    budget_report: dict
    budget_round: int  # how many times the Budget Agent sent the Stay Agent back (max 3)
    hotel_cap: float | None  # nightly hotel limit set by the user or the Budget Agent
    trip_id: int | None
    research_errors: list[ResearchError]  # research agents that failed in the latest plan (empty = all fine)
    llm_calls: Annotated[int, operator.add]  # language model calls made in this conversation
