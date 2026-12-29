"""Pasted rutracker link / direct tracker search → kind-aware confirm."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiogram.types import InlineKeyboardMarkup

from movie_handler_clients.core.state_db import StateDb
from movie_handler_clients.telegram.handlers import details as details_mod
from movie_handler_clients.telegram.handlers import rutracker_search as search_mod
from movie_handler_clients.telegram.handlers import rutracker_url as url_mod
from movie_handler_clients.telegram.handlers import search as text_mod
from movie_handler_clients.telegram.keyboards import search_results_keyboard
from movie_handler_clients.telegram.movie_meta_cache import MovieMetaCache
from movie_handler_clients.telegram.search_cache import SearchCache
from movie_handler_clients.telegram.title_cache import TitleCache

TOPIC = 6843582
SERIES_TITLE = "Тяжёлый люкс / Сезон: 1 / Серии: 1-8 из 8 (Иван Иванов) [2025, WEB-DL 1080p]"
PLAIN_TITLE = "Тяжёлый люкс (Иван Иванов) [2025, WEB-DL 1080p]"


def _callbacks(kb: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data or "" for row in kb.inline_keyboard for b in row]


def _target() -> tuple[SimpleNamespace, SimpleNamespace]:
    pending = SimpleNamespace(edit_text=AsyncMock())
    return SimpleNamespace(answer=AsyncMock(return_value=pending)), pending


def _torrent(title: str, forum: str | None = None) -> AsyncMock:
    torrent = AsyncMock()
    torrent.get_topic_info.return_value = {
        "topic": {"topic_id": TOPIC, "title": title, "forum_name": forum},
        "error": None,
    }
    return torrent


def _metadata(results: list[dict[str, Any]]) -> AsyncMock:
    mcp = AsyncMock()
    mcp.call_tool.return_value = {"results": results, "error": None}
    return mcp


async def _lookup(
    torrent: AsyncMock, mcp: AsyncMock, title_cache: TitleCache
) -> tuple[str, InlineKeyboardMarkup]:
    target, pending = _target()
    await url_mod.run_topic_lookup(
        target,  # type: ignore[arg-type]
        TOPIC,
        42,
        torrent,
        mcp,
        title_cache,
        MovieMetaCache(),
        {1},
    )
    (text,), kwargs = pending.edit_text.call_args
    return text, kwargs["reply_markup"]


async def test_unmatched_series_release_confirms_as_series() -> None:
    """The reported bug: a series pasted by link, unknown to the metadata
    sources, must not be filed as a movie."""
    title_cache = TitleCache()
    text, kb = await _lookup(_torrent(SERIES_TITLE), _metadata([]), title_cache)

    assert "📺 сериал" in text
    assert _callbacks(kb) == [f"tdl:{TOPIC}::s", f"tdk:{TOPIC}"]
    # The cleaned title is parked for the confirm step.
    assert title_cache.get(f"rt-{TOPIC}") == ("Тяжёлый люкс", 2025, "series", None)


async def test_unmatched_release_of_unknown_kind_asks() -> None:
    text, kb = await _lookup(_torrent(PLAIN_TITLE), _metadata([]), TitleCache())

    assert "выберите" in text
    assert _callbacks(kb) == [f"tdl:{TOPIC}::m", f"tdl:{TOPIC}::s", f"tdl:{TOPIC}::c"]


async def test_forum_name_settles_the_kind() -> None:
    text, kb = await _lookup(_torrent(PLAIN_TITLE, "Русские сериалы"), _metadata([]), TitleCache())
    assert "📺 сериал" in text and _callbacks(kb)[0] == f"tdl:{TOPIC}::s"


async def test_single_candidate_release_evidence_beats_card_kind() -> None:
    card = {"imdb_id": "tt1234567", "title": "Тяжёлый люкс", "year": 2025, "kind": "movie"}
    text, kb = await _lookup(_torrent(SERIES_TITLE), _metadata([card]), TitleCache())

    assert "📺 сериал" in text
    assert _callbacks(kb) == [f"tdl:{TOPIC}:tt1234567:s", f"tdk:{TOPIC}:tt1234567"]


async def test_several_candidates_carry_kind_and_unlinked_row_asks_when_unknown() -> None:
    cards = [
        {"imdb_id": "tt0000001", "title": "A", "year": 2025, "kind": "series"},
        {"imdb_id": "tt0000002", "title": "B", "year": 2025, "kind": "cartoon"},
    ]
    _text, kb = await _lookup(_torrent(PLAIN_TITLE), _metadata(cards), TitleCache())
    # Release says nothing → each card's own kind; unlinked → kind picker.
    assert _callbacks(kb) == [
        f"tdl:{TOPIC}:tt0000001:s",
        f"tdl:{TOPIC}:tt0000002:c",
        f"tdk:{TOPIC}",
    ]

    _text, kb = await _lookup(_torrent(SERIES_TITLE), _metadata(cards), TitleCache())
    assert _callbacks(kb) == [
        f"tdl:{TOPIC}:tt0000001:s",
        f"tdl:{TOPIC}:tt0000002:s",
        f"tdl:{TOPIC}::s",
    ]
    assert all(len(cb.encode()) <= 64 for cb in _callbacks(kb))


async def test_kind_choice_swaps_keyboard() -> None:
    cq = SimpleNamespace(
        data=f"tdk:{TOPIC}:tt1234567",
        message=SimpleNamespace(edit_reply_markup=AsyncMock()),
        answer=AsyncMock(),
    )
    await details_mod.on_kind_choice(cq)  # type: ignore[arg-type]
    kb = cq.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    assert _callbacks(kb) == [
        f"tdl:{TOPIC}:tt1234567:m",
        f"tdl:{TOPIC}:tt1234567:s",
        f"tdl:{TOPIC}:tt1234567:c",
    ]


def _confirm_cq(data: str) -> SimpleNamespace:
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=42, first_name="T", last_name=None, username="t"),
        message=SimpleNamespace(
            answer=AsyncMock(),
            answer_document=AsyncMock(),
            edit_reply_markup=AsyncMock(),
            chat=SimpleNamespace(id=42),
        ),
        answer=AsyncMock(),
    )


@pytest.fixture
def db(tmp_path: Path) -> StateDb:
    return StateDb(path=tmp_path / "s.sqlite")


async def _confirm(
    data: str,
    db: StateDb,
    title_cache: TitleCache,
    meta_cache: MovieMetaCache | None = None,
) -> AsyncMock:
    torrent = AsyncMock()
    torrent.get_torrent_file.return_value = {
        "file": {"content_base64": "Zm9v", "filename": "x.torrent"},
        "error": None,
    }
    rtorrent = AsyncMock()
    rtorrent.add_torrent.return_value = {
        "download": {"hash": "A" * 40, "name": "Tyazhelyj.lyuks.S01.1080p"},
        "error": None,
    }
    await details_mod.on_torrent_confirm(
        _confirm_cq(data),  # type: ignore[arg-type]
        torrent=torrent,
        rtorrent=rtorrent,
        title_cache=title_cache,
        movie_meta_cache=meta_cache or MovieMetaCache(),
        state_db=db,
        admin_user_ids={1},
    )
    return rtorrent


async def test_confirm_unlinked_download_uses_kind_from_button(db: StateDb) -> None:
    title_cache = TitleCache()
    title_cache.put(f"rt-{TOPIC}", "Тяжёлый люкс", 2025, None)

    rtorrent = await _confirm(f"tdl:{TOPIC}::s", db, title_cache)

    assert rtorrent.add_torrent.call_args.kwargs["kind"] == "series"
    row = db.get_download_by_hash("A" * 40)
    assert row is not None
    assert row.kind == "series" and row.imdb_id is None and row.media_id == f"rt-{TOPIC}"
    # Cleaned topic title, not the .torrent's file name.
    assert row.title == "Тяжёлый люкс (2025)"


async def test_confirm_button_kind_overrides_card_kind(db: StateDb) -> None:
    title_cache = TitleCache()
    title_cache.put("tt1234567", "Тяжёлый люкс", 2025, "movie")

    rtorrent = await _confirm(f"tdl:{TOPIC}:tt1234567:s", db, title_cache)

    assert rtorrent.add_torrent.call_args.kwargs["kind"] == "series"
    row = db.get_download_by_hash("A" * 40)
    assert row is not None and row.kind == "series" and row.imdb_id == "tt1234567"


async def test_confirm_without_kind_code_keeps_card_kind(db: StateDb) -> None:
    """Buttons sent before this change carry no kind — the cache still rules."""
    title_cache = TitleCache()
    title_cache.put("tt1234567", "Show", 2020, "series")

    rtorrent = await _confirm(f"tdl:{TOPIC}:tt1234567", db, title_cache)

    assert rtorrent.add_torrent.call_args.kwargs["kind"] == "series"


# ------------------------------------------------------- direct tracker search


def _msg(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, from_user=SimpleNamespace(id=42), answer=AsyncMock())


async def test_empty_metadata_search_offers_rutracker() -> None:
    cache = SearchCache()
    msg = _msg("сериал «Тяжёлый люкс»")
    await text_mod.on_text(msg, mcp=_metadata([]), search_cache=cache)  # type: ignore[arg-type]

    (body,), kwargs = msg.answer.call_args
    assert "Ничего не нашлось" in body and "rutracker" in body
    (callback,) = _callbacks(kwargs["reply_markup"])
    assert callback.startswith("rts:")
    entry = cache.get(callback[4:])
    assert entry is not None and entry[0] == "сериал «Тяжёлый люкс»"


def test_search_results_keyboard_ends_with_rutracker_row() -> None:
    kb = search_results_keyboard([{"imdb_id": "tt1", "title": "A", "kind": "movie"}], "qid")
    assert _callbacks(kb) == ["d:tt1:qid", "rts:qid"]


def _search_cq(data: str, user_id: int = 42) -> SimpleNamespace:
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(answer=AsyncMock()),
        answer=AsyncMock(),
    )


def _row(
    topic_id: int, title: str, *, seeders: int, size_gb: float, forum: str = ""
) -> dict[str, Any]:
    return {
        "topic_id": topic_id,
        "title": title,
        "forum_name": forum,
        "seeders": seeders,
        "size_bytes": int(size_gb * 1024**3),
        "url": f"https://rutracker.org/forum/viewtopic.php?t={topic_id}",
    }


async def test_rutracker_search_lists_releases_best_seeded_first() -> None:
    cache = SearchCache()
    qid = cache.put("сериал «Тяжёлый люкс»", [])
    torrent = AsyncMock()
    torrent.search_torrents.return_value = {
        "results": [
            _row(1, PLAIN_TITLE + " <b>", seeders=3, size_gb=2, forum="Наше кино"),
            _row(2, SERIES_TITLE, seeders=40, size_gb=20),
            _row(3, "Huge remux", seeders=99, size_gb=80, forum="Наше кино"),
        ],
        "error": None,
    }
    cq = _search_cq(f"rts:{qid}")

    await search_mod.on_rutracker_search(
        cq,  # type: ignore[arg-type]
        torrent=torrent,
        search_cache=cache,
        admin_user_ids={1},
    )

    # Kind hint and quotes are stripped before the tracker sees the query.
    torrent.search_torrents.assert_awaited_once_with("Тяжёлый люкс", limit=50, tg_user_id=42)
    (text,), kwargs = cq.message.answer.call_args
    # A regular user: the 80 GB movie is over the 15 GB cap and dropped;
    # the 20 GB series stays under the series cap.
    assert "Huge remux" not in text
    assert text.index("Серии: 1-8") < text.index("&lt;b&gt;")  # 40 seeders before 3
    assert "1. 📺" in text and "2. 🎬" in text
    assert "&lt;b&gt;" in text  # titles are HTML-escaped
    assert _callbacks(kwargs["reply_markup"]) == ["rtp:2", "rtp:1"]


async def test_rutracker_search_admin_sees_oversized_releases() -> None:
    cache = SearchCache()
    qid = cache.put("X", [])
    torrent = AsyncMock()
    torrent.search_torrents.return_value = {
        "results": [_row(3, "Huge remux", seeders=99, size_gb=80, forum="Наше кино")],
        "error": None,
    }
    cq = _search_cq(f"rts:{qid}", user_id=1)
    await search_mod.on_rutracker_search(
        cq,  # type: ignore[arg-type]
        torrent=torrent,
        search_cache=cache,
        admin_user_ids={1},
    )
    assert _callbacks(cq.message.answer.call_args.kwargs["reply_markup"]) == ["rtp:3"]


async def test_rutracker_search_expired_query() -> None:
    torrent = AsyncMock()
    cq = _search_cq("rts:gone")
    await search_mod.on_rutracker_search(
        cq,  # type: ignore[arg-type]
        torrent=torrent,
        search_cache=SearchCache(),
        admin_user_ids={1},
    )
    torrent.search_torrents.assert_not_awaited()
    assert cq.answer.call_args.kwargs.get("show_alert") is True


async def test_rutracker_search_nothing_found() -> None:
    cache = SearchCache()
    qid = cache.put("X", [])
    torrent = AsyncMock()
    torrent.search_torrents.return_value = {"results": [], "error": None}
    cq = _search_cq(f"rts:{qid}")
    await search_mod.on_rutracker_search(
        cq,  # type: ignore[arg-type]
        torrent=torrent,
        search_cache=cache,
        admin_user_ids={1},
    )
    (text,), _ = cq.message.answer.call_args
    assert "Ничего не нашлось на rutracker" in text


async def test_confirm_film_passes_plex_folder_with_imdb_hint(db: StateDb) -> None:
    title_cache = TitleCache()
    title_cache.put("tt2709692", "Гринч", 2018, "cartoon")

    rtorrent = await _confirm(f"tdl:{TOPIC}:tt2709692", db, title_cache)

    assert rtorrent.add_torrent.call_args.kwargs["folder"] == "Гринч (2018) {imdb-tt2709692}"


async def test_confirm_series_passes_plex_folder_with_tmdb_hint(db: StateDb) -> None:
    title_cache = TitleCache()
    title_cache.put("tt1234567", "Тяжёлый люкс", 2025, "series")
    meta = MovieMetaCache()
    meta.put("tt1234567", tmdb_id=4242)

    rtorrent = await _confirm(f"tdl:{TOPIC}:tt1234567", db, title_cache, meta)

    assert rtorrent.add_torrent.call_args.kwargs["folder"] == "Тяжёлый люкс (2025) {tmdb-4242}"


async def test_confirm_series_without_tmdb_or_unlinked_has_no_folder(db: StateDb) -> None:
    title_cache = TitleCache()
    title_cache.put("tt1234567", "Show", 2020, "series")
    title_cache.put(f"rt-{TOPIC}", "Тяжёлый люкс", 2025, None)

    rtorrent = await _confirm(f"tdl:{TOPIC}:tt1234567", db, title_cache)
    assert rtorrent.add_torrent.call_args.kwargs["folder"] is None
    rtorrent = await _confirm(f"tdl:{TOPIC}::m", db, title_cache)
    assert rtorrent.add_torrent.call_args.kwargs["folder"] is None


@pytest.mark.parametrize("configured", [True, False])
async def test_confirm_indexed_cache_miss(db: StateDb, configured: bool) -> None:
    cq = _confirm_cq(f"tdl:{TOPIC}::s")
    torrent = AsyncMock()
    torrent.get_torrent_file.return_value = {"error": {"code": "torrent_unavailable"}}
    magnet = "magnet:?xt=urn:btih:" + "A" * 40
    torrent.get_magnet_link.return_value = {"magnet": {"topic_id": TOPIC, "magnet": magnet}}
    rtorrent = AsyncMock()
    rtorrent.add_torrent.return_value = {"download": {"hash": "A" * 40, "name": ""}}
    await details_mod.on_torrent_confirm(
        cq, torrent, rtorrent if configured else None, TitleCache(), MovieMetaCache(), db, {1}
    )
    torrent.get_magnet_link.assert_awaited_once_with(TOPIC, tg_user_id=42)
    cq.message.answer_document.assert_not_awaited()
    if configured:
        args = rtorrent.add_torrent.call_args.kwargs
        assert args["torrent_file_base64"] is None and args["magnet"] == magnet
        assert args["kind"] == "series" and args["comment"].endswith(f"t={TOPIC}")
        row = db.get_download_by_hash("A" * 40)
        assert row and row.media_id == f"rt-{TOPIC}"
    else:
        assert magnet in cq.message.answer.call_args.args[0]


async def test_invalid_metadata_does_not_trigger_magnet(db: StateDb) -> None:
    torrent, rtorrent = AsyncMock(), AsyncMock()
    torrent.get_torrent_file.return_value = {
        "error": {"code": "upstream_error", "message": "Bad metadata"}
    }
    await details_mod.on_torrent_confirm(
        _confirm_cq(f"tdl:{TOPIC}::m"), torrent, rtorrent, TitleCache(), MovieMetaCache(), db, {1}
    )
    torrent.get_magnet_link.assert_not_awaited()
    rtorrent.add_torrent.assert_not_awaited()


MAGNET = "magnet:?xt=urn:btih:" + "A" * 40 + "&tr=http%3A%2F%2Fbt3.t-ru.org&dn=%D0%A2!%20(X)"


async def _paste(text: str, torrent: AsyncMock) -> SimpleNamespace:
    target, pending = _target()
    target.text, target.from_user = text, SimpleNamespace(id=42)
    await url_mod.on_rutracker_url(
        target,  # type: ignore[arg-type]
        torrent,
        _metadata([]),
        TitleCache(),
        MovieMetaCache(),
        {1},
    )
    return pending


@pytest.mark.parametrize("linked", [True, False])
async def test_pasted_magnet_skips_the_forum(linked: bool) -> None:
    topic_id = TOPIC if linked else 10**14 + 5
    torrent = AsyncMock()
    torrent.register_magnet.return_value = {"topic": {"topic_id": topic_id, "title": SERIES_TITLE}}
    link = f"https://rutracker.org/forum/viewtopic.php?t={TOPIC}\n" if linked else ""
    pending = await _paste(link + MAGNET, torrent)
    torrent.register_magnet.assert_awaited_once_with(
        MAGNET, TOPIC if linked else None, tg_user_id=42
    )
    torrent.get_topic_info.assert_not_awaited()
    kb = pending.edit_text.call_args.kwargs["reply_markup"]
    assert _callbacks(kb)[0] == f"tdl:{topic_id}::s"


async def test_unknown_topic_asks_for_a_magnet_instead_of_a_challenge() -> None:
    torrent = AsyncMock()
    torrent.get_topic_info.return_value = {"error": {"code": "topic_not_indexed"}}
    pending = await _paste(f"https://rutracker.net/forum/viewtopic.php?t={TOPIC}", torrent)
    assert "магнет" in pending.edit_text.call_args.args[0]
    assert "reply_markup" not in pending.edit_text.call_args.kwargs


async def test_magnet_without_topic_is_sent_without_a_forum_link(db: StateDb) -> None:
    rtorrent = await _confirm(f"tdl:{10**14 + 5}::m", db, TitleCache())
    assert rtorrent.add_torrent.call_args.kwargs["comment"] is None
