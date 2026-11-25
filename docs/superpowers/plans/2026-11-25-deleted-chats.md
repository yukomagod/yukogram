# Удалённые сообщения: выбор чатов (2.2.1) — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** выбирать по чатам, что Yukogram сохраняет: удалённые и правки, фото, уведомления об удалении.
**Architecture:** три поля чата в `Chats` (`keep_deleted`, `keep_photos`, `notify_deleted`: "" / "on" / "off") и общее
правило `archive_mode` ("all" / "only"). Решает одна функция `Engine._keeps(cid, what, kind)`, её зовут
`_archive`, `_archive_photo`, `_on_edited`, `_on_deleted`. `Archive.clear_chat` стирает сохранённое чата.
**Spec:** `docs/superpowers/specs/2026-11-25-deleted-chats-design.md`

## Global Constraints
- Не трогать то, что меняет 2.3.0 (см. замысел, «Ограничения»).
- Значения полей чата — только "", "on", "off"; иначе `UserError`.
- Главный выключатель `archive_on` сильнее всего.

## Review Focus
1. Лички и обычные группы: Telegram сообщает об удалении без чата — уведомление решается по чату найденной строки
   (тест в задаче 2).
2. Режим «только в выбранных» и фото: без сохранения сообщений фото не сохраняются (тест в задаче 2).
3. Стирание чата не трогает другие чаты и удаляет файлы фото (тест в задаче 1).

### Task 1: поля чата, общее правило, стирание чата
**Files:** `app/yukogram/config.py` (`DEFAULTS`, `CHOICES`, `Chats.get/set`), `app/yukogram/archive.py`
(`clear_chat`), `tests/test_deleted_chats.py`.
- [ ] Тесты: `test_chat_fields_saved_and_validated`, `test_clear_chat_only_that_chat` → FAIL.
- [ ] Реализовать → PASS. Commit.

### Task 2: решение по чатам в движке и API
**Files:** `app/yukogram/engine.py` (`_keeps`, `_archive`, `_archive_photo`, `_on_edited`, `_on_deleted`,
`chat_config`, `archive_clear_chat`, `state()["archive_chats"]`), `app/yukogram/server.py`
(`/api/archive/clear_chat`), `tests/test_deleted_chats.py` (класс на `EngineCase`).
- [ ] Тесты: `test_chat_off_not_saved`, `test_only_selected`, `test_edits_and_deletes_follow_choice`,
  `test_notify_per_chat`, `test_photos_per_chat`, `test_state_lists_chat_choices`, `test_clear_chat_api` → FAIL.
- [ ] Реализовать → PASS, весь набор PASS. Commit.

### Task 3: интерфейс
**Files:** `app/yukogram/web/app.js` (раздел настроек `sec-archive`, профиль `openProfile`, ACT `arch-chat`,
`arch-clear-chat`, `arch-reset-chat`), `app/yukogram/web/style.css`.
- [ ] Проверить в демо (порт 8790, данные во временной папке): переключатели в профиле, список в настройках,
  стирание, узкое окно. Commit.

### Task 4: выпуск 2.2.1
- [ ] Версия, changelog, README; весь набор; проверка ветки свежим проверяющим; сборка; сообщить сессии 2.3.0;
  слить в main; выложить; перезапуск (пользователь сказал «делай все»).
