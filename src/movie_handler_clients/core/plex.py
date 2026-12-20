"""Library folder names that let Plex match a download by id.

Plex reads an id hint in braces from a folder name and matches on it
instead of guessing from the release's file names (which on rutracker
are often transliterated or carry no year): films take ``{imdb-tt…}``,
series only ``{tmdb-…}``/``{tvdb-…}`` — Plex's TV agent ignores IMDb ids.
rtorrent-mcp puts the payload inside (or names it after) this folder.
"""

from __future__ import annotations

import re

from .media_kind import Kind

_IMDB_RE = re.compile(r"^tt\d{7,10}$")


def plex_folder_name(
    *,
    title: str,
    year: int | None,
    kind: Kind | None,
    imdb_id: str | None,
    tmdb_id: int | None,
) -> str | None:
    """``Title (Year) {hint}``, or ``None`` when there is no usable id or
    title (the download then lands where it always did)."""
    title = " ".join((title or "").split())
    if not title:
        return None
    if kind == "series":
        if not tmdb_id or tmdb_id <= 0:
            return None
        hint = f"{{tmdb-{tmdb_id}}}"
    else:
        if not imdb_id or not _IMDB_RE.match(imdb_id):
            return None
        hint = f"{{imdb-{imdb_id}}}"
    # Braces would confuse Plex's hint parser; rtorrent-mcp cleans the rest.
    title = title.replace("{", "(").replace("}", ")")
    year_part = f" ({year})" if year else ""
    return f"{title}{year_part} {hint}"


__all__ = ["plex_folder_name"]
