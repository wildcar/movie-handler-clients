"""Unit tests for core.media_watch_client.MediaWatchClient (HTTP mocked with respx)."""

from __future__ import annotations

import httpx
import pytest
import respx

from movie_handler_clients.core.media_watch_client import MediaWatchClient, MediaWatchError

BASE = "https://v.example"


def _client() -> MediaWatchClient:
    return MediaWatchClient(base_url=BASE, api_token="secret")


@respx.mock
async def test_register_passes_lite_fields_through() -> None:
    """Newer servers add ``lite_status`` / ``lite_mode`` to every record;
    the client must hand them over untouched."""
    route = respx.post(f"{BASE}/api/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "records": [
                    {
                        "id": "rt-1",
                        "watch_url": f"{BASE}/watch/rt-1",
                        "stream_url": f"{BASE}/stream/rt-1",
                        "file_path": "/m/a.mkv",
                        "season": None,
                        "episode": None,
                        "lite_status": "pending",
                        "lite_mode": "encode",
                    }
                ],
                "warnings": [],
            },
        )
    )
    async with _client() as mw:
        result = await mw.register(path="/m/a.mkv", title="A", kind="movie", media_id="rt-1")

    assert route.calls.last.request.headers["Authorization"] == "Bearer secret"
    record = result["records"][0]
    assert record["id"] == "rt-1"
    assert record["lite_status"] == "pending"
    assert record["lite_mode"] == "encode"


@respx.mock
async def test_register_without_lite_fields_still_parses() -> None:
    """Old servers omit the fields — callers read a missing key as ``""``."""
    respx.post(f"{BASE}/api/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "records": [
                    {
                        "id": "rt-1",
                        "watch_url": f"{BASE}/watch/rt-1",
                        "stream_url": f"{BASE}/stream/rt-1",
                        "file_path": "/m/a.mkv",
                    }
                ],
                "warnings": [],
            },
        )
    )
    async with _client() as mw:
        result = await mw.register(path="/m/a.mkv", title="A", kind="movie", media_id="rt-1")
    assert result["records"][0].get("lite_status", "") == ""


@respx.mock
async def test_lite_status_returns_queue_and_records() -> None:
    body = {
        "enabled": True,
        "queue_length": 3,
        "current": {
            "id": "rt-1-s01e02",
            "title": "Show",
            "percent": 41.5,
            "fps": 47.0,
            "worker": "homepc",
            "eta_seconds": 1234,
        },
        "worker": {"name": "homepc", "last_seen": "2026-12-16T10:00:00+00:00", "seconds_ago": 12},
        "records": {"rt-1": {"status": "running", "mode": "encode", "percent": 41.5, "error": ""}},
    }
    route = respx.get(f"{BASE}/api/lite/status").mock(return_value=httpx.Response(200, json=body))
    async with _client() as mw:
        status = await mw.lite_status(["rt-1", "rt-2", "rt-1"])

    assert status == body
    request = route.calls.last.request
    assert request.url.params["ids"] == "rt-1,rt-2"  # de-duplicated, order kept
    assert request.headers["Authorization"] == "Bearer secret"


@respx.mock
async def test_lite_status_chunks_ids_and_merges_records() -> None:
    ids = [f"rt-{n}" for n in range(120)]

    def answer(request: httpx.Request) -> httpx.Response:
        asked = request.url.params["ids"].split(",")
        return httpx.Response(
            200,
            json={
                "enabled": True,
                "queue_length": len(asked),
                "current": None,
                "worker": None,
                "records": {i: {"status": "pending", "mode": "encode"} for i in asked},
            },
        )

    route = respx.get(f"{BASE}/api/lite/status").mock(side_effect=answer)
    async with _client() as mw:
        status = await mw.lite_status(ids)

    assert status is not None
    assert [len(c.request.url.params["ids"].split(",")) for c in route.calls] == [50, 50, 20]
    assert set(status["records"]) == set(ids)
    # Queue-level fields come from the first response.
    assert status["queue_length"] == 50


@respx.mock
async def test_lite_status_without_ids_sends_no_ids_param() -> None:
    route = respx.get(f"{BASE}/api/lite/status").mock(
        return_value=httpx.Response(
            200,
            # PHP encodes an empty map as a JSON list.
            json={
                "enabled": True,
                "queue_length": 0,
                "current": None,
                "worker": None,
                "records": [],
            },
        )
    )
    async with _client() as mw:
        status = await mw.lite_status()

    assert status is not None
    assert status["records"] == {}
    assert "ids" not in route.calls.last.request.url.params


@respx.mock
async def test_lite_status_without_ids_tolerates_a_missing_records_key() -> None:
    respx.get(f"{BASE}/api/lite/status").mock(
        return_value=httpx.Response(
            200, json={"enabled": True, "queue_length": 2, "current": None, "worker": None}
        )
    )
    async with _client() as mw:
        status = await mw.lite_status()

    assert status is not None
    assert status["queue_length"] == 2
    assert status["records"] == {}


@pytest.mark.parametrize("code", [404, 503])
@respx.mock
async def test_lite_status_feature_absent_returns_none(code: int) -> None:
    """404 — a server older than the endpoint; 503 — the API is switched off."""
    respx.get(f"{BASE}/api/lite/status").mock(
        return_value=httpx.Response(code, json={"error": "nope", "message": "nope"})
    )
    async with _client() as mw:
        assert await mw.lite_status(["rt-1"]) is None


@respx.mock
async def test_lite_status_server_error_raises() -> None:
    respx.get(f"{BASE}/api/lite/status").mock(
        return_value=httpx.Response(500, json={"message": "boom"})
    )
    async with _client() as mw:
        with pytest.raises(MediaWatchError) as excinfo:
            await mw.lite_status(["rt-1"])
    assert excinfo.value.status == 500


@respx.mock
async def test_lite_status_malformed_success_raises() -> None:
    """A 200 without ``records`` (a proxy's HTML page, say) must not read
    as «none of these records exist» — the bot would drop them silently."""
    respx.get(f"{BASE}/api/lite/status").mock(
        return_value=httpx.Response(200, text="<html>hello</html>")
    )
    async with _client() as mw:
        with pytest.raises(MediaWatchError):
            await mw.lite_status(["rt-1"])
