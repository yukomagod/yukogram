# Сверка окна мозга (app.js) и родного клиента

Окно мозга удалено (`yukogram_window.*`). Страница мозга по-прежнему открывается в браузере: http://127.0.0.1:8765.
Каждый `data-act` из `brain/app/yukogram/web/app.js` (230 штук) отнесён к одной из групп.

## Родной экран Yukogram (Настройки → Yukogram, меню ✦, меню сообщения, меню чата)

| data-act | Где теперь |
|---|---|
| ai-check, cc-login, cc-install, limits, limits-close, limits-probe | «Claude и лимиты» |
| set-provider, set-mode, set-owner, toggle-set, priv-set | «ИИ и ключи», «Настройки мозга» |
| tg-start, tg-code, tg-signin, tg-password, tg-logout, skip-login, login-hide | «Telegram мозга» (открывается сам, если нужен вход) |
| learn-go, learn-pick, learn-refresh, learn-sync, learn-forget, learn-reset, learn-close, learn-settings, stat-pick | «Анализатор файлов», «Чему учиться», «Статистика» |
| fc-show, fc-open, fc-copy, fc-explain, fc-mark, fc-close, fc-tool, fc-path, fc-pick, fc-again | отчёт о файле: «Разбор ИИ», «Это вирус», «Ложная тревога», «Проверить файл с компьютера» |
| dl-show, dl-cancel, downloads-open | «Недавние загрузки» |
| prot-chat, prot-close, prot-code, prot-code-hide, prot-settings, protect, scam-ok, scam-more, scam-block, dismiss | меню сообщения (антимошенник), «Проверить ссылку» |
| rep-set, dev-trust, dev-kick, dev-kick-others | «Доверие к собеседнику», защита аккаунта (в настройках мозга) |
| arch-chat, arch-clear, arch-clear-chat, arch-forget, arch-kind, arch-open, arch-reset-chat | «Архив» (+ очистка), «Убрать из копии» в меню сообщения |
| person-build, person-close, person-learn, person-retry, person-save, person-toggle, person-undo, contact-*, pf-add, pf-rm, pf-send | «Собеседники», карточка собеседника («Вернуть прежнюю») |
| build-profile, save-profile, profile, prof-open, profile-close, src-remove | «Источники стиля» |
| head-act, head-tone, head-tone-open, quick-tone, tone-add, tone-del, tone-reset, sb-n, sb-run, sb-tone | тоны и «Проверить ИИ на примере» |
| regen, suggest, suggest-hint, edit-variant, send-variant, send-raw, send-cancel, ask-yes, ask-no, dgr-yes, dgr-no, toggle-pause, unpause-chat | кнопка ✦, варианты, «Ответ не нужен», «Почему так ответил» |
| remind, remind-menu, promise-act | «Напомнить» в меню сообщения, «Обещания» |
| job-cancel, job-now, job-edit | плашка над полем ввода (`yukogram_bar.*`): «Ответ уйдёт через N с: «…»» и кнопки «Изменить» / «Отправить сейчас» / «Отменить»; это очередь автоответов мозга, не отложенные сообщения Telegram |
| suggest (на входящее), ready-точка | та же плашка: «Yukogram подготовил ответ: «…»» с «Вставить» / «Варианты» / «Скрыть» (появляется, когда поле пустое); точка на ✦ осталась |
| read-all | главное меню → «Прочитать все чаты» (родная функция клиента, мозг не нужен; архив тоже) |
| translate | «Перевести» в меню сообщения |
| digest-day, summary, summary-close | «Итоги дня», «Сводка» |
| backup-full, backup-style, restore-cancel, restore-go, restore-pick, export-chats, data-open, stt-install, stt-cancel | «Данные и прочее» |
| ai-check, notify-perm, set-autostart | «Настройки мозга» (уведомления); автозапуск есть в настройках клиента |

## Уже есть в Telegram Desktop / AyuGram (отдельно не делал)

chat-menu, chat-search, close-chat, new-chat, new-close, new-create, new-menu, open-chat, open-chat-go, join, jump, to-latest, folder, glob-open, drawer, drawer-go, mark-read, attach, attach-file, gif-send, sticker-send, emoji-put, voice-start, voice-send, voice-cancel, round-toggle, poll-*, sched-at, sched-cancel, sched-open, sched-toggle, fwd-close, fwd-go, pick-copy, pick-delete, pick-end, pick-forward, msg-edit-cancel, edit-cancel, msg-menu, msg-edit-cancel, msg-react, react-chip, pin-step, pin-x, quote-cancel, quote-jump, kbtn-copy, kbtn-other, kbtn-press, rk-press, rk-toggle, bot-start, contact-add, contact-del, contact-menu, contact-new, contacts-retry, ct-close, ct-submit, shot, shot-copy, shot-save, media-save, star, view-open, vp-rate, vp-seek, vp-toggle, vw-back, vw-close, vw-forward, vw-jump, vw-next, vw-prev, vw-zoom, me-back, me-close, me-open, me-photo-del, me-privacy, me-save, me-user-save, panel, panel-retry, panel-set, panel-tab, sheet-close, sheet-rm, sheet-send, edits-toggle (AyuGram хранит изменённые и удалённые сообщения сам).

## Не переносил (относится только к окну мозга)

jfilter, unfilter (фильтры журнала в окне), app-quit, night, scale-toggle, set-accent, set-theme, set-ui, set-wall, make-shortcuts, demo-msg, open-browser, dev-kick (окно), head-act (оформление окна).

## Новое в клиенте (в app.js этого не было)

| Функция | Где |
|---|---|
| «Его сообщения»: общие группы человека, его сообщения в них, публичные группы по ссылке, отправка в мозг | профиль человека (кнопка рядом с «Общие группы», пункт меню «⋮»), меню чата; `yukogram_his.*`; без участия мозга, кроме «Отправить в мозг» (`POST /api/style/upload`) |
