# movie-handler-clients — functional & technical specification

Source of truth for *what this repo does* and *how it is built*. Cross-repo
contract (the MCP servers, end-to-end flows across hosts, `media_id` shape) lives
in `../AGENTS/SPEC.md`; this document is the client-side detail.

## Purpose

The client / orchestration hub of `movie_handler`. It turns natural-language chat
("Найди фильм *Дюна 2* и скачай его") or a pasted video/torrent URL into a
search → confirm → download → playback-link flow, by calling the MCP servers over
streamable-HTTP and tracking everything in `state.sqlite`. Today it is an
**aiogram 3.x Telegram bot** (long-polling). It is an MCP **client**, not a server,
and runs a deterministic algorithmic workflow — no LLM agent.

## Stack

- Python ≥ 3.11, `asyncio`, `uv`.
- `aiogram` 3.x (Telegram, long-polling).
- Official Anthropic `mcp` SDK as a streamable-HTTP **client**.
- `pydantic` v2 + `pydantic-settings` (config/secrets via `.env`).
- `structlog` (JSON in prod, to stderr).
- Persistence: stdlib `sqlite3` (`check_same_thread=False` + one lock) for
  `state.sqlite`; `aiosqlite` for the MCP traffic log.
- Lint/types/tests: `ruff`, `mypy --strict`, `pytest` + `pytest-asyncio` + `respx`.

## Shared `core/`

Platform-agnostic so future web/VK frontends reuse it:

- `config.py` — `Settings` from env + `.env`.
- `logging_conf.py` — `structlog` bootstrap.
- `i18n.py` — Russian UI strings via `t(key, **kwargs)`, keyed for a future
  language switcher (handlers never embed literal Russian).
- `formatters.py` — HTML rendering for Telegram (poster cards, rating links to
  TMDB/IMDb/КиноПоиск, progress bars, size/seeders/resolution labels).
- `mcp_client.py` — `BaseMCPClient`: **self-healing** streamable-HTTP MCP client.
  Starts disconnected (a failed connect at startup is non-fatal); a background
  supervisor reconnects every 15 s; `call_tool` reconnects on demand and drops the
  session on a disconnect-looking error so the supervisor heals it. Pings an
  optional notifier `down` once on drop and `up` once on recovery. Exposes
  `name`, `connected`, `set_notifier`, `start_supervisor`.
  Each session is owned by its own asyncio task (`_run_session`): the transport's
  anyio cancel scope may only be exited by the task that entered it, so every
  other task asks for teardown through an event instead of closing the stack
  itself. Closing it cross-task used to deliver the cancellation to the bot's
  main task and kill the process (2026-07-25).
  Every `call_tool` carries a read timeout (`_CALL_TIMEOUT`, 60 s; per-call
  override via `timeout_seconds`, e.g. 40 s for yt-dlp metadata tools), so a
  silent server surfaces as `MCPClientError` rather than a stuck handler. A
  read timeout keeps the session — only disconnect-looking errors drop it.
- Per-server thin wrappers: `trailer_client.py`, `torrent_client.py` (rutracker),
  `rtorrent_client.py`, `yt_dlp_client.py`, `media_watch_client.py` (httpx client
  for media-watch-web `/api/register`, `/api/records`, `/api/lite/status`).
- `state_db.py` — the `state.sqlite` repository facade (see Persistent state).
- `traffic_log.py` — SQLite request/response log of every MCP call, lazy TTL purge.

## Download entry points

Three ways to start a download; all converge on the same confirm + poller path.

- **(a) Free-text search** → metadata → torrent picker → confirm. Every answer
  ends with «Искать на rutracker» (`rts:<query_id>`, `handlers/rutracker_search.py`)
  — the only row when metadata found nothing or failed. It runs the cleaned query
  (quotes and «сериал/фильм» hints stripped) against the tracker at `limit=50` and
  lists the 10 best-seeded releases by full title, numbered, with a kind icon, size
  and seeders (non-admin size caps apply, per detected kind). A number button
  (`rtp:<topic_id>`) continues as entry point (b).
