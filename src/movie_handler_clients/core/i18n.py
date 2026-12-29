"""Tiny i18n shim — Russian strings today, structured so a language switcher
can be added later by keying ``_messages`` on locale.
"""

from __future__ import annotations

from typing import Final

RU: Final[dict[str, str]] = {
    "start.greeting": (
        "Помогу найти фильм или сериал, и скачать его. "
        "Понимаю ссылки на видеоролики и скачиваю их. "
        "Помогу с плейлистами с видео. "
        "Скачанное доступно для просмотра здесь или через Plex. "
        "Храниться долго не будет: скачали — посмотрели.\n\n"
        "Пришлите название фильма или ссылку на видео или плейлист"
    ),
    "search.empty_query": "Пришлите название фильма текстом.",
    "search.no_results": "Ничего не нашлось по запросу «{query}».",
    "search.error": "Не удалось выполнить поиск: {detail}",
    "search.results_header": "«{query}»:",
    "search.section.movies": "🎦 Фильмы:",
    "search.section.series": "🧼 Сериалы:",
    "search.rutracker_button": "🔎 Искать на rutracker",
    "search.no_results_hint": "Можно поискать раздачу напрямую на rutracker.",
    "rt_search.header": "🔎 rutracker, «<b>{query}</b>» — раздач: {n}. Выберите номер:",
    "rt_search.item": '{n}. {icon} <a href="{url}">{title}</a>\n    {size} · раздают {seeders}',
    "rt_search.expired": "Запрос устарел — пришлите название ещё раз.",
    "kind.movie": "фильм",
    "kind.series": "сериал",
    "kind.cartoon": "мультфильм",
    "kind.unknown": "❔ тип не определён",
    "details.error": "Не удалось получить подробности: {detail}",
    "details.not_found": "Похоже, этого фильма больше нет в базе.",
    "details.sources_failed": "⚠️ Недоступны источники: {sources}",
    "details.button_trailer": "Трейлер",
    "details.button_download": "↓ Скачать",
    "details.button_back": "← К списку",
    "stub.trailer": "🎬 Сервис трейлеров временно недоступен.",
    "stub.download": "↓ Сервис скачивания временно недоступен.",
    "download.list_header": ("<b>{query}</b>\n{n} раздач, выберите размер и качество:"),
    "download.searching": "🔎 Ищу раздачи…",
    "download.fetching": "↓ Скачиваю .torrent…",
    "download.no_results": "↓ Ничего не нашлось на rutracker.",
    "download.error": "Не удалось получить раздачи: {detail}",
    "download.captcha": (
        "rutracker просит капчу — войдите вручную в браузере и обновите cookie "
        "bb_session в файле сервиса."
    ),
    "download.not_configured": "На сервере не заданы логин и пароль rutracker.",
    "challenge.button": "🛡 Открыть браузер",
    "challenge.retry_button": "✅ Проверку прошёл — повторить",
    "challenge.retrying": "Повторяю запрос…",
    "challenge.retried_for_user": "Запрос повторён у пользователя — результат придёт ему.",
    "challenge.retry_expired": "Ссылка на повтор устарела. Повторите действие заново.",
    "challenge.admin_prompt": (
        "rutracker закрыт проверкой Cloudflare. Откройте ссылку, поставьте "
        "галочку «Я человек», вернитесь сюда и нажмите «Проверку прошёл». "
        "Ссылка действует 30 минут."
    ),
    "challenge.login_prompt": (
        "Сессия rutracker разлогинена. Откройте ссылку, при необходимости "
        "пройдите проверку Cloudflare, войдите логином и паролем, вернитесь "
        "сюда и нажмите «Проверку прошёл». Ссылка действует 30 минут."
    ),
    "challenge.user_wait": (
        "rutracker закрыт проверкой Cloudflare — администратор уже получил "
        "ссылку для её прохождения. Попробуйте через пару минут."
    ),
    "challenge.login_user_wait": (
        "Сессия rutracker разлогинена — администратор уже получил ссылку для "
        "входа. Попробуйте через пару минут."
    ),
    "challenge.admin_pinged": (
        "Пользователь наткнулся на проверку Cloudflare на rutracker. "
        "Пройдите её по кнопке и нажмите «Проверку прошёл» — запрос "
        "повторится у пользователя."
    ),
    "challenge.login_admin_pinged": (
        "Пользователь упёрся в разлогиненную сессию rutracker. Войдите по "
        "кнопке и нажмите «Проверку прошёл» — запрос повторится у "
        "пользователя."
    ),
    "download.reopen_card": "Откройте карточку фильма заново и нажмите «Скачать».",
    "download.magnet": "Файл .torrent недоступен. Ссылка для торрент-клиента\n{magnet}",
    "download.sent_caption": "✅ Торрент-файл готов.",
    "download.sent_to_server": (
        "✅ Поставил на закачку на сервере: <b>{name}</b>\n/status — посмотреть прогресс"
    ),
    "download.sent_to_server_series": (
        "📺 Поставил на закачку (сериал): <b>{name}</b>\n/status — посмотреть прогресс"
    ),
    "download.sent_to_server_cartoon": (
        "🎨 Поставил на закачку (мультфильм): <b>{name}</b>\n/status — посмотреть прогресс"
    ),
    "download.sent_to_server_noname": (
        "✅ Поставил на закачку на сервере.\n/status — посмотреть прогресс"
    ),
    "trailer.not_found": "🎬 Трейлеры не найдены.",
    "trailer.error": "Не удалось получить трейлеры: {detail}",
    "trailer.alternatives": "Другие варианты:",
    "trailer.language.ru": "🇷🇺 Русский",
    "trailer.language.en": "🇬🇧 English",
    "trailer.language.other": "🌐 {code}",
    "trailer.language.unknown": "🌐 Язык не указан",
    "trailer.kind.trailer": "Трейлер",
    "trailer.kind.teaser": "Тизер",
    "trailer.kind.clip": "Клип",
    "trailer.kind.featurette": "Фичуретка",
    "trailer.kind.other": "Видео",
    "download.complete": "✅ Закачка завершена: <b>{name}</b>",
    "download.complete_noname": "✅ Закачка завершена.",
    "download.complete_with_link": ("✅ «<b>{name}</b>» загружен\n🎬 {url}"),
    "download.complete_episodes_header": (
        "📺 «<b>{name}</b>» — закачка готова, доступно серий: {n}"
    ),
    "download.complete_episode_line": "S{season:02d}E{episode:02d} — {url}",
    "download.complete_extra_line": "🎬 {url}",
    "download.register_failed": (
        "⚠️ Закачка «<b>{name}</b>» завершилась, но регистрация на media-watch не удалась: {detail}"
    ),
    "download.lite_pending_note": (
        "⏳ Версия для просмотра в браузере ещё готовится: это занимает от "
        "нескольких минут до нескольких часов. Пришлю сообщение, когда она "
        "будет готова."
    ),
    "download.lite_ready": "✅ Версия для просмотра готова: «<b>{name}</b>»\n🎬 {url}",
    "download.lite_ready_series": (
        "✅ Все серии «<b>{name}</b>» готовы для просмотра в браузере\n📺 {url}"
    ),
    "download.lite_failed": (
        "⚠️ Не удалось подготовить версию для просмотра в браузере: «<b>{name}</b>»"
    ),
    "download.lite_failed_series": (
        "⚠️ Не удалось подготовить версию для просмотра в браузере: «<b>{name}</b>», "
        "серий с ошибкой: {failed} из {total}"
    ),
    "download.lite_failed_reason": "Причина: {detail}",
    "download.lite_failed_hint": "Оригинал по-прежнему можно скачать по ссылке:\n🎬 {url}",
    "whoami.user": "👤 Telegram id: <code>{tg_id}</code>\n🆔 Внутренний id: <code>{id}</code>",
    "whoami.admin_yes": "🛡 Админ: да",
    "whoami.admin_no": "🛡 Админ: нет",
    "download.confirm_button": "↓ Скачать",
    "download.confirm_as_button": "↓ Скачать как {kind}",
    "download.change_kind_button": "Изменить тип",
    "download.kind_line": "Тип: {kind}",
    "download.kind_ask_line": "Не смог определить тип — выберите, как скачать:",
    "download.confirm_message": '<b>{title}</b>\n\n<a href="{url}">rutracker</a>',
    "download.confirm_message_no_url": "<b>{title}</b>",
    "download.confirm_message_no_title": '<a href="{url}">rutracker</a>',
    "download.pick_season": "Какой сезон скачать?",
    "download.season_label": "Сезон {n}",
    "download.season_all": "Все сезоны",
    "download.season_filter_label": "{title} — сезон {season}",
    "torrents.header": "Ваши раздачи ({n}):",
    "torrents.header_admin": "Все раздачи в rtorrent ({n}):",
    "torrents.page": "— стр. {page}/{pages}",
    "torrents.empty": "Раздач нет.",
    "torrents.unavailable": "↓ Сервер закачек сейчас недоступен, попробуйте позже.",
    "torrents.gone": "Этой раздачи больше нет (или она не ваша). Обновите список.",
    "torrents.refresh": "🔄",
    "torrents.owner_unknown": "не через бота",
    "torrents.state.seeding": "раздаётся",
    "torrents.state.downloading": "качается",
    "torrents.state.paused": "на паузе",
    "torrents.state.stopped": "остановлена",
    "torrents.card.state": "Статус: {state}, скачано {pct}%",
    "torrents.card.size": "Размер: {size}",
    "torrents.card.rate": "Скорость: {rate}/с",
    "torrents.card.error": "⚠️ {message}",
    "torrents.card.owner": "Запустил: {owner}",
    "torrents.card.kind": "Тип: {kind}",
    "torrents.btn.kind": "📂 Изменить тип",
    "torrents.btn.kind_to": "Перенести в: {kind}",
    "torrents.kind_ask": (
        "Сейчас <b>{name}</b> — {kind}.\n\n"
        "Перенос переместит файлы в каталог нового типа и заново создаст "
        "ссылки для просмотра (серии или один фильм). Закачка при этом не теряется."
    ),
    "torrents.kind_moving": "Переношу…",
    "torrents.kind_moving_progress": "⏳ Переношу <b>{name}</b> в «{kind}»…",
    "torrents.kind_done": "📂 Тип изменён: {kind}, файлы перенесены.",
    "torrents.kind_done_in_place": "📂 Тип изменён: {kind}.",
    "torrents.kind_reregister": "Новые ссылки для просмотра придут в течение пары минут.",
    "torrents.kind_same": "Раздача уже этого типа.",
    "torrents.kind_error": "Не удалось перенести раздачу: {detail}",
    "torrents.card.topic": '<a href="{url}">Тема на rutracker</a>',
    "torrents.btn.update": "🔄 Обновить с трекера",
    "torrents.btn.remove": "🗑 Удалить раздачу",
    "torrents.btn.remove_data": "🔥 Удалить вместе с файлами",
    "torrents.btn.back": "← К списку",
    "torrents.btn.confirm_yes": "Да, удалить",
    "torrents.btn.cancel": "Отмена",
    "torrents.confirm_remove": (
        "Удалить раздачу <b>{name}</b>?\n\nСкачанные файлы останутся, "
        "ссылки на просмотр продолжат работать."
    ),
    "torrents.confirm_remove_data": (
        "Удалить раздачу <b>{name}</b> <b>вместе со всеми файлами</b>?\n\n"
        "Будут удалены скачанные и перекодированные файлы, ссылки на просмотр "
        "перестанут работать. Отменить это нельзя."
    ),
    "torrents.removing": "Удаляю…",
    "torrents.removing_progress": "⏳ Удаляю раздачу <b>{name}</b>…",
    "torrents.removing_data": (
        "⏳ Удаляю раздачу <b>{name}</b> и её файлы…\n\n"
        "Это может занять минуту, сообщение обновится само."
    ),
    "torrents.updating_progress": "⏳ Проверяю торрент <b>{name}</b> на трекере…",
    "torrents.removed": "🗑 Раздача <b>{name}</b> удалена, файлы оставлены.",
    "torrents.removed_data": "🔥 Раздача <b>{name}</b> удалена вместе с файлами ({n} шт.).",
    "torrents.remove_error": "Не удалось удалить раздачу: {detail}",
    "torrents.updating": "Проверяю торрент на трекере…",
    "torrents.update_unchanged": "Торрент на трекере не изменился.",
    "torrents.update_done": (
        "🔄 Торрент на трекере обновился — перезакачал его. Уже скачанное "
        "используется, докачается только новое."
    ),
    "torrents.update_no_topic": (
        "Не знаю, с какой темы rutracker скачана <b>{name}</b> — обновить не получится."
    ),
    "torrents.update_not_indexed": (
        "Не нашёл раздачу <b>{name}</b> в базе. Чтобы обновить, пришлите одним сообщением "
        "ссылку на тему и магнет-ссылку, а потом повторите обновление."
    ),
    "torrents.update_error": "Не удалось обновить раздачу: {detail}",
    "status.header": "Список закачек:",
    "status.no_downloads": "Отслеживаемых закачек нет.",
    "status.not_configured": "↓ Сервер закачек не настроен.",
    "status.rtorrent_error": "⚠️ {message}",
    "status.lite_queue": "🎞 Версии для браузера: в очереди {n}",
    "status.lite_queue_empty": "🎞 Версии для браузера: очередь пуста.",
    "status.lite_current": "Сейчас кодируется: <b>{title}</b>, {percent}%",
    "status.lite_current_worker": "Сейчас кодируется: <b>{title}</b>, {percent}% ({worker})",
    "list.header": "Медиатека:",
    "list.empty": "Пока ничего нет. Пришлите название фильма и нажмите «↓ Скачать».",
    "list.movie_link": '• <a href="{url}">{title}</a>',
    "list.cartoon_link": '• <a href="{url}">{title}</a>',
    "list.series_link": '• <a href="{url}">{title}</a> — {n} {episodes_word}',
    "errors.generic": "Что-то пошло не так. Попробуйте ещё раз чуть позже.",
    "rt_url.fetching": "🔎 Смотрю раздачу на rutracker…",
    "rt_url.topic_failed": "Не удалось получить страницу раздачи: {detail}",
    "rt_url.not_indexed": (
        "Этой раздачи нет в базе, а сам rutracker закрыт проверкой Cloudflare.\n\n"
        "Откройте раздачу у себя в браузере, скопируйте магнет-ссылку и пришлите её сюда. "
        "Или поищите раздачу по названию."
    ),
    "rt_url.candidates_header": (
        "📦 <b>{title}</b>\n\nПохоже на один из этих фильмов — выберите, чтобы привязать карточку:"
    ),
    "rt_url.no_match_header": (
        "📦 <b>{title}</b>\n\nНе нашёл в базе фильмов. Можно скачать без привязки."
    ),
    "rt_url.candidate_button": "{title} ({year})",
    "rt_url.candidate_button_no_year": "{title}",
    "rt_url.unlink_button": "Скачать без привязки",
    "ydl.fetching": "🔎 Смотрю видео…",
    "ydl.unsupported": "Ссылка не распознана как ссылка на трекер или видео.",
    "ydl.probe_failed": (
        "Ссылка распознана, но не удалось получить данные видео. Попробуйте ещё раз позже."
    ),
    "ydl.internal_error": (
        "Не смог обработать ссылку — внутренняя ошибка. Попробуйте ещё раз позже."
    ),
    "ydl.youtube_blocked": (
        "Ссылка YouTube распознана, но YouTube отклонил запрос сервера "
        "(проверка «я не робот»). Скорее всего, на сервере загрузок устарели "
        "cookies YouTube — нужно вмешательство администратора."
    ),
    "ydl.yandex_preview_hint": (
        "Яндекс.Видео-превью не поддерживается. Откройте видео и пришлите "
        "ссылку на оригинальный источник (YouTube / VK / RuTube / …)."
    ),
    "ydl.preview": ("<b>{title}</b>\n{channel} · {duration}"),
    "ydl.preview_no_channel": "<b>{title}</b>\n{duration}",
    "ydl.confirm_button": "↓ Скачать",
    "ydl.start_failed": "Не удалось поставить на скачивание: {detail}",
    "ydl.start_timeout": ("Сервер загрузок не ответил вовремя. Попробуйте ещё раз позже."),
    "ydl.queued": ("↓ Поставил на скачивание: <b>{title}</b>\n/status — посмотреть прогресс"),
    "ydl.live_unsupported": "Прямые трансляции не поддерживаются.",
    "ydl.playlist_header": (
        "📋 <b>{title}</b>\n"
        "Плейлист на {n} {video_word}. Скопируйте ссылку нужного "
        "видео и пришлите в чат:"
    ),
    "ydl.playlist_truncated_hint": "(показаны первые {limit} из {total})",
    "ydl.playlist_entry": '{n}. <a href="{url}">{title}</a> ({duration})',
    "ydl.duration_unknown": "—",
    "admin.not_admin": "Команда доступна только администраторам.",
    "admin.notify_on": "🔔 Уведомления о закачках пользователей включены.",
    "admin.notify_off": "🔕 Уведомления о закачках пользователей выключены.",
    "admin.user_downloaded_movie": ('📥 <b>{user}</b> скачал: <a href="{url}">{title}</a>'),
    "admin.user_downloaded_series": ("📥 <b>{user}</b> скачал серии (<b>{title}</b>): {url}"),
    "admin.user_downloaded_noname": ('📥 <b>{user}</b> скачал: <a href="{url}">…</a>'),
    "admin.global_list_header": "🗂 Все закачки пользователей:",
    "admin.global_list_empty": "Ни одной зарегистрированной закачки.",
    "admin.global_list_user_header": "👤 <b>{name}</b>",
    "admin.global_list_movie_line": '  • <a href="{url}">{title}</a>',
    "admin.global_list_series_line": '  • <a href="{url}">{title}</a> ({n} серий)',
    "admin.mcp_down": ("⚠️ Не удалось подключиться к сервису «{name}». Пробую переподключиться…"),
    "admin.mcp_up": "✅ Подключение к сервису «{name}» восстановлено.",
}


def t(key: str, /, **kwargs: object) -> str:
    """Return the Russian string for ``key``, formatted with ``kwargs``."""
    template = RU.get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template
