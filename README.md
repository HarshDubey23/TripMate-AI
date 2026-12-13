# TripMate AI

**Multi-agent travel planning assistant.** One request, six agents, one checked plan.

**Live demo:** https://tripmate-ai-pszz.onrender.com (free Render instance: the first visit after a quiet spell takes about a minute to wake up).

> "Plan 5 days in Goa for 2 from Delhi in January. Budget ₹50,000. We love beaches and local food."

TripMate turns that sentence into a plan with flight and hotel options, a day-by-day itinerary, weather, and a cost table checked against the budget. If the plan is over budget, the Budget Agent sends the Stay Agent back for a cheaper hotel (up to 3 rounds). Nothing is final until the user approves it; approved plans export to PDF and to a calendar file.

The same travel tools are also published as an **MCP server**, so Claude Desktop, Cursor, VS Code or MCP Inspector can use them directly.

Team: Kartikey Kumar, Disha, Harsh Dubey, Naitik Kukreja.

## Architecture

```mermaid
flowchart LR
    U[User: web chat] -->|POST /api/chat, streamed events| API[FastAPI service]
    API --> G[LangGraph StateGraph<br/>shared TripState + SQLite checkpointer]
    subgraph Agents
      S[Supervisor] --> D[Destination] & T[Transport] & H[Stay]
      D & T & H --> I[Itinerary] --> B[Budget]
      B -->|over budget, round < 3| H
      B --> A[Human approval]
      A -->|changes requested| S
    end
    G --- Agents
    D --> OSM[OpenStreetMap geocoding] & OM[Open-Meteo weather] & GEO[Geoapify places] & RAG[FAISS travel-guide RAG]
    T --> SF[SerpApi Google Flights]
    H --> SH[SerpApi Google Hotels]
    B --> FX[Frankfurter currency]
    S & I --> LLM[LLM via OpenRouter / Groq]
    A --> DB[(SQLite trip history)] --> X[PDF + .ics export]
    MCP[MCP server] --> TOOLS[same tools module]
```

| Agent | Job | Uses |
|---|---|---|
| **Supervisor** | Turns the conversation into a structured trip brief; asks for missing details; applies change requests | LLM |
| **Destination** | Location, weather, nearby places, travel-guide notes | OpenStreetMap, Open-Meteo, Geoapify, FAISS RAG |
| **Transport** | Round-trip flight options, picks the cheapest | SerpApi Google Flights |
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
  graph.py      LangGraph StateGraph: nodes, parallel fan-out, join, budget loop, approval
  agents.py     the six agents + human approval node
  state.py      TripBrief (Pydantic) and TripState (shared graph state)
  tools.py      weather, geocoding, places, flights, hotels, currency, trip cost
  rag.py        travel-guide retrieval: TF-IDF vectors in a FAISS index
  llm.py        OpenAI-compatible chat model + robust JSON parsing
  storage.py    SQLite trip history
  exports.py    PDF (fpdf2) and calendar (.ics)
mcp_server/
  server.py       FastMCP server: 6 tools, guide resources, plan_trip prompt
  client_demo.py  MCP client that starts the server over stdio and calls it
data/guides/    travel guides (RAG source) and cost estimates
static/         web interface (HTML, CSS, JavaScript)
tests/          16 automated tests (fake LLM, no network)
```

## Run locally (Windows PowerShell)

Python 3.11+ is required (developed with 3.13).

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env      # then put your LLM_API_KEY in .env
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000. API docs: http://127.0.0.1:8000/docs.

Only `LLM_API_KEY` is required. A free [Groq](https://console.groq.com/keys) key works: set `LLM_BASE_URL=https://api.groq.com/openai/v1` and `LLM_MODEL=openai/gpt-oss-120b`. Add `SERPAPI_API_KEY` for live flight and hotel prices and `GEOAPIFY_API_KEY` for nearby attractions. Weather, maps and currency need no key.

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

## Deploy

- **Render:** New → Blueprint → this repository (`render.yaml`), then set `LLM_API_KEY`. Free instances reset trip history on redeploy.
- **Any Docker host:** `docker build -t tripmate . && docker run -p 8000:8000 --env-file .env tripmate`.

## Limits

TripMate plans but does not book. Forecasts reach 16 days, so later trips show last year's weather for the same dates. Daily spend and fallback prices are estimates from `data/guides/costs.json`. Travel guides cover 8 Indian destinations; others rely on the model's general knowledge. No train or bus search yet.