- **(b) Pasted rutracker topic URL or magnet** (`handlers/rutracker_url.py`) →
  `get_topic_info`, or `register_magnet` when the message has a magnet (with or without the URL)
  → metadata search on the cleaned title → match candidates → confirm. Router
  registered **before** `search` so the broad text filter doesn't swallow URLs.
  Also the landing point of a pick from the direct tracker search.
  `topic_not_indexed` asks for the magnet instead of a Cloudflare hand-off. A magnet of an
  unknown topic has an id from 10^14 up: it gets no forum link and no tracker update.
- **(c) Pasted any-yt-dlp URL** (`handlers/youtube_url.py`) → `probe` → preview →
  confirm. Broad `https?://…`; registered **after** rutracker so its links don't
  double-fire. `?list=` → `list_playlist` (plain-text list). Live streams refused.
  Extractor/upstream failures are reported separately from genuinely unsupported
  URLs; YouTube anti-bot responses explicitly say that the link itself was recognised.
  Confirm waits at most 45 seconds for `start_download`, then reports a visible
  timeout instead of leaving the callback silently pending. The «Смотрю видео…»
  bubble is always resolved: the card's photo is sent *before* the bubble is
  deleted, Telegram's refusal to fetch a thumbnail URL («wrong type of the web
  page content» — static.1tv.ru) falls back to uploading the bytes ourselves
  (8 s / 5 MiB cap) and then to a text-only card, and the error path sends a
  fresh message when the bubble is already gone. Any unexpected failure is logged with a
  traceback and rewritten as `ydl.internal_error`, so a crash can't read as a
  frozen bot. Genuine cancellation (shutdown) is logged and re-raised, not
  turned into user-facing copy.

(a) and (b) join the `tdl:<topic_id>[:<imdb_id>[:<kind code>]]` confirm callback →
rutracker `.torrent` fetch → `rtorrent.add_torrent` (with `kind` → destination
dir, and `folder` → a Plex library folder `Title (Year) {imdb-tt…}` for films and
cartoons or `{tmdb-N}` for series, built in `core/plex.py` from `TitleCache` +
`MovieMetaCache.tmdb_id`; none for unlinked `rt-` downloads or a series with no
TMDB id). (c)
goes through `ydl:<token>` (token from `ydl_cache`, to fit Telegram's 64-byte
`callback_data`) → `yt-dlp-mcp.start_download`. Both insert a `downloads` row.

On a confirmed new download, only a structured `torrent_unavailable` from
the indexed RuTracker path triggers `get_magnet_link` for the same topic.
Submit that magnet to rtorrent with the same routing and persistence as a file.
If submission is unavailable, offer the magnet in chat. Replacement still
requires a .torrent. No magnet retry after an ambiguous add or validation error.

## Media kind

`core/media_kind.py`. The kind (`movie | series | cartoon`) picks the rtorrent
directory and the media-watch registration mode (one file vs one record per
episode), so a wrong one files a series under movies and registers its largest
episode as "the film".

- **Carried in the confirm button** as a one-letter code (`m`/`s`/`c`), which wins
  over the in-memory title cache — a restart between preview and confirm, or an
  unlinked download with no imdb id, no longer falls back to the default dir.
  Buttons without a code (sent before 2026-11-29) still use the cache.
- **Card flow (a):** the code is the card's kind (search result, `cartoon` from
  details).
- **Topic flow (b):** `detect_kind(title, forum_name)` reads the release —
  season/episode markers in the title («Сезон: 1», «Серии: 1-8 из 8», `[01-05 из
  05]`, `S01E02`) → series, whatever the forum; else the forum name («…сериалы»,
  «Мультсериалы» → series; «…мультфильмы», «Аниме» → cartoon; «…кино», «…фильмы»
  → movie); else unknown. `resolve_kind` reconciles it with a matched card:
  series evidence on the release wins, a `cartoon` card survives a «кино» forum,
  otherwise release first, card second.
- The confirm message shows «Тип: 📺 сериал» and an «Изменить тип» button
  (`tdk:<topic_id>[:<imdb_id>]`) that swaps the keyboard for «Скачать как фильм /
  сериал / мультфильм». Unlinked and undetected → that picker is shown outright
  (the bot asks instead of guessing). With several candidates each button carries
  its own resolved kind; «Скачать без привязки» uses the detected kind or opens
  the picker.
