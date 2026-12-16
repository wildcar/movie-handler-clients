"""Telegram bot entrypoint (aiogram 3.x, long-polling, single process)."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from html import escape as _esc
from typing import Any
from urllib.parse import urlparse

import structlog
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import BotCommand, BotCommandScopeChat

from ..core.config import Settings, get_settings
from ..core.i18n import t
from ..core.logging_conf import configure_logging
from ..core.mcp_client import MovieMetadataMCPClient
from ..core.media_watch_client import MediaWatchClient, MediaWatchError
from ..core.rtorrent_client import RtorrentMCPClient
from ..core.state_db import (
    LITE_PENDING_STATUSES,
    MAX_REGISTER_ATTEMPTS,
    Download,
    DownloadWithUser,
    Identity,
    LiteOutcome,
    StateDb,
    WatchRecord,
)
from ..core.torrent_client import RutrackerTorrentMCPClient
from ..core.traffic_log import TrafficLog
from ..core.trailer_client import MovieTrailerMCPClient
from ..core.yt_dlp_client import YtDlpMCPClient
from .challenge import router as challenge_router
from .handlers import admin as admin_handler
from .handlers import details as details_handler
from .handlers import list as list_handler
from .handlers import rutracker_search as rutracker_search_handler
from .handlers import rutracker_url as rutracker_url_handler
from .handlers import search as search_handler
from .handlers import status as status_handler
from .handlers import torrents as torrents_handler
from .handlers import whoami as whoami_handler
from .handlers import youtube_url as youtube_url_handler
from .movie_meta_cache import MovieMetaCache
from .search_cache import SearchCache
from .title_cache import TitleCache
from .torrent_cache import TorrentCache
from .trailer_cache import TrailerCache
from .ydl_cache import YtDlpCache

log = structlog.get_logger(__name__)


_POLL_INTERVAL = 60  # seconds between completion checks
_PRUNE_INTERVAL_TICKS = 60  # one prune per ~hour, ridden along with the poller
_LITE_ERROR_MAX_CHARS = 200  # server error text shown in the follow-up message

# Telegram failures worth another try on the next tick. Anything else
# (bot blocked, chat gone, bad markup) will not get better by waiting.
_TRANSIENT_SEND_ERRORS = (TelegramNetworkError, TelegramRetryAfter, TelegramServerError)


async def _poll_completions(
    bot: Bot,
    rtorrent: RtorrentMCPClient | None,
    yt_dlp: YtDlpMCPClient | None,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
) -> None:
    """Background task: pick up completed downloads, register them with
    media-watch-web, and notify the user with the resulting watch link(s).
    Persistent across restarts via state_db. Dispatches per row by
    ``download.source`` — yt-dlp tasks go through ``yt-dlp-mcp``,
    everything else through rtorrent.

    Every tick also follows up on lite copies: records whose
    browser-playable version was still being prepared at registration
    are checked against media-watch-web, and once every awaited record
    of a download is resolved the user gets a second message.

    Once an hour the same loop also runs a prune pass: pulls the list
    of live record ids from media-watch-web and drops any local
    ``watch_records`` (and their owning ``downloads``) that aren't on
    the server anymore, so files deleted from disk fall out of /list."""
    tick = 0
    while True:
        await asyncio.sleep(_POLL_INTERVAL)
        tick += 1
        try:
            pending = state_db.list_pending()
        except Exception as exc:
            log.warning("poll.list_pending_failed", error=str(exc))
            continue
        for entry in pending:
            try:
                await _process_one(bot, rtorrent, yt_dlp, state_db, media_watch, entry)
            except Exception as exc:
                log.exception("poll.process_failed", hash=entry.download.info_hash, error=str(exc))

        try:
            await _follow_up_lite_copies(bot, state_db, media_watch)
        except Exception as exc:
            log.exception("poll.lite_failed", error=str(exc))

        if media_watch is not None and tick % _PRUNE_INTERVAL_TICKS == 0:
            try:
                live_ids = await media_watch.list_record_ids()
                removed = state_db.prune_missing_watch_records(live_ids)
                if removed:
                    log.info("poll.prune", removed=removed, live=len(live_ids))
            except Exception as exc:
                log.warning("poll.prune_failed", error=str(exc))


async def _process_one(
    bot: Bot,
    rtorrent: RtorrentMCPClient | None,
    yt_dlp: YtDlpMCPClient | None,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
    entry: DownloadWithUser,
) -> None:
    dl = entry.download
    if dl.source == "yt-dlp":
        if yt_dlp is None:
            return  # poller can't talk to the MCP, leave the row pending
        await _process_ytdlp(bot, yt_dlp, state_db, media_watch, entry)
    else:
        if rtorrent is None:
            return
        await _process_rtorrent(bot, rtorrent, state_db, media_watch, entry)


async def _process_rtorrent(
    bot: Bot,
    rtorrent: RtorrentMCPClient,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
    entry: DownloadWithUser,
) -> None:
    dl = entry.download
    try:
        payload = await rtorrent.get_download_status(dl.info_hash)
    except Exception as exc:
        log.warning("poll.rtorrent_failed", hash=dl.info_hash, error=str(exc))
        return

    if err := payload.get("error"):
        code = (err or {}).get("code") if isinstance(err, dict) else None
        if code == "not_found":
            state_db.mark_cancelled(dl.info_hash, "rtorrent reports not_found")
        return

    rt_dl = payload.get("download") or {}
    if rt_dl.get("state") != "complete":
        return

    # Prefer ``base_path`` (the actual content path — file for single-file
    # torrents, folder for multi-file) over ``directory`` (the shared
    # download dir). Falling back to ``directory`` would point the
    # registration at /mnt/.../Movie/ for *every* single-file torrent
    # and our scanner would always pick the same largest file there.
    payload_path = str(rt_dl.get("base_path") or "").strip()
    if not payload_path:
        payload_path = str(rt_dl.get("directory") or "").strip()
    if not payload_path:
        log.warning("poll.no_payload_path", hash=dl.info_hash)
        return

    rt_name = str(rt_dl.get("name") or "").strip()
    await _register_and_notify(bot, state_db, media_watch, entry, payload_path, rt_name=rt_name)


async def _process_ytdlp(
    bot: Bot,
    yt_dlp: YtDlpMCPClient,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
    entry: DownloadWithUser,
) -> None:
    """yt-dlp path. ``info_hash`` carries the task_id we got from
    ``start_download``. Status states come from yt-dlp-mcp:
    queued/running → keep polling; complete → register; failed →
    mark_cancelled."""
    dl = entry.download
    try:
        payload = await yt_dlp.get_download_status(dl.info_hash)
    except Exception as exc:
        log.warning("poll.ytdlp_failed", task_id=dl.info_hash, error=str(exc))
        return

    if err := payload.get("error"):
        code = (err or {}).get("code") if isinstance(err, dict) else None
        if code == "not_found":
            # yt-dlp-mcp lost the task (e.g. the SQLite store was wiped).
            # Without status we can't finalise; treat as cancelled.
            state_db.mark_cancelled(dl.info_hash, "yt-dlp reports not_found")
        return

    task = payload.get("task") or {}
    state = str(task.get("state") or "")
    if state in ("queued", "running"):
        return
    if state in ("failed", "cancelled"):
        msg = str(task.get("error") or f"yt-dlp state={state}")
        state_db.mark_cancelled(dl.info_hash, msg)
        return
    if state != "complete":
        log.info("poll.ytdlp_unknown_state", task_id=dl.info_hash, state=state)
        return

    output_path = str(task.get("output_path") or "").strip()
    if not output_path:
        log.warning("poll.ytdlp_no_output_path", task_id=dl.info_hash)
        return

    await _register_and_notify(bot, state_db, media_watch, entry, output_path)


async def _register_and_notify(
    bot: Bot,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
    entry: DownloadWithUser,
    payload_path: str,
    *,
    rt_name: str = "",
) -> None:
    """Shared post-completion path: try to register the file on
    media-watch-web, save the resulting watch records, send the user
    the watch link, and mark the download as registered. On
    media-watch failure we retry up to ``MAX_REGISTER_ATTEMPTS`` times
    before giving up.

    Records whose lite copy is still being prepared are saved as
    waiting; the message says so and ``_follow_up_lite_copies`` sends
    the second one when they are done."""
    dl = entry.download
    chat_id = _identity_chat_id(entry.identity)

    if media_watch is None:
        # No media-watch — fall back to a plain «closed» notification.
        name = (rt_name or dl.title or "").strip()
        msg = t("download.complete", name=_esc(name)) if name else t("download.complete_noname")
        await _safe_send(bot, chat_id, msg)
        state_db.mark_registered(dl.id)
        return

    try:
        result = await media_watch.register(
            path=payload_path,
            title=dl.title,
            kind=dl.kind,
            media_id=dl.media_id,
            description=dl.description,
            poster_url=dl.poster_url,
        )
    except MediaWatchError as exc:
        if dl.register_attempts + 1 >= MAX_REGISTER_ATTEMPTS:
            state_db.mark_register_failed(dl.id, str(exc))
            failed_msg = t(
                "download.register_failed",
                name=_esc(dl.title),
                detail=_esc(str(exc)),
            )
            await _safe_send(bot, chat_id, failed_msg)
            state_db.record_notification(
                user_id=dl.user_id,
                download_id=dl.id,
                platform="telegram",
                status="sent",
            )
        else:
            state_db.mark_pending_register(dl.id, str(exc))
            log.info(
                "poll.register_retry_scheduled",
                hash=dl.info_hash,
                attempts=dl.register_attempts + 1,
            )
        return

    records = result.get("records") or []
    warnings = result.get("warnings") or []
    if warnings:
        log.info("media_watch.warnings", hash=dl.info_hash, warnings=warnings)

    saved = state_db.insert_watch_records(dl.id, records)
    state_db.mark_registered(dl.id)

    msg = _format_completion_message(dl, saved)
    await _safe_send(bot, chat_id, msg)
    state_db.record_notification(
        user_id=dl.user_id,
        download_id=dl.id,
        platform="telegram",
        status="sent",
    )

    # Fan-out to admins who toggled `notify_downloads` on. The downloader
    # himself is not double-notified — he already got the watch link
    # message above.
    await _notify_admins_of_download(bot, state_db, entry, saved)


async def _notify_admins_of_download(
    bot: Bot,
    state_db: StateDb,
    entry: DownloadWithUser,
    watch_records: list[WatchRecord],
) -> None:
    if not watch_records:
        return
    dl = entry.download
    admin_chats = _notifying_admin_chats(state_db, dl)
    if not admin_chats:
        return

    user_label = (
        (entry.identity.meta or {}).get("first_name")
        if isinstance(entry.identity.meta, dict)
        else None
    )
    user_label = user_label or entry.identity.external_id
    first = watch_records[0]
    if dl.kind == "series" and len(watch_records) > 1:
        # Series → link to the series index page on media-watch-web.
        admin_msg = t(
            "admin.user_downloaded_series",
            user=_esc(str(user_label)),
            title=_esc(dl.title or "—"),
            url=_series_index_url(dl, first.watch_url),
        )
    else:
        title = dl.title or ""
        if title:
            admin_msg = t(
                "admin.user_downloaded_movie",
                user=_esc(str(user_label)),
                title=_esc(title),
                url=first.watch_url,
            )
        else:
            admin_msg = t(
                "admin.user_downloaded_noname",
                user=_esc(str(user_label)),
                url=first.watch_url,
            )
    # These admins get the follow-up message too, so tell them it is coming.
    admin_msg = _with_lite_note(admin_msg, watch_records)

    for chat_id in admin_chats:
        await _safe_send(bot, chat_id, admin_msg)


def _notifying_admin_chats(state_db: StateDb, dl: Download) -> list[int]:
    """Chats of the admins who opted into download notifications, minus
    the downloader — he gets the owner's copy of every message."""
    chats: list[int] = []
    for admin_user, admin_identity in state_db.list_notifying_admins():
        if admin_user.id == dl.user_id:
            continue
        chat_id = _identity_chat_id(admin_identity)
        if chat_id is not None:
            chats.append(chat_id)
    return chats


