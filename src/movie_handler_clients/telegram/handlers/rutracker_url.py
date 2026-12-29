"""Handle a pasted rutracker.org topic URL or magnet link.

The user drops a link like ``https://rutracker.org/forum/viewtopic.php?t=6843582``
mid-chat. We fetch the topic title via ``rutracker-torrent-mcp.get_topic_info``,
clean it down to a ``Name (Year)`` form, run a metadata search, and surface:

- a single candidate → one preview message + ``tdl:`` confirm button (with imdb)
- several candidates → buttons «Это X» / «Это Y» / «Скачать без привязки»
- no candidates    → preview + ``tdl:`` confirm with empty imdb (rt-only id)

A pick from the direct tracker search (``rtp:<topic_id>``, see
``rutracker_search``) enters the same lookup, as if its link were pasted.

A magnet link, alone or together with the topic URL, is registered with the
MCP first: it holds the hash and the title, so the forum is not needed.

Every confirm button carries the media kind. It is read off the release
itself (title markers such as «Сезон: 1», the forum name) and reconciled
with the matched card; the message shows it and offers to change it, and
when nothing tells — an unlinked release from an unhelpful forum — the
user is asked to pick movie / series / cartoon instead of the bot
silently filing a series under movies.

The actual .torrent fetch and rtorrent push happens in
``details.on_torrent_confirm`` (callback ``tdl:``); this module only wedges
the URL flow into the search → preview pipeline. The composite media id
(``rt-<topic_id>``) is computed downstream at insert time, so nothing about
imdb-vs-no-imdb leaks into ``state_db``.
"""

from __future__ import annotations

import re
from typing import Any

import structlog
from aiogram import F, Router
from aiogram.types import CallbackQuery, InaccessibleMessage, Message, User

from ...core.i18n import t
from ...core.mcp_client import MCPClientError, MovieMetadataMCPClient
from ...core.media_kind import Kind, as_kind, detect_kind, kind_label, resolve_kind
from ...core.torrent_client import RutrackerTorrentMCPClient, topic_url
from ..challenge import maybe_handle_challenge
from ..keyboards import (
    kind_choice_keyboard,
    rutracker_url_candidates_keyboard,
    torrent_confirm_keyboard,
)
from ..movie_meta_cache import MovieMetaCache
from ..title_cache import TitleCache

router = Router(name="rutracker_url")
log = structlog.get_logger(__name__)


_RUTRACKER_URL_RE = re.compile(
    r"https?://rutracker\.(?:org|net|nl)/forum/viewtopic\.php\?(?:[^\s]*&)?t=(\d+)",
    re.IGNORECASE,
)
_MAGNET_RE = re.compile(r"magnet:\?\S*xt=urn:btih:\S+", re.IGNORECASE)
# Matches the leading "Russian / English" pair that rutracker uploaders
# use almost universally. We keep only the part before the slash for the
# display title; both halves are kept for the metadata-search query.
_TITLE_SPLIT_RE = re.compile(r"\s+/\s+")
# Year sits inside the technical-tag bracket: «… [2024, США, фантастика, …]».
_YEAR_BRACKET_RE = re.compile(r"\[\s*(\d{4})\b")
_YEAR_BARE_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
# Trailing technical tags in parens or brackets — strip them off the
# display title.
_TRAIL_TECHNICAL_RE = re.compile(r"\s*[\[(].*$")

# Cap — Telegram inline keyboard rows + callback_data length both push
# back if we get greedy. 3 candidates + the unlink row = 4 buttons.
_MAX_CANDIDATES = 3


def detect_rutracker_topic_url(text: str) -> int | None:
    """Return the topic id if `text` *is* (or just contains) a rutracker
    topic URL; otherwise None."""
    m = _RUTRACKER_URL_RE.search(text or "")
    return int(m.group(1)) if m else None


def detect_magnet(text: str) -> str | None:
    m = _MAGNET_RE.search(text or "")
    return m.group(0) if m else None


@router.message(F.text.regexp(_MAGNET_RE, mode="search"))
@router.message(F.text.regexp(_RUTRACKER_URL_RE, mode="search"))
async def on_rutracker_url(
    message: Message,
    torrent: RutrackerTorrentMCPClient | None,
    mcp: MovieMetadataMCPClient,
    title_cache: TitleCache,
    movie_meta_cache: MovieMetaCache,
    admin_user_ids: set[int],
) -> None:
    text = message.text or ""
    topic_id = detect_rutracker_topic_url(text)
    magnet = detect_magnet(text)
    if topic_id is None and magnet is None:
        return  # filter said yes, regex says no — nothing to do
    tg_user_id = message.from_user.id if message.from_user else None
    await run_topic_lookup(
        message,
        topic_id,
        tg_user_id,
        torrent,
        mcp,
        title_cache,
        movie_meta_cache,
        admin_user_ids,
        requester=message.from_user,
        magnet=magnet,
    )


