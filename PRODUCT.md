# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Anyone planning a trip with a fixed budget, solo or in a group:
- Indian leisure travellers (couples, families, friends) planning a domestic trip.
- Students and college groups: tight budgets, often on a phone.
- Travel agents and company travel teams planning trips for others, who need the numbers and sources at a glance.
The same person may come back to compare, revise and approve a plan before booking it themselves.

## Product Purpose
TripMate AI turns one natural-language trip request into a checked plan: flight and hotel options, a day-by-day itinerary, weather, and a cost table compared with the budget. Success is a plan the user trusts enough to approve and book from, without opening six tabs.

## Positioning
Six specialist agents research in parallel and check each other: the Budget Agent sends the Stay Agent back for a cheaper hotel (up to 3 rounds) before the user ever sees an over-budget plan. Prices and weather come only from tools, never from the model. Nothing is final until the user approves.

## Operating Context
Group ESE project (Kartikey Kumar, Disha, Harsh Dubey, Naitik Kukreja), demonstrated live to examiners and extended live on exam day. Users chat, watch the agents work in real time, review the plan, request changes in plain language, approve, then download a PDF and a calendar file. Approved trips are kept in a history list.

## Capabilities and Constraints
- FastAPI backend streams agent progress as server-sent events; the frontend is plain HTML, CSS and JavaScript (no build step), so it can be edited quickly on exam day.
- Live prices need a SerpApi key; without it prices are labelled estimates. Weather, maps and currency need no key.
- Weather forecast reaches 16 days; later trips show the same dates last year.
- Travel guides (RAG) cover 8 Indian destinations.
- Plans but does not book; links out to Google Flights and hotel pages.

## Brand Commitments
Name "TripMate AI". Line from the CA-2 deck: "One request, six agents, one checked plan."

## Evidence on Hand
No real user testimonials, usage numbers or press. Do not invent any. Market figures in the CA-2 deck are sourced there (WTTC, Longwoods, Agoda) and belong to the deck, not the app.

## Product Principles
- Show where every number comes from, and when it is an estimate.
- Make the agents' work visible: the plan is earned, not conjured.
- The user decides: review, change, approve.
- Work for one person on a phone and for a group comparing on a laptop.

## Accessibility & Inclusion
WCAG 2.2 AA. Indian number formatting (₹, lakh grouping). Plain language.