def _identity_chat_id(identity: Identity) -> int | None:
    chat = identity.chat_id or identity.external_id
    try:
        return int(chat) if chat is not None else None
    except ValueError:
        return None


def _series_index_url(dl: Download, sample_watch_url: str) -> str:
    """Series index page on media-watch-web — same host as any episode's
    watch URL, keyed by the parent ``media_id``."""
    parsed = urlparse(sample_watch_url)
    base = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    return f"{base}/series/{dl.media_id}"


def _with_lite_note(text: str, watch_records: list[WatchRecord]) -> str:
    """Append the «browser version is still being prepared» line when at
    least one record waits for its lite copy; otherwise return ``text``
    unchanged."""
    if any(r.lite_state == "waiting" for r in watch_records):
        return text + "\n\n" + t("download.lite_pending_note")
    return text


def _format_completion_message(dl: Download, watch_records: list[WatchRecord]) -> str:
    return _with_lite_note(_format_completion_body(dl, watch_records), watch_records)


def _format_completion_body(dl: Download, watch_records: list[WatchRecord]) -> str:
    if not watch_records:
        return t("download.complete", name=_esc(dl.title))
    if dl.kind == "series" and len(watch_records) > 1:
        lines = [t("download.complete_episodes_header", name=_esc(dl.title), n=len(watch_records))]
        for r in watch_records:
            if r.season is not None and r.episode is not None:
                lines.append(
                    t(
                        "download.complete_episode_line",
                        season=r.season,
                        episode=r.episode,
                        url=r.watch_url,
                    )
                )
            else:
                lines.append(t("download.complete_extra_line", url=r.watch_url))
        return "\n".join(lines)
    return t("download.complete_with_link", name=_esc(dl.title), url=watch_records[0].watch_url)


