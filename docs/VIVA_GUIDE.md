# TripMate AI - ESE Viva and Practical Preparation

## How the ESE is marked (100)

| Component | Marks | When | What the examiner checks |
|---|---|---|---|
| Project report | 20 | Before ESE | Your own copy of the template, filled for TripMate |
| Existing project | 20 | Before ESE | It runs, it is deployed, every feature in the report works |
| Practical (new feature on the day) | 30 | ESE day | You add a use case to this codebase, live |
| Individual viva | 30 | ESE day | Your own understanding, not the group's |

## The viva, expanded

The viva is individual. Expect questions across six areas. For each, the examiner usually starts broad and then pushes one level deeper ("why?", "what if it fails?", "show me in the code").

### 1. Problem and idea (why this project exists)
- What problem does TripMate solve, and for whom? *Trip planning is spread over flights, hotels, weather, maps, reviews and budget; TripMate replaces those tabs with one conversation and checks the plan against live data and the budget.*
- Why multi-agent instead of one chatbot? *Each agent has one job and can be tested alone; three research agents run in parallel; the Budget Agent checks the others' work.*
- What makes it different from asking ChatGPT? *Prices and weather come from tools, not model memory; the budget is checked by code; the user approves before anything is final.*

### 2. Architecture and workflow
- Draw the graph: Supervisor → (Destination, Transport, Stay in parallel) → Itinerary → Budget → (loop to Stay, max 3) → Approval → END or back to Supervisor.
- What is `TripState`? *A TypedDict shared by all nodes; each node returns only the keys it changes; `messages` uses the `add_messages` reducer so the conversation accumulates.*
- How does parallel execution work? *A conditional edge from the Supervisor returns a list of three nodes; LangGraph runs them in the same step. `add_edge([...], "itinerary")` is a join: the Itinerary waits for all three.*
- How does the budget loop end? *`route_after_budget` goes back to Stay only if over budget, fewer than 3 rounds have run and a cheaper hotel exists; otherwise it goes to approval with a warning.*
- What is the checkpointer? *`SqliteSaver` saves the state after every step under a `thread_id`, so a conversation survives restarts and the graph can pause.*
- How does human approval work? *`interrupt()` in the approval node pauses the graph. `/api/approve` resumes it with `Command(resume={"approved": True})`; a chat message while paused resumes it with feedback, which goes back to the Supervisor.*

