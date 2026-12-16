"""Async HTTP client for the media-watch-web registration API.

Wraps ``POST /api/register``, ``GET /api/records``,
``DELETE /api/records/{id}`` and ``GET /api/lite/status``. The remote
server validates ``path`` against its own ``media_roots`` whitelist, so
we don't pre-validate here; we just propagate whatever the server says.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

log = structlog.get_logger(__name__)

# ``GET /api/lite/status`` takes the ids in the query string; keep each
# request comfortably below URL-length limits.
_LITE_STATUS_CHUNK = 50


class MediaWatchError(Exception):
    """Raised on non-success HTTP status or transport failures."""

    def __init__(self, message: str, *, status: int | None = None, body: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass
class MediaWatchClient:
    base_url: str
    api_token: str
    timeout_seconds: float = 15.0
    _http: httpx.AsyncClient | None = None

    async def __aenter__(self) -> MediaWatchClient:
        url = self.base_url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError(
                f"MEDIA_WATCH_BASE_URL must start with http:// or https://; got {url!r}"
            )
        self._http = httpx.AsyncClient(
            base_url=url,
            headers={"Authorization": f"Bearer {self.api_token}"},
            timeout=self.timeout_seconds,
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def register(
        self,
        *,
        path: str,
        title: str,
        kind: str,
        media_id: str,
        description: str = "",
        poster_url: str = "",
    ) -> dict[str, Any]:
        """POST /api/register. Returns the parsed JSON body on 200.

        ``media_id`` is the composite ``<source>-<id>`` key
        (``rt-<topic_id>`` / ``imdb-tt…`` / ``yt-<video_id>``);
        media-watch-web validates the format server-side.

        Each item of ``records`` may carry ``lite_status`` (``""`` /
        ``not_needed`` / ``pending`` / ``running`` / ``ready`` /
        ``failed``) and ``lite_mode`` — whether a browser-playable copy
        is still being produced. Older servers omit both; the body is
        passed through untouched either way.

        Raises ``MediaWatchError`` on any non-2xx response, with the
        decoded body attached for the caller to log/inspect.
        """
        body: dict[str, Any] = {
            "path": path,
            "title": title,
            "kind": kind,
            "media_id": media_id,
        }
        if description:
            body["description"] = description
        if poster_url:
            body["poster_url"] = poster_url

        resp = await self._client().post("/api/register", json=body)
        return self._unwrap(resp, "register")

    async def list_record_ids(self) -> list[str]:
        """Return every record id media-watch-web currently has.

        Used by the bot's periodic prune to discover deletions: anything
        the bot has in ``state.watch_records`` but not here is an
        orphan and should be cleaned up so ``/list`` and the series
        index stay honest.
        """
        resp = await self._client().get("/api/records")
        body = self._unwrap(resp, "list_record_ids")
        ids = body.get("ids") or []
        return [str(i) for i in ids if isinstance(i, str)]

    async def delete(self, record_id: str, *, purge: bool = False) -> dict[str, Any]:
        """DELETE /api/records/{id}. ``purge`` also drops child records
        (series episodes ``<id>-sNNeNN``) and unlinks remuxed share mp4s."""
        params = {"purge": "1"} if purge else None
        resp = await self._client().delete(f"/api/records/{record_id}", params=params)
        # 404 here is benign — the record was already gone.
        if resp.status_code == 404:
            return {"id": record_id, "deleted": False}
        return self._unwrap(resp, "delete")

    async def lite_status(self, ids: Sequence[str] | None = None) -> dict[str, Any] | None:
        """GET /api/lite/status — the lite-copy (browser-playable version)
        queue, plus the per-record state of ``ids``.

        Ids are de-duplicated and sent at most ``_LITE_STATUS_CHUNK`` per
        request; the ``records`` maps are merged, the queue-level fields
        (``enabled``, ``queue_length``, ``current``, ``worker``) come from
        the first response. ``records`` in the result is always a dict and
        holds only ids the server still knows — a deleted record is simply
        absent. No ids → one request for the queue-level fields alone.

        Returns ``None`` when the server has no such feature: 404 from a
        server that predates the endpoint, 503 from one with the API
        switched off. Any other failure raises ``MediaWatchError``.
        """
        unique = list(dict.fromkeys(i for i in (ids or ()) if i))
        chunks: list[list[str] | None] = [
            unique[i : i + _LITE_STATUS_CHUNK] for i in range(0, len(unique), _LITE_STATUS_CHUNK)
        ] or [None]

        merged: dict[str, Any] = {}
        records: dict[str, Any] = {}
        for n, chunk in enumerate(chunks):
            params = {"ids": ",".join(chunk)} if chunk else None
            resp = await self._client().get("/api/lite/status", params=params)
            if resp.status_code in (404, 503):
                return None
            body = self._unwrap(resp, "lite_status")
            chunk_records = body.get("records")
            if isinstance(chunk_records, dict):
                records.update(chunk_records)
            elif chunk is not None and chunk_records != []:
                # Ids were asked for. PHP may encode an empty map as ``[]``;
                # anything else is not the endpoint we expect (a proxy's
                # HTML page, say). The caller reads a missing id as «record
                # deleted», so a body without ``records`` must not pass for
                # an empty answer.
                raise MediaWatchError(
                    "media-watch lite_status failed: malformed response",
                    status=resp.status_code,
                    body=body,
                )
            if n == 0:
                merged = dict(body)
        merged["records"] = records
        return merged

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            raise RuntimeError("MediaWatchClient used outside `async with`")
        return self._http

    @staticmethod
    def _unwrap(resp: httpx.Response, op: str) -> dict[str, Any]:
        try:
            payload = resp.json()
        except ValueError:
            payload = {"raw": resp.text}
        if resp.is_success:
            return payload if isinstance(payload, dict) else {}
        message = (
            payload.get("message") if isinstance(payload, dict) else f"HTTP {resp.status_code}"
        )
        log.warning("media_watch.error", op=op, status=resp.status_code, body=payload)
        raise MediaWatchError(
            f"media-watch {op} failed: {message}",
            status=resp.status_code,
            body=payload,
        )


__all__ = ["MediaWatchClient", "MediaWatchError"]