async def _follow_up_lite_copies(
    bot: Bot,
    state_db: StateDb,
    media_watch: MediaWatchClient | None,
) -> None:
    """One poller tick of lite-copy bookkeeping.

    Phase 1 asks media-watch-web about every record still waiting and
    stores the outcome per record. Phase 2 sends one follow-up message
    per download whose awaited records are all resolved, then stops
    tracking it. Both phases read their work from SQLite, so a restart
    between them (or in the middle of a long encode) loses nothing, and
    the tracking is cleared right after the owner's message is out, so
    the message is not repeated.

    A server without the endpoint (``lite_status`` → ``None``) or a
    failed request leaves everything waiting for the next tick."""
    waiting = state_db.list_lite_waiting()
    if waiting and media_watch is not None:
        try:
            status = await media_watch.lite_status([r.media_watch_id for r in waiting])
        except Exception as exc:
            log.warning("poll.lite_status_failed", waiting=len(waiting), error=str(exc))
            status = None
        if status is not None:
            _resolve_lite_records(state_db, waiting, status.get("records") or {})

    for outcome in state_db.list_lite_resolved():
        try:
            await _send_lite_follow_up(bot, state_db, outcome)
        except Exception as exc:
            log.exception("poll.lite_notify_failed", download=outcome.download.id, error=str(exc))