### 3. AI and prompts
- Where is the LLM used, and where deliberately not? *Supervisor (understanding the request) and Itinerary (writing the plan). Not for prices, weather or the budget sum: those are tools and code, so they cannot be hallucinated.*
- How do you get structured output? *The prompt asks for JSON with exact keys; `extract_json` handles plain JSON, ```json fences and extra text; Pydantic (`TripBrief`, `Itinerary`) validates types and ranges.*
- What if the model returns bad data? *Validation fails → the Supervisor asks the user to restate; itinerary dates are recomputed in code, never trusted from the model.*
- Which model and why? *gpt-4o-mini via OpenRouter (cheap, good JSON); any OpenAI-compatible provider works by changing `LLM_BASE_URL`/`LLM_MODEL`, e.g. Groq's free openai/gpt-oss-120b.*
- Temperature 0.3: why? *Mostly factual, structured output; low randomness.*

### 4. RAG and MCP
- Explain your RAG. *Travel guides are split into sections, turned into TF-IDF character n-gram vectors, L2-normalised and stored in a FAISS `IndexFlatIP`, so inner product = cosine similarity. The Destination Agent retrieves the top sections for the destination and the Itinerary prompt uses them.*
- Why character n-grams? *They match plurals and small spelling differences ("houseboat" vs "houseboats") without a neural embedding model, so it runs offline and free.*
- What would you change for a bigger corpus? *Dense embeddings (e.g. sentence-transformers) and an approximate index such as `IndexIVFFlat` or HNSW.*
- What is MCP? *Model Context Protocol: a standard way for AI clients to discover and call external tools. Our server offers the three primitives: tools (actions), resources (read-only data, the guides) and prompts (a reusable template).*
- stdio vs HTTP transport? *stdio: the client starts the server as a subprocess (Claude Desktop). Streamable HTTP: the server runs on a port and many clients can connect.*
- Why one `tools.py` for both the agents and the MCP server? *One implementation, two interfaces: a fix applies to both.*

### 5. Implementation details
- Show where an API failure is handled (`tools._fail`). Why only the status code in the message? *httpx error text contains the URL, and SerpApi URLs contain the API key.*
- How are searches cached? *`functools.lru_cache` on `_get`, keyed by URL and sorted params.*
- How is cost computed? *`trip_cost`: flights × travellers + hotel × (days−1) nights × ceil(travellers/2) rooms + daily spend × days × travellers.*
- How does the UI show progress? *`graph.stream(stream_mode="updates")` yields one update per node; FastAPI streams them as server-sent events; JavaScript reads the stream and adds timeline rows.*
- How do you stop XSS from model text? *The frontend only uses `textContent`, never `innerHTML`.*
- How do exports work? *fpdf2 builds the PDF; the .ics is written by hand as one all-day VEVENT per day, with commas and semicolons escaped.*

### 6. Testing, deployment, limits
- How do you test without spending API calls? *A scripted fake LLM and a blocked network (`tests/conftest.py`); this also tests every fallback path.*
- Run `python -m pytest -q` and explain one test, e.g. the budget loop: ₹61,000 → cap ₹2,250/night → Budget stay → ₹49,000.
- Deployment: Docker + Render blueprint; secrets set in the Render dashboard, never in Git.
- Limits: does not book; 16-day forecast; estimates without SerpApi; 8 guide destinations; no trains or buses.

### Personal questions to prepare for (individual marks)
- Which part did *you* build? Be ready to open that file and explain each function.
- What was the hardest bug? (Good honest examples from this build: the join edge with the budget loop; geocoding "Goa" returned Genoa until we switched to OpenStreetMap with a country; long Windows paths broke DLL loading.)
- What would you do with two more weeks? (See Future scope.)

## Practical: likely "add a feature" tasks and where to change

| Likely task | Files to change | Approach |
|---|---|---|
| Add a train/bus option | `tools.py`, `agents.py` (Transport), `app.js` | New tool returning options in the same shape as flights; Transport picks the cheaper mode |
| Add a seventh agent (e.g. Safety/Visa or Packing list) | `agents.py`, `graph.py`, `state.py`, `main.py` `describe`, `app.js` | New node function, add to the node list, add an edge (e.g. after itinerary), new state key, render a card |
| Add a "preferred hotel rating" filter | `state.py` (`TripBrief`), Supervisor prompt, `pick_hotel` | New brief field; filter options before picking |
| Support another currency for display | `budget` agent, `app.js` | Use `convert_currency` from INR to the user's currency |
| Add a new destination guide | `data/guides/<name>.md`, `costs.json` | Same `## section` format; RAG picks it up on restart |
| Add a new MCP tool | `mcp_server/server.py` | `@mcp.tool()` function calling `tools.*`; add to the test's expected names |
| Email or share the plan | `main.py`, `app.js` | New endpoint returning the plan text; button in the approved view |
| Change the budget retry limit | `agents.py` `MAX_BUDGET_ROUNDS` | One constant; tests show the effect |

Practise at least two of these before the exam, then run `python -m pytest -q`.

## Five-minute demo script

1. Show the home page and the status chips (model, live or estimated prices).
2. Send the Goa example. Narrate the agent timeline: parallel research, itinerary, "over budget → Stay Agent finds a cheaper hotel".
3. Walk through the budget card, weather, flights, hotels, itinerary and the RAG notes used.
4. Type a change ("make it 4 days"), show the re-plan, then approve.
5. Download the PDF and the calendar file; open Saved trips.
6. Run `python -m mcp_server.client_demo` to show the MCP server.
7. Run the tests.