- An unlinked download stores the cleaned topic title («Название (год)», cached
  under `rt-<topic_id>`) rather than the raw .torrent name.
- Wrong anyway → «Изменить тип» in `/torrents` (below).

## Search → confirm pipeline

1. **Search.** Free text → `search_movie` → aggregated candidates (rating /
   country / kind), cached in `SearchCache`.
2. **Details.** Tap a hit → `get_movie_details` → poster + facts + buttons
   `[← К списку]` `[Трейлер]` `[↓ Скачать]`. Title icon 🎬 / 🎨 / 📺 by kind.
   `kind` prefers the originating search result (movie vs series) and only
   overrides to `cartoon` from details — keeps series out of the movie dir.
3. **Download (movie/cartoon).** `↓ Скачать` → rutracker search by `{title} {year}`
   with a **no-year fallback** (some releases tag production year, not premiere) →
   flat top-10 list sorted by seeders, each row `2,3 Гб • раздают 133 • 720p • SDR`
   (Russian comma sizes; resolution normalised, `4K→2160p`; HDR binary; source tags
   dropped).
4. **Download (series).** `↓ Скачать` → season picker (count from
   `MovieDetails.number_of_seasons`); picking a season searches by **title only** at
   `limit=50`, then client-side `_parse_seasons` keeps releases whose parsed season
   set contains the pick (bundles like «Сезон: 1-5» match). Never year-qualify a
   series query.
5. **Pick release.** Preview = full title + rutracker topic link + a single
   confirm button (`tdl:`). The `.torrent` fetch + rtorrent push fire only after
   confirm; the confirm button is removed on the second tap to block double-fire.

## Completion poller (bot-side)

Every **60 s** the bot iterates `state.list_pending()` and dispatches by
`download.source` in `_process_one`:

- `source != "yt-dlp"` → `rtorrent.get_download_status(info_hash)`; on complete
  prefer `base_path` over `directory` for the content path.
- `source == "yt-dlp"` → `yt-dlp-mcp.get_download_status(task_id)`; pick `output_path`.

Both converge on `_register_and_notify`: `media_watch.register(media_id, …)` →
save `watch_records` + `mark_registered` + send the watch URL. On failure, retry
up to `MAX_REGISTER_ATTEMPTS = 5` ticks, then `register_failed` (admin must reset —
see deferred `/reretry`). Every **60th tick (~1 h)** the bot pulls `GET /api/records`
and prunes dead `watch_records` / orphan `downloads` (files deleted on disk fall
out of `/list`).

### Lite copies (browser-playable versions)

media-watch-web may need minutes to ~6 hours to produce a copy a browser can
play. The watch link exists at once; the bot tells the user when the copy is done.

- **Contract.** Every item of the register response's `records[]` may carry
  `lite_status` (`""` / `not_needed` / `pending` / `running` / `ready` / `failed`)
  and `lite_mode`; a record is *being prepared* iff the status is `pending` or
  `running`. Servers that predate the feature omit both (read as `""`).
  `GET /api/lite/status?ids=a,b,…` (same Bearer token) returns `enabled`,
  `queue_length`, `current`, `worker` and `records: {id: {status, mode, percent,
  error}}` — only ids that still exist. 404 (old server) and 503 (API off) make
  `MediaWatchClient.lite_status()` return `None`; ids go ≤50 per request.
- **First message.** Unchanged when nothing is being prepared. Otherwise the
  usual link(s) plus `download.lite_pending_note` («версия для просмотра в
  браузере ещё готовится… пришлю сообщение»); those records are stored with
  `watch_records.lite_state = 'waiting'`. The admin fan-out copy gets the same line.
