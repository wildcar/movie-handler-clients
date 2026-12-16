"""Tests for the completion-poll handler in bot._process_one — wires
state_db, rtorrent (mocked), and media-watch-web (mocked) together.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from movie_handler_clients.core.i18n import t
from movie_handler_clients.core.media_watch_client import MediaWatchError
from movie_handler_clients.core.state_db import MAX_REGISTER_ATTEMPTS, StateDb
from movie_handler_clients.telegram.bot import _process_one


def _make_pending(db: StateDb, *, kind: str = "movie") -> tuple[StateDb, int]:
    user = db.upsert_telegram_user(tg_user_id=42, chat_id=42)
    dl = db.add_download(
        user_id=user.id,
        info_hash="cc" * 20,
        kind=kind,
        title="Movie X",
        media_id="rt-12345",
        imdb_id="tt1",
        description="d",
        poster_url="p",
    )
    return db, dl.id


async def test_completion_registers_and_notifies(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db, dl_id = _make_pending(StateDb(path=tmp_path / "s.sqlite"))
    try:
        rtorrent = AsyncMock()
        rtorrent.get_download_status = AsyncMock(
            return_value={
                "download": {
                    "state": "complete",
                    "name": "Movie X",
                    # `directory` is the shared download dir; `base_path`
                    # is the actual file. Bot must prefer base_path so
                    # single-file torrents don't all land on the largest
                    # video file in the shared dir (real prod bug).
                    "directory": "/mnt/storage/Media/Video/Movie",
                    "base_path": "/mnt/storage/Media/Video/Movie/Movie X.mkv",
                },
                "error": None,
            }
        )
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={
                "records": [
                    {
                        "id": "tt1",
                        "watch_url": "https://v.example/watch/tt1",
                        "stream_url": "https://v.example/stream/tt1",
                        "file_path": "/mnt/storage/Media/Video/Movie/Movie X/file.mkv",
                        "season": None,
                        "episode": None,
                    }
                ],
                "warnings": [],
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())

        entry = db.list_pending()[0]
        await _process_one(bot, rtorrent, None, db, media_watch, entry)  # type: ignore[arg-type]

        media_watch.register.assert_awaited_once()
        kwargs = media_watch.register.call_args.kwargs
        assert kwargs["path"] == "/mnt/storage/Media/Video/Movie/Movie X.mkv"
        assert kwargs["kind"] == "movie"
        assert kwargs["media_id"] == "rt-12345"

        bot.send_message.assert_awaited_once()
        sent_text = bot.send_message.call_args.args[1]
        assert "https://v.example/watch/tt1" in sent_text

        download = db.get_download_by_hash("cc" * 20)
        assert download is not None and download.state == "registered"
        assert len(db.list_watch_records(dl_id)) == 1
    finally:
        db.close()


async def test_completion_register_failure_retries_then_gives_up(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db, _ = _make_pending(StateDb(path=tmp_path / "s.sqlite"))
    try:
        rtorrent = AsyncMock()
        rtorrent.get_download_status = AsyncMock(
            return_value={
                "download": {
                    "state": "complete",
                    "name": "X",
                    "directory": "/mnt/x",
                },
                "error": None,
            }
        )
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            side_effect=MediaWatchError("server angry", status=500, body={})
        )
        bot = SimpleNamespace(send_message=AsyncMock())

        for _ in range(MAX_REGISTER_ATTEMPTS):
            entry = db.list_pending()[0]
            await _process_one(bot, rtorrent, None, db, media_watch, entry)  # type: ignore[arg-type]

        download = db.get_download_by_hash("cc" * 20)
        assert download is not None and download.state == "register_failed"
        bot.send_message.assert_awaited_once()
        assert "не удалась" in bot.send_message.call_args.args[1]
    finally:
        db.close()


async def test_no_media_watch_falls_back_to_legacy_message(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db, _ = _make_pending(StateDb(path=tmp_path / "s.sqlite"))
    try:
        rtorrent = AsyncMock()
        rtorrent.get_download_status = AsyncMock(
            return_value={
                "download": {
                    "state": "complete",
                    "name": "Y",
                    "directory": "/mnt/y",
                },
                "error": None,
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())
        entry = db.list_pending()[0]
        await _process_one(bot, rtorrent, None, db, None, entry)  # type: ignore[arg-type]

        bot.send_message.assert_awaited_once()
        download = db.get_download_by_hash("cc" * 20)
        assert download is not None and download.state == "registered"
    finally:
        db.close()


async def test_ytdlp_completion_registers_via_output_path(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """yt-dlp branch: poller resolves output_path via get_download_status,
    then runs the same register-and-notify path as rtorrent."""
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        user = db.upsert_telegram_user(tg_user_id=42, chat_id=42)
        db.add_download(
            user_id=user.id,
            info_hash="task1234abcd",  # task_id, not BT info hash
            kind="movie",
            title="Veritasium video",
            media_id="yt-aBcDeFg1234",
            source="yt-dlp",
            description="d",
            poster_url="p",
        )

        yt_dlp = AsyncMock()
        yt_dlp.get_download_status = AsyncMock(
            return_value={
                "task": {
                    "task_id": "task1234abcd",
                    "state": "complete",
                    "output_path": "/mnt/storage/Media/Video/Clip/veritasium/foo.mp4",
                },
                "error": None,
            }
        )
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={
                "records": [
                    {
                        "id": "yt-aBcDeFg1234",
                        "watch_url": "https://v.example/watch/yt-aBcDeFg1234",
                        "stream_url": "https://v.example/stream/yt-aBcDeFg1234",
                        "file_path": "/mnt/storage/Media/Video/Clip/veritasium/foo.mp4",
                        "season": None,
                        "episode": None,
                    }
                ],
                "warnings": [],
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())
        entry = db.list_pending()[0]
        await _process_one(bot, None, yt_dlp, db, media_watch, entry)  # type: ignore[arg-type]

        kwargs = media_watch.register.call_args.kwargs
        assert kwargs["path"] == "/mnt/storage/Media/Video/Clip/veritasium/foo.mp4"
        assert kwargs["media_id"] == "yt-aBcDeFg1234"

        download = db.get_download_by_hash("task1234abcd")
        assert download is not None and download.state == "registered"
    finally:
        db.close()


async def test_series_completion_lists_all_episodes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db, _ = _make_pending(StateDb(path=tmp_path / "s.sqlite"), kind="series")
    try:
        rtorrent = AsyncMock()
        rtorrent.get_download_status = AsyncMock(
            return_value={
                "download": {
                    "state": "complete",
                    "name": "Show",
                    "directory": "/mnt/series/Show",
                },
                "error": None,
            }
        )
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={
                "records": [
                    {
                        "id": "tt1-s01e01",
                        "watch_url": "https://v.example/watch/tt1-s01e01",
                        "stream_url": "https://v.example/stream/tt1-s01e01",
                        "file_path": "/mnt/series/Show/E01.mkv",
                        "season": 1,
                        "episode": 1,
                    },
                    {
                        "id": "tt1-s01e02",
                        "watch_url": "https://v.example/watch/tt1-s01e02",
                        "stream_url": "https://v.example/stream/tt1-s01e02",
                        "file_path": "/mnt/series/Show/E02.mkv",
                        "season": 1,
                        "episode": 2,
                    },
                ],
                "warnings": [],
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())
        entry = db.list_pending()[0]
        await _process_one(bot, rtorrent, None, db, media_watch, entry)  # type: ignore[arg-type]

        sent_text = bot.send_message.call_args.args[1]
        assert "S01E01" in sent_text and "S01E02" in sent_text
        assert sent_text.count("https://v.example/watch/") == 2
    finally:
        db.close()


def _complete_rtorrent() -> AsyncMock:
    rtorrent = AsyncMock()
    rtorrent.get_download_status = AsyncMock(
        return_value={
            "download": {"state": "complete", "name": "Movie X", "base_path": "/mnt/x/X.mkv"},
            "error": None,
        }
    )
    return rtorrent


def _movie_record(**extra: object) -> dict[str, object]:
    return {
        "id": "rt-12345",
        "watch_url": "https://v.example/watch/rt-12345",
        "stream_url": "https://v.example/stream/rt-12345",
        "file_path": "/mnt/x/X.mkv",
        "season": None,
        "episode": None,
        **extra,
    }


async def test_completion_says_browser_version_is_still_being_prepared(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """A record whose lite copy is pending/running: the link still goes
    out at once, plus the «ещё готовится» line, and the record is stored
    as waiting for the follow-up message."""
    db, dl_id = _make_pending(StateDb(path=tmp_path / "s.sqlite"))
    try:
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={
                "records": [_movie_record(lite_status="pending", lite_mode="encode")],
                "warnings": [],
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())

        entry = db.list_pending()[0]
        await _process_one(bot, _complete_rtorrent(), None, db, media_watch, entry)  # type: ignore[arg-type]

        bot.send_message.assert_awaited_once()
        sent_text = bot.send_message.call_args.args[1]
        assert sent_text == (
            t("download.complete_with_link", name="Movie X", url="https://v.example/watch/rt-12345")
            + "\n\n"
            + t("download.lite_pending_note")
        )
        assert "ещё готовится" in sent_text and "—" not in t("download.lite_pending_note")

        download = db.get_download_by_hash("cc" * 20)
        assert download is not None and download.state == "registered"
        assert [r.lite_state for r in db.list_watch_records(dl_id)] == ["waiting"]
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-12345"]
    finally:
        db.close()


@pytest.mark.parametrize(
    "lite",
    [
        {},
        {"lite_status": ""},
        {"lite_status": "not_needed"},
        {"lite_status": "ready", "lite_mode": "remux"},
        {"lite_status": "failed"},
    ],
)
async def test_completion_message_unchanged_when_nothing_is_being_prepared(  # type: ignore[no-untyped-def]
    tmp_path, lite: dict[str, object]
) -> None:
    """Old server (no fields) or a record that needs no waiting: the
    message is exactly what it was before lite copies, nothing is tracked."""
    db, _ = _make_pending(StateDb(path=tmp_path / "s.sqlite"))
    try:
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={"records": [_movie_record(**lite)], "warnings": []}
        )
        bot = SimpleNamespace(send_message=AsyncMock())

        entry = db.list_pending()[0]
        await _process_one(bot, _complete_rtorrent(), None, db, media_watch, entry)  # type: ignore[arg-type]

        bot.send_message.assert_awaited_once()
        assert bot.send_message.call_args.args[1] == t(
            "download.complete_with_link", name="Movie X", url="https://v.example/watch/rt-12345"
        )
        assert db.list_lite_waiting() == []
    finally:
        db.close()


async def test_series_completion_notes_preparation_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db, _ = _make_pending(StateDb(path=tmp_path / "s.sqlite"), kind="series")
    try:
        media_watch = AsyncMock()
        media_watch.register = AsyncMock(
            return_value={
                "records": [
                    {
                        "id": f"rt-12345-s01e0{n}",
                        "watch_url": f"https://v.example/watch/rt-12345-s01e0{n}",
                        "stream_url": f"https://v.example/stream/rt-12345-s01e0{n}",
                        "file_path": f"/mnt/series/Show/E0{n}.mkv",
                        "season": 1,
                        "episode": n,
                        "lite_status": status,
                        "lite_mode": "encode",
                    }
                    for n, status in ((1, "running"), (2, "pending"), (3, "ready"))
                ],
                "warnings": [],
            }
        )
        bot = SimpleNamespace(send_message=AsyncMock())
        entry = db.list_pending()[0]
        await _process_one(bot, _complete_rtorrent(), None, db, media_watch, entry)  # type: ignore[arg-type]

        sent_text = bot.send_message.call_args.args[1]
        assert sent_text.count("https://v.example/watch/") == 3
        assert sent_text.count(t("download.lite_pending_note")) == 1
        assert sent_text.endswith(t("download.lite_pending_note"))
        assert len(db.list_lite_waiting()) == 2
    finally:
        db.close()