def _resolve_lite_records(
    state_db: StateDb,
    waiting: list[WatchRecord],
    records: dict[str, Any],
) -> None:
    for rec in waiting:
        info = records.get(rec.media_watch_id)
        if info is None:
            # Deleted on media-watch — nothing left to announce.
            state_db.set_lite_state(rec.id, "")
            continue
        if not isinstance(info, dict):
            continue
        status = str(info.get("status") or "")
        if status in LITE_PENDING_STATUSES:
            continue
        if status in ("ready", "not_needed"):
            state_db.set_lite_state(rec.id, "ready")
        elif status == "failed":
            # `reason` is the server's wording for people; `error` is the
            # technical message (ffmpeg output), kept as a fallback for
            # servers that do not send a reason.
            why = str(info.get("reason") or info.get("error") or "")
            state_db.set_lite_state(rec.id, "failed", why[:1000])
        elif status == "":
            # The server no longer tracks a lite copy for this record (the
            # feature was switched off) — nothing will ever become ready.
            state_db.set_lite_state(rec.id, "")
        else:
            # A status this bot version does not know: keep waiting rather
            # than drop the promised message.
            log.debug("poll.lite_unknown_status", record=rec.media_watch_id, status=status)


async def _send_lite_follow_up(bot: Bot, state_db: StateDb, outcome: LiteOutcome) -> None:
    """Second message for one download — to the owner and to the admins
    who follow everyone's downloads, i.e. whoever got the first one."""
    dl = outcome.download
    text = _format_lite_message(dl, outcome.records)
    owner_chat = _identity_chat_id(outcome.identity)
    if owner_chat is None:
        log.warning("notify.no_chat_id")
    else:
        try:
            await bot.send_message(
                owner_chat, text, parse_mode="HTML", disable_web_page_preview=False
            )
        except _TRANSIENT_SEND_ERRORS as exc:
            # Leave the rows resolved-but-unannounced: the next tick retries.
            log.warning("notify.lite_retry_later", chat=owner_chat, error=str(exc))
            return
        except Exception as exc:
            log.warning("notify.failed", chat=owner_chat, error=str(exc))

    failed = any(r.lite_state == "failed" for r in outcome.records)
    state_db.clear_lite(dl.id)
    state_db.record_notification(
        user_id=dl.user_id,
        download_id=dl.id,
        platform="telegram",
        status="lite_failed" if failed else "lite_ready",
    )
    for chat_id in _notifying_admin_chats(state_db, dl):
        await _safe_send(bot, chat_id, text)