async def run_topic_lookup(
    target: Message,
    topic_id: int | None,
    tg_user_id: int | None,
    torrent: RutrackerTorrentMCPClient | None,
    mcp: MovieMetadataMCPClient,
    title_cache: TitleCache,
    movie_meta_cache: MovieMetaCache,
    admin_user_ids: set[int],
    requester: User | None = None,
    magnet: str | None = None,
) -> None:
    """Topic → candidates → confirm buttons, answering below ``target``.

    With ``magnet`` the topic id is optional: the MCP names the topic.

    Split out of the handler so a challenge hand-off can replay it from
    the «Проверку прошёл» button, which arrives as a callback query on a
    different message than the pasted link.
    """
    if torrent is None:
        await target.answer(t("stub.download"))
        return

    pending = await target.answer(t("rt_url.fetching"))

    try:
        if magnet is not None:
            topic_payload = await torrent.register_magnet(magnet, topic_id, tg_user_id=tg_user_id)
        elif topic_id is not None:
            topic_payload = await torrent.get_topic_info(topic_id, tg_user_id=tg_user_id)
        else:
            raise ValueError("topic_id or magnet is required")
    except MCPClientError as exc:
        log.warning("rt_url.topic_failed", error=str(exc))
        await pending.edit_text(t("rt_url.topic_failed", detail=str(exc)))
        return

    if err := topic_payload.get("error"):
        if isinstance(err, dict) and err.get("code") == "topic_not_indexed":
            await pending.edit_text(t("rt_url.not_indexed"))
            return
        if not await maybe_handle_challenge(
            pending,
            err,
            tg_user_id,
            admin_user_ids,
            edit=True,
            requester=requester,
            retry=lambda new_cq: _retry_topic_lookup(
                new_cq,
                topic_id,
                torrent,
                mcp,
                title_cache,
                movie_meta_cache,
                admin_user_ids,
                magnet,
            ),
        ):
            await pending.edit_text(t("rt_url.topic_failed", detail=_err_msg(err)))
        return

    topic = topic_payload.get("topic") or {}
    raw_title = str(topic.get("title") or "")
    if topic_id is None:
        topic_id = topic.get("topic_id")
    if not raw_title or not isinstance(topic_id, int):
        await pending.edit_text(t("rt_url.topic_failed", detail="empty title"))
        return

    display_title, search_title, year = _clean_topic_title(raw_title)
    forum_name = topic.get("forum_name")
    detected = detect_kind(raw_title, forum_name if isinstance(forum_name, str) else None)
    # The unlinked download has no imdb id to key the caches on: stash the
    # cleaned title under ``rt-<topic_id>`` so the `tdl:` confirm can store
    # «Название (год)» instead of the raw .torrent name.
    title_cache.put(f"rt-{topic_id}", display_title, year, detected)

    candidates = await _find_candidates(mcp, search_title, year, tg_user_id=tg_user_id)
    # Pre-populate caches so the downstream `tdl:` confirm picks up the
    # right kind/poster without re-fetching.
    for c in candidates:
        imdb = str(c.get("imdb_id") or "")
        if not imdb:
            continue
        # Preserve cartoon → cartoon and series → series; anything else
        # (None, unknown) falls back to movie. The previous logic
        # downgraded cartoon to movie, which then defeated the per-kind
        # routing on rtorrent-mcp and the media-watch episode-suffix
        # detection.
        title_cache.put(
            imdb,
            str(c.get("title") or ""),
            int(c["year"]) if isinstance(c.get("year"), int) else None,
            as_kind(c.get("kind")) or "movie",
        )
        movie_meta_cache.put(
            imdb,
            description=str(c.get("description") or ""),
            poster_url=str(c.get("poster_url") or ""),
            tmdb_id=c.get("tmdb_id"),
        )

    display_year = f" ({year})" if year else ""
    pretty_title = f"{display_title}{display_year}"

    if len(candidates) == 1:
        only = candidates[0]
        imdb_id = str(only.get("imdb_id") or "")
        kind = resolve_kind(detected, as_kind(only.get("kind")) or "movie")
        await pending.edit_text(
            _confirm_text(pretty_title, topic_id) + _kind_line(kind),
            parse_mode="HTML",
            reply_markup=torrent_confirm_keyboard(
                topic_id, imdb_id, kind=kind, allow_kind_change=True
            ),
            disable_web_page_preview=True,
        )
        return

    if not candidates:
        # Nothing in the metadata sources: the release is all we have.
        # A recognised kind gets a one-tap confirm (plus «Изменить тип»);
        # an unrecognised one is asked for outright.
        await pending.edit_text(
            t("rt_url.no_match_header", title=_esc(pretty_title)) + _kind_line(detected),
            parse_mode="HTML",
            reply_markup=(
                torrent_confirm_keyboard(topic_id, "", kind=detected, allow_kind_change=True)
                if detected
                else kind_choice_keyboard(topic_id, "")
            ),
            disable_web_page_preview=True,
        )
        return

    await pending.edit_text(
        t("rt_url.candidates_header", title=_esc(pretty_title))
        + (_kind_line(detected) if detected else ""),
        parse_mode="HTML",
        reply_markup=rutracker_url_candidates_keyboard(
            topic_id, candidates, detected_kind=detected
        ),
        disable_web_page_preview=True,
    )