- **Follow-up (`_follow_up_lite_copies`, every tick).** Phase 1: one
  `lite_status` call for all waiting ids → per record `ready`/`not_needed` →
  `lite_state='ready'`; `failed` → `'failed'` + `lite_error`; id absent (record
  deleted) or status `""` → tracking dropped silently; `pending`/`running`/unknown
  → keep waiting. `None` or an exception → nothing changes this tick. Phase 2:
  every download with resolved records and none waiting gets **one** message
  (`download.lite_ready`, `…_ready_series` with the `/series/<media_id>` link, or
  `…_failed[_series]` + shortened server error + «оригинал можно скачать»), sent to
  the owner and to the admins with `notify_downloads` (the first message's
  recipients, re-derived at send time); then `clear_lite` resets the rows to `''`.
- **Restart safety.** Both phases work off SQLite: a restart mid-encode keeps
  `waiting`, a restart between resolving and sending keeps `ready`/`failed` until
  the message is out, and clearing right after the owner's send prevents repeats.
  A transient Telegram error (network / 5xx / 429) on the owner's send leaves the
  rows for the next tick; permanent errors are logged and dropped.

## Persistent state

**`state.sqlite`** (`STATE_DB_PATH`, default `.cache/state.sqlite`), schema versioned
via `PRAGMA user_version` (current **2**). On a version mismatch the migration drops
`downloads`, `watch_records`, `notifications` (preserving `users` + `user_identities`)
— no backfill; the bot re-registers fresh.

