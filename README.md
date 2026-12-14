# TripMate AI

TripMate AI builds a daily itinerary, checks the group budget and pauses for approval. Six LangGraph workers coordinate the plan. A seventh node handles the human decision.

[Open the planner](https://tripmate-ai-pszz.onrender.com) · [API playground](https://tripmate-ai-pszz.onrender.com/docs) · [Viva guide](docs/VIVA_GUIDE.md) · [UX audit](docs/FRONTEND_AUDIT.md)

![TripMate landscape](static/india.webp)

**Live demo:** https://tripmate-ai-pszz.onrender.com (free Render instance: the first visit after a quiet spell takes about a minute to wake up).

> "Plan 5 days in Goa for 2 from Delhi in January. Budget ₹50,000. We love beaches and local food."

TripMate turns that sentence into a plan with flight, train and bus options, hotel options, a day-by-day itinerary, weather, and a cost table checked against the budget. If the plan is over budget, the Budget Agent sends the Stay Agent back for a cheaper hotel (up to 3 rounds). Nothing is final until the user approves it; approved plans export to PDF and to a calendar file.

The same travel tools are also published as an **MCP server**, so Claude Desktop, Cursor, VS Code or MCP Inspector can use them directly.

Team: Kartikey Kumar, Disha, Harsh Dubey, Naitik Kukreja.

## Try one complete conversation

1. Use the form or chat. If asked for missing details, reply in the same conversation.
2. Check the sources. Historical weather and estimated prices have their own labels.
3. Select **Change** and ask for a shorter trip. Review the updated dates and budget.
4. Select **Approve & save**. Download the PDF or ICS file. Reopen the trip from **Saved trips** in the same browser.

### Reproduce a budget decision

The offline Goa fixture uses two people and five days. Flights cost ₹19,000 for the pair and daily expenses add ₹22,000. A ₹5,000 room for four nights brings the total to ₹61,000. The ₹50,000 limit leaves ₹9,000 for accommodation, so the next nightly cap is ₹2,250. Choosing a ₹2,000 room brings the revised total to ₹49,000. Live results will differ.

One-day trips skip hotel lookup. If the cheapest available option still exceeds the budget, the app shows the gap. Run `python -m pytest -q tests/test_workflow.py -k budget_loop` to trace the offline example.

## Use-Case Task

**Problem.** Planning a budget trip means checking flights, trains, hotels, weather and things to do across many sites, then adding it all up by hand. TripMate does this from one request and keeps the plan within the budget.

**Actors**

| Actor | Role |
|---|---|
| Traveller (primary) | A student, family, couple or group planning a domestic trip with a fixed budget |
| Travel agent / company travel desk | Plans trips for others and needs numbers with their sources |
| External services | OpenStreetMap, Open-Meteo, Geoapify, SerpApi, Frankfurter, the LLM provider |
| MCP client | Claude Desktop, Cursor, VS Code or MCP Inspector using the same travel tools |

**Use cases**

| ID | Use case | Actor | Main flow | Result |
|---|---|---|---|---|
| UC-1 | Request a trip plan | Traveller | Fills the form or types a request in English, Hindi or Hinglish | Supervisor builds a structured trip brief |
| UC-2 | Supply missing details | Traveller | Supervisor asks for any missing detail (dates, budget, people); the user replies in the same chat | Planning continues from the saved checkpoint |
| UC-3 | Research the trip | System | Destination, Transport and Stay agents run in parallel | Weather, places, guide notes, travel and hotel options; failed tools are labelled, not hidden |
| UC-4 | Build the itinerary | System | Itinerary agent writes a day-by-day plan from guide notes and weather | Validated daily plan (one repair attempt if days are invalid) |
| UC-5 | Keep within budget | System | Budget agent totals the costs; if over budget it sends Stay back for a cheaper hotel, up to 3 rounds | Plan within budget, or the remaining gap is shown |
| UC-6 | Review and change the plan | Traveller | Selects **Change** and writes the change ("3 din kar do, sasta hotel") | Workflow re-runs with the updated brief |
| UC-7 | Approve and export | Traveller | Selects **Approve & save** | Trip saved to history; PDF and `.ics` calendar downloads |
| UC-8 | Reopen a saved trip | Traveller | Opens **Saved trips** in the same browser | Approved plan loads with its exports |
| UC-9 | Use the tools from another AI app | MCP client | Connects to the MCP server and calls a tool | Weather, prices, guides or cost estimate returned |

**Example task.** *"Plan 5 days in Goa for 2 from Delhi in January. Budget ₹50,000. We love beaches and local food."* The first draft costs ₹61,000. The Budget agent caps the room at ₹2,250 a night, Stay picks a ₹2,000 room, and the final plan costs ₹49,000. The user approves it and downloads the PDF.

**Out of scope.** TripMate plans but does not book, has no login across devices, and its travel guides cover 8 Indian destinations.

## Implementation

**Tech stack:** Python 3.13, FastAPI, LangGraph (StateGraph, SQLite checkpointer, `interrupt()`), Pydantic, FAISS with TF-IDF vectors, an OpenAI-compatible LLM (Groq or OpenRouter), fpdf2, FastMCP, SQLite, plain HTML/CSS/JavaScript, Docker and Render.

**How each part is built**

1. **Shared state** (`app/state.py`). `TripBrief` is a Pydantic model for the trip details. `TripState` holds the brief, messages, research results, itinerary, budget report and round count. Every agent reads and updates this one state.
2. **Workflow graph** (`app/graph.py`). LangGraph connects the nodes: `supervisor → research → itinerary → budget → approval`. Conditional edges end the turn when details are missing, loop `budget → stay → budget` while over budget, and send a change request back to `supervisor`.
3. **Parallel research** (`app/research.py`). A subgraph runs Destination, Transport and Stay at the same time. Each is wrapped so a failure becomes an entry in `research_errors` and the plan still completes.
4. **Agents** (`app/agents.py`). Supervisor and Itinerary are the only agents that call the LLM, and they are told not to state prices. Stay picks the best-rated hotel under the nightly cap. Budget computes the total, sets a new cap and retries until `MAX_BUDGET_ROUNDS = 3`. Retries reuse the saved hotel list, so they use no extra API calls.
5. **Tools** (`app/tools.py`). Weather, geocoding, places, flights, trains and buses, hotels, currency and trip cost. Each tool returns `{"available": false, "error": ...}` instead of raising. Without a SerpApi key, prices come from `data/guides/costs.json` and are labelled estimates.
6. **RAG** (`app/rag.py`). The travel guides in `data/guides/` are split, turned into TF-IDF vectors and stored in a FAISS index. Results are filtered by destination.
7. **LLM layer** (`app/llm.py`). One OpenAI-compatible client with JSON parsing that tolerates messy model output.
8. **Human approval** (`approval` node). `interrupt()` pauses the graph. The SQLite checkpointer keeps the state until `POST /api/approve` resumes it with "approve" or a change.
9. **API and streaming** (`app/main.py`). `POST /api/chat` streams each node's result as server-sent events, so the page fills in as agents finish. `POST /api/travel` returns the same result as one JSON object. A 30-day HTTP-only cookie keeps each browser's threads and trips separate.
10. **Storage and export** (`app/storage.py`, `app/exports.py`). Approved trips go to SQLite. They export to PDF with fpdf2 and to an `.ics` calendar file.
11. **Frontend** (`static/`). Plain HTML, CSS and JavaScript with no build step. It reads the event stream and shows sources and estimate labels.
12. **MCP server** (`mcp_server/server.py`). FastMCP publishes 6 tools, the guide resources and a `plan_trip` prompt, reusing `app/tools.py`.
13. **Testing** (`tests/`). The LLM is replaced with a scripted fake and the network is blocked. Tests cover the parallel fan-out, the budget loop, the 3-round stop, approval, change requests, RAG filtering, key redaction, MCP, the HTTP API and exports.
14. **Deployment.** `Dockerfile` and `render.yaml`. API keys stay in `.env` and are never sent to the browser.

## Architecture

```mermaid
flowchart LR
    U[User: web chat] -->|POST /api/chat, streamed events| API[FastAPI service]
    API --> G[LangGraph StateGraph<br/>shared TripState + SQLite checkpointer]
    subgraph Agents
      S[Supervisor] --> D[Destination] & T[Transport] & H[Stay]
      D & T & H --> J[Join first research pass] --> I[Itinerary] --> B[Budget]
      H -->|retry only| B
      S -->|incomplete brief| Q[Ask for details and end turn]
      B -->|over budget, round < 3| H
      B -->|done checking| A[Human approval]
      A -->|changes requested| S
    end
    G --> S
    D --> OSM[OpenStreetMap geocoding] & OM[Open-Meteo weather] & GEO[Geoapify places] & RAG[FAISS travel-guide RAG]
    T --> SF[SerpApi Google Flights + Maps transit]
    H --> SH[SerpApi Google Hotels]
    B --> FX[Frankfurter currency]
    S & I --> LLM[LLM via OpenRouter / Groq]
    A -->|approved| DB[(SQLite trip history)] --> X[PDF + .ics export]
    MCP[MCP server] --> TOOLS[same tools module]
```

| Agent | Job | Uses |
|---|---|---|
| **Supervisor** | Turns the conversation into a structured trip brief; asks for missing details; applies change requests | LLM |
| **Destination** | Location, weather, nearby places, travel-guide notes | OpenStreetMap, Open-Meteo, Geoapify, FAISS RAG |
| **Transport** | Round-trip flight, train and bus options; picks the cheapest in the mode the traveller chose (flight by default) | SerpApi Google Flights; Google Maps transit times via SerpApi; train/bus fares are labelled distance estimates |
| **Stay** | Hotel shortlist, picks the best-rated within the nightly cap | SerpApi Google Hotels |
| **Itinerary** | Day-by-day plan grounded in guide notes and weather | LLM |
| **Budget** | Adds up costs, compares with the budget (any currency), sends Stay back if over | Frankfurter, cost rules |

Design rules from our CA-2 proposal, and where they live in the code:

- **Prices only from tools.** The LLM is used only by the Supervisor and Itinerary agents and is told not to mention prices. All numbers come from `app/tools.py`.
- **Survives an API failure.** Every tool returns `{"available": false, "error": ...}` instead of raising; the plan still completes and the UI shows what was unavailable. Without a SerpApi key, prices are clearly labelled estimates.
- **Stops after 3 rounds.** `MAX_BUDGET_ROUNDS = 3` in `app/agents.py`; retries reuse the hotel list already fetched, so they cost no API quota.
- **Easy to start.** A short form (from, to, date, days, people, budget, interests) or plain words in Hindi, English or Hinglish. Asking for a change ("3 din kar do, sasta hotel") re-plans with the same agents.
- **Plan prints live.** Each agent's result streams to the page as soon as it finishes (server-sent events carry the plan data per step), so the weather, flights and hotel appear before the itinerary is written.
- **User in control.** LangGraph `interrupt()` pauses the graph at the approval node; the state is saved by the checkpointer until the user approves or asks for changes.
- **Keys stay in `.env`.** Never sent to the browser; error messages carry only status codes so keys in URLs cannot leak.

## Project structure

```
app/
  main.py       FastAPI: chat (server-sent events), approve, trips, PDF/ICS export, health
  graph.py      LangGraph StateGraph: supervisor, research subgraph, budget loop, approval
  research.py   research subgraph: Destination, Transport and Stay in parallel, failures kept as research_errors
  agents.py     the six agents + human approval node
  state.py      TripBrief (Pydantic) and TripState (shared graph state)
  tools.py      weather, geocoding, places, flights, trains/buses, hotels, currency, trip cost
  rag.py        travel-guide retrieval: TF-IDF vectors in a FAISS index
  llm.py        OpenAI-compatible chat model + robust JSON parsing
  storage.py    SQLite trip history
  exports.py    PDF (fpdf2) and calendar (.ics)
mcp_server/
  server.py       FastMCP server: 6 tools, guide resources, plan_trip prompt
  client_demo.py  MCP client that starts the server over stdio and calls it
data/guides/    travel guides (RAG source) and cost estimates
static/         web interface (HTML, CSS, JavaScript)
tests/          workflow, HTTP, MCP, exports and optional browser tests
```

## Run locally (Windows PowerShell)

Use Python 3.13 to match the Docker image. Run these commands in the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env now. Choose one provider and its matching model.
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000. API docs: http://127.0.0.1:8000/docs.

Only `LLM_API_KEY` is required. A free [Groq](https://console.groq.com/keys) key works: set `LLM_BASE_URL=https://api.groq.com/openai/v1` and `LLM_MODEL=openai/gpt-oss-120b`. Add `SERPAPI_API_KEY` for live flight and hotel prices and `GEOAPIFY_API_KEY` for nearby attractions. Weather, maps and currency need no key.

## Follow a request through the API

| Request | Purpose |
| --- | --- |
| `POST /api/chat` | Send a message and optional thread ID. Feedback on a pending draft resumes the workflow. |
| `POST /api/travel` | The same as `/api/chat`, answered as one JSON object: `thread_id`, `status`, `answer`, `flight_results`, `hotel_results`, `itinerary`, `budget_report`, `research_errors`, `llm_calls`. Keep the `tripmate_session` cookie to continue a thread. |
| `GET /api/state/{thread_id}` | Restore a browser's checkpoint. |
| `POST /api/approve` | Resume a paused thread. A missing decision point returns HTTP 409. |
| `GET /api/trips` | List approved plans for this browser. |
| `GET /api/trips/{id}` | Read a saved trip. Append `/pdf` or `/ics` to export it. |
| `GET /api/health` | See configured services. Provider quota and uptime require a real request. |

The browser posts JSON with fetch and reads server-sent events. A **step** carries one node update. A **result** contains the final state for the turn. An **error** ends the attempt. Keep the same cookie jar for approval and exports.

Checkpoints contain in-progress state, including messages. History receives a snapshot only after approval. A 30-day HTTP-only cookie separates browsers. Clearing it loses access to that session. Records created before session isolation have no browser owner. There is no cross-device login. Use fictional data for classroom demos.

## MCP server

```powershell
.\.venv\Scripts\python -m mcp_server.client_demo        # starts the server and calls it
.\.venv\Scripts\python -m mcp_server.server --http      # streamable HTTP on http://127.0.0.1:8001/mcp
npx @modelcontextprotocol/inspector .\.venv\Scripts\python mcp_server/server.py   # visual inspector
```

| Type | Name | What it does |
|---|---|---|
| Tool | `get_weather` | Forecast (or last year's weather for dates over 16 days away) |
| Tool | `convert_currency` | ECB exchange rates |
| Tool | `search_flights` / `search_hotels` | Live prices via SerpApi, or labelled estimates |
| Tool | `search_travel_guide` | FAISS search over the guides |
| Tool | `estimate_trip_cost` | Flights + hotel + daily spend |
| Resource | `guide://{destination}`, `guide://destinations` | Full travel guides |
| Prompt | `plan_trip` | Step-by-step planning prompt that uses the tools |

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "tripmate": {
      "command": "C:\\path\\to\\TripMate-AI\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\TripMate-AI\\mcp_server\\server.py"]
    }
  }
}
```

## Tests

```powershell
.\.venv\Scripts\python -m pytest -q
```

The tests replace the LLM with a scripted fake and block the network, so they are free and repeatable. They check the parallel fan-out, the budget loop (Goa: ₹61,000 draft → cheaper hotel → ₹49,000), the 3-round stop, approval and change requests, missing-detail questions, RAG filtering, API-key redaction, MCP tools and resources, the HTTP API and both exports.

Install Chrome and run `python -m pip install playwright` in the project environment to include the three optional browser sizes. Run pytest again. Browser requests go through FastAPI TestClient with a scripted model. Invalid or duplicate itinerary days trigger one repair attempt before planning stops.

For style checks, install Ruff and run `ruff check app tests mcp_server` and `ruff format --check app tests mcp_server`. The frontend uses plain HTML, CSS and JavaScript with packaged fonts. No Node build is needed.

## Deploy

- **Render:** New → Blueprint → this repository (`render.yaml`), then set `LLM_API_KEY`. Free instances reset trip history on redeploy.
- **Any Docker host:** `docker build -t tripmate . && docker run -p 8000:8000 --env-file .env tripmate`.

## Limits

TripMate plans but does not book. Forecasts reach 16 days, so later trips show last year's weather for the same dates. Daily spend and fallback prices are estimates from `data/guides/costs.json`. Travel guides cover 8 Indian destinations; others rely on the model's general knowledge. No train or bus search yet.
