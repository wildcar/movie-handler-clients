"""Media kind (movie / series / cartoon): guessing it from a tracker
release and carrying it through Telegram callback data.

The kind decides two things downstream: which directory rtorrent-mcp
downloads into, and how media-watch-web registers the payload (one file
for a movie or cartoon, one record per episode for a series). When a
download is not tied to a metadata card — a pasted rutracker link, a pick
from a direct tracker search — the release title and its forum are the
only evidence, so we read the kind off them.
"""

from __future__ import annotations

import re
from typing import Literal

from .i18n import t

Kind = Literal["movie", "series", "cartoon"]

KINDS: tuple[Kind, ...] = ("movie", "series", "cartoon")

# One-letter codes keep ``tdl:<topic>:<imdb>:<code>`` and
# ``trt:k<code>:<hash>`` inside Telegram's 64-byte callback_data.
_CODE_BY_KIND: dict[Kind, str] = {"movie": "m", "series": "s", "cartoon": "c"}
_KIND_BY_CODE: dict[str, Kind] = {code: kind for kind, code in _CODE_BY_KIND.items()}

_ICONS: dict[Kind, str] = {"movie": "🎬", "series": "📺", "cartoon": "🎨"}

# What rutracker uploaders write on a series release: «Сезон: 1»,
# «2 сезон», «Серии: 1-8 из 8», «[01-10 из 10]», «S01», «S01E05».
_SERIES_TITLE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bсезон\w*\s*[:№#]?\s*\d", re.IGNORECASE),
    re.compile(r"\b\d{1,2}\s*(?:[-–—]\s*\d{1,2}\s*)?(?:-?(?:й|ый|ой|ий)\s+)?сезон", re.IGNORECASE),
    re.compile(r"\bсери[ияй]\b", re.IGNORECASE),
    re.compile(r"\bэпизод\w*\s*[:№#]?\s*\d", re.IGNORECASE),
    re.compile(r"\b\d{1,3}\s*(?:[-–—]\s*\d{1,3}\s*)?из\s+\d{1,3}\b", re.IGNORECASE),
    re.compile(r"\bS\d{1,2}(?:E\d{1,3})?\b", re.IGNORECASE),
    re.compile(r"\bseason\s*\d", re.IGNORECASE),
)

# Forum (category) names, lower-cased substring match. Series first:
# «Мультсериалы» must not fall through to the cartoon bucket — its
# payload is still a set of episodes.
_SERIES_FORUM_MARKS = ("сериал", "дорам", "телешоу", "тв-шоу")
_CARTOON_FORUM_MARKS = ("мультфильм", "мультипликац", "аниме")
_MOVIE_FORUM_MARKS = ("кино", "фильм", "театр")


def detect_kind(title: str, forum_name: str | None = None) -> Kind | None:
    """Guess the kind of a tracker release; ``None`` when nothing tells.

    Episode markers in the title win over everything — a release that
    lists seasons or episodes is a series wherever it was posted.
    """
    if any(rx.search(title or "") for rx in _SERIES_TITLE_RES):
        return "series"
    forum = (forum_name or "").lower()
    if any(mark in forum for mark in _SERIES_FORUM_MARKS):
        return "series"
    if any(mark in forum for mark in _CARTOON_FORUM_MARKS):
        return "cartoon"
    if any(mark in forum for mark in _MOVIE_FORUM_MARKS):
        return "movie"
    return None


def resolve_kind(detected: Kind | None, meta_kind: Kind | None) -> Kind | None:
    """Combine the release's own evidence with the metadata card's kind.

    A release that looks like a series is one, whatever the matched card
    says (the match itself may be wrong). «Cartoon» only ever comes from
    metadata genres or a cartoon forum, so it survives a plain «movie»
    verdict from the other side. Otherwise the release wins, then the card.
    """
    if detected == "series":
        return "series"
    if meta_kind == "cartoon":
        return "cartoon"
    return detected or meta_kind


def kind_code(kind: Kind | None) -> str:
    """Callback-data code for ``kind``; empty string for unknown."""
    return _CODE_BY_KIND.get(kind, "") if kind else ""


def kind_from_code(code: str) -> Kind | None:
    return _KIND_BY_CODE.get(code)


def as_kind(value: object) -> Kind | None:
    """Narrow an arbitrary value (a DB column, an MCP field) to a kind."""
    if value == "movie":
        return "movie"
    if value == "series":
        return "series"
    if value == "cartoon":
        return "cartoon"
    return None


def kind_icon(kind: Kind | None) -> str:
    return _ICONS.get(kind, "❔") if kind else "❔"


def kind_label(kind: Kind | None) -> str:
    """«📺 сериал» — icon plus the Russian noun, for messages and buttons."""
    if kind is None:
        return t("kind.unknown")
    return f"{_ICONS[kind]} {t('kind.' + kind)}"


__all__ = [
    "KINDS",
    "Kind",
    "as_kind",
    "detect_kind",
    "kind_code",
    "kind_from_code",
    "kind_icon",
    "kind_label",
    "resolve_kind",
]
