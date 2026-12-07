"""Tests for the MarketBridge MCP tool server.

The tools are called through a real in-memory MCP client session, so these
tests cover the protocol layer as well as the tool logic. ChromaDB is
replaced by a fake whose failures we control.
"""

from __future__ import annotations

import json

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import mcp_server


class FakeCollection:
    """Fails the first `fail_times` queries, then returns two customers."""

    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.calls = 0

    def count(self) -> int:
        return 2

    def query(self, query_texts, n_results, include):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("chroma timeout")
        return {
            "metadatas": [[{"id": "C002", "name": "Sarah"}, {"id": "C009", "name": "Jordan"}]],
            "distances": [[0.2, 0.35]],
        }


class FakeRag:
    def __init__(self, collection):
        self.collection = collection

    def fallback_customer_search(self, product, query):
        return [{"id": "C020", "relevance_score": 15}]


@pytest.fixture
def fake_rag(monkeypatch):
    """Install a fake RAG system; returns a function to set its failure count."""
    monkeypatch.setattr(mcp_server.time, "sleep", lambda s: None)

    def install(fail_times: int = 0) -> FakeCollection:
        collection = FakeCollection(fail_times)
        monkeypatch.setattr(mcp_server, "_rag", FakeRag(collection))
        return collection

    return install


async def call(tool: str, **args) -> dict:
    async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
        result = await session.call_tool(tool, args)
        assert not result.isError, result.content
        return json.loads(result.content[0].text)


@pytest.mark.anyio
async def test_server_lists_all_tools():
    async with create_connected_server_and_client_session(mcp_server.mcp._mcp_server) as session:
        tools = {t.name for t in (await session.list_tools()).tools}
    assert tools == {"search_customers", "get_customer", "check_inventory", "get_budget"}


@pytest.mark.anyio
async def test_search_returns_vector_results(fake_rag):
    fake_rag(fail_times=0)
    out = await call("search_customers", query="students", product="Headphones", top_k=2)
    assert out["source"] == "chromadb"
    assert [c["id"] for c in out["customers"]] == ["C002", "C009"]
    assert out["customers"][0]["similarity"] == 0.8


@pytest.mark.anyio
async def test_search_retries_transient_failures(fake_rag):
    collection = fake_rag(fail_times=2)  # fails twice, succeeds on 3rd attempt
    out = await call("search_customers", query="students")
    assert out["source"] == "chromadb"
    assert collection.calls == 3


@pytest.mark.anyio
async def test_search_falls_back_when_retries_exhausted(fake_rag):
    collection = fake_rag(fail_times=99)
    out = await call("search_customers", query="students")
    assert out["source"] == "keyword_fallback"
    assert "chroma timeout" in out["warning"]
    assert out["customers"][0]["id"] == "C020"
    assert collection.calls == 3


@pytest.mark.anyio
async def test_get_customer_found_and_missing():
    assert (await call("get_customer", customer_id="C001"))["name"] == "Alex Chen"
    assert "error" in await call("get_customer", customer_id="C999")


@pytest.mark.anyio
async def test_check_inventory_sums_regions():
    out = await call("check_inventory", product="wireless headphones")
    assert out["found"] is True
    assert out["total_available"] == sum(r["available"] for r in out["regions"])
    assert (await call("check_inventory", product="Toaster"))["found"] is False


def test_with_retry_backoff_delays():
    delays: list[float] = []
    attempts = {"n": 0}

    @mcp_server.with_retry(attempts=3, base_delay=0.1, sleep=delays.append)
    def flaky():
        attempts["n"] += 1
        raise TimeoutError("down")

    with pytest.raises(TimeoutError):
        flaky()
    assert attempts["n"] == 3
    assert delays == [0.1, 0.2]


@pytest.fixture
def anyio_backend():
    return "asyncio"
