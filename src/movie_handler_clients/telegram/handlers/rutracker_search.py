"""Direct rutracker search — the way out when the metadata sources don't
know a title.

The free-text search goes through movie-metadata-mcp; a title missing
there used to be a dead end even though the tracker had it. Every search
answer now carries an «Искать на rutracker» button (``rts:<query_id>``):
it runs the user's cleaned query against the tracker itself and lists the
best-seeded releases by their full titles, numbered. Picking a number
(``rtp:<topic_id>``, handled in ``rutracker_url``) continues exactly like
a pasted topic link — metadata match attempt, kind detection, confirm.
"""

from __future__ import annotations

from html import escape as _esc
from typing import Any

import structlog
from aiogram import F, Router
from aiogram.types import CallbackQuery, InaccessibleMessage

from ...core.i18n import t
from ...core.mcp_client import MCPClientError
from ...core.media_kind import kind_icon
from ...core.torrent_client import RutrackerTorrentMCPClient
from ..challenge import maybe_handle_challenge
from ..keyboards import (
    release_kind,
    release_size_label,
    rutracker_results_keyboard,
    top_releases,
)
from ..search_cache import SearchCache
from .search import _clean_query

router = Router(name="rutracker_search")
log = structlog.get_logger(__name__)

# The tracker ranks by its own relevance; fetch a wide page and pick the
# best-seeded rows ourselves.
_SEARCH_LIMIT = 50
# Release titles run to 200+ characters of codec tags; ten of them must
# stay well inside Telegram's 4096-character message cap.
_TITLE_LIMIT = 160


@router.callback_query(F.data.startswith("rts:"))
async def on_rutracker_search(
    cq: CallbackQuery,
    torrent: RutrackerTorrentMCPClient | None,
    search_cache: SearchCache,
    admin_user_ids: set[int],
) -> None:
    query_id = (cq.data or "")[4:]
    entry = search_cache.get(query_id)
    if entry is None:
        # In-memory cache: gone after a restart. The query text is not in
        # the callback data, so the user has to send it again.
        await cq.answer(t("rt_search.expired"), show_alert=True)
        return
    query, _kind_hint = _clean_query(entry[0])
    await _run_rutracker_search(cq, torrent, query or entry[0].strip(), admin_user_ids)


async def _run_rutracker_search(
    cq: CallbackQuery,
    torrent: RutrackerTorrentMCPClient | None,
    query: str,
    admin_user_ids: set[int],
) -> None:
    """Search the tracker for ``query`` and answer below ``cq.message``.

    Separate from the handler so a challenge hand-off can replay it from
    the «Проверку прошёл» button.
    """
    message = cq.message
    if torrent is None or message is None or isinstance(message, InaccessibleMessage):
        await cq.answer(t("stub.download"), show_alert=True)
        return
    tg_user_id = cq.from_user.id if cq.from_user else None

    await cq.answer(t("download.searching"))

    try:
        payload = await torrent.search_torrents(query, limit=_SEARCH_LIMIT, tg_user_id=tg_user_id)
    except MCPClientError as exc:
        log.warning("rt_search.failed", error=str(exc))
        await message.answer(t("download.error", detail=str(exc)))
        return

    if err := payload.get("error"):
        code = err.get("code") if isinstance(err, dict) else None
        if code == "captcha_required":
            await message.answer(t("download.captcha"))
        elif code == "not_configured":
            await message.answer(t("download.not_configured"))
        elif not await maybe_handle_challenge(
            message,
            err,
            tg_user_id,
            admin_user_ids,
            requester=cq.from_user,
            retry=lambda new_cq: _run_rutracker_search(new_cq, torrent, query, admin_user_ids),
        ):
            detail = err.get("message") or err.get("code") if isinstance(err, dict) else err
            await message.answer(t("download.error", detail=str(detail)))
        return

    is_admin = tg_user_id is not None and tg_user_id in admin_user_ids
    results = top_releases(payload.get("results") or [], is_admin=is_admin)
    if not results:
        await message.answer(t("download.no_results"))
        return

    await message.answer(
        render_results(query, results),
        parse_mode="HTML",
        reply_markup=rutracker_results_keyboard(results),
        disable_web_page_preview=True,
    )


def render_results(query: str, results: list[dict[str, Any]]) -> str:
    """Numbered release list: kind icon, full title (linked to the topic),
    size and seeders. The numbers match the keyboard buttons."""
    lines = [t("rt_search.header", query=_esc(query), n=len(results)), ""]
    for n, r in enumerate(results, start=1):
        title = str(r.get("title") or "?")
        if len(title) > _TITLE_LIMIT:
            title = title[: _TITLE_LIMIT - 1] + "…"
        seeders = r.get("seeders")
        lines.append(
            t(
                "rt_search.item",
                n=n,
                icon=kind_icon(release_kind(r)),
                url=_esc(
                    str(r.get("url") or "")
                    or f"https://rutracker.org/forum/viewtopic.php?t={r['topic_id']}"
                ),
                title=_esc(title),
                size=release_size_label(r),
                seeders=seeders if isinstance(seeders, int) else 0,
            )
        )
    return "\n".join(lines)


__all__ = ["render_results", "router"]
