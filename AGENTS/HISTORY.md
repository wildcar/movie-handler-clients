# History

Newest first. Each entry ≤5 lines using the format in `AGENTS.md`. Repo-local log;
cross-repo context lives in `../AGENTS/HISTORY.md`.

---

## 2026-12-29 · Show rtorrent errors
- What: `/status` and the `/torrents` card print `Download.message`.
- Why: A failed download looked merely paused in the bot.
- Files: src/movie_handler_clients/{core/i18n,telegram/handlers/{status,torrents}}.py, tests/unit/test_status.py, AGENTS/
- Next: Check after the `homesrv` deploy.

## 2026-12-29 · Paste a magnet, no Cloudflare loop on links
- What: Magnets are accepted alone or with a topic URL. Unindexed topics ask for a magnet. «Обновить с трекера» finds the topic by title first.
- Why: A pasted link opened the forum, whose verification loops forever.
- Files: src/movie_handler_clients/{core/{torrent_client,i18n}.py,telegram/handlers/{rutracker_url,details,torrents}.py}, tests/unit/, AGENTS/
- Next: Watch the first real download from a pasted magnet.

## 2026-12-27 · Indexed torrent fallback
- What: On metadata unavailability, confirm uses the same topic's magnet and keeps the existing routing and state handling. Preserve MCP peers dependencies on updates.
- Why: Some public .torrent caches are incomplete and a swarm may respond later on the media host.
- Files: src/movie_handler_clients/{core,telegram/handlers/details.py}, tests/unit/test_rutracker_flows.py, deploy/update.sh, AGENTS/
- Next: Verify against the deployed RuTracker MCP.

## 2026-12-20 · Plex library folder on rutracker downloads
- What: the `tdl:` confirm passes `folder` = `Title (Year) {imdb-tt…}` (films/cartoons) or `{tmdb-N}` (series) to `add_torrent`; `MovieMetaCache` keeps `tmdb_id`.
- Why: Plex guesses titles from release file names and missed «Гринч»; an id hint makes the match exact.
- Files: `core/plex.py`, `core/rtorrent_client.py`, `telegram/{movie_meta_cache,handlers/details,handlers/rutracker_url}.py`, tests.
- Next: deploy with `rtorrent-mcp`; check the first film in Plex.

## 2026-12-16 · Lite copies: «ещё готовится» note + second message when ready
- What: `MediaWatchClient.lite_status()` (chunked, `None` on 404/503); `watch_records.lite_state/lite_error` via idempotent ALTER; completion message notes a pending browser version; poller resolves waiting records every tick and sends one ready/failed follow-up per download; `/status` shows admins the encode queue.
- Why: media-watch-web now prepares browser-playable copies for minutes to hours after registration — the link worked before the video did.
- Files: `core/{media_watch_client,state_db,i18n}.py`, `telegram/bot.py`, `telegram/handlers/status.py`, `tests/unit/test_{lite_follow_up,media_watch_client,completion_flow,state_db}.py`, `AGENTS/{SPEC,STATE}.md`, `README.md`.
- Next: deploy after the matching `media-watch-web` release; watch a real encode end to end.

## 2026-11-29 · Direct rutracker search, kind detection, «Изменить тип»
- What: «Искать на rutracker» under every search answer (`rts:`/`rtp:`); kind read off the release (`core/media_kind.py`), shown/changeable/asked in the confirm and carried in `tdl:…:<code>`; `/torrents` shows the kind and moves a download between kinds (`move_download` → purge → re-register).
- Why: «Тяжёлый люкс» wasn't in the metadata sources (dead end), and pasted by link it was filed and registered as a movie.
- Files: `core/{media_kind,i18n,state_db,rtorrent_client}.py`, `telegram/keyboards.py`, `telegram/handlers/{search,rutracker_search,rutracker_url,details,torrents}.py`, tests.
- Next: deploy `rtorrent-mcp` on `homesrv`, then the bot; re-file the misplaced series via `/torrents`.