def _format_lite_message(dl: Download, records: list[WatchRecord]) -> str:
    """Text of the follow-up message. ``records`` is every watch record
    of the download; the ones marked ``ready`` / ``failed`` are those the
    first message promised news about."""
    resolved = [r for r in records if r.lite_state in ("ready", "failed")]
    failed = [r for r in resolved if r.lite_state == "failed"]
    name = _esc(dl.title)
    is_series = dl.kind == "series" and len(records) > 1
    if is_series:
        url = _series_index_url(dl, records[0].watch_url)
    else:
        url = (failed or resolved or records)[0].watch_url

    if not failed:
        return t(
            "download.lite_ready_series" if is_series else "download.lite_ready", name=name, url=url
        )

    if is_series:
        lines = [
            t("download.lite_failed_series", name=name, failed=len(failed), total=len(records))
        ]
    else:
        lines = [t("download.lite_failed", name=name)]
    detail = next((e for e in (_shorten_error(r.lite_error) for r in failed) if e), "")
    if detail:
        lines.append(t("download.lite_failed_reason", detail=_esc(detail)))
    lines.append(t("download.lite_failed_hint", url=url))
    return "\n".join(lines)


def _shorten_error(error: str) -> str:
    """First non-empty line of a server error, whitespace collapsed and
    capped — ffmpeg stderr does not belong in a chat message."""
    line = next((ln for ln in (" ".join(raw.split()) for raw in error.splitlines()) if ln), "")
    if len(line) > _LITE_ERROR_MAX_CHARS:
        return line[: _LITE_ERROR_MAX_CHARS - 1].rstrip() + "…"
    return line


