"""Unit tests for state_db.StateDb."""

from __future__ import annotations

import sqlite3

from movie_handler_clients.core.state_db import StateDb


def test_user_upsert_and_admin_flag(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        u1 = db.upsert_telegram_user(tg_user_id=42, display_name="A", chat_id=42)
        assert u1.is_admin is False

        # Re-upsert with admin=True promotes.
        u2 = db.upsert_telegram_user(tg_user_id=42, display_name="A", is_admin=True)
        assert u2.id == u1.id
        assert u2.is_admin is True

        # Subsequent upsert without admin must NOT demote (sticky).
        u3 = db.upsert_telegram_user(tg_user_id=42, is_admin=False)
        assert u3.is_admin is True
    finally:
        db.close()


def test_download_lifecycle(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        u = db.upsert_telegram_user(tg_user_id=7, chat_id=7)
        d = db.add_download(
            user_id=u.id,
            info_hash="aabb" * 10,
            kind="movie",
            title="T",
            media_id="rt-12345",
            imdb_id="tt1",
            description="desc",
            poster_url="p",
        )
        assert d.state == "downloading"
        assert d.info_hash == ("aabb" * 10).upper()
        assert d.description == "desc"
        assert d.media_id == "rt-12345"

        # idempotent re-add — keeps id, refreshes title.
        d2 = db.add_download(
            user_id=u.id, info_hash="aabb" * 10, kind="movie", title="T2", media_id="rt-12345"
        )
        assert d2.id == d.id
        assert d2.title == "T2"
        # description preserved when not provided again.
        assert d2.description == "desc"

        # pending — increments attempts, keeps row in pending list.
        db.mark_pending_register(d.id, "boom")
        pending = db.list_pending()
        assert any(p.download.id == d.id for p in pending)
        assert pending[0].download.register_attempts == 1
        assert pending[0].download.state == "complete_pending_register"

        # mark registered → drops from pending.
        records = db.insert_watch_records(
            d.id,
            [
                {
                    "id": "tt1",
                    "watch_url": "https://w/watch/tt1",
                    "stream_url": "https://w/stream/tt1",
                    "file_path": "/x/a.mkv",
                }
            ],
        )
        assert len(records) == 1
        db.mark_registered(d.id)
        assert all(p.download.id != d.id for p in db.list_pending())

        stored = db.list_watch_records(d.id)
        assert stored[0].watch_url == "https://w/watch/tt1"
    finally:
        db.close()


def test_pending_includes_telegram_identity(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        u = db.upsert_telegram_user(tg_user_id=99, chat_id=12345)
        db.add_download(
            user_id=u.id, info_hash="ff" * 20, kind="series", title="Show", media_id="rt-77"
        )
        pending = db.list_pending()
        assert len(pending) == 1
        assert pending[0].identity.platform == "telegram"
        assert pending[0].identity.external_id == "99"
        assert pending[0].identity.chat_id == "12345"
    finally:
        db.close()


def _record(media_watch_id: str, **extra: object) -> dict[str, object]:
    return {
        "id": media_watch_id,
        "watch_url": f"https://w/watch/{media_watch_id}",
        "stream_url": f"https://w/stream/{media_watch_id}",
        "file_path": f"/x/{media_watch_id}.mkv",
        **extra,
    }


def test_lite_tracking_lifecycle(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = StateDb(path=tmp_path / "s.sqlite")
    try:
        u = db.upsert_telegram_user(tg_user_id=7, chat_id=700)
        d = db.add_download(
            user_id=u.id, info_hash="ab" * 20, kind="series", title="Show", media_id="rt-5"
        )
        saved = db.insert_watch_records(
            d.id,
            [
                _record("rt-5-s01e01", season=1, episode=1, lite_status="pending"),
                _record("rt-5-s01e02", season=1, episode=2, lite_status="running"),
                _record("rt-5-s01e03", season=1, episode=3, lite_status="ready"),
                _record("rt-5-s01e04", season=1, episode=4, lite_status="not_needed"),
                _record("rt-5-s01e05", season=1, episode=5),  # old server: no field
            ],
        )
        assert [r.lite_state for r in saved] == ["waiting", "waiting", "", "", ""]

        waiting = db.list_lite_waiting()
        assert [r.media_watch_id for r in waiting] == ["rt-5-s01e01", "rt-5-s01e02"]
        assert db.list_lite_resolved() == []

        # One of two resolved — the download is not ready for its message.
        db.set_lite_state(waiting[0].id, "failed", "ffmpeg exited 1")
        assert db.list_lite_resolved() == []
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-5-s01e02"]

        db.set_lite_state(waiting[1].id, "ready", "ignored for non-failures")
        outcomes = db.list_lite_resolved()
        assert len(outcomes) == 1
        assert outcomes[0].download.id == d.id
        assert outcomes[0].identity.chat_id == "700"
        assert [(r.lite_state, r.lite_error) for r in outcomes[0].records] == [
            ("failed", "ffmpeg exited 1"),
            ("ready", ""),
            ("", ""),
            ("", ""),
            ("", ""),
        ]

        db.clear_lite(d.id)
        assert db.list_lite_resolved() == []
        assert db.list_lite_waiting() == []
        assert all(r.lite_state == "" for r in db.list_watch_records(d.id))
    finally:
        db.close()


def test_lite_state_survives_reopen_and_reregister_resets_it(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "s.sqlite"
    db = StateDb(path=path)
    u = db.upsert_telegram_user(tg_user_id=7, chat_id=7)
    d = db.add_download(user_id=u.id, info_hash="ab" * 20, kind="movie", title="T", media_id="rt-5")
    db.insert_watch_records(d.id, [_record("rt-5", lite_status="pending")])
    db.close()

    db = StateDb(path=path)
    try:
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-5"]

        # A fresh registration is the new source of truth for the record.
        db.insert_watch_records(d.id, [_record("rt-5", lite_status="ready")])
        assert db.list_lite_waiting() == []
        assert db.list_lite_resolved() == []
    finally:
        db.close()


def test_lite_columns_migrate_onto_existing_db(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """A database created before lite copies has no ``lite_*`` columns.
    Opening it must add them in place — no schema-version reset, existing
    rows kept and read as «nothing awaited»."""
    path = tmp_path / "s.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(
        f"""
        CREATE TABLE users (
            id            INTEGER PRIMARY KEY,
            display_name  TEXT NOT NULL DEFAULT '',
            is_admin      INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            notify_downloads INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE user_identities (
            user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            platform     TEXT NOT NULL,
            external_id  TEXT NOT NULL,
            chat_id      TEXT,
            meta         TEXT NOT NULL DEFAULT '{{}}',
            created_at   TEXT NOT NULL,
            PRIMARY KEY (platform, external_id)
        );
        CREATE TABLE downloads (
            id                 INTEGER PRIMARY KEY,
            user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            info_hash          TEXT NOT NULL UNIQUE,
            kind               TEXT NOT NULL,
            media_id           TEXT NOT NULL,
            imdb_id            TEXT,
            title              TEXT NOT NULL,
            description        TEXT NOT NULL DEFAULT '',
            poster_url         TEXT NOT NULL DEFAULT '',
            state              TEXT NOT NULL,
            state_message      TEXT NOT NULL DEFAULT '',
            source             TEXT NOT NULL DEFAULT '',
            register_attempts  INTEGER NOT NULL DEFAULT 0,
            created_at         TEXT NOT NULL,
            updated_at         TEXT NOT NULL,
            completed_at       TEXT
        );
        CREATE TABLE watch_records (
            id              INTEGER PRIMARY KEY,
            download_id     INTEGER NOT NULL REFERENCES downloads(id) ON DELETE CASCADE,
            media_watch_id  TEXT NOT NULL,
            watch_url       TEXT NOT NULL,
            stream_url      TEXT NOT NULL,
            file_path       TEXT NOT NULL,
            season          INTEGER,
            episode         INTEGER,
            created_at      TEXT NOT NULL,
            UNIQUE (download_id, media_watch_id)
        );
        INSERT INTO users VALUES (1, 'A', 0, 'now', 'now', 0);
        INSERT INTO user_identities VALUES (1, 'telegram', '7', '7', '{{}}', 'now');
        INSERT INTO downloads VALUES
            (1, 1, 'HASH', 'movie', 'rt-9', NULL, 'Old movie', '', '', 'registered',
             '', '', 0, 'now', 'now', 'now');
        INSERT INTO watch_records VALUES
            (1, 1, 'rt-9', 'https://w/watch/rt-9', 'https://w/stream/rt-9', '/x/a.mkv',
             NULL, NULL, 'now');
        PRAGMA user_version = {StateDb.SCHEMA_VERSION};
        """
    )
    conn.commit()
    conn.close()

    db = StateDb(path=path)
    try:
        records = db.list_watch_records(1)
        assert len(records) == 1  # not wiped by a version reset
        assert records[0].watch_url == "https://w/watch/rt-9"
        assert records[0].lite_state == "" and records[0].lite_error == ""
        assert db.list_lite_waiting() == []

        # The new columns are usable on the migrated table.
        db.insert_watch_records(1, [_record("rt-9", lite_status="pending")])
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-9"]
    finally:
        db.close()

    # Opening again is a no-op (the ALTERs are idempotent).
    db = StateDb(path=path)
    try:
        assert [r.media_watch_id for r in db.list_lite_waiting()] == ["rt-9"]
    finally:
        db.close()