## 2026-11-08 · /torrents: progress line instead of lingering confirm buttons
- What: on «Да, удалить» / «Обновить» the card is replaced at once by «⏳ Удаляю… / Проверяю…» with no keyboard; the result message replaces it.
- Why: deleting files takes a while and the confirm buttons stayed up, which looked like the tap was lost.
- Files: `telegram/handlers/torrents.py`, `core/i18n.py`, `tests/unit/test_torrents.py`.
- Next: —

## 2026-11-08 · /torrents: manage rtorrent downloads
- What: new `handlers/torrents.py` — paginated list (admin: all, user: own), card with «Удалить раздачу» / «Удалить вместе с файлами» / «Обновить с трекера»; `state_db.{list_torrent_downloads,replace_download_hash,delete_download}`; clients gain `remove(delete_data)`, `replace_torrent`, `media_watch.delete(purge=)`.
- Why: users asked to see and clean up their downloads and to pick up updated rutracker releases.
- Files: `telegram/handlers/torrents.py`, `telegram/bot.py`, `core/{state_db,rtorrent_client,media_watch_client,i18n}.py`, `tests/unit/test_torrents.py`.
- Next: deploy bot after `rtorrent-mcp` + `media-watch-web` are live on `homesrv`.

## 2026-10-13 · Admin's «Проверку прошёл» replays in the user's chat
- What: the parked retry now remembers the requester (`User`) and the origin message; when someone else (an admin) presses the button, `on_challenge_passed` replays with the callback query re-addressed (`model_copy`) to the requester and their message, and tells the admin «Запрос повторён у пользователя». Admin ping text updated accordingly.
- Why: a user hit Cloudflare, the admin solved it and pressed retry — «N раздач, выберите размер и качество» arrived in the admin's chat, the user got nothing.
- Files: `telegram/challenge.py`, `telegram/handlers/{details,rutracker_url}.py`, `core/i18n.py`, `tests/unit/test_challenge.py`.
- Next: —

## 2026-09-14 · Log handled probe rejections; honest «not a bot» message
- What: `_probe_and_render` logs `ydl.probe_rejected` (url, error code, first line of the upstream message) for handled `probe` errors; `ydl.youtube_blocked` says the server's YouTube cookies are probably stale and an admin is needed instead of «попробуйте позже».
- Why: three `youtu.be/XgnBN8BLc-o` attempts produced only «YouTube отклонил запрос сервера» with nothing in the journal — the cause (yt-dlp 2026.03.17 + read-only cookies on `homesrv`) had to be dug out of `mcp_traffic.sqlite` and a manual `health_check`.
- Files: `telegram/handlers/youtube_url.py`, `core/i18n.py`, `AGENTS/{STATE,HISTORY}.md`.
- Next: server-side fix is in `yt-dlp-mcp` (update unit, cookies 0660) — apply on `homesrv`.

## 2026-09-12 · «Проверку прошёл» retry button on the challenge hand-off
- What: the challenge message gained a second button that replays the interrupted action (`_run_torrent_search`, `_run_torrent_confirm`, `_run_topic_lookup` split out for it); retries park in-process (30 min, single-shot); `manual_auth_required` now says "сессия разлогинена, войдите", not "Cloudflare".
- Why: after solving Turnstile via VNC there was nothing to press — repeating the request hit the same message, and the login-form screen was mislabelled as a Cloudflare check.
- Files: `telegram/challenge.py`, `telegram/bot.py`, `telegram/handlers/{details,rutracker_url}.py`, `core/i18n.py`, `AGENTS/STATE.md`, `tests/unit/test_challenge.py`.
- Next: —

---