- `users` — `id`, `display_name`, `is_admin` (bootstrapped from `ADMIN_TELEGRAM_IDS`),
  `notify_downloads` (admin opt-in DM on others' completions, via `/notify_toggle`).
- `user_identities` — PK `(platform, external_id)`, `chat_id`, `meta`; ready for
  VK/web frontends without schema change.
- `downloads` — `info_hash` UNIQUE (**overloaded**: 40-char BT hash for rutracker,
  16-char yt-dlp `task_id`; `_normalise_info_hash` upper-cases only the BT shape),
  `media_id` (composite cross-server key), `imdb_id` (nullable, metadata only),
  `kind`, `title`, `description`, `poster_url`, `state`
  (`downloading`/`complete_pending_register`/`registered`/`register_failed`/`cancelled`),
  `source`, `register_attempts`, timestamps.
- `watch_records` — one per playable item; `(download_id, media_watch_id)` UNIQUE;
  `watch_url`, `stream_url`, `file_path`, `season`, `episode`, `lite_state`
  (`''` untracked / `waiting` / `ready` / `failed` — see Lite copies), `lite_error`.
- `notifications` — sent-notification ledger (`status`: `sent`, `lite_ready`,
  `lite_failed`).

Purely additive columns (`users.notify_downloads`, `watch_records.lite_*`) are
added by idempotent `ALTER TABLE … ADD COLUMN` after the DDL, **not** by a
`user_version` bump — existing rows survive.

**In-memory caches** (`telegram/`): `SearchCache`, `TitleCache`
(`(title, year, kind, seasons)`), `TorrentCache`, `TrailerCache`, `MovieMetaCache`
(poster + description stashed at details time to skip a re-fetch on download),
`YtDlpCache` (token → `(url, title)`).

## Slash commands & bot menu

`bot.set_my_commands` registers the user menu: `/start`, `/status`, `/list`,
`/torrents`.
Admins additionally get `/notify_toggle` and `/global_list` via per-chat
`BotCommandScopeChat`. `/whoami` works but is hidden.

- `/start` — greeting; covers all three entry points.
- `/status` (rtorrent's `message` is shown as a ⚠️ line, also in the `/torrents` card) — in-flight downloads with a progress bar (both rtorrent + yt-dlp
  branches). "not_configured" means the server URL is genuinely unset (a
  configured-but-down client raises and degrades, it isn't "not configured").
  Admins also get the lite-copy queue from `lite_status()` at the bottom (queue
  length, current title + percent + worker, or «очередь пуста»); skipped silently
  when media-watch lacks the endpoint, has the feature off, or is slow (5 s cap).
- `/list` — the user library, one row per title (🎬/🎨/📺), each a Telegram
  hyperlink to `/watch/<media_id>`; series collapsed to one line linking to
  `/series/<media_id>`.
- `/torrents` — manage rtorrent downloads (`handlers/torrents.py`). Admins see
  every download in rtorrent's session (owner shown, «не через бота» for ones added
  by hand); users see only their own `state.sqlite` rows (non-yt-dlp, not
  cancelled) that are still in rtorrent. Paginated list (8/page): kind icon
  (🎬/📺/🎨 — the bot row's kind, else `Download.kind` from rtorrent-mcp, else ❔),
  name, state, percent; tap → card (with «Тип: …») and four actions, each
  re-checking ownership:
  - «Удалить раздачу» → `rtorrent.remove` (files kept); an in-flight row becomes
    `cancelled`, a registered one stays in `/list`.
  - «Удалить вместе с файлами» → `rtorrent.remove(delete_data=True)` (server-side
    path guards), then media-watch `DELETE /api/records/<media_id>?purge=1`
    (episodes + remuxed share mp4s) — only for downloads the bot owns a row for —
    and `state_db.delete_download`. Foreign torrents' share files go with the
    hourly sweep.
  - «Обновить с трекера» → topic id from `media_id` `rt-N` or the ruTorrent
    comment URL → `get_torrent_file` → `rtorrent.replace_torrent`; unchanged hash
    → «не изменился»; changed → `state_db.replace_download_hash` (row back to
    `downloading`, poller re-registers idempotently). On `topic_not_indexed` one
    search by the stored title, then a retry. Cloudflare challenges go
    through the usual hand-off with retry.
  - «Изменить тип» (`trt:k:` → `trt:km:`/`ks:`/`kc:`) → `rtorrent.move_download`
    (payload renamed into the other kind's dir; in-flight downloads continue
    there). Only after a successful move: for a row that already went through
    registration, media-watch `DELETE …?purge=1` (the old records and their share
    mp4s are wrong for the new kind) and `state_db.change_download_kind` — kind
    updated, watch records dropped, row back to `downloading`, so the poller
    re-registers under the new kind within a minute and sends new links. A torrent
    without a bot row is just moved.
  Both deletions ask for confirmation. Callback data `trt:<op>:<hash|page>`.
- `/whoami` — user id + admin flag (hidden).
- `/notify_toggle` (admin) — flip per-admin DM-on-any-completion.
- `/global_list` (admin) — every user's downloads; chunked to respect Telegram's
  4096-char message cap.

## Project structure

```
src/movie_handler_clients/
  core/         config, logging_conf, i18n, formatters, mcp_client, traffic_log,
                state_db, media_kind, trailer_client, torrent_client,
                rtorrent_client, yt_dlp_client, media_watch_client
  telegram/
    bot.py      entrypoint: routers, MCP clients + supervisors + admin notifier,
                set_my_commands, 60 s completion poller (+ lite-copy follow-up)
                + ~hourly prune
    keyboards.py, *_cache.py (search/title/torrent/trailer/movie_meta/ydl)
    handlers/   search, rutracker_search, details, status, list, torrents,
                whoami, admin (notify_toggle/global_list), rutracker_url,
                youtube_url
deploy/         systemd units (movie-handler-telegram + per-MCP) + update.sh
tests/          unit/ (handlers, formatters, traffic log, caches, completion flow,
                lite follow-up, media-watch client),
                integration/ (live Telegram getMe + MCP tools/list, opt-in)
```

## Current state

- ✅ Telegram bot live: all three download entry points, completion poller, prune,
  self-healing MCP clients, admin notifications.
- ⏳ Web (FastAPI + WebSocket) frontend — not started.
- ⏳ VK (`vkbottle`) frontend — not started.
- ⏳ Deferred `/reretry` admin command — see `AGENTS/STATE.md`.

## Data sources & dependencies

MCP servers (over streamable-HTTP with Bearer `MCP_AUTH_TOKEN`): `movie-metadata-mcp`
(8765), `movie-trailer-mcp` (8766), `rutracker-torrent-mcp` (8767), `rtorrent-mcp`
(8768, optional), `yt-dlp-mcp` (8769, optional). HTTP: media-watch-web `/api/*`.
See `../AGENTS/SPEC.md` for the cross-repo map and `AGENTS/ENV.md` for URLs/tokens.
