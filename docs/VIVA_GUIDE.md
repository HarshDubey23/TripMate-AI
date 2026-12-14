# TripMate AI - ESE Viva and Practical Preparation

## How the ESE is marked (100)

| Component | Marks | When | What the examiner checks |
|---|---|---|---|
| Project report | 20 | Before ESE | Your own copy of the template, filled for TripMate |
| Existing project | 20 | Before ESE | It runs, it is deployed, every feature in the report works |
| Practical (new feature on the day) | 30 | ESE day | You add a use case to this codebase, live |
| Individual viva | 30 | ESE day | Your own understanding, not the group's |

## Individual rehearsal for 30 marks

The college announced a 30-mark individual viva. Use this practice split to diagnose weak areas. The evaluator's sub-scores may differ.

| Target | Practice marks | Evidence |
| --- | ---: | --- |
| Problem | 4 | State a user need, constraints and one failure case. |
| Graph | 6 | Draw the parallel branches, join, hotel loop and approval interrupt. |
| Model boundaries | 5 | Contrast brief extraction, schedule validation and deterministic costs. |
| Retrieval and tools | 4 | Show a guide, a retrieved section, a source label and MCP. |
| Debugging | 6 | Run the one-day, browser isolation and budget tests. |
| Individual work | 5 | Demonstrate a change you made, a trade-off and a measurable next step. |

### Opening answer

“TripMate turns a travel brief into a cost-checked itinerary. A model reads the request and writes the schedule. Python handles the money. Three workers research destination, transport and stay in parallel. Once all three finish, the graph builds the itinerary and checks the cost. In the offline Goa example, changing only the hotel reduces the total from ₹61,000 to ₹49,000. The traveller can request changes or approve the result. Approval saves a snapshot for PDF and calendar export. The app makes no bookings.”

### Follow-up questions

- **Can a second browser open my plan?** The API scopes graph and history lookups to the current browser. Show the two-client test in tests/test_tools_mcp_api.py. Clearing the session cookie loses access.
- **What happens with days 1, 1 and 3?** The sequence must equal the requested range. One repair is allowed. Another malformed response stops before approval.
- **What survives a refresh?** SQLite checkpoints hold in-progress state. History holds approved snapshots. Ephemeral hosting can lose both on redeploy.
- **What is the difference from [TriPlanner](https://github.com/itsapexdanav/TripPlaner-AI--A-multi-Agent-Travel-Planner-With-LangGraph)?** Its backend links flight, hotel, itinerary and final nodes sequentially. TripMate adds parallel research, a bounded hotel loop, clarification and an approval interrupt. Parallel calls can consume provider quota simultaneously.
- **Why can a live demo differ from a passing test?** Provider inventory changes. An offline test fixes the input data so it can check the calculation exactly. Compare the source labels.

## The viva, expanded

The viva is individual. Expect questions across six areas. For each, the examiner usually starts broad and then pushes one level deeper ("why?", "what if it fails?", "show me in the code").

### 1. Problem and idea (why this project exists)
- What problem does TripMate solve, and for whom? *Trip planning is spread over flights, hotels, weather, maps, reviews and budget; TripMate replaces those tabs with one conversation and checks the plan against live data and the budget.*
- Why multi-agent instead of one chatbot? *Each agent has one job and can be tested alone; three research agents run in parallel; the Budget Agent checks the others' work.*
- What makes it different from asking ChatGPT? *Prices and weather come from tools, not model memory; the budget is checked by code; the user approves before anything is final.*

### 2. Architecture and workflow
- Draw the graph: Supervisor → (Destination, Transport, Stay in parallel) → Itinerary → Budget → (loop to Stay, max 3) → Approval → END or back to Supervisor.
- What is `TripState`? *A TypedDict shared by all nodes; each node returns only the keys it changes; `messages` uses the `add_messages` reducer so the conversation accumulates.*
- How does parallel execution work? *The three research agents live in their own subgraph (`app/research.py`). START has an edge to each, so LangGraph runs them in the same step; the subgraph ends only when all three finish, so the Itinerary waits for all of them. A failed agent leaves an empty section marked `available: False` and a line in `research_errors`, instead of stopping the plan.*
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

## Three timed practical drills

1. **Per-person PDF cost, 12 minutes.** In app/exports.py, add a line after the group total in plan_pdf. Divide total_inr by travellers and display two decimals. Show ₹24,500.00 for ₹49,000 split in two and ₹3,333.33 for ₹10,000 split in three. Explain why rounding individual shares before summing can lose a paisa.
2. **Packing checklist, 25 minutes.** Add a typed packing field to TripState. Create a pure weather-based checklist with an unavailable-weather fallback. Replace itinerary → budget with itinerary → packing → budget. Keep the stay retry edge intact. Add the field to PLAN_KEYS, the step description and frontend PLAN_FIELDS. Render text nodes. Assert one packing step even when the hotel changes.
3. **New guide, 15 minutes.** Add a Markdown guide with one city title and double-hash sections. Add sourced local estimates and a destination suggestion. Restart to rebuild the cached index. Query a relevant phrase, then another city. Assert that unrelated guide notes stay out. Explain why lexical retrieval can miss synonyms.

## Five-minute demo script

1. Show the home page and the status chips (model, live or estimated prices).
2. Send the Goa example. Narrate the agent timeline: parallel research, itinerary, "over budget → Stay Agent finds a cheaper hotel".
3. Walk through the budget card, weather, flights, hotels, itinerary and the RAG notes used.
4. Type a change ("make it 4 days"), show the re-plan, then approve.
5. Download the PDF and the calendar file; open Saved trips.
6. Run `python -m mcp_server.client_demo` to show the MCP server.
7. Run the tests.
