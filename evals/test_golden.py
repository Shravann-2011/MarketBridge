"""Golden-dataset evaluation of the MarketBridge campaign graph.

Each case in golden_cases.json runs through the full LangGraph workflow and
is checked field by field. When a case fails, the message names the field,
so you can tell whether the cause is the agent logic, the LLM output or the
data.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import LIVE

GOLDEN = json.loads((Path(__file__).parent / "golden_cases.json").read_text())["cases"]

LEAD_STATUSES = {"APPROVED FOR LAUNCH", "PROCEED WITH CAUTION", "READY TO LAUNCH"}


def _number_after(label: str, text: str) -> float:
    match = re.search(rf"{label}:\s*\$?([\d,\.]+)", text)
    assert match, f"'{label}' not found in output"
    return float(match.group(1).replace(",", "").rstrip("."))


def extract(result: dict) -> dict:
    """Pull the checkable fields out of the agents' text reports."""
    inventory = result["Inventory"]
    lead = result["Lead"]
    final = result["Final Plan"]
    return {
        "campaign_budget": int(_number_after("Total Budget", result["Finance"])),
        "roi_multiple": _number_after("ROI Multiple", result["Finance"]),
        "available_units": int(_number_after("Available", inventory)),
        "demand_units": int(_number_after("Demand", inventory)),
        "inventory_status": next(
            s for s in ("EXCELLENT", "ADEQUATE", "AT RISK") if s in inventory
        ),
        "lead_status": next((s for s in LEAD_STATUSES if s in lead), "UNKNOWN"),
        "final_status": "APPROVED" if final.startswith("✅ APPROVED") else "REVIEW NEEDED",
    }


@pytest.fixture(scope="module")
def run():
    from agent_graph import run_campaign_graph

    return run_campaign_graph


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_golden_case(case: dict, run) -> None:
    result = run(case["query"], case["product"])

    # Every agent must produce its report with the expected header.
    for key, header in [
        ("Creative", "CREATIVE STRATEGY"),
        ("Finance", "FINANCIAL ANALYSIS"),
        ("Inventory", "INVENTORY STATUS"),
        ("Lead", "LEAD AGENT"),
    ]:
        assert header in result[key], f"{key} report missing header '{header}'"

    got = extract(result)
    expected = dict(case["expected"])

    if LIVE:
        # The lead agent's wording comes from the LLM, so only require a valid status.
        assert got.pop("lead_status") in LEAD_STATUSES
        expected.pop("lead_status")

    mismatches = {
        field: {"expected": value, "got": got[field]}
        for field, value in expected.items()
        if got[field] != value
    }
    assert not mismatches, f"{case['id']} ({case['product']}, '{case['query']}'): {mismatches}"


def test_golden_set_is_balanced() -> None:
    """Guard against the dataset drifting to only one outcome."""
    statuses = {c["expected"]["final_status"] for c in GOLDEN}
    assert statuses == {"APPROVED", "REVIEW NEEDED"}
    assert len(GOLDEN) >= 20
