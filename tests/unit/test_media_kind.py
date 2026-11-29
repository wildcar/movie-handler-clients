"""Kind detection from tracker releases and its callback-data codes."""

from __future__ import annotations

import pytest

from movie_handler_clients.core.media_kind import (
    KINDS,
    detect_kind,
    kind_code,
    kind_from_code,
    kind_label,
    resolve_kind,
)


@pytest.mark.parametrize(
    ("title", "forum", "expected"),
    [
        # Episode markers in the title — the forum doesn't matter.
        (
            "Тяжёлый люкс / Сезон: 1 / Серии: 1-8 из 8 (Иван Иванов) [2025, WEB-DL 1080p]",
            None,
            "series",
        ),
        (
            "Во все тяжкие / Breaking Bad / Сезон 1-5 [2008-2013, BDRip]",
            "Зарубежное кино",
            "series",
        ),
        ("Чернобыль / Chernobyl [01-05 из 05] (2019) WEB-DL", None, "series"),
        ("Severance S02 1080p ATVP WEB-DL", None, "series"),
        ("The Bear S01E03 720p", None, "series"),
        ("Клан Сопрано / 2 сезон / полный", None, "series"),
        # Nothing in the title — the forum decides.
        (
            "Одни из нас / The Last of Us (Крейг Мейзин) [2023]",
            "Зарубежные сериалы (HD Video)",
            "series",
        ),
        ("Смешарики (2004)", "Мультсериалы", "series"),
        ("Душа / Soul (Пит Доктер) [2020, BDRip]", "Зарубежные мультфильмы", "cartoon"),
        ("Дюна / Dune (Дени Вильнёв) [2021, BDRip 1080p]", "Зарубежное кино (HD Video)", "movie"),
        ("Брат (Алексей Балабанов) [1997, DVDRip]", "Наше кино", "movie"),
        # Nothing at all.
        ("Дюна / Dune (Дени Вильнёв) [2021, BDRip 1080p]", None, None),
        ("Концерт в Альберт-холле [2019]", "Музыкальное видео", None),
        # Titles that merely contain look-alike words stay movies.
        ("Сезон охоты / Open Season [2006, BDRip]", "Зарубежные мультфильмы", "cartoon"),
        ("Серийный убийца [2019, WEB-DL]", "Зарубежное кино", "movie"),
        ("S1m0ne / Симона [2002, BDRip]", "Зарубежное кино", "movie"),
    ],
)
def test_detect_kind(title: str, forum: str | None, expected: str | None) -> None:
    assert detect_kind(title, forum) == expected


def test_resolve_kind_prefers_series_evidence_then_cartoon_then_release() -> None:
    # The release says series — the matched card can't talk it out of it.
    assert resolve_kind("series", "movie") == "series"
    assert resolve_kind("series", "cartoon") == "series"
    # Cartoon is a metadata-genre verdict; a «кино» forum doesn't undo it.
    assert resolve_kind("movie", "cartoon") == "cartoon"
    assert resolve_kind(None, "cartoon") == "cartoon"
    # Otherwise the release wins, and the card fills in when it is silent.
    assert resolve_kind("movie", "series") == "movie"
    assert resolve_kind(None, "series") == "series"
    assert resolve_kind(None, None) is None


def test_codes_round_trip_and_labels() -> None:
    for kind in KINDS:
        assert kind_from_code(kind_code(kind)) == kind
    assert kind_code(None) == ""
    assert kind_from_code("") is None and kind_from_code("x") is None
    assert kind_label("series") == "📺 сериал"
    assert "не определён" in kind_label(None)
