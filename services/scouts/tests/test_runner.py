import asyncio

import httpx
import pytest
import respx

from src.runner import run_source
from src.sources.yc import API as YC
from src.toolclient import BudgetExceeded, SourceError, ToolClient

from .conftest import FakeTools

META = {"batches": {"summer-2025": {}, "winter-2025": {}}}


def company(i):
    return {"id": i, "slug": f"c{i}", "name": f"C{i}", "one_liner": f"Thing {i}", "status": "Active"}


def run(tools, sink, limit=10):
    return asyncio.run(run_source("yc", tools, sink, limit))


def test_items_are_stored_once_rerun_inserts_nothing(sink):
    tools = FakeTools({f"{YC}/meta.json": [META], f"{YC}/batches/summer-2025.json": [[company(1), company(2)]],
                       f"{YC}/batches/winter-2025.json": [[]]})
    first = run(tools, sink)
    second = run(tools, sink)
    assert (first.fetched, first.inserted) == (2, 2)
    assert (second.fetched, second.inserted) == (2, 0)


def test_source_failure_keeps_partial_results(sink):
    tools = FakeTools({f"{YC}/meta.json": [META], f"{YC}/batches/summer-2025.json": [[company(1)]],
                       f"{YC}/batches/winter-2025.json": [SourceError("yc-oss.github.io returned HTTP 503")]})
    r = run(tools, sink)
    assert r.inserted == 1
    assert r.errors == ["yc-oss.github.io returned HTTP 503"]


def test_empty_source_is_reported(sink):
    """Behaviour test: an empty source."""
    tools = FakeTools({f"{YC}/meta.json": [{"batches": {}}]})
    r = run(tools, sink)
    assert r.fetched == 0 and r.errors == ["empty: source returned no items"]


def test_budget_exceeded_stops_the_run(sink):
    tools = FakeTools({f"{YC}/meta.json": [BudgetExceeded({"kind": "pages"})]})
    r = run(tools, sink)
    assert r.errors == ["budget_exceeded: pages"]


def test_unknown_source_is_rejected(sink):
    with pytest.raises(ValueError):
        asyncio.run(run_source("myspace", FakeTools({}), sink, 1))


@respx.mock
def test_tool_client_maps_tool_layer_errors():
    tc = ToolClient("http://tools:8000", client=httpx.AsyncClient(), run_id="run_1")
    route = respx.post("http://tools:8000/fetch")

    route.mock(return_value=httpx.Response(402, json={"error": "budget_exceeded", "kind": "pages"}))
    with pytest.raises(BudgetExceeded):
        asyncio.run(tc.get_json("https://hn.algolia.com/api/v1/search"))

    route.mock(return_value=httpx.Response(200, json={"status": 404, "domain": "api.github.com", "data": None}))
    with pytest.raises(SourceError, match="HTTP 404"):
        asyncio.run(tc.get_json("https://api.github.com/x"))

    route.mock(return_value=httpx.Response(200, json={"status": 200, "domain": "d", "data": {"ok": 1}}))
    assert asyncio.run(tc.get_json("https://hn.algolia.com/x")) == {"ok": 1}
    assert route.calls[-1].request.read().count(b'"run_id":"run_1"') == 1
