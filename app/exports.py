"""Exports for an approved plan: a PDF summary and an .ics calendar file (one all-day event per day)."""

from datetime import date, datetime, timedelta, timezone

from fpdf import FPDF


def _latin(text) -> str:
    # The built-in PDF fonts cover Latin-1 only, so the rupee sign and emoji are replaced.
    text = str(text).replace("₹", "Rs ")
    for bad, good in {
        "–": "-",
        "—": "-",
        "‑": "-",
        "\u202f": " ",
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "…": "...",
    }.items():
        text = text.replace(bad, good)
    return text.encode("latin-1", "replace").decode("latin-1")


def plan_pdf(plan: dict) -> bytes:
    b, report = plan["brief"], plan["budget_report"]
    pdf = FPDF()
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()

    def heading(text, size=13):
        pdf.set_font("Helvetica", "B", size)
        pdf.multi_cell(0, 8, _latin(text), new_x="LMARGIN", new_y="NEXT")

    def line(text, style=""):
        pdf.set_font("Helvetica", style, 10)
        pdf.multi_cell(0, 5.5, _latin(text), new_x="LMARGIN", new_y="NEXT")

    heading(f"TripMate AI - {b['days']} days in {b['destination']}", 16)
    line(
        f"From {b['origin']} | starts {b['start_date']} | {b['travellers']} traveller(s) | budget {b['budget']:,.0f} {b['currency']}"
    )
    pdf.ln(3)

    heading("Cost summary")
    for name, amount in report["lines"].items():
        line(f"{name}: Rs {amount:,.0f}")
    status = {True: "within budget", False: "over budget", None: "not checked"}[report["within_budget"]]
    line(f"Total: Rs {report['total_inr']:,.0f} ({status})", "B")
    for note in report["notes"]:
        line(f"Note: {note}", "I")
    pdf.ln(3)

    heading("Travel and stay")
    flight, hotel = plan["flights"]["selected"], plan["hotels"]["selected"]
    if flight:
        line(
            f"Flight: {flight['airline']} - Rs {flight['price_per_person']:,.0f} per person (source: {plan['flights']['source']})"
        )
    if hotel:
        line(
            f"Hotel: {hotel['name']} - Rs {hotel['price_per_night']:,.0f} per night (source: {plan['hotels']['source']})"
        )
    pdf.ln(3)

    heading("Day-by-day itinerary")
    for d in plan["itinerary"]["days"]:
        line(f"Day {d['day']} ({d['date']}): {d['title']}", "B")
        line(f"Morning: {d['morning']}")
        line(f"Afternoon: {d['afternoon']}")
        line(f"Evening: {d['evening']}")
        pdf.ln(1.5)
    if plan["itinerary"].get("tips"):
        heading("Tips")
        for tip in plan["itinerary"]["tips"]:
            line(f"- {tip}")
    pdf.ln(2)
    line(
        "Prices change quickly: re-check them before booking. TripMate plans trips but does not book them.",
        "I",
    )
    return bytes(pdf.output())


def _ics_escape(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def plan_ics(plan: dict, trip_id: int) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TripMate AI//EN", "CALSCALE:GREGORIAN"]
    for d in plan["itinerary"]["days"]:
        day = date.fromisoformat(d["date"])
        summary = f"Day {d['day']}: {d['title']}"
        description = f"Morning: {d['morning']}\nAfternoon: {d['afternoon']}\nEvening: {d['evening']}"
        lines += [
            "BEGIN:VEVENT",
            f"UID:tripmate-{trip_id}-day{d['day']}@tripmate.local",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(description)}",
            f"LOCATION:{_ics_escape(plan['brief']['destination'])}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
