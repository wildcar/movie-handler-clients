"""Stash extra metadata fields (description, poster URL, TMDB id) keyed by IMDb id.

Populated when the user opens the details card; consumed when the
download tap pushes a Download row into ``state_db`` so the registration
to media-watch-web on completion can carry the same poster/description
the user already saw, without a second ``get_movie_details`` round-trip.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass


@dataclass(frozen=True)
class MovieMeta:
    description: str = ""
    poster_url: str = ""
    # Plex matches series by TMDB/TVDB id only, not IMDb — see plex.py.
    tmdb_id: int | None = None


class MovieMetaCache:
    def __init__(self, capacity: int = 2048) -> None:
        self._store: OrderedDict[str, MovieMeta] = OrderedDict()
        self._capacity = capacity

    def put(
        self,
        imdb_id: str,
        *,
        description: str = "",
        poster_url: str = "",
        tmdb_id: object = None,
    ) -> None:
        self._store[imdb_id] = MovieMeta(
            description=description or "",
            poster_url=poster_url or "",
            tmdb_id=tmdb_id if isinstance(tmdb_id, int) and tmdb_id > 0 else None,
        )
        self._store.move_to_end(imdb_id)
        while len(self._store) > self._capacity:
            self._store.popitem(last=False)

    def get(self, imdb_id: str) -> MovieMeta | None:
        meta = self._store.get(imdb_id)
        if meta is not None:
            self._store.move_to_end(imdb_id)
        return meta


__all__ = ["MovieMeta", "MovieMetaCache"]
