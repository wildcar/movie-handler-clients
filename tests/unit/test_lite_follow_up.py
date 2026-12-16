"""Tests for the lite-copy follow-up in the completion poller
(``bot._follow_up_lite_copies``): the second message a user gets once the
browser-playable version of a download is ready, or has failed.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage

from movie_handler_clients.core.i18n import t
from movie_handler_clients.core.media_watch_client import MediaWatchError
from movie_handler_clients.core.state_db import StateDb
from movie_handler_clients.telegram import bot as bot_module
from movie_handler_clients.telegram.bot import _follow_up_lite_copies
from movie_handler_clients.telegram.handlers.status import _lite_queue_lines, on_status

OWNER_CHAT = 42
BASE = "https://v.example"


def _record(media_watch_id: str, lite_status: str = "pending", **extra: Any) -> dict[str, Any]:
    return {
        "id": media_watch_id,
        "watch_url": f"{BASE}/watch/{media_watch_id}",
        "stream_url": f"{BASE}/stream/{media_watch_id}",
        "file_path": f"/mnt/{media_watch_id}.mkv",
        "season": None,
        "episode": None,
        "lite_status": lite_status,
        "lite_mode": "encode",
        **extra,
    }


def _registered_movie(db: StateDb, lite_status: str = "pending") -> int:
    """A movie that went through registration, as ``_register_and_notify``
    leaves it."""
    user = db.upsert_telegram_user(tg_user_id=OWNER_CHAT, chat_id=OWNER_CHAT)
    dl = db.add_download(
        user_id=user.id, info_hash="cc" * 20, kind="movie", title="Movie <X>", media_id="rt-1"
    )
    db.insert_watch_records(dl.id, [_record("rt-1", lite_status)])
    db.mark_registered(dl.id)
    return dl.id


def _registered_series(db: StateDb, statuses: tuple[str, ...]) -> int:
    user = db.upsert_telegram_user(tg_user_id=OWNER_CHAT, chat_id=OWNER_CHAT)
    dl = db.add_download(
        user_id=user.id, info_hash="dd" * 20, kind="series", title="Show", media_id="rt-2"
    )
    db.insert_watch_records(
        dl.id,
        [
            _record(f"rt-2-s01e{n:02d}", status, season=1, episode=n)
            for n, status in enumerate(statuses, start=1)
        ],
    )
    db.mark_registered(dl.id)
    return dl.id


def _media_watch(records: dict[str, Any] | None) -> AsyncMock:
    """media-watch whose ``lite_status`` answers with ``records`` (``None``
    → the whole call returns ``None``, like an old server)."""
    media_watch = AsyncMock()
    media_watch.lite_status = AsyncMock(
        return_value=None
        if records is None
        else {
            "enabled": True,
            "queue_length": 0,
            "current": None,
            "worker": None,
            "records": records,
        }
    )
    return media_watch


def _bot() -> SimpleNamespace:
    return SimpleNamespace(send_message=AsyncMock())


def _texts(bot: SimpleNamespace) -> list[tuple[int, str]]:
    return [(c.args[0], c.args[1]) for c in bot.send_message.call_args_list]


async def test_ready_sends_second_message_once(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        dl_id = _registered_movie(db)
        bot = _bot()
        media_watch = _media_watch({"rt-1": {"status": "ready", "mode": "encode", "error": ""}})

        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]

        media_watch.lite_status.assert_awaited_once_with(["rt-1"])
        assert _texts(bot) == [
            (
                OWNER_CHAT,
                t("download.lite_ready", name="Movie &lt;X&gt;", url=f"{BASE}/watch/rt-1"),
            )
        ]
        assert "Версия для просмотра готова: «<b>Movie &lt;X&gt;</b>»" in _texts(bot)[0][1]
        assert [r.lite_state for r in db.list_watch_records(dl_id)] == [""]

        # Later ticks have nothing to ask and nothing to say.
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        media_watch.lite_status.assert_awaited_once()
        bot.send_message.assert_awaited_once()
    finally:
        db.close()


async def test_not_needed_counts_as_ready(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db, "running")
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "not_needed", "mode": "", "error": ""}}),
        )
        assert _texts(bot)[0][1].startswith("✅ Версия для просмотра готова")
    finally:
        db.close()


async def test_still_running_keeps_waiting(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        for status in ("pending", "running"):
            await _follow_up_lite_copies(
                bot,  # type: ignore[arg-type]
                db,
                _media_watch({"rt-1": {"status": status, "mode": "encode", "percent": 41.5}}),
            )
        bot.send_message.assert_not_awaited()
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-1"]
    finally:
        db.close()


async def test_failed_sends_failure_message_with_short_error(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        error = "ffmpeg exited with 1: <codec> " + "x" * 400 + "\nsecond line of stderr"
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "failed", "mode": "encode", "error": error}}),
        )

        ((chat, text),) = _texts(bot)
        assert chat == OWNER_CHAT
        assert text.startswith("⚠️ Не удалось подготовить версию для просмотра")
        assert "«<b>Movie &lt;X&gt;</b>»" in text
        assert "Причина: ffmpeg exited with 1: &lt;codec&gt; x" in text
        assert "second line" not in text
        assert "…" in text and len(text) < 500
        assert "Оригинал по-прежнему можно скачать" in text
        assert text.endswith(f"{BASE}/watch/rt-1")
        assert "—" not in text
        assert db.list_lite_waiting() == [] and db.list_lite_resolved() == []
    finally:
        db.close()


async def test_failed_prefers_the_servers_reason_for_people(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        info = {
            "status": "failed",
            "mode": "encode",
            "error": "dv5: Dolby Vision profile 5 has no HDR10 base layer",
            "reason": "Файл записан в Dolby Vision без слоя HDR10 (профиль 5).",
        }
        await _follow_up_lite_copies(bot, db, _media_watch({"rt-1": info}))  # type: ignore[arg-type]
        text = _texts(bot)[0][1]
        assert "Причина: Файл записан в Dolby Vision без слоя HDR10 (профиль 5)." in text
        assert "dv5:" not in text
    finally:
        db.close()


async def test_failed_without_error_text_omits_reason_line(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "failed", "mode": "encode", "error": ""}}),
        )
        text = _texts(bot)[0][1]
        assert "Причина" not in text
        assert f"{BASE}/watch/rt-1" in text
    finally:
        db.close()


async def test_deleted_record_is_dropped_silently(tmp_path: Path) -> None:
    """The server lists only records that still exist — an absent id means
    the record was deleted, so there is nothing left to announce."""
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        dl_id = _registered_movie(db)
        bot = _bot()
        await _follow_up_lite_copies(bot, db, _media_watch({}))  # type: ignore[arg-type]

        bot.send_message.assert_not_awaited()
        assert db.list_lite_waiting() == [] and db.list_lite_resolved() == []
        assert len(db.list_watch_records(dl_id)) == 1  # pruning stays the hourly sync's job
    finally:
        db.close()


async def test_old_server_keeps_waiting(tmp_path: Path) -> None:
    """``lite_status`` → ``None`` (404/503): do nothing this tick."""
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        media_watch = _media_watch(None)
        for _ in range(3):
            await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]

        assert media_watch.lite_status.await_count == 3
        bot.send_message.assert_not_awaited()
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-1"]
    finally:
        db.close()


async def test_status_request_failure_keeps_waiting_and_does_not_raise(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        media_watch = AsyncMock()
        media_watch.lite_status = AsyncMock(side_effect=MediaWatchError("boom", status=500))
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        media_watch.lite_status = AsyncMock(side_effect=RuntimeError("connection reset"))
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]

        bot.send_message.assert_not_awaited()
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-1"]
    finally:
        db.close()


async def test_no_media_watch_keeps_waiting(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        await _follow_up_lite_copies(bot, db, None)  # type: ignore[arg-type]
        bot.send_message.assert_not_awaited()
        assert len(db.list_lite_waiting()) == 1
    finally:
        db.close()


async def test_nothing_pending_never_asks_or_sends(tmp_path: Path) -> None:
    """A download whose records were playable from the start gets no
    second message, and the server is not even queried."""
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db, "ready")
        bot = _bot()
        media_watch = _media_watch({"rt-1": {"status": "ready"}})
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        media_watch.lite_status.assert_not_awaited()
        bot.send_message.assert_not_awaited()
    finally:
        db.close()


async def test_series_resolved_only_when_every_episode_is(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        # Episode 3 was playable from the start; 1 and 2 are awaited.
        _registered_series(db, ("pending", "pending", "not_needed"))
        bot = _bot()

        media_watch = _media_watch(
            {"rt-2-s01e01": {"status": "ready"}, "rt-2-s01e02": {"status": "running"}}
        )
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        media_watch.lite_status.assert_awaited_once_with(["rt-2-s01e01", "rt-2-s01e02"])
        bot.send_message.assert_not_awaited()

        # Only the episode still waiting is asked about from now on.
        media_watch = _media_watch({"rt-2-s01e02": {"status": "running"}})
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        media_watch.lite_status.assert_awaited_once_with(["rt-2-s01e02"])
        bot.send_message.assert_not_awaited()

        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-2-s01e02": {"status": "ready"}}),
        )
        assert _texts(bot) == [
            (OWNER_CHAT, t("download.lite_ready_series", name="Show", url=f"{BASE}/series/rt-2"))
        ]
        assert "Все серии «<b>Show</b>» готовы" in _texts(bot)[0][1]
    finally:
        db.close()


async def test_series_with_failures_reports_how_many(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_series(db, ("pending", "pending", "pending", "ready"))
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch(
                {
                    "rt-2-s01e01": {"status": "failed", "error": ""},
                    "rt-2-s01e02": {"status": "failed", "error": "no audio stream"},
                    "rt-2-s01e03": {"status": "ready", "error": ""},
                }
            ),
        )

        ((_, text),) = _texts(bot)
        assert text.startswith("⚠️ Не удалось подготовить версию для просмотра")
        assert "«<b>Show</b>», серий с ошибкой: 2 из 4" in text
        assert "Причина: no audio stream" in text
        assert text.endswith(f"{BASE}/series/rt-2")
    finally:
        db.close()


async def test_series_episode_deleted_meanwhile_does_not_block_the_rest(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_series(db, ("pending", "pending"))
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-2-s01e02": {"status": "ready"}}),
        )
        assert [text for _, text in _texts(bot)] == [
            t("download.lite_ready_series", name="Show", url=f"{BASE}/series/rt-2")
        ]
    finally:
        db.close()


async def test_unknown_status_keeps_waiting_empty_status_stops_silently(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "paused"}}),
        )
        assert len(db.list_lite_waiting()) == 1

        await _follow_up_lite_copies(bot, db, _media_watch({"rt-1": {"status": ""}}))  # type: ignore[arg-type]
        assert db.list_lite_waiting() == [] and db.list_lite_resolved() == []
        bot.send_message.assert_not_awaited()
    finally:
        db.close()


async def test_restart_neither_loses_nor_repeats_the_message(tmp_path: Path) -> None:
    path = tmp_path / "s.sqlite"

    # Waiting state survives a restart during the encode.
    db = StateDb(path=path)
    _registered_movie(db)
    db.close()

    db = StateDb(path=path)
    waiting = db.list_lite_waiting()
    assert [r.media_watch_id for r in waiting] == ["rt-1"]
    # The bot dies right after the outcome is stored, before the message.
    db.set_lite_state(waiting[0].id, "ready")
    db.close()

    db = StateDb(path=path)
    try:
        bot = _bot()
        # After the restart the server may even be unreachable — the stored
        # outcome is enough to send the message.
        await _follow_up_lite_copies(bot, db, _media_watch(None))  # type: ignore[arg-type]
        assert [text for _, text in _texts(bot)] == [
            t("download.lite_ready", name="Movie &lt;X&gt;", url=f"{BASE}/watch/rt-1")
        ]
    finally:
        db.close()

    # And one more restart does not send it again.
    db = StateDb(path=path)
    try:
        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "ready"}}),
        )
        bot.send_message.assert_not_awaited()
    finally:
        db.close()


async def test_transient_telegram_error_retries_on_next_tick(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        network_down = TelegramNetworkError(
            method=SendMessage(chat_id=OWNER_CHAT, text="x"), message="timeout"
        )
        bot = SimpleNamespace(send_message=AsyncMock(side_effect=[network_down, None]))
        media_watch = _media_watch({"rt-1": {"status": "ready"}})

        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        assert len(db.list_lite_resolved()) == 1  # still owed

        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]
        assert bot.send_message.await_count == 2
        assert db.list_lite_resolved() == []
        media_watch.lite_status.assert_awaited_once()  # the outcome was not re-fetched
    finally:
        db.close()


async def test_permanent_telegram_error_is_not_retried(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        bot = SimpleNamespace(send_message=AsyncMock(side_effect=RuntimeError("bot was blocked")))
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "ready"}}),
        )
        assert db.list_lite_resolved() == [] and db.list_lite_waiting() == []
    finally:
        db.close()


async def test_notifying_admins_get_the_second_message_too(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        admin = db.upsert_telegram_user(tg_user_id=900, chat_id=900, is_admin=True)
        db.set_notify_downloads(admin.id, True)
        silent_admin = db.upsert_telegram_user(tg_user_id=901, chat_id=901, is_admin=True)
        assert silent_admin.notify_downloads is False

        bot = _bot()
        await _follow_up_lite_copies(
            bot,  # type: ignore[arg-type]
            db,
            _media_watch({"rt-1": {"status": "ready"}}),
        )
        sent = _texts(bot)
        assert [chat for chat, _ in sent] == [OWNER_CHAT, 900]
        assert sent[0][1] == sent[1][1]
    finally:
        db.close()


async def test_same_record_awaited_by_two_downloads_is_asked_once(tmp_path: Path) -> None:
    """Two users downloaded the same release: one id in the request, one
    message per download."""
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        _registered_movie(db)
        other = db.upsert_telegram_user(tg_user_id=77, chat_id=77)
        dl = db.add_download(
            user_id=other.id, info_hash="ee" * 20, kind="movie", title="Movie <X>", media_id="rt-1"
        )
        db.insert_watch_records(dl.id, [_record("rt-1")])
        db.mark_registered(dl.id)

        bot = _bot()
        media_watch = _media_watch({"rt-1": {"status": "ready"}})
        await _follow_up_lite_copies(bot, db, media_watch)  # type: ignore[arg-type]

        assert sorted(chat for chat, _ in _texts(bot)) == [OWNER_CHAT, 77]
    finally:
        db.close()


# ---------------------------------------------------------- /status (admins)


async def test_status_queue_lines_show_queue_and_current_job() -> None:
    media_watch = AsyncMock()
    media_watch.lite_status = AsyncMock(
        return_value={
            "enabled": True,
            "queue_length": 3,
            "current": {
                "id": "rt-1-s01e02",
                "title": "Show <S01E02>",
                "percent": 41.5,
                "fps": 47.0,
                "worker": "homepc",
                "eta_seconds": 1234,
            },
            "worker": {"name": "homepc", "last_seen": "x", "seconds_ago": 12},
            "records": {},
        }
    )
    lines = await _lite_queue_lines(media_watch)
    media_watch.lite_status.assert_awaited_once_with()
    assert lines == [
        t("status.lite_queue", n=3),
        t(
            "status.lite_current_worker",
            title="Show &lt;S01E02&gt;",
            percent="42",
            worker="homepc",
        ),
    ]


async def test_status_queue_lines_empty_queue() -> None:
    media_watch = AsyncMock()
    media_watch.lite_status = AsyncMock(
        return_value={
            "enabled": True,
            "queue_length": 0,
            "current": None,
            "worker": None,
            "records": {},
        }
    )
    assert await _lite_queue_lines(media_watch) == [t("status.lite_queue_empty")]


async def test_status_queue_lines_skipped_when_feature_absent() -> None:
    assert await _lite_queue_lines(None) == []

    old_server = AsyncMock()
    old_server.lite_status = AsyncMock(return_value=None)
    assert await _lite_queue_lines(old_server) == []

    broken = AsyncMock()
    broken.lite_status = AsyncMock(side_effect=MediaWatchError("boom", status=500))
    assert await _lite_queue_lines(broken) == []

    disabled = AsyncMock()
    disabled.lite_status = AsyncMock(return_value={"enabled": False, "records": {}})
    assert await _lite_queue_lines(disabled) == []


async def test_status_appends_queue_lines_for_admins_only(tmp_path: Path) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        media_watch = AsyncMock()
        media_watch.lite_status = AsyncMock(
            return_value={"enabled": True, "queue_length": 2, "current": None, "records": {}}
        )

        async def status_text(tg_user_id: int) -> str:
            message = SimpleNamespace(from_user=SimpleNamespace(id=tg_user_id), answer=AsyncMock())
            await on_status(
                message,  # type: ignore[arg-type]
                AsyncMock(),
                None,
                db,
                media_watch=media_watch,
                admin_user_ids={900},
            )
            return str(message.answer.call_args.args[0])

        assert await status_text(900) == (
            t("status.no_downloads") + "\n\n" + t("status.lite_queue", n=2)
        )
        assert await status_text(42) == t("status.no_downloads")
        media_watch.lite_status.assert_awaited_once()
    finally:
        db.close()


# ------------------------------------------------------------------ poll loop


async def test_poll_loop_follows_up_every_tick_and_survives_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        ticks = 0
        three_ticks = asyncio.Event()

        async def exploding_follow_up(*_args: Any) -> None:
            nonlocal ticks
            ticks += 1
            if ticks >= 3:
                three_ticks.set()
            raise RuntimeError("lite follow-up blew up")

        monkeypatch.setattr(bot_module, "_POLL_INTERVAL", 0)
        monkeypatch.setattr(bot_module, "_follow_up_lite_copies", exploding_follow_up)

        task = asyncio.create_task(
            bot_module._poll_completions(_bot(), None, None, db, None)  # type: ignore[arg-type]
        )
        try:
            await asyncio.wait_for(three_ticks.wait(), timeout=5)
            assert not task.done()
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    finally:
        db.close()