def _kind_line(kind: Kind | None) -> str:
    """Trailing «Тип: 📺 сериал» paragraph, or the ask-to-pick prompt."""
    if kind is None:
        return "\n\n" + t("download.kind_ask_line")
    return "\n\n" + t("download.kind_line", kind=kind_label(kind))


@router.callback_query(F.data.startswith("rtp:"))
async def on_search_pick(
    cq: CallbackQuery,
    torrent: RutrackerTorrentMCPClient | None,
    mcp: MovieMetadataMCPClient,
    title_cache: TitleCache,
    movie_meta_cache: MovieMetaCache,
    admin_user_ids: set[int],
) -> None:
    """A numbered pick from the direct tracker search: `rtp:<topic_id>`.
    From here on it is a pasted topic link."""
    tail = (cq.data or "")[4:]
    if not tail.isdigit() or cq.message is None or isinstance(cq.message, InaccessibleMessage):
        await cq.answer()
        return
    await cq.answer()
    await run_topic_lookup(
        cq.message,
        int(tail),
        cq.from_user.id if cq.from_user else None,
        torrent,
        mcp,
        title_cache,
        movie_meta_cache,
        admin_user_ids,
        requester=cq.from_user,
    )


async def _retry_topic_lookup(
    cq: CallbackQuery,
    topic_id: int | None,
    torrent: RutrackerTorrentMCPClient | None,
    mcp: MovieMetadataMCPClient,
    title_cache: TitleCache,
    movie_meta_cache: MovieMetaCache,
    admin_user_ids: set[int],
    magnet: str | None = None,
) -> None:
    """Replay the lookup below ``cq.message`` on behalf of ``cq.from_user``.

    For a redirected retry (admin solved the challenge for a user) both
    point at the original requester — see `challenge.on_challenge_passed`.
    """
    await cq.answer(t("challenge.retrying"))
    if cq.message is None or isinstance(cq.message, InaccessibleMessage):
        return
    await run_topic_lookup(
        cq.message,
        topic_id,
        cq.from_user.id if cq.from_user else None,
        torrent,
        mcp,
        title_cache,
        movie_meta_cache,
        admin_user_ids,
        requester=cq.from_user,
        magnet=magnet,
    )


def _clean_topic_title(raw: str) -> tuple[str, str, int | None]:
    """Decompose the rutracker title into ``(display, search_query, year)``.

    `display` is the trimmed Russian (or first) title with no technical
    tags — what the user actually wants to see in chat.
    `search_query` keeps both Russian and English title halves (split by
    `/`) to give movie-metadata-mcp the best shot at matching.
    `year` is parsed from the ``[YYYY, …]`` bracket when present; bare
    4-digit fallback otherwise.
    """
    year: int | None = None
    m = _YEAR_BRACKET_RE.search(raw)
    if m:
        year = int(m.group(1))
    else:
        m2 = _YEAR_BARE_RE.search(raw)
        if m2:
            year = int(m2.group(1))

    body = _TRAIL_TECHNICAL_RE.sub("", raw).strip()
    if not body:
        body = raw.strip()

    parts = _TITLE_SPLIT_RE.split(body)
    display = parts[0].strip() if parts else body
    # Search with both halves joined — TMDB matches surprisingly well on
    # the bilingual blob, and it costs nothing on the API side.
    search_query = " ".join(p.strip() for p in parts if p.strip()) or display
    return display, search_query, year


async def _find_candidates(
    mcp: MovieMetadataMCPClient,
    search_query: str,
    year: int | None,
    *,
    tg_user_id: int | None,
) -> list[dict[str, Any]]:
    args: dict[str, Any] = {"title": search_query}
    if year is not None:
        args["year"] = year

    try:
        payload = await mcp.call_tool("search_movie", args, tg_user_id=tg_user_id)
    except MCPClientError as exc:
        log.warning("rt_url.search_failed", error=str(exc))
        return []
    if payload.get("error"):
        return []

    results = [r for r in (payload.get("results") or []) if r.get("imdb_id")]
    # Cheap ranking: prefer year matches, then descending by year so
    # newer releases bubble up.
    results.sort(
        key=lambda r: (
            1 if year is not None and r.get("year") == year else 0,
            r.get("year") or 0,
        ),
        reverse=True,
    )
    return results[:_MAX_CANDIDATES]


def _confirm_text(title: str, topic_id: int) -> str:
    if url := topic_url(topic_id):
        return t("download.confirm_message", title=_esc(title), url=url)
    return t("download.confirm_message_no_url", title=_esc(title))


def _esc(s: str) -> str:
    from html import escape

    return escape(s)


def _err_msg(err: object) -> str:
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or err)
    return str(err)
