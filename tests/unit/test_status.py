"""rtorrent errors in /status and in the /torrents card."""

from __future__ import annotations

from movie_handler_clients.telegram.handlers.status import _format_row
from movie_handler_clients.telegram.handlers.torrents import TorrentItem, render_card

ROW = {"hash": "A" * 40, "name": "Film", "size_bytes": 100, "completed_bytes": 0, "state": "paused"}


def test_error_is_shown_and_escaped() -> None:
    broken = {**ROW, "message": "Command failed: <junk>"}
    assert _format_row(broken).endswith("⚠️ Command failed: &lt;junk&gt;")
    text, _kb = render_card(TorrentItem(broken, None, None), is_admin=False)
    assert "⚠️ Command failed: &lt;junk&gt;" in text


def test_no_warning_without_a_message() -> None:
    # An older rtorrent-mcp does not send the field at all.
    assert "⚠️" not in _format_row(ROW) + _format_row({**ROW, "message": ""})
