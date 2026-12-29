# State

Repo-local snapshot. Overwrite each iteration. Cross-repo view → `../AGENTS/STATE.md`.

## Goal

The client / orchestration hub of `movie_handler`: turn chat or a pasted URL into
search → confirm → download → playback-link, via MCP clients + `state.sqlite`.
Telegram today; web (FastAPI+WS) and VK later.

## Now

- 2026-12-29. rtorrent errors are shown in `/status` and the `/torrents` card. Needs
  the `rtorrent-mcp` release with `Download.message` on `homesrv`.
- 2026-12-29. Pasted magnets (alone or with the topic URL) go through
  `register_magnet`. A URL of an unindexed topic asks for the magnet. No
  Cloudflare hand-off on either path. Needs the matching rutracker-torrent-mcp.
- 2026-12-27. Confirmed downloads can use the indexed RuTracker magnet
  when the server returns `torrent_unavailable`. The usual file path and
  update flow remain in place. Tested with stubbed Telegram and rTorrent.
  The deployment helper keeps the MCP peers extra installed.

- Telegram bot live end to end: all three download entry points (free-text search,
  pasted rutracker URL, pasted yt-dlp URL), 60 s completion poller + ~hourly prune,
  self-healing MCP clients with admin down/up notifications.
- Commands: `/start` `/status` `/list` `/torrents` (user menu); `/notify_toggle`
  `/global_list` (admin); `/whoami` (hidden).
- 2026-11-08: `/torrents` added — list rtorrent downloads (admin: all, user: own),
  remove / remove with files (incl. remuxed copies) / update from rutracker.
  Deployed 2026-11-08 together with `rtorrent-mcp` and `media-watch-web`; the
  delete/update buttons have not yet been exercised on a real torrent. `state.sqlite` schema at `user_version=2`.
- 2026-11-29 (deployed the same day: bot host runs `79954b2`, clean start, all
  MCP sessions opened; `rtorrent-mcp` pulled + restarted on `homesrv` by the
  maintainer): direct rutracker search when metadata has no match («Искать на
  rutracker» under every search answer); media kind detected from the release
  (title markers + forum) for pasted links / tracker picks, shown in the confirm
  message, changeable, asked for when unknown, and carried in the `tdl:` button;
  `/torrents` shows the kind and «Изменить тип» moves a download between
  movie / series / cartoon and re-registers it. Unit-tested only — none of the
  new buttons has been pressed against live Telegram, rutracker or rtorrent yet.
- 2026-12-16 (**deployed on the bot host the same day** at `0636d2b`: clean start,
  `watch_records` gained `lite_state`/`lite_error`, 67 watch records and 29
  downloads intact, state DB backed up as `.cache/state.before-lite-2026-12-16.sqlite`;
  dormant until `media-watch-web` on `homesrv` gets the matching release and
  `lite_enabled` — the old server sends no `lite_status`): lite copies. When a
  registered record's browser-playable version is still being prepared, the
  completion message adds «версия для просмотра в браузере ещё готовится», the
  record is stored as `watch_records.lite_state='waiting'`, and the 60 s poller
  asks `/api/lite/status` every tick; once every awaited record of a download is
  resolved the owner (and notifying admins) get one second message — ready,
  all episodes ready, or failed with the server's reason. `/status` shows admins
  the encode queue. New columns arrive via idempotent `ALTER TABLE`
  (`user_version` stays 2). Unit-tested only — never run against a live server.
- Pasted-video errors distinguish unsupported URLs from recognised URLs rejected by
  YouTube anti-bot protection or another upstream extraction failure; download
  confirmation reports a visible error if `start_download` exceeds 45 seconds.
  Handled probe errors are logged as `ydl.probe_rejected` (url, code, first line of
  the upstream message) — before 2026-09-14 only the traffic DB had them.
  `ydl.youtube_blocked` now tells the user the server's YouTube cookies are likely
  stale and an admin is needed (the fix lives on `homesrv`, see
  `../yt-dlp-mcp/AGENTS/STATE.md`).
- MCP sessions are owned by a dedicated task each, so a stale-session reconnect
  from a handler task no longer cancels the bot's main task (that crash-looped the
  process on 2026-07-25). Tool calls carry a read timeout (60 s; 40 s for yt-dlp
  metadata), and the «Смотрю видео…» bubble is always resolved — an unexpected
  failure becomes `ydl.internal_error` with a traceback in the log.
- Preview thumbnails survive hosts that Telegram itself can't fetch: the bot
  downloads the image and uploads the bytes, then degrades to a text-only card.
  The bubble is deleted only after the photo card is accepted.
- Harness migrated to the `agent-template` layout.
- Cloudflare-challenge hand-off: on `cloudflare_challenge` / `manual_auth_required`
  from rutracker the bot mints a one-time token (30 min, file shared with
  `challenge-gate` on the same host) and sends admins a «Пройти проверку» button
  linking to the gated noVNC page (`https://rtcc.wildcar.org/enter/<token>`).
  Non-admins get a "wait" note; feature off when the two env vars are unset.
  The hand-off carries a second button, «Проверку прошёл — повторить», which
  replays the action the challenge interrupted (torrent search, `tdl:` fetch,
  pasted-URL lookup) in the chat where it was pressed; the retry is parked
  in-process for 30 min, fires once, and the wording now distinguishes a
  Cloudflare gate from a logged-out session (that one asks for a sign-in).
- 2026-12-20: downloads tied to a metadata card pass `folder` to `add_torrent` —
  `Title (Year) {imdb-…}` / `{tmdb-…}` so Plex matches by id. Deployed
  2026-12-20 (`8d02a9a`, clean start). An `rtorrent-mcp` without `folder` silently ignores the argument
  (FastMCP drops unknown args), so deploy order does not matter.

## Next

- Once `media-watch-web` has lite copies switched on: watch one real encode from
  «ещё готовится» to the second message (the follow-up has never run against a
  live server).
- (when needed) Web (FastAPI + WebSocket) frontend in this repo.
- (when needed) VK (`vkbottle`) frontend in this repo.

## Open questions

- —

## Deferred

- **`/reretry` admin command.** After 5 failed `/api/register` attempts a row is
  `register_failed` and the bot stops. Add `/reretry [<info_hash>]` in
  `telegram/handlers/` resetting matching rows to
  `complete_pending_register, register_attempts=0` (admin can reset any row, users
  only their own) + a `state_db.reset_register_state(download_id)` repo method. The
  60 s poller then picks them up automatically.
