"""Inline keyboards for the Telegram bot."""

from __future__ import annotations

import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ..core.i18n import t
from ..core.media_kind import (
    KINDS,
    Kind,
    as_kind,
    detect_kind,
    kind_code,
    kind_label,
    resolve_kind,
)

# Cap on how many releases the bot surfaces in the torrent picker.
# rutracker often returns 30+ rows for popular titles; the user only
# ever picked from the top of the list.
_MAX_TORRENT_ROWS = 10

# Per-kind size cap for non-admin users. Prevents an ordinary user from
# accidentally claiming the storage budget with a 200 GB Remux when a
# 6 GB BDRip would do. Admins see every release regardless.
_USER_SIZE_LIMIT_SERIES = 75 * 1024**3
_USER_SIZE_LIMIT_OTHER = 15 * 1024**3


def search_results_keyboard(items: list[dict[str, object]], query_id: str) -> InlineKeyboardMarkup:
    """One button per search hit in the SearchV2 format:
    ``Title, YYYY, Country 🟢 7.9``.

    Items arrive already sorted by the handler (movies first, then series,
    each bucket descending by year). The last row is the escape hatch for
    titles the metadata sources don't know: search rutracker directly.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for item in items:
        imdb_id = item.get("imdb_id")
        if not imdb_id:
            continue
        rows.append(
            [
                InlineKeyboardButton(
                    text=_search_button_label(item)[:64],
                    callback_data=f"d:{imdb_id}:{query_id}",
                )
            ]
        )
    rows.append([_rutracker_search_button(query_id)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _rutracker_search_button(query_id: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=t("search.rutracker_button"), callback_data=f"rts:{query_id}")


def rutracker_search_keyboard(query_id: str) -> InlineKeyboardMarkup:
    """Lone «Искать на rutracker» button — shown when the metadata search
    came back empty (or failed) and there is no card to start from."""
    return InlineKeyboardMarkup(inline_keyboard=[[_rutracker_search_button(query_id)]])


def release_kind(r: dict[str, object]) -> Kind | None:
    """Kind of a tracker search row, read off its title and forum."""
    forum = r.get("forum_name")
    return detect_kind(str(r.get("title") or ""), forum if isinstance(forum, str) else None)


def top_releases(results: list[dict[str, object]], *, is_admin: bool) -> list[dict[str, object]]:
    """The rows a direct tracker search shows: best-seeded first, capped at
    ``_MAX_TORRENT_ROWS``. Non-admins get the same per-release size cap as
    in the card flow — the series budget for what looks like a series,
    the movie budget for everything else."""
    valid = [r for r in results if isinstance(r.get("topic_id"), int)]
    if not is_admin:
        valid = [
            r
            for r in valid
            if _size_bytes(r)
            <= (_USER_SIZE_LIMIT_SERIES if release_kind(r) == "series" else _USER_SIZE_LIMIT_OTHER)
        ]

    def _seeders(r: dict[str, object]) -> int:
        s = r.get("seeders")
        return s if isinstance(s, int) else 0

    valid.sort(key=_seeders, reverse=True)
    return valid[:_MAX_TORRENT_ROWS]


def release_size_label(r: dict[str, object]) -> str:
    size = _size_bytes(r)
    return _human_size_ru(size) if size > 0 else "? Б"


def rutracker_results_keyboard(results: list[dict[str, object]]) -> InlineKeyboardMarkup:
    """Number buttons under a direct tracker search: the message text
    carries the numbered release titles, a tap on «3» picks the third.
    ``rtp:<topic_id>`` continues exactly like a pasted topic link."""
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for n, r in enumerate(results, start=1):
        row.append(InlineKeyboardButton(text=str(n), callback_data=f"rtp:{r['topic_id']}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _search_button_label(item: dict[str, object]) -> str:
    icon = "🧼" if item.get("kind") == "series" else "🎦"
    title = str(item.get("title") or "—")
    parts: list[str] = [title]
    year = item.get("year")
    if year:
        parts.append(str(year))
    country = item.get("country")
    if isinstance(country, str) and country:
        parts.append(country)
    label = f"{icon} " + ", ".join(parts)
    rating = item.get("rating")
    if isinstance(rating, int | float) and float(rating) > 0:
        val = float(rating)
        badge = "🔴" if val < 5 else "🟡" if val < 7 else "🟢"
        label += f" {badge} {val:.1f}"
    return label


def _format_torrent_label(r: dict[str, object]) -> str:
    """Unified button label: ``2,3 Гб • раздают 133 • 720p • SDR``.

    Format is fixed (always four segments) so the user can scan a column
    of releases by position. Resolution is normalised: ``2160p`` even
    when the title says «4K», ``UNKp`` when nothing parseable is found.
    HDR is binary — any HDR / HDR10[+] / Dolby Vision flag → ``HDR``,
    otherwise ``SDR``. Source tags (BDRip / WEB-DL / etc.) are dropped
    intentionally.
    """
    size_b = r.get("size_bytes")
    size_part = _human_size_ru(int(size_b)) if isinstance(size_b, int) and size_b > 0 else "? Б"

    seeders = r.get("seeders")
    seeders_part = f"раздают {int(seeders) if isinstance(seeders, int) else 0}"

    resolution_part = _resolution_label(r)
    hdr_part = "HDR" if r.get("hdr") else "SDR"

    return f"{size_part} • {seeders_part} • {resolution_part} • {hdr_part}"


_RES_NP_RE = re.compile(r"\b(\d{3,4})p\b", re.IGNORECASE)
_RES_K_RE = re.compile(r"\b([248])\s*[Kk]\b")
# 4K → 2160p, 8K → 4320p. (2K stays as a hint: rutracker uploaders use
# it loosely for 1080p remasters; we don't translate.)
_K_TO_P = {"4": "2160p", "8": "4320p"}


def _size_bytes(r: dict[str, object]) -> int:
    s = r.get("size_bytes")
    # Missing / unparseable size → treat as «unknown, let it through»
    # so the user can still see odd-shaped rows from rutracker.
    return s if isinstance(s, int) and s > 0 else 0


def _resolution_label(r: dict[str, object]) -> str:
    quality = str(r.get("quality") or "")
    m = _RES_NP_RE.fullmatch(quality)
    if m:
        return f"{m.group(1)}p"
    title = str(r.get("title") or "")
    m = _RES_NP_RE.search(title)
    if m:
        return f"{m.group(1)}p"
    m = _RES_K_RE.search(title)
    if m:
        return _K_TO_P.get(m.group(1), "UNKp")
    return "UNKp"


def torrent_list_keyboard(
    results: list[dict[str, object]],
    *,
    imdb_id: str = "",
    is_series: bool = False,
    is_admin: bool = True,
) -> InlineKeyboardMarkup:
    """Top releases sorted by seeders, capped at 10 rows.

    The caller passes the raw rutracker-mcp results; we sort by seeders
    descending, drop rows without a topic id, and render at most
    ``_MAX_TORRENT_ROWS`` buttons. No pin/expand logic — the per-row
    label carries enough context for the user to choose at a glance.

    Non-admins are capped on per-release size: 75 GB for series, 15 GB
    for everything else. Admins see every release. The cap silently
    drops oversized rows rather than rendering them with a disabled
    state — the picker is supposed to fit the user's library budget,
    not surface what they can't have.
    """
    valid = [r for r in results if isinstance(r.get("topic_id"), int)]
    if not is_admin:
        limit = _USER_SIZE_LIMIT_SERIES if is_series else _USER_SIZE_LIMIT_OTHER
        valid = [r for r in valid if _size_bytes(r) <= limit]

    def _seeders(r: dict[str, object]) -> int:
        s = r.get("seeders")
        return s if isinstance(s, int) else 0

    valid.sort(key=_seeders, reverse=True)
    rows: list[list[InlineKeyboardButton]] = []
    for r in valid[:_MAX_TORRENT_ROWS]:
        topic_id_raw = r["topic_id"]
        if not isinstance(topic_id_raw, int):
            continue
        topic_id = topic_id_raw
        cb = f"tor:{topic_id}:{imdb_id}" if imdb_id else f"tor:{topic_id}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=_format_torrent_label(r)[:64],
                    callback_data=cb,
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _tdl(topic_id: int, imdb_id: str, kind: Kind | None) -> str:
    """``tdl:<topic_id>[:<imdb_id>[:<kind code>]]`` — the confirm callback.
    Trailing empty parts are dropped; an unlinked download with a known
    kind keeps the empty imdb slot (``tdl:123::s``)."""
    code = kind_code(kind)
    if code:
        return f"tdl:{topic_id}:{imdb_id}:{code}"
    return f"tdl:{topic_id}:{imdb_id}" if imdb_id else f"tdl:{topic_id}"


def rutracker_url_candidates_keyboard(
    topic_id: int,
    candidates: list[dict[str, object]],
    *,
    detected_kind: Kind | None = None,
) -> InlineKeyboardMarkup:
    """Buttons rendered after a user pastes a rutracker URL: one row per
    matched movie/series from movie-metadata-mcp (carries the imdb id),
    plus a final «Скачать без привязки» row that goes to the confirm step
    with no imdb attached.

    Every button carries the kind to download as: what the release itself
    says (``detected_kind``) reconciled with the candidate's own kind. The
    unlinked row has only the release to go by — when that says nothing it
    opens the kind picker (``tdk:``) instead of guessing.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for c in candidates:
        imdb_id = str(c.get("imdb_id") or "")
        if not imdb_id:
            continue
        title = str(c.get("title") or "?")
        year = c.get("year")
        if isinstance(year, int):
            label = t("rt_url.candidate_button", title=title, year=year)
        else:
            label = t("rt_url.candidate_button_no_year", title=title)
        kind = resolve_kind(detected_kind, as_kind(c.get("kind")) or "movie")
        rows.append(
            [
                InlineKeyboardButton(text=label[:64], callback_data=_tdl(topic_id, imdb_id, kind)),
            ]
        )
    unlink_cb = _tdl(topic_id, "", detected_kind) if detected_kind else f"tdk:{topic_id}"
    rows.append([InlineKeyboardButton(text=t("rt_url.unlink_button"), callback_data=unlink_cb)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def torrent_confirm_keyboard(
    topic_id: int,
    imdb_id: str,
    *,
    kind: Kind | None = None,
    allow_kind_change: bool = False,
) -> InlineKeyboardMarkup:
    """Single «Скачать» button shown under the release confirmation
    message. Callback `tdl:` triggers the actual rutracker fetch +
    rtorrent push (the bare `tor:` callback only opens the preview).

    ``kind`` rides along in the callback so the download lands in the
    right library even when the title cache is gone (bot restart) or was
    never filled (unlinked download). ``allow_kind_change`` adds a second
    row that swaps this keyboard for the kind picker.
    """
    rows = [
        [
            InlineKeyboardButton(
                text=t("download.confirm_button"), callback_data=_tdl(topic_id, imdb_id, kind)
            ),
        ]
    ]
    if allow_kind_change:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("download.change_kind_button"),
                    callback_data=f"tdk:{topic_id}:{imdb_id}" if imdb_id else f"tdk:{topic_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kind_choice_keyboard(topic_id: int, imdb_id: str) -> InlineKeyboardMarkup:
    """«Скачать как фильм / сериал / мультфильм» — asked when the kind
    can't be read off the release, and offered as an override when it can."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("download.confirm_as_button", kind=kind_label(kind)),
                    callback_data=_tdl(topic_id, imdb_id, kind),
                )
            ]
            for kind in KINDS
        ]
    )


def _human_size_ru(n: int) -> str:
    """Russian-style size: ``2,3 Гб`` / ``540 Мб`` / ``999 Кб``.

    GB and TB are formatted with one decimal place using a comma; MB
    and KB drop the fractional part since «540,0 Мб» reads worse than
    «540 Мб» in a tight button label.
    """
    if n >= 1024**4:
        return f"{n / 1024**4:.1f}".replace(".", ",") + " Тб"
    if n >= 1024**3:
        return f"{n / 1024**3:.1f}".replace(".", ",") + " Гб"
    if n >= 1024**2:
        return f"{n // 1024**2} Мб"
    if n >= 1024:
        return f"{n // 1024} Кб"
    return f"{n} Б"


_TRAILER_ICONS = {"trailer": "🎦", "teaser": "🎞", "clip": "📼", "featurette": "🎥"}
_TRAILER_KIND_LABEL = {
    "trailer": "Трейлер",
    "teaser": "Тизер",
    "clip": "Клип",
    "featurette": "Фичуретка",
}


def trailer_alternatives_keyboard(
    trailers: list[dict[str, object]], *, imdb_id: str, start_index: int = 1
) -> InlineKeyboardMarkup:
    """Keyboard for the secondary trailers (all but the main one).

    ``start_index`` is the offset into the full trailers list — the main
    trailer lives at index 0 and is posted as a preview message, so we
    start at 1 here. The callback carries the absolute index so the pick
    handler can look up the trailer in the cache.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for i, trl in enumerate(trailers, start=start_index):
        kind = str(trl.get("kind") or "trailer")
        icon = _TRAILER_ICONS.get(kind, "🎬")
        kind_label = _TRAILER_KIND_LABEL.get(kind, "Видео")
        title = str(trl.get("title") or kind_label)
        lang = trl.get("language")
        if lang == "ru":
            lang_label = "RU"
        elif lang == "en":
            lang_label = "EN"
        elif isinstance(lang, str) and lang:
            lang_label = lang.upper()
        else:
            lang_label = "—"
        # Single-line (Telegram truncates \n on iOS/Android).
        btn_label = f"{icon} {title} · {kind_label} · {lang_label}"
        rows.append([InlineKeyboardButton(text=btn_label[:64], callback_data=f"tr:{imdb_id}:{i}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def season_picker_keyboard(imdb_id: str, seasons: int) -> InlineKeyboardMarkup:
    """One button per season. No «All seasons» button — the per-result
    button labels carry only resolution / release type, so a list mixing
    single-season releases with multi-season bundles would be ambiguous
    («Сезон: 1-5» indistinguishable from «Сезон: 3»). The bot filters
    results to releases that cover exactly the chosen season."""
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for season in range(1, seasons + 1):
        row.append(
            InlineKeyboardButton(
                text=t("download.season_label", n=season),
                callback_data=f"dls:{imdb_id}:{season}",
            )
        )
        # Lay seasons out in rows of 4 so 12-season shows don't blow up the
        # button column.
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def details_keyboard(
    imdb_id: str, query_id: str | None, *, kind: str | None = None
) -> InlineKeyboardMarkup:
    """DetailsV2: [Back | Trailer] on top row, [⬇ Download] full-width below.

    The trailer button's icon mirrors the title kind (🎦 for movies,
    🧼 for series, 🎨 for cartoons) so the card reads consistently.
    """
    trailer_icon = "🧼" if kind == "series" else "🎨" if kind == "cartoon" else "🎦"
    top_row: list[InlineKeyboardButton] = []
    if query_id:
        top_row.append(
            InlineKeyboardButton(text=t("details.button_back"), callback_data=f"b:{query_id}")
        )
    top_row.append(
        InlineKeyboardButton(
            text=f"{trailer_icon} {t('details.button_trailer')}",
            callback_data=f"t:{imdb_id}",
        )
    )
    rows: list[list[InlineKeyboardButton]] = [
        top_row,
        [InlineKeyboardButton(text=t("details.button_download"), callback_data=f"dl:{imdb_id}")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)
