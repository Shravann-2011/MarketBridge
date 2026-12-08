
![CI](https://github.com/Shravann-2011/MarketBridge/actions/workflows/ci.yml/badge.svg)

# MarketBridge – Multi-Agent GenAI Campaign Planner

**1st Place, Silver Spectrum Hackathon 2025** (180+ teams)

MarketBridge automates marketing campaign planning with specialized LLM agents (Creative, Finance, Inventory) that collaborate to produce a feasible, data-driven plan. Agents use Retrieval-Augmented Generation (RAG) over ChromaDB and Google Gemini.

## Features

- **LangGraph orchestration:** Creative, Finance and Inventory agents run in parallel, then a Lead agent coordinates them into a final plan, with per-node retries and fallbacks
- **MCP tool server:** customer search, inventory and budget data exposed as Model Context Protocol tools, with exponential-backoff retries and a keyword fallback
- **Golden-dataset evals:** 24 labelled campaign cases run in CI on every push, and against live Gemini before a model change
- **RAG-enabled agents:** retrieval over ChromaDB for CRM, finance and inventory context
- **What-If ROI simulator:** compare scenarios by discount, duration, target size and budget before spending
- **Sentiment and trend analysis:** analyzes campaign text and keywords for optimization
- **Real-time updates:** WebSocket channel for live agent collaboration

## Tech Stack

| Layer | Technologies |
|---|---|
| Frontend | React, Vite, Framer Motion |
| Backend | Python, FastAPI |
| AI / LLM | Google Gemini API, LangGraph, MCP |
| Retrieval | RAG, ChromaDB |

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/run_campaign` | Run the multi-agent planning system |
| POST | `/api/what_if` | Generate what-if scenarios |
| POST | `/api/sentiment_analysis` | Sentiment and trend analysis |
| GET | `/health` | Health check |
| WS | `/ws/{client_id}` | Real-time agent updates |

## Setup

### Backend

    cd backend
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    python main.py

Runs at http://localhost:8000 (API docs at /docs). Create `backend/.env`:

    GEMINI_API_KEY=your_gemini_api_key
    GEMINI_MODEL=gemini-2.0-flash   # optional

### Frontend

    cd frontend
    npm install
    npm run dev

Runs at http://localhost:5173.

## Agent Workflow (LangGraph)

```mermaid
graph TD
    START --> creative
    START --> finance
    START --> inventory
    creative --> lead
    finance --> lead
    inventory --> lead
    lead --> final_plan
    final_plan --> END
```

`backend/agent_graph.py` defines the graph. Specialist nodes retry up to 3 times with backoff; if an agent still fails, it returns a safe fallback report and the error is recorded in state, so one failing agent never breaks the whole plan. Set `MARKETBRIDGE_LEGACY=1` to run the original sequential pipeline. Set `GEMINI_MODEL` to change the model version.

## MCP Tool Server

`backend/mcp_server.py` exposes MarketBridge data to any MCP client:

| Tool | Purpose |
|---|---|
| `search_customers` | Semantic search over the ChromaDB customer index |
| `get_customer` | One customer profile by id |
| `check_inventory` | Stock by region, flags regions below reorder level |
| `get_budget` | Marketing budget configuration |

Data calls retry with exponential backoff. If ChromaDB is still down, `search_customers` falls back to keyword search and returns a warning instead of an error.

    cd backend
    python mcp_server.py          # stdio
    mcp dev mcp_server.py         # MCP Inspector

## Evaluation

`evals/golden_cases.json` holds 24 golden cases (4 products x 6 campaign types). Each case runs through the full graph and is checked field by field: budget, ROI, available stock, demand, inventory status, lead status and final go/no-go.

    pytest evals -v                                            # offline, deterministic (CI)
    EVAL_LIVE=1 GEMINI_API_KEY=... GEMINI_MODEL=gemini-2.5-flash pytest evals -v   # live model

A failing case names the field that changed, so you can tell whether the regression came from the agent logic, the LLM output or the data.

## Retrieval Experiment

`experiments/chunking_experiment.py` compares ways of chunking customer profiles on 22 labelled queries. With TF-IDF:

| Strategy | Chunks | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| Previous index text | 20 | 0.788 | 0.841 | 0.921 |
| **Full profile (now used)** | 20 | **0.947** | **0.962** | **1.0** |
| Per-field chunks | 80 | 0.902 | 0.947 | 1.0 |
| 16-word windows | 83 | 0.932 | 0.947 | 1.0 |
| 32-word windows | 40 | 0.932 | 0.947 | 1.0 |

The previous index text skipped purchase history and segments, so `rag_system.py` now indexes the full profile (collection `marketbridge_customers_v2`). Run with ChromaDB's default embedding model: `python experiments/chunking_experiment.py --embedder minilm`.

## Testing

    pip install fastapi==0.104.1 httpx==0.27.2 pytest pytest-cov anyio python-dotenv numpy uvicorn langgraph "mcp>=1.20,<2"
    pytest tests --cov=main --cov=mcp_server
    pytest evals -v

`tests/` covers the API layer and the MCP server (tools called through a real in-memory MCP client session, including retry and fallback paths). Gemini, ChromaDB and the sentiment analyzer are mocked, so tests run offline with no API key. CI runs both suites on every push via GitHub Actions.

## Folder Structure

    MarketBridge/
    ├── frontend/          # React + Vite UI
    ├── backend/
    │   ├── agents/        # Creative, Finance, Inventory agents
    │   ├── agent_graph.py # LangGraph workflow
    │   ├── agent_manager.py
    │   ├── mcp_server.py  # MCP tool server
    │   ├── rag_system.py
    │   ├── scenario_generator.py
    │   ├── scripts/       # manual demo and Gemini check scripts
    │   └── main.py        # FastAPI entry point
    ├── tests/             # pytest suite
    ├── evals/             # golden-dataset evals
    ├── experiments/       # retrieval chunking experiment
    └── .github/workflows/ # CI

Benchmark the What-If endpoint (in-process latency): `python benchmark.py`