## 2026-08-21 · Cloudflare-challenge hand-off button
- What: on `cloudflare_challenge`/`manual_auth_required` the bot writes a one-time token and sends admins an inline button to the gated noVNC page; non-admins get a wait note. New env: `RUTRACKER_CHALLENGE_URL_BASE`, `RUTRACKER_CHALLENGE_TOKEN_PATH`.
- Why: solving Turnstile required an operator SSH tunnel; now it's one tap from a phone via `rtcc.wildcar.org` (gate lives in rutracker-torrent-mcp/deploy).
- Files: `telegram/challenge.py`, `core/{config,i18n}.py`, `telegram/handlers/{details,rutracker_url}.py`, `deploy/movie-handler-telegram.service`, `.env.example`, `tests/unit/test_challenge.py`.
- Next: —

---

## 2026-07-25 · Send the preview card before deleting the bubble
- What: `answer_photo` failures no longer lose the card: the bubble is deleted only on success, a URL Telegram won't fetch is re-sent as uploaded bytes, then as a text card; `_safe_edit` falls back to a new message.
- Why: 1tv thumbnails come back to Telegram as «wrong type of the web page content», and the bubble had already been deleted — the user saw «Смотрю видео…» blink out into silence.
- Files: `AGENTS/{SPEC,STATE}.md`, `handlers/youtube_url.py`, `tests/unit/test_youtube_url.py`.
- Next: —

## 2026-07-25 · Stop a stale-session reconnect from killing the bot
- What: MCP sessions moved into per-client owner tasks (no cross-task cancel-scope exit); read timeout on every `call_tool` (40 s for yt-dlp metadata); the «Смотрю видео…» bubble always resolves, `ydl.internal_error` added.
- Why: A pasted video URL after the media-host session went stale reconnected from the handler task, cancelled the main task, and exited the process — the user just saw «Смотрю видео…» forever.
- Files: `AGENTS/{SPEC,STATE}.md`, `core/{mcp_client,yt_dlp_client,i18n}.py`, `handlers/youtube_url.py`, `tests/unit/{test_mcp_client,test_youtube_url}.py`.
- Next: Deployed on `r1117636`; watch for `mcp.session_lost` / `mcp.call_timeout` in the journal.

## 2026-07-21 · Correct Telegram bot deployment host
- What: Corrected deploy docs: the bot and its local MCPs run on `r1117636`, not `homesrv`.
- Why: Maintainer correction confirmed by the active local systemd units and `/opt/movie-handler-clients` checkout.
- Files: `AGENTS.md`, `AGENTS/ENV.md`, `AGENTS/HISTORY.md`.
- Next: Keep media-service operations such as yt-dlp cookies on `homesrv`.

## 2026-07-21 · Report stalled yt-dlp download confirmation
- What: Bounded the `start_download` callback at 45 seconds and show a visible timeout message when the MCP call stalls.
- Why: Telegram acknowledged the button and hid it, but a hung production probe left the handler waiting forever with no follow-up.
- Files: `AGENTS/SPEC.md`, `AGENTS/STATE.md`, `core/i18n.py`, `handlers/youtube_url.py`, `tests/unit/test_youtube_url.py`.
- Next: Pair with the server-side metadata subprocess timeout in `yt-dlp-mcp`.

## 2026-07-21 · Distinguish YouTube anti-bot failures from invalid links
- What: Pasted-video probe errors now report recognised-but-rejected YouTube URLs separately from unsupported URLs; added regression coverage for the reported `youtu.be` link.
- Why: YouTube's `Sign in to confirm you’re not a bot` response was misleadingly shown as «ссылка не распознана».
- Files: `AGENTS/SPEC.md`, `AGENTS/STATE.md`, `core/i18n.py`, `handlers/youtube_url.py`, `tests/unit/test_youtube_url.py`.
- Next: Rotate production YouTube cookies or add a PO-token provider if anti-bot rejection persists.

