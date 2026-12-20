from movie_handler_clients.core.plex import plex_folder_name


def test_film_uses_imdb_hint() -> None:
    assert (
        plex_folder_name(
            title="Гринч", year=2018, kind="movie", imdb_id="tt2709692", tmdb_id=360920
        )
        == "Гринч (2018) {imdb-tt2709692}"
    )


def test_series_uses_tmdb_hint_only() -> None:
    assert (
        plex_folder_name(title="Show", year=None, kind="series", imdb_id="tt1234567", tmdb_id=7)
        == "Show {tmdb-7}"
    )
    assert (
        plex_folder_name(title="Show", year=2020, kind="series", imdb_id="tt1234567", tmdb_id=None)
        is None
    )


def test_no_title_or_bad_id_gives_none() -> None:
    assert (
        plex_folder_name(title=" ", year=2018, kind="movie", imdb_id="tt2709692", tmdb_id=None)
        is None
    )
    assert (
        plex_folder_name(title="X", year=2018, kind="cartoon", imdb_id="rt-1", tmdb_id=None) is None
    )


def test_braces_in_title_do_not_fake_a_hint() -> None:
    assert (
        plex_folder_name(title="A {b}", year=None, kind=None, imdb_id="tt2709692", tmdb_id=None)
        == "A (b) {imdb-tt2709692}"
    )
