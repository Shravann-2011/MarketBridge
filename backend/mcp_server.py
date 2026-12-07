"""MCP (Model Context Protocol) server for MarketBridge's enterprise data.

Exposes the ChromaDB customer index and the budget/inventory data as MCP
tools, so any MCP client (an agent, Claude Desktop, the MCP Inspector) can
call them the same way.

Reliability:
  * every data call goes through `with_retry` (exponential backoff);
  * if ChromaDB is still failing after the retries, `search_customers`
    falls back to keyword search and says so in its result, rather than
    raising an error at the agent.

Run it:
    python mcp_server.py                      # stdio transport
    mcp dev mcp_server.py                     # with the MCP Inspector
"""

from __future__ import annotations

import json
import logging
import os
import time
from functools import wraps
from typing import Any, Callable, TypeVar

from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

T = TypeVar("T")

mcp = FastMCP("marketbridge-data")


# ---------------------------------------------------------------------------
# Retry with exponential backoff
# ---------------------------------------------------------------------------

def with_retry(
    attempts: int = 3,
    base_delay: float = 0.2,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    sleep: Callable[[float], None] | None = None,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Retry a call up to `attempts` times, doubling the delay each time."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            for attempt in range(1, attempts + 1):
                try:
                    return func(*args, **kwargs)
                except retry_on as exc:
                    if attempt == attempts:
                        raise
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        "%s failed (attempt %d/%d): %s; retrying in %.2fs",
                        func.__name__, attempt, attempts, exc, delay,
                    )
                    (sleep or time.sleep)(delay)
            raise AssertionError("unreachable")

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Data access (kept separate from the MCP layer so it can be mocked in tests)
# ---------------------------------------------------------------------------

_rag = None


def get_rag():
    """Lazily create the ChromaDB RAG system (slow to start, so not at import)."""
    global _rag
    if _rag is None:
        from rag_system import get_rag_system

        _rag = get_rag_system()
    return _rag


def _load_json(name: str) -> dict:
    with open(os.path.join(DATA_DIR, name)) as f:
        return json.load(f)


@with_retry()
def _vector_search(query: str, product: str, top_k: int) -> list[dict]:
    rag = get_rag()
    if rag.collection is None:
        raise ConnectionError("ChromaDB collection is not available")
    results = rag.collection.query(
        query_texts=[f"{query} {product}"],
        n_results=min(top_k, rag.collection.count()),
        include=["metadatas", "distances"],
    )
    customers = []
    for metadata, distance in zip(results["metadatas"][0], results["distances"][0]):
        customer = dict(metadata)
        customer["similarity"] = round(max(0.0, 1.0 - distance), 3)
        customers.append(customer)
    return customers


# ---------------------------------------------------------------------------
# MCP tools
# ---------------------------------------------------------------------------

@mcp.tool()
def search_customers(query: str, product: str = "", top_k: int = 5) -> dict:
    """Find the customers most relevant to a campaign.

    Args:
        query: campaign goal or audience, e.g. "budget students back to college".
        product: product being promoted, e.g. "Wireless Headphones".
        top_k: number of customers to return (1-20).
    """
    top_k = max(1, min(int(top_k), 20))
    try:
        customers = _vector_search(query, product, top_k)
        return {"source": "chromadb", "customers": customers}
    except Exception as exc:  # noqa: BLE001 - fail safe, never crash the agent
        logger.error("Vector search failed after retries: %s", exc)
        fallback = get_rag().fallback_customer_search(product, query)[:top_k]
        return {
            "source": "keyword_fallback",
            "warning": f"vector search unavailable: {exc}",
            "customers": fallback,
        }


@mcp.tool()
def get_customer(customer_id: str) -> dict:
    """Return one customer profile by id, e.g. "C001"."""
    customers = with_retry()(_load_json)("customers.json")["customers"]
    for customer in customers:
        if customer.get("id") == customer_id:
            return customer
    return {"error": f"customer {customer_id} not found"}


@mcp.tool()
def check_inventory(product: str) -> dict:
    """Return stock by region for a product, and whether any region is low."""
    rows = with_retry()(_load_json)("inventory.json").get("products", [])
    matches = [r for r in rows if r.get("product", "").lower() == product.lower()]
    if not matches:
        return {"product": product, "found": False, "regions": []}
    regions = [
        {
            "region": r.get("region"),
            "available": r.get("stock", 0) - r.get("reserved", 0),
            "below_reorder_level": r.get("stock", 0) - r.get("reserved", 0)
            < r.get("reorder_level", 0),
        }
        for r in matches
    ]
    return {
        "product": product,
        "found": True,
        "total_available": sum(r["available"] for r in regions),
        "regions": regions,
    }


@mcp.tool()
def get_budget() -> dict:
    """Return the marketing budget configuration."""
    return with_retry()(_load_json)("budget.json")


if __name__ == "__main__":
    mcp.run()