## 2026-06-23 · Migrate harness to agent-template layout
- What: Added `AGENTS.md`, `CLAUDE.md` pointer, `AGENTS/{SPEC,STATE,HISTORY,MEMORY,ENV}.md`, `docs/adr/TEMPLATE.md`; folded `history.md`/`env.md` in.
- Why: Adopt the standard `wildcar/agent-template` harness across the workspace.
- Files: `AGENTS.md`, `CLAUDE.md`, `AGENTS/*`, `docs/adr/TEMPLATE.md`.
- Next: Keep README as the human setup guide; harness drives agent work.

## 2026-06-14 · Self-healing MCP clients + admin connect-loss notifications
- What: `BaseMCPClient` no longer fatal on startup; background supervisor reconnects every 15 s, `call_tool` reconnects on demand; admins pinged `mcp_down`/`mcp_up`.
- Why: A media-host blip at bot restart left clients `None` for the process life, silently breaking downloads.
- Files: `core/mcp_client.py`, `telegram/bot.py`, `core/i18n.py`, tests.
- Next: `None` now means URL unset (truly "not_configured"); configured-but-down clients raise and callers degrade.

## 2026-04-27 · Pasted-YouTube-URL flow + generic yt-dlp downloads
- What: `handlers/youtube_url.py` claims any URL; playlist→`list_playlist` text list, single→`probe`→preview→`start_download`; poller `_process_one` dispatches by `source`.
- Why: Same mid-pipeline preview/confirm UX for any yt-dlp-supported URL via the new `yt-dlp-mcp`.
- Files: `core/yt_dlp_client.py`, `handlers/youtube_url.py`, `telegram/bot.py`, `telegram/ydl_cache.py`, `core/i18n.py`, tests.
- Next: Pair deploy with media-watch-web (media_id regex extended to `dl-…`); live streams refused upfront.

## 2026-04-27 · kind=cartoon plumbing + 🎨 marker
- What: `Kind` extended to movie|series|cartoon; details/`/list`/`tdl:` route animated movies to `Cartoon/` with a 🎨 icon.
- Why: Centralised cartoon detection in movie-metadata-mcp; bot just plumbs the kind through to rtorrent + media-watch.
- Files: `handlers/details.py`, `core/formatters.py`, `telegram/keyboards.py`, `core/i18n.py`.
- Next: Pair deploy with movie-metadata-mcp + rtorrent-mcp + media-watch-web.

## 2026-04-26 · Torrent picker — flat top-10 list
- What: Replaced bucketed «3 пина + Показать ещё» with one seeders-sorted top-10 list; labels `2,3 Гб • раздают 133 • 720p • SDR` (HDR binary, source tags dropped).
- Why: Bucketed layout was hard to scan and mixed resolution with unused source tags.
- Files: `telegram/keyboards.py`, `core/formatters.py`, `core/i18n.py`.
- Next: Removed `pinned_torrents`/`torall:` handler and now-unused i18n keys.

## 2026-04-26 · Composite media-id + pasted-rutracker-URL flow
- What: Added `downloads.media_id` (`rt-<topic_id>`); `imdb_id` demoted to nullable metadata; new `handlers/rutracker_url.py` (topic URL → `get_topic_info` → metadata match → `tdl:` confirm).
- Why: imdb_id PK collided across releases of one film; users wanted to paste a topic URL.
- Files: `core/state_db.py`, `core/media_watch_client.py`, `handlers/rutracker_url.py`.
- Next: Schema reset via `user_version`→2 (drops downloads/watch/notifications); pair with media-watch-web `wipe-records.php`.

## 2026-04-25 · «Показать ещё» in place + release-pick confirm step
- What: `torall:` edits the original markup instead of a new card; `tor:` shows a preview + single «⬇️ Скачать» that fires the new `tdl:` confirm; button removed on tap.
- Why: Fewer cards, and a confirm step before committing the rtorrent push (block double-tap re-fire).
- Files: `telegram/handlers/details.py`, `telegram/keyboards.py`.
- Next: `tdl:` owns the actual rutracker fetch + rtorrent push.

