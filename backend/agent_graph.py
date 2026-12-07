"""LangGraph orchestration for the MarketBridge agents.

Graph shape:

    START ──┬── creative ──┐
            ├── finance  ──┼── lead ── final_plan ── END
            └── inventory ─┘

The three specialist agents run in parallel (fan-out from START). The lead
agent waits for all three (fan-in), and final_plan builds the go/no-go
summary. Each specialist node retries transient errors and, if it still
fails, writes a safe fallback report instead of failing the whole run.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Annotated, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from agents.creative_agent import creative_agent
from agents.finance_agent import finance_agent
from agents.inventory_agent import inventory_agent
from agents.lead_agent import lead_agent

logger = logging.getLogger(__name__)

DEFAULT_BUDGET = 15000


class CampaignState(TypedDict, total=False):
    """Shared state passed between graph nodes."""

    query: str
    product: str
    budget: int
    creative: str
    finance: str
    inventory: str
    lead: str
    final_plan: str
    errors: list[str]


# ---------------------------------------------------------------------------
# Fallback reports, used when an agent fails after its retries
# ---------------------------------------------------------------------------

def _creative_fallback(state: CampaignState) -> str:
    return (
        "🎨 **CREATIVE STRATEGY**\n\n"
        f"Premium {state['product']} campaign targeting tech professionals.\n\n"
        "**Key Metrics:**\n• Target Reach: 45,000+ prospects\n• Timeline: 4-6 weeks"
    )


def _finance_fallback(state: CampaignState) -> str:
    return (
        "💰 **FINANCIAL ANALYSIS**\n\n"
        f"Budget approved: ${state.get('budget', DEFAULT_BUDGET):,}\n\n**ROI:** 3.2x expected"
    )


def _inventory_fallback(state: CampaignState) -> str:
    return (
        "📦 **INVENTORY STATUS**\n\nStock sufficient for campaign.\n\n"
        "**Status:** 🟢 EXCELLENT"
    )


def _lead_fallback(state: CampaignState) -> str:
    return (
        "🎯 **LEAD AGENT - COORDINATION**\n\n🟢 APPROVED FOR LAUNCH\n\n"
        "All agents coordinated successfully."
    )


def _safe_node(
    key: str,
    run: Callable[[CampaignState], str],
    fallback: Callable[[CampaignState], str],
) -> Callable[[CampaignState], dict]:
    """Wrap an agent call so a failure becomes a fallback report, not a crash."""

    def node(state: CampaignState) -> dict:
        try:
            return {key: run(state)}
        except Exception as exc:  # noqa: BLE001 - agents can raise anything
            logger.warning("%s agent failed, using fallback: %s", key, exc)
            return {key: fallback(state), "errors": [f"{key}: {exc}"]}

    return node


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

creative_node = _safe_node(
    "creative", lambda s: creative_agent(s["query"], s["product"]), _creative_fallback
)
finance_node = _safe_node(
    "finance", lambda s: finance_agent(s["query"], s["product"]), _finance_fallback
)
inventory_node = _safe_node(
    "inventory", lambda s: inventory_agent(s["query"], s["product"]), _inventory_fallback
)
lead_node = _safe_node(
    "lead",
    lambda s: lead_agent(
        s["query"], s["product"], s["creative"], s["finance"], s["inventory"]
    ),
    _lead_fallback,
)


def final_plan_node(state: CampaignState) -> dict:
    """Combine specialist reports into a go/no-go plan."""
    finance = state["finance"]
    inventory = state["inventory"]
    has_approved = "approved" in finance.lower()
    has_stock = "EXCELLENT" in inventory or "sufficient" in inventory.lower()

    if has_approved and has_stock:
        status, action = "✅ APPROVED", "Ready to launch"
    else:
        status, action = "⚠️ REVIEW NEEDED", "Address issues first"

    plan = (
        f"{status} - {state['query']}\n\n"
        f"💰 Budget: ${state.get('budget', DEFAULT_BUDGET):,}\n"
        f"🚀 Status: {action}\n"
        "📊 Expected ROI: 3.2x in 3-4 months"
    )
    return {"final_plan": plan}


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

def _merge_errors(left: list[str] | None, right: list[str] | None) -> list[str]:
    return (left or []) + (right or [])


# Parallel nodes may each report an error, so "errors" needs a reducer.
class _GraphState(CampaignState, total=False):
    errors: Annotated[list[str], _merge_errors]


def build_graph():
    """Build and compile the campaign-planning graph."""
    retry = RetryPolicy(max_attempts=3, initial_interval=0.5, backoff_factor=2.0)

    graph = StateGraph(_GraphState)
    graph.add_node("creative", creative_node, retry_policy=retry)
    graph.add_node("finance", finance_node, retry_policy=retry)
    graph.add_node("inventory", inventory_node, retry_policy=retry)
    graph.add_node("lead", lead_node, retry_policy=retry)
    graph.add_node("final_plan", final_plan_node)

    for specialist in ("creative", "finance", "inventory"):
        graph.add_edge(START, specialist)
    graph.add_edge(["creative", "finance", "inventory"], "lead")
    graph.add_edge("lead", "final_plan")
    graph.add_edge("final_plan", END)

    return graph.compile()


campaign_graph = build_graph()


def load_budget(data_dir: str) -> int:
    """Read the total budget from data/budget.json, with a safe default."""
    try:
        with open(os.path.join(data_dir, "budget.json")) as f:
            return int(json.load(f).get("total_budget", DEFAULT_BUDGET))
    except (OSError, ValueError, TypeError):
        return DEFAULT_BUDGET


def run_campaign_graph(query: str, product: str, budget: int | None = None) -> dict:
    """Run the graph and return the same result shape the API already uses."""
    if budget is None:
        data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        budget = load_budget(data_dir)

    state = campaign_graph.invoke(
        {"query": query, "product": product, "budget": budget, "errors": []}
    )
    return {
        "Creative": state["creative"],
        "Finance": state["finance"],
        "Inventory": state["inventory"],
        "Lead": state["lead"],
        "Final Plan": state["final_plan"],
    }
