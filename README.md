<div align="center">

# 🌉 MarketBridge

**Multi-agent GenAI campaign planner: AI agents plan a marketing campaign together and return a go/no-go decision.**

[![CI](https://github.com/Shravann-2011/MarketBridge/actions/workflows/ci.yml/badge.svg)](https://github.com/Shravann-2011/MarketBridge/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)
![MCP](https://img.shields.io/badge/MCP-tool%20server-6E56CF)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)

🏆 **1st place, Silver Spectrum Hackathon 2025** (out of 180+ teams)

</div>

---

## What it does

You describe a campaign, like *"Festive sale for students"* for *Wireless Headphones*. MarketBridge then:

1. Runs three **specialist agents in parallel**:
   - **Creative** writes the strategy, audience and channels.
   - **Finance** sets the budget and ROI.
   - **Inventory** checks whether stock covers the expected demand.
2. A **Lead agent** reads all three reports, flags conflicts and recommends launch, caution or hold.
3. A **final plan** gives a go/no-go decision with the budget and expected ROI.

Each agent calls **Google Gemini**. If Gemini is slow or down, every agent falls back to deterministic business rules, so a campaign run always finishes.

## Highlights

| | |
|---|---|
| 🔀 **LangGraph orchestration** | A typed `StateGraph` fans out to 3 agents and joins at the Lead agent. Each node retries with backoff and falls back safely. |
| 🧰 **MCP tool server** | Customer search, inventory and budget data are exposed as Model Context Protocol tools, with exponential-backoff retries and a keyword-search fallback. |
| 🔎 **RAG over ChromaDB** | Semantic search over customer profiles to choose target segments. |
| ✅ **Golden-dataset evals** | 24 labelled campaign cases run through the full graph on every push, and can run against live Gemini before a model upgrade. |
| 📐 **Retrieval experiment** | 5 chunking strategies measured on 22 labelled queries. Indexing the full profile raised recall@3 from **0.80 to 0.91** with MiniLM embeddings. |
| 🧪 **Tested API** | 27 pytest tests: 96% coverage of `main.py`, 92% of `mcp_server.py`, with mocked LLM calls. |
| 📈 **What-If simulator** | Compares conservative, balanced and aggressive scenarios by discount, duration, audience size and budget. |

## Architecture

```mermaid
flowchart LR
    UI[React + Vite UI] -->|REST| API[FastAPI]
    API --> G

    subgraph G[LangGraph workflow]
        direction LR
        S((start)) --> C[Creative]
        S --> F[Finance]
        S --> I[Inventory]
        C --> L[Lead]
        F --> L
        I --> L
        L --> P[Final plan]
    end

    C & F & I & L -.-> LLM[(Google Gemini)]
    MCP[MCP tool server] --> DB[(ChromaDB<br/>customer index)]
    MCP --> D[(budget and<br/>inventory data)]
    Client[Any MCP client] --> MCP
```

| Component | File | Role |
|---|---|---|
| API | `backend/main.py` | REST endpoints, request logging and `/metrics` |
| Workflow | `backend/agent_graph.py` | LangGraph state, nodes, edges, retry policy |
| Agents | `backend/agents/` | Creative, Finance, Inventory and Lead agents |
| Tool server | `backend/mcp_server.py` | MCP tools with retries and fallback |
| Retrieval | `backend/rag_system.py` | ChromaDB index of customer profiles |

## Quick start

**1. Backend**

```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add your Gemini key
python main.py              # http://localhost:8000  (docs at /docs)
```

**2. Frontend**

```bash
cd frontend
npm install
npm run dev                 # http://localhost:5173
```

**3. MCP server (optional)**

```bash
cd backend
python mcp_server.py        # stdio transport
mcp dev mcp_server.py       # opens the MCP Inspector to try each tool
```

### Environment variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GEMINI_API_KEY` | For live LLM output | none | Gemini API key. Without it, agents use their rule-based fallback. |
| `GEMINI_MODEL` | No | `gemini-2.0-flash` | Model used by every agent. Change it to test a new model version. |
| `MARKETBRIDGE_LEGACY` | No | unset | Set to `1` to run the original sequential pipeline instead of the graph. |

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/run_campaign` | Run the agent workflow. Body: `{"query": "...", "product": "..."}` |
| `POST` | `/api/what_if` | Generate what-if scenarios |
| `POST` | `/api/sentiment_analysis` | Sentiment and keyword trend analysis |
| `GET` | `/health` | Health check |
| `GET` | `/metrics` | Request counts, errors and average latency by path |
| `WS` | `/ws/{client_id}` | Real-time agent status channel |

```bash
curl -X POST http://localhost:8000/run_campaign \
  -H "Content-Type: application/json" \
  -d '{"query": "Festive sale for students", "product": "Smart Watch"}'
```

## How the agent workflow works

`backend/agent_graph.py` defines a LangGraph `StateGraph` over a typed `CampaignState`:

- **Fan-out:** `creative`, `finance` and `inventory` all start from `START` and run in parallel.
- **Fan-in:** `lead` waits for all three, then `final_plan` builds the decision.
- **Retries:** each agent node has a `RetryPolicy` with 3 attempts and exponential backoff.
- **Fail-safe:** if an agent still fails, its node writes a safe fallback report and logs the error to an `errors` list in the state, using a reducer so parallel nodes can each add errors. One failing agent never breaks the whole plan.

## MCP tool server

| Tool | Returns |
|---|---|
| `search_customers(query, product, top_k)` | The most relevant customers from ChromaDB, with similarity scores |
| `get_customer(customer_id)` | One full customer profile |
| `check_inventory(product)` | Stock by region, and which regions are below their reorder level |
| `get_budget()` | Budget configuration |

Each data call retries 3 times, with delays doubling each time (0.2 s, then 0.4 s). If ChromaDB is still unavailable, `search_customers` returns keyword-search results with `"source": "keyword_fallback"` and a warning, rather than an error. The tests call every tool through a real in-memory MCP client session, including the retry and fallback paths.

## Evaluation

`evals/golden_cases.json` holds **24 golden cases** (4 products × 6 campaign types). Each case runs through the full graph and is checked field by field: budget, ROI, available stock, demand, inventory status, Lead status and the final go/no-go decision.

```bash
pytest evals -v                                    # offline and deterministic (runs in CI)
EVAL_LIVE=1 GEMINI_API_KEY=... \
  GEMINI_MODEL=gemini-2.5-flash pytest evals -v    # live: test a model upgrade before switching
```

A failing case names the field that changed. That tells you whether a regression came from the agent logic, the LLM output or the data.

## Retrieval experiment

`experiments/chunking_experiment.py` compares ways of splitting customer profiles into chunks, using 22 labelled queries and two embedders: ChromaDB's default neural model (all-MiniLM-L6-v2) and TF-IDF as a keyword baseline.

| Strategy | Chunks | MiniLM R@3 | MiniLM R@5 | MiniLM MRR | TF-IDF R@3 | TF-IDF R@5 |
|---|---:|---:|---:|---:|---:|---:|
| Original index text | 20 | 0.803 | 0.932 | 0.929 | 0.788 | 0.841 |
| **Full profile (now used)** | 20 | **0.909** | 0.955 | 0.932 | **0.947** | **0.962** |
| Per-field chunks | 80 | 0.894 | 0.939 | 0.955 | 0.902 | 0.947 |
| 16-word windows | 83 | 0.886 | **0.985** | **0.977** | 0.932 | 0.947 |
| 32-word windows | 40 | 0.864 | 0.939 | 0.977 | 0.932 | 0.947 |

**What it found:**

- **A real bug:** the original index read fields the data doesn't have (`interests`, `income`), so purchase history and customer segments were never indexed. Indexing the full profile raised recall@3 from 0.80 to 0.91 with MiniLM, and recall@5 from 0.84 to 0.96 with TF-IDF.
- **Why the full profile stays the default:** 16-word windows rank slightly better with MiniLM (recall@5 0.985, MRR 0.977), but they need 4x as many chunks, and they come out behind the full profile on recall@3. With 20 customers and 22 queries, a gap of a few points is only one or two queries, so it isn't worth the extra index size yet.
- **Next step:** repeat the experiment on a larger labelled set before changing the default.

```bash
python experiments/chunking_experiment.py --embedder minilm   # needs chromadb; downloads the model once
python experiments/chunking_experiment.py                     # TF-IDF baseline
```

## Testing

```bash
pip install fastapi==0.115.12 httpx==0.27.2 pytest pytest-cov anyio \
    python-dotenv numpy uvicorn langgraph "mcp>=1.20,<2"
pytest tests --cov=main --cov=mcp_server     # 27 tests: API + MCP server
pytest evals -v                              # 24 golden cases
python benchmark.py                          # in-process latency of /api/what_if
```

Gemini, ChromaDB and the sentiment analyzer are mocked, so everything runs offline with no API key. GitHub Actions runs both suites on every push.

## Project structure

```
MarketBridge/
├── backend/
│   ├── main.py               # FastAPI app
│   ├── agent_graph.py        # LangGraph workflow
│   ├── agent_manager.py      # entry point used by the API
│   ├── agents/               # Creative, Finance, Inventory, Lead
│   ├── mcp_server.py         # MCP tool server
│   ├── rag_system.py         # ChromaDB retrieval
│   ├── scenario_generator.py # What-If simulator
│   ├── data/                 # customers, budget, inventory (sample data)
│   └── scripts/              # manual demo and Gemini check
├── frontend/                 # React 19 + Vite UI
├── tests/                    # pytest: API and MCP server
├── evals/                    # golden-dataset evals
├── experiments/              # retrieval chunking experiment
└── .github/workflows/ci.yml  # CI
```

## Known limitations and roadmap

- [ ] **Budget mismatch:** the Finance agent picks a budget tier from the campaign text, but the final plan uses the total in `budget.json`. These should come from one source.
- [ ] **Decision mismatch:** when stock is only *adequate*, the Lead agent still approves, but the final plan asks for review. The evals surface this in 4 cases.
- [ ] **MCP not yet wired in:** agents don't call the MCP tools yet. The next step is to switch from hard-coded stock levels to `check_inventory`.
- [ ] **Simulated progress:** the agent progress bar in the UI is simulated. Real progress should stream over the WebSocket channel.
- [ ] **Sample data only:** customer, budget and inventory data are synthetic.