## 2026-04-25 · Strict single-season filter, drop «Все сезоны»
- What: Season-filtered list keeps only releases whose parsed season set is exactly `{chosen}`; removed «Все сезоны» button (`dla:` kept as no-op).
- Why: Mixing «Сезон: 1-5» bundles with «Сезон: 3» releases was ambiguous at pick time.
- Files: `telegram/handlers/details.py`, `telegram/keyboards.py`.
- Next: —

## 2026-04-25 · Series search: drop year, parse season ranges client-side
- What: Series queries omit year and `S0N`; fetch limit=50 by title, `_parse_seasons` matches «Сезон: 3», «1-5», `S03`, `S03E07`, etc.
- Why: Russian rutracker tags multi-season releases with year ranges, not scene `S0N`; year-qualified queries returned zero (Breaking Bad).
- Files: `telegram/handlers/details.py`.
- Next: Movies unchanged (year-qualified + no-year fallback); header reads «Title — сезон N».

## 2026-04-25 · Season picker before rutracker search
- What: Series «⬇️ Скачать» opens a season picker (count from new `MovieDetails.number_of_seasons`); pulled the search→list flow into `_run_torrent_search`.
- Why: Let the user pick a season before searching; movies skip the picker.
- Files: `telegram/handlers/details.py`, `telegram/title_cache.py`.
- Next: Later tightened to strict single-season filter.

## 2026-04-25 · /list command, status hint, bot menu
- What: New `/list` (registered downloads as watch-URL hyperlinks); completion msg gains a `/status` hint; `set_my_commands` registers the menu.
- Why: Give users a library view and a discoverable command menu.
- Files: `telegram/handlers/list.py`, `core/state_db.py` (`list_user_registered`), `telegram/bot.py`.
- Next: —

## 2026-04-25 · Year-mismatch fallback for rutracker search
- What: `on_download` retries with the bare title when the year-qualified search returns empty.
- Why: TMDB/Kinopoisk report premiere year, rutracker tags production year (Чебурашка 2: 2026 vs 2025) → zero hits.
- Files: `telegram/handlers/details.py`.
- Next: Captcha/not_configured errors stay silent during the fallback.

## 2026-04-25 · Use metadata title (not rtorrent filename) for registered downloads
- What: Reversed precedence — persist the cached metadata title (+year) as the Download title, fall back to the rtorrent name only when the cache was evicted.
- Why: The .torrent filename leaked into the watch-page header.
- Files: `telegram/handlers/details.py`.
- Next: Existing rows keep their old title until re-registered.

## 2026-04-25 · Use rtorrent base_path (not directory) for media-watch register
- What: Completion poller prefers `download.base_path` over `directory`, falling back to `directory` only when empty.
- Why: `directory` is the shared parent dir; the scanner picked the largest file there, so one big release stole all registrations.
- Files: `telegram/bot.py`.
- Next: Requires the rtorrent-mcp that exposes `base_path`.

## 2026-04-25 · Persistent state + media-watch hand-off on completion
- What: Replaced in-memory `DownloadTracker` with SQLite `state.sqlite` (users/identities/downloads/watch_records/notifications); poller POSTs `/api/register`, persists links, retries ≤5; added `MediaWatchClient`, `MovieMetaCache`, `/whoami`.
- Why: Survive restarts and hand finished downloads to media-watch-web.
- Files: `core/state_db.py`, `core/media_watch_client.py`, `telegram/bot.py`, `telegram/handlers/whoami.py`.
- Next: `ADMIN_TELEGRAM_IDS` bootstraps `is_admin`.

## 2026-04-23 · Link rating labels + preserve series kind
- What: Details formatter links rating labels to TMDB/IMDb/КиноПоиск (Metacritic plain); `kind` cache prefers the search result so series aren't routed into the movie dir.
- Why: Clickable rating sources; correct rtorrent routing when metadata degrades.
- Files: `core/formatters.py`, `telegram/handlers/details.py`, tests.
- Next: —