async def _safe_send(bot: Bot, chat_id: int | None, text: str) -> None:
    if chat_id is None:
        log.warning("notify.no_chat_id")
        return
    try:
        await bot.send_message(chat_id, text, parse_mode="HTML", disable_web_page_preview=False)
    except Exception as exc:
        log.warning("notify.failed", chat=chat_id, error=str(exc))


async def _run(settings: Settings) -> None:
    async with AsyncExitStack() as stack:
        traffic = TrafficLog(settings.log_db_path, ttl_days=settings.log_ttl_days)
        await traffic.open()
        stack.push_async_callback(traffic.close)

        state_db = StateDb(path=settings.state_db_path)
        stack.callback(state_db.close)

        # Every MCP client is self-healing: an unreachable server at startup
        # is logged but never fatal — the client begins disconnected and a
        # background supervisor (wired below, once the bot can notify admins)
        # keeps retrying. So construction here can't fail on connectivity.
        mcp = await stack.enter_async_context(
            MovieMetadataMCPClient(
                url=settings.movie_metadata_mcp_url,
                auth_token=settings.mcp_auth_token,
                traffic_log=traffic,
                name="Поиск фильмов (metadata)",
            )
        )
        # Trailer MCP is optional — if it's down or not reachable, the bot
        # keeps running and the trailer button falls back to the stub.
        trailer = await stack.enter_async_context(
            MovieTrailerMCPClient(
                url=settings.movie_trailer_mcp_url,
                auth_token=settings.mcp_auth_token,
                traffic_log=traffic,
                name="Трейлеры",
            )
        )

        # Torrent MCP is also optional — same degradation story.
        torrent = await stack.enter_async_context(
            RutrackerTorrentMCPClient(
                url=settings.rutracker_torrent_mcp_url,
                auth_token=settings.mcp_auth_token,
                traffic_log=traffic,
                name="Поиск раздач (rutracker)",
            )
        )

        # rtorrent MCP is opt-in: the URL defaults to None. When set, the
        # download flow pushes the .torrent straight to the media server;
        # when unset, we fall back to sending the file to the user as a
        # Telegram document. When set but currently unreachable, the client
        # self-heals and the same fallback applies until it reconnects.
        rtorrent: RtorrentMCPClient | None = None
        if settings.rtorrent_mcp_url:
            rtorrent = await stack.enter_async_context(
                RtorrentMCPClient(
                    url=settings.rtorrent_mcp_url,
                    auth_token=settings.mcp_auth_token,
                    traffic_log=traffic,
                    name="Сервер закачек (rtorrent)",
                )
            )

        # yt-dlp MCP — opt-in. When unset, pasted YouTube/Vimeo/Twitch
        # URLs land on «ссылка не распознана».
        yt_dlp: YtDlpMCPClient | None = None
        if settings.yt_dlp_mcp_url:
            yt_dlp = await stack.enter_async_context(
                YtDlpMCPClient(
                    url=settings.yt_dlp_mcp_url,
                    auth_token=settings.mcp_auth_token,
                    traffic_log=traffic,
                    name="Загрузчик видео (yt-dlp)",
                )
            )

        # media-watch-web is opt-in too: when both URL and token are set
        # we register completed downloads there and hand the user a
        # watch link; when not configured, we keep the old "download
        # finished" notification flow.
        media_watch: MediaWatchClient | None = None
        if settings.media_watch_base_url and settings.media_watch_api_token:
            try:
                media_watch = await stack.enter_async_context(
                    MediaWatchClient(
                        base_url=settings.media_watch_base_url,
                        api_token=settings.media_watch_api_token,
                    )
                )
            except (Exception, BaseExceptionGroup) as exc:
                log.warning(
                    "media_watch.unavailable",
                    url=settings.media_watch_base_url,
                    error=str(exc),
                )

        bot = Bot(token=settings.telegram_bot_token)
        stack.push_async_callback(bot.session.close)

        admin_user_ids = settings.admin_user_ids()

        # Self-healing wiring: now that the bot exists we can give every MCP
        # client a notifier (pings admins when a server drops and when it
        # recovers) and start its background reconnect supervisor. The
        # supervisors are torn down by each client's __aexit__ on shutdown.
        async def _notify_admins_mcp(event: str, name: str) -> None:
            text = t("admin.mcp_down" if event == "down" else "admin.mcp_up", name=name)
            for admin_id in admin_user_ids:
                await _safe_send(bot, admin_id, text)

        for client in (mcp, trailer, torrent, rtorrent, yt_dlp):
            if client is None:
                continue
            client.set_notifier(_notify_admins_mcp)
            client.start_supervisor()

        # aiogram injects any kwargs we pass to the Dispatcher constructor
        # into handlers that declare matching parameter names.
        dp = Dispatcher(
            mcp=mcp,
            trailer=trailer,
            torrent=torrent,
            rtorrent=rtorrent,
            yt_dlp=yt_dlp,
            search_cache=SearchCache(),
            title_cache=TitleCache(),
            torrent_cache=TorrentCache(),
            trailer_cache=TrailerCache(),
            movie_meta_cache=MovieMetaCache(),
            ydl_cache=YtDlpCache(),
            state_db=state_db,
            admin_user_ids=admin_user_ids,
            media_watch=media_watch,
        )
        # Challenge first: its «Проверку прошёл» callback replays whatever
        # the hand-off interrupted, and belongs to no feature router.
        dp.include_router(challenge_router)
        dp.include_router(status_handler.router)
        dp.include_router(torrents_handler.router)
        dp.include_router(list_handler.router)
        dp.include_router(whoami_handler.router)
        dp.include_router(admin_handler.router)
        # URL routers come *before* the search router — search matches
        # anything not starting with `/`, so a pasted URL would land there
        # as free-text. rutracker first because its filter is the
        # narrowest; youtube_url claims everything http(s) it sees and
        # would otherwise swallow rutracker links.
        dp.include_router(rutracker_url_handler.router)
        dp.include_router(youtube_url_handler.router)
        dp.include_router(search_handler.router)
        dp.include_router(rutracker_search_handler.router)
        dp.include_router(details_handler.router)

        base_commands = [
            BotCommand(command="start", description="Что я умею"),
            BotCommand(command="status", description="Прогресс закачек"),
            BotCommand(command="list", description="Медиатека"),
            BotCommand(command="torrents", description="Раздачи: удалить, обновить"),
        ]
        admin_commands = [
            *base_commands,
            BotCommand(command="notify_toggle", description="Уведомления о закачках"),
            BotCommand(command="global_list", description="Все закачки пользователей"),
        ]
        await bot.set_my_commands(base_commands)
        # Per-admin scoped menu — Telegram surfaces these only in the
        # admin's private chat with the bot. `BotCommandScopeChat`
        # accepts chat_id which equals user_id for private DMs.
        for admin_id in admin_user_ids:
            try:
                await bot.set_my_commands(
                    admin_commands,
                    scope=BotCommandScopeChat(chat_id=admin_id),
                )
            except Exception as exc:
                log.warning("admin.menu_failed", admin_id=admin_id, error=str(exc))

        log.info("bot.starting")
        if rtorrent is not None or yt_dlp is not None:
            poll_task = asyncio.create_task(
                _poll_completions(bot, rtorrent, yt_dlp, state_db, media_watch)
            )
            stack.callback(poll_task.cancel)
        await dp.start_polling(bot)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        asyncio.run(_run(settings))
    except (KeyboardInterrupt, SystemExit):
        log.info("bot.stopped")


if __name__ == "__main__":
    main()
