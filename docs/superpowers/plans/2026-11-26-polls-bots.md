# Опросы, кнопки ботов и чаты с ботами как в Telegram — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** опрос виден в пузыре — голос (один или несколько вариантов), проценты, викторина с правильным ответом и
объяснением, «Отменить голос», живые итоги, свой опрос из 📎; кнопки ботов под сообщениями нажимаются (ответ строкой,
окошком или ссылкой через проверку); чаты с ботами есть в списке — с клавиатурой бота, «Запустить» и командами; ИИ
Yukogram ботов не трогает никогда.

**Architecture:** `tg.py` отдаёт у сообщения опрос (`poll`), вид кнопок (`kind`) и клавиатуру бота (`keyboard`),
пускает ботов в список и в события, помнит «номер опроса → сообщения» для живых итогов, а голос, отмену, новый опрос,
нажатие и команды делает тонкими методами поверх Telethon — по номеру варианта и по (ряд, столбец, надпись), байты в
окно не уходят; `DemoTG` — те же методы на опросах «Друзей» и Демо-боте. Движок закрывает ботам каждый вход ИИ одной
проверкой `_bot_chat`, решает, какая клавиатура бота сейчас (`current_keyboard`), проверяет ссылку из ответа бота;
сервер — пять маршрутов. Окно: пузырь опроса и окно «Новый опрос», кнопки ботов с крутилкой, 🤖 в списке, клавиатура
под полем, «Запустить», список команд.

**Tech Stack:** Python 3.11+ и стандартная библиотека, Telethon 1.42 (слой 222) и Starlette 1.7 из `app/lib`; окно —
обычный JS без библиотек (WebView2/Chromium); чистые функции окна проверяются в node, как `WebLinkHelpers` в
`tests/test_protect.py`.

**Spec:** `docs/superpowers/specs/2026-11-26-polls-bots-design.md`

## Global Constraints

- Python — только стандартная библиотека и то, что уже лежит в `app/lib`; окно — без внешних скриптов; демо
  (`demo.py`) Telethon не импортирует (из `.tg` — только внутри функций и только то, что Telethon не тянет).
- Тесты и проверка в окне не трогают настоящие данные и Telegram: демо, `YUKOGRAM_DATA` во временной папке, порт
  8791.
- Тексты — по-русски, простыми словами, ровно как в задачах.
- Запросы к Telegram — только эти (сверены с `app/lib/telethon`, Telethon 1.42.0, слой 222):
  `client.get_messages(peer, ids=номер)` — через `_media_msg(…, fresh=True)`: перед голосом, отменой и нажатием
  сообщение всегда свежее; `functions.messages.SendVoteRequest(peer=…, msg_id=…, options=[байты вариантов])` (`[]` —
  отменить голос); `functions.messages.SendMediaRequest(peer=…, media=types.InputMediaPoll(…), message="",
  reply_to=types.InputReplyToMessage(reply_to_msg_id=…) или None)`; `functions.messages.GetBotCallbackAnswerRequest(
  peer=…, msg_id=…, data=…)` — никогда с `game` и `password`; `functions.users.GetFullUserRequest(peer)` — только чат
  с ботом, не чаще раза в `BOT_INFO_TTL`; `client.send_read_acknowledge(peer)` — только в `send_poll` при `mark_read`.
  Не брать: `Message.click` (нажимает и открывает всё подряд), `StartBotRequest` («Запустить» — это текст «/start»),
  `GetPollResultsRequest`, `GetPollVotesRequest`.
- Пределы и времена: `POLL_Q_MAX = 255`, `POLL_OPT_MAX = 100`, `POLL_OPTS_MIN = 2`, `POLL_OPTS_MAX = 10`,
  `POLL_SOLUTION_MAX = 200` (всё — в единицах UTF-16, `Engine._u16`); `POLL_KEEP = 500`; `PRESS_TIMEOUT = 10.0`
  (сек); `BOT_INFO_TTL = 600` (сек); `BOT_URL_MAX = 2048`; `COPY_MAX = 256`; `KB_PLACEHOLDER_MAX = 64`; команды — до
  100, вида `^[A-Za-z0-9_]{1,32}$`; описание бота — до 1000 знаков; номер варианта, ряд и столбец из окна — 0–99.
- ИИ ботов не трогает (цель 6 замысла): `Engine._bot_chat(cid)` — единственная проверка «это чат с ботом»; ранний
  выход в `_on_message` для чата с ботом и для `from_bot`; отказ `BOT_AI` в `_generate`, `suggest`, `summary`,
  `translate`, `file_check_explain`, `person_card_build`; `BOT_MODE` в `chat_config`; `BOT_LEARN` в `learn_start`;
  `_person_model` переписку бота не качает; `_protect_message` у ботов — только ссылки; `_promise_from` — не у ботов;
  «Выкл» в `chats_list` / `chat_view`; без ботов в `digest()["waiting"]` и в `DemoTG.demo_sources`. Голос, отмена,
  нажатие и опрос — только из маршрутов окна.
- Режим призрака: голос, отмена и нажатие `mark_read` не зовут; `send_poll` — `mark_read=not self._ghost("read")`;
  после голоса, отмены, нажатия и опроса — `self._after_send()`.
- Служебный чат 777000 — ни одного запроса: в tg.py `_check_chat` (через `_media_msg`, `_chat_peer`), в движке
  `_closed`; маршруты — 400 с текстом `_closed`.
- Байты вариантов и данные кнопок в окно не уходят: в `msg_dict` их нет; окно шлёт номера вариантов и (ряд, столбец,
  надпись).
- Логи: в `log.txt` — ни текстов опросов, кнопок и ответов ботов; в журнал — только `self._log("you_sent", cid,
  f"[опрос] {вопрос}", "через Yukogram")`.
- `msg_dict` не падает: новые поля — через `getattr(…, None)`, каждое — в своём `try` (проверка — `FakeMsg` с
  ломающимися частями).
- «Защиту» (`openMsgLink` не трогать), карточку антивируса, действия с сообщениями 2.7.0 и медиа 2.8.0 не
  перестраивать — только вставки из списка «точечно».
- Своё — новыми блоками. tg.py: «# ---- опросы, кнопки ботов, чаты с ботами ----» в конце класса `TG` (после
  `mark_listened`), помощники модуля — в самом конце файла (после `media_fields`), раздел «# ---- опросы и боты ----».
  engine.py: `current_keyboard` и тексты `BOT_AI`, `BOT_MODE`, `BOT_LEARN`, `POLL_PRIVATE` — после `quote_of`; блок
  «# ---- опросы, кнопки ботов, чаты с ботами» — после `media_listened` (перед `job_action`). server.py: обработчики —
  после `stream_get`, маршруты — после `r("/api/chats/{cid}/msgs/listened", …)`. demo.py: `_poll` и таблицы ботов —
  после `_dress_media`, методы — в конце `DemoTG` (после `mark_listened`). app.js: блок «опросы, кнопки ботов, чаты с
  ботами» — после раздела «---- скачать» (после `downloadsDirHtml`, перед «собеседник»), свой `Object.assign(ACT, …)`
  «Опросы и боты» — после «Скачать». style.css — в конце, раздел «---- опросы и боты ----». Тесты — новый
  `tests/test_polls_bots.py`.
- Точечно, по строке-две, можно: tg.py — `_msg_links`, `msg_dict`, `TG.__init__`, `stop`, `_ready`, `_load_dialogs`,
  `history`, `_remember`, `_event_msg`, `_on_new`, `_msg_dicts`; engine.py — импорт из `.tg`, `Engine.__init__`, входы
  ИИ из списка выше, `chats_list`, `chat_view`, `digest`, `send`, `_msg_patch`, `demo_scenario`; server.py — список
  маршрутов; demo.py — импорт `copy`, `_seed`, `DemoTG.__init__`, `chat_info`, `search_global`, `dialogs`, `send`,
  `simulate`, `demo_sources`; app.js — `kbtnHtml` (первая строка), `msgHtml` (одна вставка), `MSG_MENU`, `msgCan`,
  `renderChatList`, `inFolder`, `inTgFolder`, `dvChat`, `chatSub`, `canTranslate`, `renderChatHead`, `renderPerson`,
  `renderChat` (последняя строка), `openChat`, `onMessage` (последняя строка), ACT `attach` и `suggest-hint`, список
  трудных случаев демо; tests/test_protect.py — ожидание кнопки «Да» в `test_msg_dict_links_and_buttons`.
- После каждой задачи с окном — `node --check app/yukogram/web/app.js` без ошибок и перезагрузка окна без ошибок в
  консоли. Новый код на верхнем уровне блока — только `Object.assign(ICON / S, …)`, `const` / `let` своих значений,
  объявления функций и `document.addEventListener(…)`; ни один новый оператор верхнего уровня не трогает `const`,
  объявленный ниже по файлу (`ACT`, `overlayOnTop` и др.), — к ним только внутри функций; свои действия — только в
  `Object.assign(ACT, …)` после таблицы `ACT` (однажды окно уже не запустилось из-за обращения к `ACT` до
  объявления). Чистые функции, которые проверяет node, — объявления верхнего уровня: `function имя(` … `}` в начале
  строки или `const имя = …;` в одну строку (их вынимает `_js_piece`). Разметка внутри пузыря — без пробелов и
  переводов строк между тегами (у пузыря `white-space: pre-wrap`).
- Работа — в worktree `wt-polls`, ветка `tg-polls` от `main` aad2dcb (2.8.0). В `C:\Vibecodes\Yukogram\repo`, в
  других worktree и в установленной программе ничего не менять.
- Версия — следующая свободная при выпуске (задача 8).

## Review Focus

1. Сообщение бота на пути ИИ: чат с ботом со старой записью «Авто» в `chats.json`, бот пишет в группу с «Авто»,
   «Предложить ответ», «Что я пропустил», «Перевести», «Разбор с ИИ» файла из чата с ботом, портрет, обучение стиля,
   твоё «завтра скину» боту → ни одного запроса к ИИ, ни ответа, ни «Нужен ты», ни обещания, ни пометки развода; окно
   сообщение видит, ссылки проверены, уведомление — по обычным правилам (тесты
   `test_bot_messages_never_reach_the_ai`, `test_every_ai_door_is_closed_for_bots`, задача 4).
2. Ответ на нажатие: адрес-подделка, `tg://` и `javascript:`, адрес длиннее 2048, бот молчит 10 с или Telegram говорит
   `BOT_RESPONSE_TIMEOUT`, кнопку поменяли, пока окно её показывало, кнопка с паролем, игра → вердикт «опасно» и
   предупреждение до открытия / адреса нет / «Бот не ответил» / «Кнопки уже поменялись…» без нажатия и со свежими
   кнопками в окне / отказ без нажатия (тесты `test_press_sends_the_data_of_the_fresh_button`,
   `test_press_refusals_and_timeouts`, задача 2; `test_press_answer_url_gets_a_verdict`, задача 4;
   `test_answer_url_goes_through_the_link_check`, задача 6).
3. Живые итоги: итоги опроса, которого окно не видело, один опрос в двух чатах (переслали), «min»-итоги без отметки
   «твой голос», голос отменили и опрос закрыли с телефона, сбой обработчика окна, больше `POLL_KEEP` опросов → ничего
   / оба пузыря / ✓ остаётся / без ✓ и «закрыт» / Yukogram живёт дальше / помнит последние (тест
   `test_live_poll_results`, задача 1).
4. Голос, который Telegram не примет: отмена в викторине, второй ответ в викторине, голос в закрытом, два варианта в
   опросе с одним ответом, вариант за краем и повтор, отмена без голоса, опрос удалили → понятный отказ и ни одного
   `SendVoteRequest` (тесты `test_vote_refusals_never_reach_telegram`, `test_retract`, задача 2).
5. Клавиатура бота по переписке: «скрыть» новее клавиатуры, новая после «скрыть», одноразовая, после которой ты уже
   писал, «ответь мне» до и после твоего ответа, удалённое сообщение, своё сообщение → нет / новая / спрятанная /
   ответ, потом нет / мимо / мимо (тесты `test_current_keyboard_from_history`, задача 4; `test_commands_and_keyboard`,
   задача 7).

---

### Task 1: tg.py — опрос, кнопки и клавиатура в сообщении; боты в списке и в событиях; живые итоги опросов

**Files:**
- Modify: `app/yukogram/tg.py` — `_msg_links` (кнопка — `button_dict(b)`); `msg_dict` (две вставки, Step 4);
  `TG.__init__` (после строки с `self._media_cache`: `self.on_poll = None  # (чат, номер, опрос) — итоги опроса
  поменялись` и `self._polls: dict[int, dict] = {}  # опросы, что видело окно: id → {"poll", "where", "chosen",
  "correct"}`); `stop` (после `self._media_cache.clear()`: `self._polls.clear()`); `_ready` (после обработчика
  `_on_pins`: `self.client.add_event_handler(self._on_poll, events.Raw(types.UpdateMessagePoll))`); `_load_dialogs`,
  `history`, `_msg_dicts`, `_remember`, `_on_new`, `_event_msg` (Step 5); новый блок в конце `TG`; помощники — в конце
  файла.
- Modify: `tests/test_protect.py` — в `test_msg_dict_links_and_buttons` у «Да» теперь `{"text": "Да", "url": "",
  "kind": "callback"}`.
- Create: `tests/test_polls_bots.py` — шапка, помощники, `BotTg`, `PollFields(unittest.TestCase)`,
  `TgBotsAndLivePolls(BotTg)`.

**Interfaces:**
- Produces:
  - tg.py, модуль: `POLL_KEEP = 500`, `COPY_MAX = 256`, `KB_PLACEHOLDER_MAX = 64`; `poll_percents(counts: list[int],
    total: int) -> list[int]`; `poll_dict(poll, results, chosen: set | None = None, correct: set | None = None) ->
    dict | None`; `_poll_marks(results) -> tuple[set, set] | None`; `button_dict(b) -> dict`; `keyboard_dict(markup)
    -> dict | None`; `_twe(x) -> str`.
  - `msg_dict` (только когда есть): `poll` = `{"q", "opts": [{"text", "n", "pct", "chosen", "correct"}], "total",
    "voted", "closed", "multi", "quiz", "anon"[, "solution"]}`; у кнопки-не-ссылки в `buttons` — `"kind"`
    (`"callback"` | `"copy"` | `"other"`), у `"copy"` ещё `"copy"`; `keyboard` = `{"rows": [[{"text", "kind": "text" |
    "other"}]], "resize", "once", "persistent", "placeholder"}` | `{"hide": True}` | `{"force": True, "placeholder"}`.
  - TG: у списка чатов и `_chats[…]` — `"bot": bool`; событие `on_message(info, msg)` — в `info` ещё `"bot"` (чат с
    ботом) и `"from_bot"` (прислал бот); `_event_msg` → `info["bot"]`; бот из поиска (`_remember`) — `joined: True`;
    `on_poll(cid: str, mid: int, poll: dict)`; `_polls`; `_note_poll(chat_id, m) -> None`; `_poll_update(update) ->
    tuple[dict, list[tuple[str, int]]] | None`; `async _on_poll(update) -> None`.
  - tests/test_polls_bots.py: помощники `tw`, `poll_msg`, `results`, `bot_user`, `kb_msg`, `event`; `BotTg(TgCase)` с
    `_bot_tg(replies=None)`, `store(t, msgs)`, `upd(*updates)`; `FRIENDS = "-1001000000002"`.

- [ ] **Step 1: Write the failing tests** — `tests/test_polls_bots.py`.

```python
"""Опросы, кнопки ботов и чаты с ботами: поля опроса и кнопок, боты в списке и в событиях, живые итоги, голос, опрос,
нажатие, команды; ИИ ботов не трогает; демо; маршруты; чистые функции окна.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_polls_bots.py -v
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon
from test_protect import FakeMsg, _js_piece  # noqa: E402 — то, что читает msg_dict; объявление из app.js

from yukogram import demo, engine, server, tg  # noqa: E402
from yukogram.config import UserError  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
FRIENDS = "-1001000000002"  # «Дота» поддельного клиента TgCase — супергруппа


def tw(text):
    from telethon import types
    return types.TextWithEntities(text=text, entities=[])


def poll_msg(mid=5, answers=("в 12", "в 14", "в 16"), voters=(2, 1, 0), chosen=(), correct=(), total=None, pid=77,
             closed=False, multi=False, quiz=False, public=False, solution=None, min_=False, close_date=None, peer=None,
             out=False):
    """Сообщение с опросом, как его отдаёт Telethon; байты вариантов — b"0", b"1", …"""
    from telethon import types
    ans = [types.PollAnswer(text=tw(t), option=str(i).encode()) for i, t in enumerate(answers)]
    poll = types.Poll(id=pid, question=tw("Во сколько встречаемся?"), answers=ans, closed=closed, public_voters=public,
                      multiple_choice=multi, quiz=quiz, close_date=close_date)
    res = types.PollResults(min=min_, results=[types.PollAnswerVoters(option=str(i).encode(), voters=v, chosen=i in chosen,
                                                                      correct=i in correct) for i, v in enumerate(voters)],
                            total_voters=sum(voters) if total is None else total, solution=solution,
                            solution_entities=[] if solution else None)
    return types.Message(id=mid, peer_id=peer or types.PeerChannel(1000000002), date=NOW, message="", out=out,
                         media=types.MessageMediaPoll(poll=poll, results=res))


def results(voters, chosen=(), min_=False, total=None):
    from telethon import types
    return types.PollResults(min=min_, results=[types.PollAnswerVoters(option=str(i).encode(), voters=v, chosen=i in chosen)
                                                for i, v in enumerate(voters)],
                             total_voters=sum(voters) if total is None else total)


def bot_user(uid=555):
    from telethon import types
    return types.User(id=uid, first_name="Демо-бот", bot=True, access_hash=5, username="demo_bot")


def kb_msg(mid=20, peer=None, text="Жми"):
    """Сообщение бота с кнопками: обратный вызов, с паролем; ссылка, игра, копирование."""
    from telethon import types
    rows = [types.KeyboardButtonRow([types.KeyboardButtonCallback("👋 Тост", b"toast"),
                                     types.KeyboardButtonCallback("🔒 С паролем", b"pw", requires_password=True)]),
            types.KeyboardButtonRow([types.KeyboardButtonUrl("🌐 Сайт", "https://example.com"),
                                     types.KeyboardButtonGame("🎮 Игра"),
                                     types.KeyboardButtonCopy("📋 Промокод", "YUKO-2026")])]
    return types.Message(id=mid, peer_id=peer or types.PeerUser(555), date=NOW, message=text,
                         reply_markup=types.ReplyInlineMarkup(rows))


def event(chat_id, m, sender=None, chat=None, out=False):
    """Событие Telethon (NewMessage / MessageEdited) — только то, что читают _on_new и _event_msg."""
    from telethon import utils

    async def give(x):
        return x
    return SimpleNamespace(chat_id=chat_id, message=m, out=out, is_private=chat_id > 0, is_group=chat_id < 0,
                           is_channel=chat_id <= -10 ** 12, get_chat=lambda: give(chat),
                           get_input_chat=lambda: give(utils.get_input_peer(chat) if chat else None),
                           get_sender=lambda: give(sender))


class BotTg(TgCase):
    """TgCase, у которого в списке чатов есть Демо-бот (555), и поддельный get_messages."""

    async def _bot_tg(self, replies=None):
        from telethon import types, utils
        t, asked = await self._tg(replies)
        bot = bot_user()
        old = t.client.iter_dialogs

        async def iter_dialogs(limit=None):
            async for d in old(limit):
                yield d
            yield SimpleNamespace(entity=bot, input_entity=utils.get_input_peer(bot), id=555, name="Демо-бот",
                                  is_user=True, is_group=False, is_channel=False, message=None, date=None,
                                  unread_count=1, pinned=False, archived=False, folder_id=None,
                                  dialog=SimpleNamespace(notify_settings=types.PeerNotifySettings(), unread_mark=False))
        t.client.iter_dialogs = iter_dialogs
        await t._load_dialogs()
        asked.clear()
        return t, asked

    def store(self, t, msgs):
        """Поддельный get_messages: по номеру (так зовёт _media_msg) и по списку — чужих нет, None; без номеров — все
        (так зовёт history). calls — какие номера просили."""
        calls = []

        async def get_messages(peer, ids=None, **kw):
            calls.append(ids)
            if isinstance(ids, list):
                return [next((m for m in msgs if m.id == i), None) for i in ids]
            if ids is not None:
                return next((m for m in msgs if m.id == ids), None)
            return list(msgs)
        t.client.get_messages = get_messages
        return calls

    @staticmethod
    def upd(*updates):
        from telethon import types
        return types.Updates(updates=list(updates), users=[], chats=[], date=NOW, seq=0)


class PollFields(unittest.TestCase):
    def test_poll_percents(self):
        p = tg.poll_percents
        self.assertEqual(p([2, 1, 0], 3), [67, 33, 0])
        self.assertEqual(p([1, 1, 1], 3), [33, 33, 33])              # равные голоса — равные проценты
        self.assertEqual(p([5, 2], 7), [71, 29])                     # в сумме 100
        self.assertEqual(p([1, 1, 0, 0], 2), [50, 50, 0, 0])
        self.assertEqual(p([3, 2, 2, 1], 3), [100, 67, 67, 33])      # несколько ответов: каждый — от голосовавших
        self.assertEqual((p([0, 0], 0), p([], 0), p([1, 0], 1)), ([0, 0], [], [100, 0]))

    def test_poll_in_msg_dict(self):
        d = tg.msg_dict(poll_msg())
        self.assertEqual((d["media"], d["text"]), ("poll", ""))
        self.assertEqual(d["poll"], {
            "q": "Во сколько встречаемся?", "total": 3, "voted": False, "closed": False, "multi": False, "quiz": False,
            "anon": True, "opts": [{"text": "в 12", "n": 2, "pct": 67, "chosen": False, "correct": False},
                                   {"text": "в 14", "n": 1, "pct": 33, "chosen": False, "correct": False},
                                   {"text": "в 16", "n": 0, "pct": 0, "chosen": False, "correct": False}]})
        self.assertFalse([v for o in d["poll"]["opts"] for v in o.values() if isinstance(v, bytes)])  # байты — не в окно
        quiz = tg.msg_dict(poll_msg(quiz=True, chosen=(0,), correct=(1,), solution="Сначала умножение", public=True))["poll"]
        self.assertEqual((quiz["voted"], quiz["anon"], quiz["solution"], [o["correct"] for o in quiz["opts"]],
                          [o["chosen"] for o in quiz["opts"]]),
                         (True, False, "Сначала умножение", [False, True, False], [True, False, False]))
        self.assertNotIn("solution", tg.msg_dict(poll_msg(quiz=True))["poll"])   # пока не ответил — объяснения нет
        self.assertTrue(tg.msg_dict(poll_msg(close_date=NOW - dt.timedelta(minutes=1)))["poll"]["closed"])  # срок вышел
        self.assertTrue(tg.msg_dict(poll_msg(closed=True))["poll"]["closed"])
        self.assertFalse(tg.msg_dict(poll_msg(close_date=NOW + dt.timedelta(hours=1)))["poll"]["closed"])
        multi = tg.msg_dict(poll_msg(answers=("мясо", "овощи", "сок"), voters=(3, 2, 2), total=3, multi=True))["poll"]
        self.assertEqual((multi["multi"], [o["pct"] for o in multi["opts"]]), (True, [100, 67, 67]))

    def test_poll_dict_min_results_and_old_layers(self):
        from telethon import types
        m = poll_msg(chosen=(1,))
        p = tg.poll_dict(m.media.poll, results((3, 2, 0), min_=True), chosen={b"1"}, correct=set())
        self.assertEqual(([o["chosen"] for o in p["opts"]], p["voted"], [o["n"] for o in p["opts"]]),
                         ([False, True, False], True, [3, 2, 0]))
        p = tg.poll_dict(m.media.poll, None)                                       # итогов нет — нули
        self.assertEqual((p["total"], [o["n"] for o in p["opts"]], p["voted"]), (0, [0, 0, 0], False))
        old = types.Poll(id=1, question="Старый вопрос", answers=[types.PollAnswer(text="да", option=b"0")])  # строки
        self.assertEqual((tg.poll_dict(old, None)["q"], tg.poll_dict(old, None)["opts"][0]["text"]), ("Старый вопрос", "да"))
        self.assertIsNone(tg.poll_dict(None, None))
        self.assertEqual(tg._poll_marks(results((1, 0), chosen=(0,))), ({b"0"}, set()))
        self.assertIsNone(tg._poll_marks(results((1, 0), min_=True)))
        self.assertIsNone(tg._poll_marks(None))

    def test_button_kinds(self):
        from telethon import types as ty
        d = tg.msg_dict(kb_msg())
        self.assertEqual(d["buttons"], [
            [{"text": "👋 Тост", "url": "", "kind": "callback"}, {"text": "🔒 С паролем", "url": "", "kind": "other"}],
            [{"text": "🌐 Сайт", "url": "https://example.com"}, {"text": "🎮 Игра", "url": "", "kind": "other"},
             {"text": "📋 Промокод", "url": "", "kind": "copy", "copy": "YUKO-2026"}]])
        self.assertEqual(d["links"], [{"url": "https://example.com", "text": "🌐 Сайт", "via": "button"}])
        self.assertNotIn("toast", json.dumps(d, ensure_ascii=False))                # данные кнопки окну не уходят
        for b in (ty.KeyboardButtonSwitchInline("Поделиться", "q"), ty.KeyboardButtonBuy("Купить"),
                  ty.KeyboardButtonRequestPhone("Телефон"), ty.KeyboardButtonUserProfile("Профиль", 5)):
            self.assertEqual(tg.button_dict(b), {"text": b.text, "url": "", "kind": "other"})
        self.assertEqual(tg.button_dict(ty.KeyboardButtonUrlAuth("Войти", "https://site.example/login", 7)),
                         {"text": "Войти", "url": "https://site.example/login"})    # как сегодня: адрес, без входа
        self.assertEqual(len(tg.button_dict(ty.KeyboardButtonCopy("x", "я" * 300))["copy"]), tg.COPY_MAX)

    def test_reply_keyboards(self):
        from telethon import types as ty
        rows = [ty.KeyboardButtonRow([ty.KeyboardButton("Погода"), ty.KeyboardButtonRequestGeoLocation("📍 Где я")]),
                ty.KeyboardButtonRow([ty.KeyboardButton("Скрыть кнопки")])]
        m = FakeMsg("Выбери")
        m.reply_markup = ty.ReplyKeyboardMarkup(rows, resize=True, single_use=True, placeholder="Выбери кнопку")
        self.assertEqual(tg.msg_dict(m)["keyboard"], {
            "rows": [[{"text": "Погода", "kind": "text"}, {"text": "📍 Где я", "kind": "other"}],
                     [{"text": "Скрыть кнопки", "kind": "text"}]],
            "resize": True, "once": True, "persistent": False, "placeholder": "Выбери кнопку"})
        self.assertNotIn("buttons", tg.msg_dict(m))                        # это не кнопки под сообщением
        m.reply_markup = ty.ReplyKeyboardHide()
        self.assertEqual(tg.msg_dict(m)["keyboard"], {"hide": True})
        m.reply_markup = ty.ReplyKeyboardForceReply(placeholder="Твоё имя" + "я" * 100)
        self.assertEqual(tg.msg_dict(m)["keyboard"], {"force": True, "placeholder": ("Твоё имя" + "я" * 100)[:64]})
        m.reply_markup = ty.ReplyKeyboardMarkup([])
        self.assertNotIn("keyboard", tg.msg_dict(m))
        self.assertNotIn("keyboard", tg.msg_dict(FakeMsg("привет")))

    def test_broken_parts_do_not_break_the_message(self):
        o = FakeMsg("x")
        o.poll = SimpleNamespace(poll=None, results=None)              # «опрос» без опроса
        d = tg.msg_dict(o)
        self.assertEqual((d["media"], d["text"]), ("poll", "x"))
        self.assertNotIn("poll", d)
        m = FakeMsg("y")
        m.reply_markup = type("ReplyKeyboardMarkup", (), {"rows": property(lambda s: 1 / 0)})()
        self.assertEqual(tg.msg_dict(m)["text"], "y")
        self.assertNotIn("keyboard", tg.msg_dict(m))


class TgBotsAndLivePolls(BotTg):
    async def test_bot_chats_are_in_the_list(self):
        t, asked = await self._bot_tg()
        items = {c["id"]: c for c in t._dialogs_cache[1]}
        self.assertEqual((items["555"]["bot"], items["555"]["kind"], items["101"]["bot"]), (True, "private", False))
        self.assertTrue(t.chat_info("555")["bot"])
        self.assertNotIn("777000", items)
        self.assertEqual(asked, [])

    async def test_bot_messages_arrive_with_flags(self):
        from telethon import types
        t, _ = await self._bot_tg()
        got, edits = [], []

        async def on_message(info, msg):
            got.append((info, msg))

        async def on_edited(info, msg):
            edits.append((info, msg))
        t.on_message, t.on_edited = on_message, on_edited
        bot = bot_user()
        await t._on_new(event(555, kb_msg(21), sender=bot))
        await t._on_new(event(-1001000000002, types.Message(id=31, peer_id=types.PeerChannel(1000000002), date=NOW,
                                                            message="Розыгрыш!", from_id=types.PeerUser(556)),
                              sender=bot_user(556)))
        (i1, m1), (i2, m2) = got
        self.assertEqual((i1["chat_id"], i1["bot"], i1["from_bot"], m1["who"], m1["buttons"][0][0]["kind"]),
                         ("555", True, True, "Демо-бот", "callback"))
        self.assertEqual((i2["chat_id"], i2["bot"], i2["from_bot"], m2["text"]),
                         ("-1001000000002", False, True, "Розыгрыш!"))      # бот в группе — тоже приходит
        await t._on_edit(event(555, kb_msg(21, text="Сообщение изменено"), sender=bot))   # бот поменял после нажатия
        self.assertEqual((edits[0][0]["bot"], edits[0][1]["text"]), (True, "Сообщение изменено"))
        stranger = types.User(id=600, first_name="Новый бот", bot=True, access_hash=6)
        await t._on_new(event(600, types.Message(id=1, peer_id=types.PeerUser(600), date=NOW, message="hi"),
                              sender=stranger, chat=stranger))                   # бота нет в списке
        self.assertEqual((got[-1][0]["bot"], t.chat_info("600")["bot"]), (True, True))

    async def test_bot_from_search_can_be_started(self):
        from telethon import types
        t, _ = await self._tg()
        item = t._remember(types.User(id=700, first_name="Погода-бот", bot=True, access_hash=7, username="weather_bot"))
        self.assertEqual((item["joined"], item["bot"], t.chat_info("700")["joined"], t.chat_info("700")["can_post"]),
                         (True, True, True, True))
        self.assertFalse(t._remember(types.User(id=701, first_name="Незнакомец", access_hash=8))["joined"])  # людей — нет

    async def test_live_poll_results(self):
        from telethon import types
        t, _ = await self._bot_tg()
        got = []
        t.on_poll = lambda cid, mid, p: got.append((cid, mid, p))
        self.store(t, [poll_msg(5, chosen=(0,))])
        await t.history(FRIENDS, 30)                                            # переписка с опросом открыта
        t._note_poll("101", poll_msg(9, peer=types.PeerUser(101), chosen=(0,)))   # тот же опрос переслали в личку
        await t._on_poll(types.UpdateMessagePoll(poll_id=77, results=results((3, 1, 0), min_=True, total=4)))
        self.assertEqual([(c, m) for c, m, _ in got], [("-1001000000002", 5), ("101", 9)])
        p = got[0][2]
        self.assertEqual(([o["n"] for o in p["opts"]], p["total"], p["opts"][0]["chosen"], p["voted"]),
                         ([3, 1, 0], 4, True, True))                        # «min» — своя отметка прежняя
        got.clear()
        await t._on_poll(types.UpdateMessagePoll(poll_id=999, results=results((1, 0, 0))))   # опроса окно не видело
        self.assertEqual(got, [])
        await t._on_poll(types.UpdateMessagePoll(poll_id=77, results=results((2, 1, 0))))    # отменили с телефона
        self.assertFalse(got[-1][2]["voted"])
        closed = poll_msg(5).media.poll
        closed.closed = True
        await t._on_poll(types.UpdateMessagePoll(poll_id=77, poll=closed, results=results((2, 1, 0))))
        self.assertTrue(got[-1][2]["closed"])
        t.on_poll = lambda *a: 1 / 0
        with self.assertLogs(tg.log, "ERROR"):
            await t._on_poll(types.UpdateMessagePoll(poll_id=77, results=results((2, 1, 0))))   # сбой не роняет
        with mock.patch.object(tg, "POLL_KEEP", 2):
            for pid in (101, 102, 103):
                t._note_poll(FRIENDS, poll_msg(pid, pid=pid))
        self.assertEqual(sorted(t._polls), [102, 103])                   # помним не больше POLL_KEEP
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL — нет `tg.poll_percents`, `TG._note_poll`; в `msg_dict` нет `poll`, у списка нет бота.

- [ ] **Step 3: Implement the module helpers** (в конце tg.py, раздел «# ---- опросы и боты ----»): константы из
  Interfaces и `poll_percents` — ровно так (правило Telegram не выводится из подписи):

```python
def poll_percents(counts: list[int], total: int) -> list[int]:
    """Проценты вариантов, как у Telegram. С одним ответом (голосов столько же, сколько голосовавших) — в сумме 100, у
    равных голосов — равные проценты: остаток достаётся вариантам с большим остатком, только если его хватает на
    всех с тем же числом голосов. С несколькими ответами — каждый от числа голосовавших, с округлением."""
    counts = [max(0, int(c or 0)) for c in counts]
    s = sum(counts)
    total = min(max(0, int(total or 0)), s)
    if not total:
        return [0] * len(counts)
    if s != total:
        return [(c * 200 + total) // (2 * total) for c in counts]
    out = [c * 100 // total for c in counts]
    left = 100 - sum(out)
    same: dict[int, list[int]] = {}
    for i, c in enumerate(counts):
        same.setdefault(c, []).append(i)
    for c in sorted(same, key=lambda c: (-(c * 100 % total), -c)):
        if c * 100 % total and len(same[c]) <= left:
            for i in same[c]:
                out[i] += 1
            left -= len(same[c])
    return out
```

  - `_twe(x)` — строка как есть, иначе `str(getattr(x, "text", "") or "")` (вопрос и варианты в слое 222 —
    `TextWithEntities`, в старых — строки).
  - `_poll_marks(results)` — `None`, если итогов нет, они `min` или в них нет `results`; иначе `({option у chosen},
    {option у correct})`.
  - `poll_dict(poll, results, chosen=None, correct=None)`: `poll` нет — `None`; итоги по байтам варианта (`results`
    нет — пусто); `counts` — `voters`, `total = int(results.total_voters or 0)`, `pct = poll_percents(counts,
    total)`; у варианта `chosen` / `correct` — из `chosen` / `correct`, если они даны (байты), иначе из итогов;
    `closed = bool(poll.closed)` или `close_date` уже прошёл; `voted` — хоть один `chosen`; `multi`, `quiz` —
    флаги опроса, `anon = not public_voters`; `solution` — только непустая строка из итогов.
  - `button_dict(b)` (по `type(b).__name__`): `KeyboardButtonUrl`, `…UrlAuth`, `…WebView`, `…SimpleWebView` —
    `{"text", "url"}`, как раньше; `KeyboardButtonCallback` без `requires_password` — `{"text", "url": "", "kind":
    "callback"}`; `KeyboardButtonCopy` — ещё `"copy": copy_text[:COPY_MAX]` и `"kind": "copy"`; прочее —
    `"kind": "other"`.
  - `keyboard_dict(markup)`: `ReplyKeyboardHide` — `{"hide": True}`; `ReplyKeyboardForceReply` — `{"force": True,
    "placeholder": (placeholder or "")[:KB_PLACEHOLDER_MAX]}`; `ReplyKeyboardMarkup` — ряды кнопок `{"text", "kind":
    "text"}` у `KeyboardButton`, `"other"` у остальных; без кнопок — `None`; плюс `resize`, `once` (`single_use`),
    `persistent`, `placeholder` (до `KB_PLACEHOLDER_MAX`); прочее — `None`.

- [ ] **Step 4: Implement the `msg_dict` / `_msg_links` lines.** В `_msg_links` вместо сборки `{"text", "url"}` —
  `line.append(button_dict(b))`, ссылка в `links` — как раньше, только у кнопок с `url`. В `msg_dict` перед `links,
  buttons = _msg_links(m)` — два блока, каждый в своём `try: … except Exception: pass`: у `kind == "poll"` — `mp =
  getattr(m, "poll", None)`, `p = poll_dict(getattr(mp, "poll", None), getattr(mp, "results", None))`, есть —
  `d["poll"] = p`; `kb = keyboard_dict(getattr(m, "reply_markup", None))`, есть — `d["keyboard"] = kb`. В
  `tests/test_protect.py` — ожидание кнопки «Да» (см. Files).

- [ ] **Step 5: Implement the `TG` changes.**
  - Точечно (см. Files): `__init__`, `stop`, `_ready`. `_load_dialogs` — из условия пропуска убрать `bot`; у пункта и у
    `_chats[…]` — `"bot": bool(getattr(ent, "bot", False))`. `_remember` — `joined = bool(known and
    known.get("joined")) or (kind == "private" and bool(getattr(ent, "bot", False)))`. `history` и `_msg_dicts` — в
    цикле перед `msg_dict` строка `self._note_poll(chat_id, m)`.
  - `_on_new`: незнакомый чат — пропуск только `chat is None` или `is_self`, в `info` — `"bot": bool(getattr(chat,
    "bot", False))`; отправитель-бот больше не выбрасывается: `from_bot = bool(getattr(sender, "bot", False))` (до
    `if not event.out:` — `from_bot = False`); перед `on_message` — `self._note_poll(chat_id, m)`; в словарь `info` —
    `"bot": bool(info.get("bot")), "from_bot": from_bot`.
  - `_event_msg`: те же два пропуска убраны (незнакомый чат — с `"bot"`), `self._note_poll(chat_id, m)`, в
    возвращаемом `info` — `"bot": bool(info.get("bot"))`.
  - С этой задачи сообщения ботов доходят до движка, а входы ИИ закрывает задача 4: ветку между ними не запускать на
    настоящем Telegram (выпуск — только задачей 8).
  - Новый блок «# ---- опросы, кнопки ботов, чаты с ботами ----»:
    - `_note_poll(chat_id, m)`: всё в `try` (сбой — `log.exception("Не получилось запомнить опрос")`); `mp =
      getattr(m, "poll", None)`, нет `mp.poll` или `m.id` — выйти; запись `self._polls.pop(poll.id, None)` или новая
      `{"where": set(), "chosen": set(), "correct": set()}`; `poll` — этот, в `where` — `(str(chat_id), int(m.id))`;
      `_poll_marks(mp.results)` не `None` — `chosen`, `correct` из него; запись — в конец, лишние сверх `POLL_KEEP` —
      с начала.
    - `_poll_update(update)`: записи по `update.poll_id` нет — `None`; есть `update.poll` — он; `marks =
      _poll_marks(update.results)` — есть: в запись, `poll_dict(poll, results)`; нет: `poll_dict(poll, results,
      chosen=запись["chosen"], correct=запись["correct"])`; вернуть `(опрос, sorted(where))`.
    - `_on_poll(update)` — в `try` (сбой — `log.exception("Не получилось разобрать итоги опроса")`): `on_poll` нет
      или `_poll_update` дал `None` — выйти; для каждого `(cid, mid)`, кроме служебного чата, — `self.on_poll(cid,
      mid, опрос)`.

- [ ] **Step 6: Run to verify they pass**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`, затем `python -m unittest discover -s tests`
  Expected: OK (610 прежних + новые) — в том числе `test_msg_dict_links_and_buttons` с новым ожиданием и
  `test_bot_message_in_group_history_gets_link_marks`.

- [ ] **Step 7: Commit**

```bash
git add app/yukogram/tg.py tests/test_polls_bots.py tests/test_protect.py
git commit -m "tg: опрос, вид кнопок и клавиатура бота в сообщении; чаты с ботами в списке, сообщения ботов в событиях; живые итоги опросов"
```

### Task 2: tg.py — голос, отмена голоса, новый опрос, нажатие кнопки, команды бота

**Files:**
- Modify: `app/yukogram/tg.py` — `TG.__init__` (`self._bot_cache: dict[str, tuple[float, dict]] = {}  # команды и
  описание ботов: чат → (когда спросили, ответ)`); `stop` (`self._bot_cache.clear()`); методы — в блок задачи 1;
  константы, тексты, таблицы, помощники — в раздел «# ---- опросы и боты ----».
- Test: `tests/test_polls_bots.py` — класс `TgPollBotActions(BotTg)`.

**Interfaces:**
- Consumes: задача 1 — `poll_dict`, `button_dict`, `_note_poll`, `_poll_update`, `BotTg`, `poll_msg`, `results`,
  `kb_msg`; `TG._media_msg`, `_peer`, `_chat_peer`, `_check_chat`, `_ask`, `MSG_ERRORS`, `PROFILE_ERRORS`.
- Produces:
  - tg.py, модуль: `POLL_Q_MAX = 255`, `POLL_OPT_MAX = 100`, `POLL_OPTS_MIN = 2`, `POLL_OPTS_MAX = 10`,
    `POLL_SOLUTION_MAX = 200`, `PRESS_TIMEOUT = 10.0`, `BOT_INFO_TTL = 600`, `BOT_URL_MAX = 2048`; тексты
    `POLL_GONE = "Этого опроса уже нет в Telegram"`, `BUTTONS_CHANGED = "Кнопки уже поменялись — посмотри на них ещё
    раз"`, `BUTTON_PHONE = "Такую кнопку пока жми в Telegram на телефоне"`, `NO_ANSWER = "Бот не ответил"`, `NOT_BOT =
    "Это не чат с ботом"`; таблицы `POLL_ERRORS`, `BOT_ERRORS`; `vote_problem(p: dict | None, options: list) -> str`;
    `retract_problem(p: dict | None) -> str`; `bot_url(url) -> str`; `_button_at(m, row: int, col: int)`.
  - TG (всё — сначала `_check_chat`, через `_media_msg` / `_chat_peer`): `async vote(chat_id, mid, options:
    list[int]) -> dict` (опрос после голоса); `async retract_vote(chat_id, mid) -> dict`; `async send_poll(chat_id,
    question: str, options: list[str], anonymous: bool = True, multiple: bool = False, quiz: bool = False, correct:
    int | None = None, solution: str = "", reply_to: int | None = None, mark_read: bool = True) -> dict` (`msg_dict`
    ушедшего; Telegram его не вернул — `{"media": "poll"}`); `async press(chat_id, mid, row: int, col: int, text: str)
    -> dict` — ровно `{"text", "alert", "url"}`; `async bot_info(chat_id) -> dict` — ровно `{"commands": [{"command",
    "description"}], "about"}`.

- [ ] **Step 1: Write the failing tests**

```python
class TgPollBotActions(BotTg):
    async def test_vote_by_index(self):
        from telethon import functions, types
        t, asked = await self._bot_tg({functions.messages.SendVoteRequest: self.upd(
            types.UpdateMessagePoll(poll_id=77, results=results((2, 2, 0), chosen=(1,))))})
        calls = self.store(t, [poll_msg(5), poll_msg(12, answers=("мясо", "овощи", "сок"), voters=(1, 0, 0), total=1,
                                                     multi=True, pid=78)])
        p = await t.vote(FRIENDS, 5, [1])
        req = asked[-1]
        self.assertEqual((type(req), req.peer, req.msg_id, req.options),
                         (functions.messages.SendVoteRequest, types.InputPeerChannel(1000000002, 2), 5, [b"1"]))
        self.assertEqual((p["voted"], p["opts"][1]["chosen"], [o["n"] for o in p["opts"]]), (True, True, [2, 2, 0]))
        self.assertEqual(calls, [5])                                        # перед голосом — свежее сообщение
        t.client.replies[functions.messages.SendVoteRequest] = self.upd()   # итогов не прислал — перечитываем
        await t.vote(FRIENDS, 12, [0, 2])
        self.assertEqual((asked[-1].options, calls[-2:]), ([b"0", b"2"], [12, 12]))

    async def test_vote_refusals_never_reach_telegram(self):
        from telethon import types
        t, asked = await self._bot_tg()
        self.store(t, [poll_msg(6, closed=True), poll_msg(7, chosen=(0,)), poll_msg(8),
                       poll_msg(10, quiz=True, chosen=(0,), correct=(1,)),
                       types.Message(id=11, peer_id=types.PeerChannel(1000000002), date=NOW, message="просто текст")])
        for mid, picks, why in ((6, [0], "Опрос уже закрыт"), (7, [1], "Ты уже голосовал — сначала отмени голос"),
                                (8, [3], "Такого варианта в опросе нет"), (8, [0, 0], "Такого варианта в опросе нет"),
                                (8, [0, 1], "Здесь можно выбрать только один вариант"), (8, [], "Выбери вариант"),
                                (10, [1], "В викторине отвечают один раз"), (11, [0], tg.POLL_GONE),
                                (40, [0], tg.POLL_GONE)):
            with self.assertRaises(UserError, msg=(mid, picks)) as cm:
                await t.vote(FRIENDS, mid, picks)
            self.assertEqual(str(cm.exception), why)
        with self.assertRaises(UserError):
            await t.vote("777000", 1, [0])
        self.assertEqual(asked, [])

    async def test_retract(self):
        from telethon import errors, functions, types
        t, asked = await self._bot_tg({functions.messages.SendVoteRequest: self.upd(
            types.UpdateMessagePoll(poll_id=77, results=results((2, 1, 0))))})
        self.store(t, [poll_msg(7, chosen=(0,)), poll_msg(10, quiz=True, chosen=(0,), correct=(1,)), poll_msg(8),
                       poll_msg(6, closed=True, chosen=(0,))])
        p = await t.retract_vote(FRIENDS, 7)
        self.assertEqual((asked[-1].options, p["voted"]), ([], False))
        for mid, why in ((10, "В викторине голос не отменить — так устроен Telegram"), (8, "Ты ещё не голосовал"),
                         (6, "Опрос уже закрыт"), (40, tg.POLL_GONE)):
            with self.assertRaises(UserError) as cm:
                await t.retract_vote(FRIENDS, mid)
            self.assertEqual(str(cm.exception), why)
        self.assertEqual(len(asked), 1)
        t.client.replies[functions.messages.SendVoteRequest] = errors.RevoteNotAllowedError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.retract_vote(FRIENDS, 7)
        self.assertEqual(str(cm.exception), "Этот голос уже не поменять")

    async def test_send_poll_request(self):
        from telethon import errors, functions, types
        t, asked = await self._bot_tg({functions.messages.SendMediaRequest: self.upd(
            types.UpdateNewChannelMessage(message=poll_msg(40, out=True), pts=1, pts_count=1))})
        d = await t.send_poll(FRIENDS, "Во сколько?", ["в 12", "в 14"], anonymous=False, multiple=True, reply_to=7,
                              mark_read=False)
        req = asked[-1]
        poll = req.media.poll
        self.assertEqual((type(req), type(req.media), poll.id, poll.question.text, [a.text.text for a in poll.answers],
                          [a.option for a in poll.answers]),
                         (functions.messages.SendMediaRequest, types.InputMediaPoll, 0, "Во сколько?", ["в 12", "в 14"],
                          [b"0", b"1"]))
        self.assertEqual((poll.public_voters, poll.multiple_choice, poll.quiz, req.media.correct_answers,
                          req.media.solution), (True, True, False, None, None))
        self.assertEqual((req.reply_to.reply_to_msg_id, req.message, d["id"], d["media"]), (7, "", 40, "poll"))
        self.assertNotIn(("read", req.peer), asked)                             # без «прочитано»
        await t.send_poll(FRIENDS, "2 + 2 × 2?", ["8", "6", "4"], quiz=True, correct=1, solution="Сначала умножение")
        m = asked[-1].media
        self.assertEqual((m.poll.quiz, m.poll.public_voters, m.correct_answers, m.solution, m.solution_entities,
                          asked[-1].reply_to), (True, False, [b"1"], "Сначала умножение", [], None))
        self.assertTrue(m._bytes())                                             # Telegram примет: объяснение — с entities
        self.assertIn(("read", types.InputPeerChannel(1000000002, 2)), asked)
        t.client.replies[functions.messages.SendMediaRequest] = errors.ChatSendPollForbiddenError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.send_poll(FRIENDS, "Ещё?", ["да", "нет"])
        self.assertEqual(str(cm.exception), "В этом чате нельзя отправлять опросы")
        n = len(asked)
        with self.assertRaises(UserError):
            await t.send_poll("777000", "?", ["а", "б"])
        self.assertEqual(len(asked), n)

    async def test_press_sends_the_data_of_the_fresh_button(self):
        from telethon import functions, types
        t, asked = await self._bot_tg({functions.messages.GetBotCallbackAnswerRequest:
                                       types.messages.BotCallbackAnswer(cache_time=0, message="Привет из Демо-бота!",
                                                                        alert=True)})
        calls = self.store(t, [kb_msg(20)])
        r = await t.press("555", 20, 0, 0, "👋 Тост")
        req = asked[-1]
        self.assertEqual((type(req), req.peer, req.msg_id, req.data, req.game, req.password),
                         (functions.messages.GetBotCallbackAnswerRequest, types.InputPeerUser(555, 5), 20, b"toast",
                          None, None))
        self.assertEqual((r, calls), ({"text": "Привет из Демо-бота!", "alert": True, "url": ""}, [20]))
        for url, kept in (("https://t.me/demo_bot?start=1", "https://t.me/demo_bot?start=1"), ("tg://resolve?domain=x", ""),
                          ("javascript:alert(1)", ""), ("https://telegrarn.org/gift", "https://telegrarn.org/gift"),
                          ("https://x.example/" + "a" * 3000, "")):
            t.client.replies[functions.messages.GetBotCallbackAnswerRequest] = types.messages.BotCallbackAnswer(
                cache_time=0, url=url)
            self.assertEqual((await t.press("555", 20, 0, 0, "👋 Тост"))["url"], kept, url)

    async def test_press_refusals_and_timeouts(self):
        from telethon import errors, functions
        t, asked = await self._bot_tg()
        self.store(t, [kb_msg(20)])
        for (row, col, text), why in (((0, 0, "Другая"), tg.BUTTONS_CHANGED), ((5, 0, "x"), tg.BUTTONS_CHANGED),
                                      ((-1, 0, "x"), tg.BUTTONS_CHANGED), ((0, 1, "🔒 С паролем"), tg.BUTTON_PHONE),
                                      ((1, 1, "🎮 Игра"), tg.BUTTON_PHONE), ((1, 0, "🌐 Сайт"), tg.BUTTON_PHONE),
                                      ((1, 2, "📋 Промокод"), tg.BUTTON_PHONE)):
            with self.assertRaises(UserError, msg=text) as cm:
                await t.press("555", 20, row, col, text)
            self.assertEqual(str(cm.exception), why)
        with self.assertRaises(UserError) as cm:
            await t.press("555", 40, 0, 0, "👋 Тост")
        self.assertEqual(str(cm.exception), "Этого сообщения уже нет в Telegram")
        self.assertEqual(asked, [])                                          # ни одного нажатия
        t.client.replies[functions.messages.GetBotCallbackAnswerRequest] = errors.BotResponseTimeoutError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.press("555", 20, 0, 0, "👋 Тост")
        self.assertEqual(str(cm.exception), tg.NO_ANSWER)

        async def slow(req, what, table=None):
            await asyncio.sleep(1)
        with mock.patch.object(tg, "PRESS_TIMEOUT", 0.05), mock.patch.object(t, "_ask", slow):
            with self.assertRaises(UserError) as cm:
                await t.press("555", 20, 0, 0, "👋 Тост")
        self.assertEqual(str(cm.exception), tg.NO_ANSWER)
        with self.assertRaises(UserError):
            await t.press("777000", 1, 0, 0, "x")

    async def test_bot_info_commands_cached(self):
        from telethon import functions, types
        full = types.users.UserFull(full_user=types.UserFull(
            id=555, settings=types.PeerSettings(), notify_settings=types.PeerNotifySettings(), common_chats_count=0,
            bot_info=types.BotInfo(user_id=555, description="Я Демо-бот", commands=[
                types.BotCommand("start", "Начать"), types.BotCommand("help", "Помощь"),
                types.BotCommand("плохая команда", "x")])), chats=[], users=[])
        t, asked = await self._bot_tg({functions.users.GetFullUserRequest: full})
        want = {"commands": [{"command": "start", "description": "Начать"}, {"command": "help", "description": "Помощь"}],
                "about": "Я Демо-бот"}
        self.assertEqual(await t.bot_info("555"), want)
        self.assertEqual((await t.bot_info("555"), len(asked)), (want, 1))             # второй раз — из памяти
        self.assertEqual((type(asked[0]), asked[0].id), (functions.users.GetFullUserRequest, types.InputPeerUser(555, 5)))
        with self.assertRaises(UserError):
            await t.bot_info("777000")
        self.assertEqual(len(asked), 1)
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL — нет `TG.vote`, `tg.POLL_GONE`.

- [ ] **Step 3: Implement the module part.**
  - `vote_problem(p, options)` — по порядку: `p` нет — `POLL_GONE`; `closed` — «Опрос уже закрыт»; пусто — «Выбери
    вариант»; повтор, не число (и `bool`), за краем `opts` — «Такого варианта в опросе нет»; `voted` — у викторины «В
    викторине отвечают один раз», иначе «Ты уже голосовал — сначала отмени голос»; больше одного без `multi` — «Здесь
    можно выбрать только один вариант»; иначе `""`.
  - `retract_problem(p)` — по порядку: нет — `POLL_GONE`; `quiz` — «В викторине голос не отменить — так устроен
    Telegram»; `closed` — «Опрос уже закрыт»; не `voted` — «Ты ещё не голосовал»; иначе `""`.
  - `bot_url(url)` — строка без пробелов по краям, если она не длиннее `BOT_URL_MAX` и подходит под
    `(?i)https?://[^\s/?#]+`, иначе `""`.
  - `_button_at(m, row, col)` — кнопка `ReplyInlineMarkup` на (`row`, `col`) или `None` (отрицательные номера — тоже
    `None`: индекс Python с конца здесь не годится).
  - `POLL_ERRORS = {**MSG_ERRORS, …}`: `MESSAGE_POLL_CLOSED` — «Опрос уже закрыт», `REVOTE_NOT_ALLOWED` — «Этот голос
    уже не поменять», `OPTION_INVALID` — «Такого варианта в опросе нет», `OPTIONS_TOO_MUCH` — «Столько вариантов сразу
    выбрать нельзя», `POLL_VOTE_REQUIRED` — «Сначала проголосуй», `CHAT_SEND_POLL_FORBIDDEN` — «В этом чате нельзя
    отправлять опросы», `POLL_ANSWERS_INVALID` — «Telegram не принял варианты: нужно от 2 до 10»,
    `POLL_OPTION_DUPLICATE` — «Варианты не должны повторяться», `POLL_OPTION_INVALID` и `POLL_ANSWER_INVALID` —
    «Telegram не принял вариант ответа — сократи его», `POLL_QUESTION_INVALID` — «Telegram не принял вопрос — сократи
    его», `POLL_UNSUPPORTED` — «Здесь опросы не поддерживаются», `QUIZ_MULTIPLE_INVALID` — «В викторине ответ только
    один — выключи «Несколько ответов»», `QUIZ_CORRECT_ANSWERS_EMPTY`, `QUIZ_CORRECT_ANSWER_INVALID`,
    `QUIZ_CORRECT_ANSWERS_TOO_MUCH` — «Выбери правильный ответ», `MEDIA_INVALID` — «Здесь опрос отправить нельзя».
  - `BOT_ERRORS = {**MSG_ERRORS, "BOT_RESPONSE_TIMEOUT": NO_ANSWER, "DATA_INVALID": …, "BUTTON_DATA_INVALID": …,
    "MESSAGE_ID_INVALID": "Этого сообщения уже нет в Telegram"}`; у обоих `…DATA_INVALID` — «Кнопка устарела — бот её
    больше не принимает».

- [ ] **Step 4: Implement the `TG` methods** (блок задачи 1; импорты Telethon — внутри методов).
  - `vote(chat_id, mid, options)`: `m = await self._media_msg(chat_id, mid, fresh=True)`; `p` — `poll_dict` его
    опроса (нет сообщения или опроса — `None`); `vote_problem(p, list(options))` — не пусто: `UserError` с ним, без
    запроса; `self._note_poll(chat_id, m)`; `r = await self._ask(functions.messages.SendVoteRequest(peer=await
    self._peer(chat_id), msg_id=int(mid), options=[answers[i].option for i in options]), "принял голос",
    POLL_ERRORS)`; вернуть `await self._poll_after(chat_id, mid, m, r)`.
  - `_poll_after(chat_id, mid, m, r)`: в `getattr(r, "updates", None) or []` есть `UpdateMessagePoll` этого опроса —
    `self._poll_update(u)[0]`; нет — перечитать (`_media_msg(…, fresh=True)`), `_note_poll`, его `poll_dict`;
    сообщения уже нет — `UserError(POLL_GONE)`.
  - `retract_vote(chat_id, mid)` — то же с `retract_problem` и `options=[]`, `what` — «отменил голос».
  - `send_poll(…)`: `peer = await self._chat_peer(chat_id)`; при `mark_read` — `send_read_acknowledge` (сбой — молча,
    как в `send_doc`); варианты — `types.PollAnswer(text=types.TextWithEntities(text=t, entities=[]),
    option=str(i).encode())`; `types.Poll(id=0, question=…, answers=…, public_voters=not anonymous,
    multiple_choice=bool(multiple), quiz=bool(quiz))`; `types.InputMediaPoll(poll, correct_answers=[answers[correct].
    option] if quiz else None, solution=solution or None, solution_entities=[] if solution else None)`;
    `SendMediaRequest(peer=peer, media=…, message="", reply_to=types.InputReplyToMessage(reply_to_msg_id=int(reply_to))
    if reply_to else None)` через `self._ask(…, "отправил опрос", POLL_ERRORS)`; `self._dialogs_cache = (0.0, …)`;
    первое `UpdateNewMessage` / `UpdateNewChannelMessage` — `_note_poll` и `msg_dict` его сообщения, нет — `{"media":
    "poll"}`. Пределы и «где можно» проверяет движок.
  - `press(chat_id, mid, row, col, text)`: свежее сообщение; нет — «Этого сообщения уже нет в Telegram»; `b =
    _button_at(m, int(row), int(col))`; нет или `str(b.text or "") != str(text)` — `UserError(BUTTONS_CHANGED)`;
    `button_dict(b).get("kind") != "callback"` — `UserError(BUTTON_PHONE)`; запрос
    `GetBotCallbackAnswerRequest(peer=await self._peer(chat_id), msg_id=int(mid), data=b.data)` через
    `asyncio.wait_for(self._ask(req, "передал нажатие боту", BOT_ERRORS), PRESS_TIMEOUT)` (`asyncio.TimeoutError` —
    `UserError(NO_ANSWER)`); вернуть `{"text": str(r.message or ""), "alert": bool(r.alert), "url": bot_url(r.url)}`.
  - `bot_info(chat_id)`: `self._check_chat(chat_id)`; запись `_bot_cache` моложе `BOT_INFO_TTL` (`time.monotonic()`) —
    её копия; иначе `full = await self._ask(functions.users.GetFullUserRequest(await self._peer(chat_id)), "показал
    команды бота")`; `bi = full.full_user.bot_info`; команды — только `^[A-Za-z0-9_]{1,32}$`, до 100; `about =
    (bi.description or "")[:1000]`; нет `bi` — пусто; в кэш; вернуть копию.

- [ ] **Step 5: Run to verify they pass**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`, затем `python -m unittest discover -s tests`
  Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add app/yukogram/tg.py tests/test_polls_bots.py
git commit -m "tg: голос и отмена по номеру варианта, новый опрос и викторина, нажатие кнопки бота по месту и надписи, команды бота"
```

### Task 3: demo.py — опросы в «Друзьях» и «Работе», Демо-бот и Погода-бот; те же методы

**Files:**
- Modify: `app/yukogram/demo.py` — импорты (`import copy`); `_poll` и таблицы ботов после `_dress_media`; `_seed()`
  (новые строки, Step 3); `DemoTG.__init__` (`self._quiz`, `self._bot_tasks`); `chat_info`, `search_global`,
  `dialogs`, `demo_sources`, `simulate`, `send` (Step 3); методы — в конце `DemoTG`.
- Test: `tests/test_polls_bots.py` — класс `DemoPollsBots(T.EngineCase)`.

**Interfaces:**
- Consumes: задачи 1–2 — `poll_percents`, `vote_problem`, `retract_problem`, `POLL_GONE`, `BUTTONS_CHANGED`,
  `BUTTON_PHONE`, `NO_ANSWER`, `NOT_BOT`, `PRESS_TIMEOUT`, `FloodWait`, `SERVICE_CHAT_TEXT`; `DemoTG._chat_guard`,
  `_find_msg`, `_own_msg`, `msg_calls`.
- Produces: `_poll(q: str, opts: list[str], counts: list[int], total: int | None = None, chosen=(), multi=False,
  quiz=False, anon=True, closed=False) -> dict` (вид `tg.poll_dict`); таблицы `_BOT_HELLO`, `_BOT_HELLO_BUTTONS`,
  `_BOT_HELLO_LINKS`, `_BOT_EDITED`, `_BOT_BACK`, `_BOT_KBD`, `_BOT_PRESS`, `_DEMO_BOTS`, `_DEMO_QUIZ`; `DemoTG`:
  `vote`, `retract_vote`, `send_poll`, `press`, `bot_info` — подписи задачи 2; `async simulate_poll_vote(cid, mid,
  option: int) -> None`; `_bot_answer(cid, text) -> list[dict]`; `async _bot_reply(cid, text) -> None`. Записи в
  `msg_calls`: `("vote", чат, номер, [варианты])`, `("retract", чат, номер)`, `("poll", чат, вопрос, [варианты],
  anonymous, multiple, quiz, correct, solution, reply_to)`, `("press", чат, номер, ряд, столбец)` — только то, что
  дошло бы до Telegram. Чаты: `"950"` «Демо-бот» (@yukogram_demo_bot), `"951"` «Погода-бот» (@weather_demo_bot,
  скрыт, пустой).

- [ ] **Step 1: Write the failing tests**

```python
class DemoPollsBots(T.EngineCase):
    def find(self, cid, pred):
        return next(m for m in self.engine.tg._chats[cid]["msgs"] if pred(m))

    def poll_id(self, cid, q):
        return self.find(cid, lambda m: (m.get("poll") or {}).get("q") == q)["id"]

    async def test_demo_polls_and_bots_are_seeded(self):
        t = self.engine.tg
        friends = [m for m in await t.history("-1005", 50) if m.get("poll")]
        self.assertEqual([(m["poll"]["q"], m["poll"]["multi"], m["poll"]["quiz"], m["poll"]["anon"]) for m in friends],
                         [("Во сколько встречаемся в субботу?", False, False, False),
                          ("Что берём на шашлыки?", True, False, True), ("Сколько будет 2 + 2 × 2?", False, True, True)])
        quiz = friends[2]["poll"]
        self.assertEqual(([o["correct"] for o in quiz["opts"]], "solution" in quiz, quiz["voted"]), ([False] * 3, False, False))
        work = next(m for m in await t.history("-1004", 50) if m.get("poll"))["poll"]
        self.assertEqual((work["closed"], work["voted"], work["opts"][0]["chosen"]), (True, True, True))
        listed = {c["id"]: c for c in await t.dialogs()}
        self.assertTrue(listed["950"]["bot"])
        self.assertNotIn("951", listed)                                          # Погода-бот — только поиском
        self.assertEqual((t.chat_info("951")["joined"], t.chat_info("951")["bot"]), (True, True))
        self.assertIn("951", [x["id"] for x in await t.search_global("погода") if x["bot"]])
        hello = self.find("950", lambda m: m.get("buttons"))
        self.assertEqual([b["kind"] for b in hello["buttons"][0]], ["callback", "callback"])
        self.assertEqual(self.find("950", lambda m: m.get("keyboard"))["keyboard"]["rows"][0][0],
                         {"text": "Погода", "kind": "text"})
        self.assertFalse({"Демо-бот", "Погода-бот"} & {s["title"] for s in t.demo_sources()})  # стиль на ботах не учится
        self.assertEqual(await t.bot_info("950"), {
            "commands": [{"command": "start", "description": "Начать заново"},
                         {"command": "help", "description": "Что я умею"},
                         {"command": "poll", "description": "Пришлю опрос"}],
            "about": "Демо-бот Yukogram: показывает кнопки под сообщениями, клавиатуру бота и команды."})
        with self.assertRaises(UserError) as cm:
            await t.bot_info("101")
        self.assertEqual(str(cm.exception), tg.NOT_BOT)

    async def test_demo_vote_retract_and_quiz(self):
        t = self.engine.tg
        mid = self.poll_id("-1005", "Во сколько встречаемся в субботу?")
        p = await t.vote("-1005", mid, [1])
        self.assertEqual(([o["n"] for o in p["opts"]], p["total"], p["voted"], p["opts"][1]["chosen"],
                          [o["pct"] for o in p["opts"]]), ([2, 2, 0], 4, True, True, [50, 50, 0]))
        with self.assertRaises(UserError):
            await t.vote("-1005", mid, [0])                                      # уже голосовал
        p = await t.retract_vote("-1005", mid)
        self.assertEqual(([o["n"] for o in p["opts"]], p["total"], p["voted"]), ([2, 1, 0], 3, False))
        quiz = self.poll_id("-1005", "Сколько будет 2 + 2 × 2?")
        q = await t.vote("-1005", quiz, [0])                                    # неправильно
        self.assertEqual(([o["correct"] for o in q["opts"]], q["opts"][0]["chosen"], q["solution"]),
                         ([False, True, False], True, "Сначала умножение: 2 × 2 = 4, потом 2 + 4 = 6"))
        with self.assertRaises(UserError) as cm:
            await t.retract_vote("-1005", quiz)
        self.assertEqual(str(cm.exception), "В викторине голос не отменить — так устроен Telegram")
        multi = self.poll_id("-1005", "Что берём на шашлыки?")
        m = await t.vote("-1005", multi, [0, 2])
        self.assertEqual(([o["n"] for o in m["opts"]], m["total"]), ([4, 2, 3, 1], 4))
        self.assertEqual([c for c in t.msg_calls if c[0] in ("vote", "retract")],
                         [("vote", "-1005", mid, [1]), ("retract", "-1005", mid), ("vote", "-1005", quiz, [0]),
                          ("vote", "-1005", multi, [0, 2])])

    async def test_demo_send_poll_press_and_bot_replies(self):
        t = self.engine.tg
        m = await t.send_poll("950", "Что лучше?", ["кнопки", "опросы"], anonymous=True, multiple=False, quiz=False,
                              correct=None, solution="", reply_to=None)
        self.assertEqual((m["media"], m["out"], m["poll"]["q"], [o["text"] for o in m["poll"]["opts"]]),
                         ("poll", True, "Что лучше?", ["кнопки", "опросы"]))
        self.assertEqual(t.msg_calls[-1], ("poll", "950", "Что лучше?", ["кнопки", "опросы"], True, False, False, None, "", None))
        hello = self.find("950", lambda x: x.get("buttons"))
        self.assertEqual(await t.press("950", hello["id"], 0, 0, "👋 Тост"),
                         {"text": "Привет из Демо-бота!", "alert": False, "url": ""})
        self.assertTrue((await t.press("950", hello["id"], 0, 1, "⚠ Окно"))["alert"])
        self.assertEqual((await t.press("950", hello["id"], 1, 1, "🎁 Подарок"))["url"], "https://telegrarn.org/gift")
        edits = []

        async def on_edited(info, msg):
            edits.append((info, msg))
        t.on_edited = on_edited
        await t.press("950", hello["id"], 2, 0, "✏ Изменить")
        self.assertEqual((edits[-1][0]["bot"], edits[-1][1]["text"], edits[-1][1]["buttons"][0][0]["text"]),
                         (True, "Сообщение изменено кнопкой ✏ — боты так умеют", "↩ Вернуть"))
        with self.assertRaises(UserError) as cm:
            await t.press("950", hello["id"], 0, 0, "👋 Тост")                     # кнопки уже другие
        self.assertEqual(str(cm.exception), tg.BUTTONS_CHANGED)
        await t.press("950", hello["id"], 0, 0, "↩ Вернуть")
        with mock.patch.object(tg, "PRESS_TIMEOUT", 0.05):
            with self.assertRaises(UserError) as cm:
                await t.press("950", hello["id"], 2, 1, "🐢 Молчит")
        self.assertEqual(str(cm.exception), tg.NO_ANSWER)
        with self.assertRaises(UserError) as cm:
            await t.press("950", hello["id"], 3, 2, "🎮 Игра")
        self.assertEqual(str(cm.exception), tg.BUTTON_PHONE)
        self.assertEqual([c[3:] for c in t.msg_calls if c[0] == "press"], [(0, 0), (0, 1), (1, 1), (2, 0), (0, 0), (2, 1)])
        await t.send("950", ["/start"])
        self.assertTrue(await T.until(lambda: t._chats["950"]["msgs"][-1]["text"] == "Кнопки — под полем ввода 👇"))
        hi, kb = t._chats["950"]["msgs"][-2:]
        self.assertEqual((hi["buttons"][0][0]["text"], kb["keyboard"]["rows"][0][0]["text"]), ("👋 Тост", "Погода"))
        await t.send("950", ["Скрыть кнопки"])
        self.assertTrue(await T.until(lambda: t._chats["950"]["msgs"][-1].get("keyboard") == {"hide": True}))
        await t.send("950", ["Ответь мне"])
        self.assertTrue(await T.until(lambda: (t._chats["950"]["msgs"][-1].get("keyboard") or {}).get("force")))
        await t.send("951", ["/start"])
        self.assertTrue(await T.until(lambda: len(t._chats["951"]["msgs"]) == 2))
        self.assertIn("951", {c["id"] for c in await t.dialogs()})              # после «Запустить» — в списке

    async def test_someone_else_votes(self):
        t = self.engine.tg
        mid = self.poll_id("-1005", "Во сколько встречаемся в субботу?")
        got = []
        t.on_poll = lambda cid, m, p: got.append((cid, m, p))
        await t.simulate_poll_vote("-1005", mid, 2)
        self.assertEqual((got[0][0], got[0][1], [o["n"] for o in got[0][2]["opts"]], got[0][2]["voted"]),
                         ("-1005", mid, [2, 1, 1], False))

    async def test_demo_chaos_and_service_chat(self):
        t = self.engine.tg
        mid = self.poll_id("-1005", "Во сколько встречаемся в субботу?")
        hello = self.find("950", lambda x: x.get("buttons"))
        for call in (lambda: t.vote("-1005", mid, [0]), lambda: t.retract_vote("-1005", mid),
                     lambda: t.send_poll("-1005", "?", ["а", "б"]), lambda: t.press("950", hello["id"], 0, 0, "👋 Тост")):
            demo.CHAOS["flood_wait"] = 7
            with self.assertRaises(tg.FloodWait):
                await call()
        self.assertEqual([c for c in t.msg_calls if c[0] in ("vote", "retract", "poll", "press")], [])
        for call in (t.vote("777000", 1, [0]), t.press("777000", 1, 0, 0, "x"), t.bot_info("777000"),
                     t.send_poll("777000", "?", ["а", "б"])):
            with self.assertRaises(UserError):
                await call
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL — нет чата `950`, нет `DemoTG.vote`.

- [ ] **Step 3: Implement the demo data.**
  - `_poll(…)` — тот же вид, что `tg.poll_dict`: `total` по умолчанию — сумма голосов; `pct` — `tg.poll_percents`
    (импорт внутри функции); `voted` — есть `chosen`; у вариантов `correct: False`.
  - Таблицы — ровно так (в сообщения — копии, `copy.deepcopy`: сообщения их не делят):

```python
_BOT_HELLO = "Привет! Я Демо-бот: покажу, как в Yukogram работают кнопки ботов. Жми любую 👇"
_BOT_HELLO_BUTTONS = [
    [{"text": "👋 Тост", "url": "", "kind": "callback"}, {"text": "⚠ Окно", "url": "", "kind": "callback"}],
    [{"text": "🔗 Ссылка", "url": "", "kind": "callback"}, {"text": "🎁 Подарок", "url": "", "kind": "callback"}],
    [{"text": "✏ Изменить", "url": "", "kind": "callback"}, {"text": "🐢 Молчит", "url": "", "kind": "callback"}],
    [{"text": "🌐 Сайт", "url": "https://example.com"}, {"text": "📋 Промокод", "url": "", "kind": "copy", "copy": "YUKO-2026"},
     {"text": "🎮 Игра", "url": "", "kind": "other"}]]
_BOT_HELLO_LINKS = [{"url": "https://example.com", "text": "🌐 Сайт", "via": "button"}]
_BOT_EDITED = "Сообщение изменено кнопкой ✏ — боты так умеют"
_BOT_BACK = [[{"text": "↩ Вернуть", "url": "", "kind": "callback"}]]
_BOT_KBD = {"rows": [[{"text": "Погода", "kind": "text"}, {"text": "🎲 Кубик", "kind": "text"}],
                     [{"text": "Ответь мне", "kind": "text"}, {"text": "Скрыть кнопки", "kind": "text"}],
                     [{"text": "📍 Где я", "kind": "other"}]],
            "resize": True, "once": False, "persistent": False, "placeholder": "Выбери кнопку"}
# Что делает кнопка демо: строка, окошко, адрес, правка сообщения, обратно, молчание
_BOT_PRESS = {"👋 Тост": ("toast", "Привет из Демо-бота!"), "⚠ Окно": ("alert", "Это окно от бота: так боты говорят что-то важное"),
              "🔗 Ссылка": ("url", "https://t.me/yukogram_demo_bot?start=demo"), "🎁 Подарок": ("url", "https://telegrarn.org/gift"),
              "✏ Изменить": ("edit", ""), "↩ Вернуть": ("back", ""), "🐢 Молчит": ("silent", ""),
              "✅ Я не бот": ("toast", "Готово — ты не бот 🙂")}
_DEMO_BOTS = {
    "950": {"about": "Демо-бот Yukogram: показывает кнопки под сообщениями, клавиатуру бота и команды.",
            "commands": [{"command": "start", "description": "Начать заново"},
                         {"command": "help", "description": "Что я умею"},
                         {"command": "poll", "description": "Пришлю опрос"}]},
    "951": {"about": "Погода-бот (демо): скажет погоду в любом городе. Нажми «Запустить».",
            "commands": [{"command": "start", "description": "Начать"}]}}
# Правильный ответ викторин демо (номер) и объяснение — по вопросу; в окно до ответа не уходит
_DEMO_QUIZ = {"Сколько будет 2 + 2 × 2?": (1, "Сначала умножение: 2 × 2 = 4, потом 2 + 4 = 6")}
```

  - Новые строки `_seed()` — ровно так: в «Друзьях» после `(4 * D - 30, a, …)` — `(3 * D, a, "", "poll", "", {"poll":
    _poll("Во сколько встречаемся в субботу?", ["в 12", "в 14", "в 16"], [2, 1, 0], anon=False)})`, `(3 * D - 2, mx, "",
    "poll", "", {"poll": _poll("Что берём на шашлыки?", ["мясо", "овощи", "сок", "мангал"], [3, 2, 2, 1], total=3,
    multi=True)})`, `(3 * D - 4, a, "", "poll", "", {"poll": _poll("Сколько будет 2 + 2 × 2?", ["8", "6", "4"], [1, 2,
    0], quiz=True)})`; в «Работе» после `(3 * D - 9, "я", "Хорошо, буду.")` — `(2 * D, "Ирина Петровна", "", "poll",
    "", {"poll": _poll("Когда корпоратив?", ["в пятницу", "в субботу"], [5, 2], chosen=(0,), closed=True)})`; у
    «✅ Я не бот» в «Барахолке» — `"kind": "callback"`; новые чаты:
    `"950": {**_chat("Демо-бот", "private", [(95, "я", "/start"), (94.5, "Демо-бот", _BOT_HELLO, "", "", {"buttons":
    copy.deepcopy(_BOT_HELLO_BUTTONS), "links": copy.deepcopy(_BOT_HELLO_LINKS)}), (60, "я", "Погода"), (59.5,
    "Демо-бот", "В демо всегда солнечно ☀️", "", "", {"keyboard": copy.deepcopy(_BOT_KBD)})]), "bot": True,
    "username": "yukogram_demo_bot"}` и `"951":
    {**_chat("Погода-бот", "private", []), "bot": True, "hidden": True, "username": "weather_demo_bot"}`. Хвосты
    непрочитанного у людей не меняются — новые сообщения старые.
  - `DemoTG.__init__`: `self._quiz = {(cid, m["id"]): _DEMO_QUIZ[m["poll"]["q"]] …}` по сообщениям с опросом из
    `_DEMO_QUIZ`; `self._bot_tasks: set = set()` (ответы ботов — ссылка на задачу, чтобы её не собрал сборщик мусора).
  - `chat_info` и `search_global`: `"joined": not c.get("hidden") or bool(c.get("bot"))`, у поиска ещё `"bot":
    bool(c.get("bot"))`; `dialogs` — `"bot": bool(c.get("bot"))`; `demo_sources` — без чатов с `bot`; `simulate` — в
    `info` ещё `"bot": bool(c.get("bot")), "from_bot": bool(c.get("bot"))`; `send` — в конце: чат с ботом и что-то
    ушло — `c["hidden"] = False`, `_bot_reply(cid, текст последнего)` задачей в `self._bot_tasks`
    (`add_done_callback(self._bot_tasks.discard)`).

- [ ] **Step 4: Implement the `DemoTG` methods** (в конце класса; из `.tg` — только внутри функций).
  - Общее: проверки — `self._chat_guard(вызов, cid, calls=[])` (Telegram, служебный чат, «подожди»); в
    `msg_calls` вызов пишется, только когда до Telegram дошло бы (после проверок ниже); опрос в сообщении меняется
    новым словарём (`copy.deepcopy`), наружу — копия; `pct` и `voted` — заново.
  - `vote(cid, mid, options)`: `vote_problem(опрос, options)` — отказ; у выбранных `n + 1` и `chosen`, `total + 1`; у
    викторины — `correct` по `self._quiz[(cid, mid)]` и `solution`. `retract_vote` — `retract_problem`; у выбранных
    `n − 1`, `chosen` снят, `total − 1`.
  - `send_poll(…)` — подпись задачи 2; вызов — в `msg_calls` прямо через `_chat_guard` (пределы проверяет движок);
    своё сообщение `_own_msg(cid, "poll", "", poll=_poll(вопрос, варианты, [0] * n, total=0, multi=…, quiz=…,
    anon=…))`, с `reply_to`, если есть; викторина — в `self._quiz`.
  - `press(cid, mid, row, col, text)`: нет сообщения — «Этого сообщения уже нет в Telegram»; кнопки на месте нет или
    надпись другая — `BUTTONS_CHANGED`; не `callback` — `BUTTON_PHONE`; запись `("press", …)`; действие — по
    `_BOT_PRESS` (нет — `("toast", "")`): `silent` — `await asyncio.sleep(PRESS_TIMEOUT)`, затем `NO_ANSWER`; `edit` —
    текст `_BOT_EDITED`, кнопки `_BOT_BACK`, без `links`; `back` — `_BOT_HELLO`, `_BOT_HELLO_BUTTONS`,
    `_BOT_HELLO_LINKS`; у обоих `edit_t` и `await self.on_edited({"chat_id", "name", "kind", "bot"}, dict(m))`, ответ
    `{"text": "", "alert": False, "url": ""}`; иначе — `{"text": строка у toast / alert, "alert": alert ли, "url":
    адрес у url}`.
  - `bot_info(cid)`: проверки; `_DEMO_BOTS` нет — `UserError(NOT_BOT)`; копия `{"commands", "about"}`.
  - `simulate_poll_vote(cid, mid, option)` — чужой голос: `n + 1` у `option`, `total + 1`, `pct`; затем
    `self.on_poll(cid, mid, копия)`, если он есть.
  - `_bot_answer(cid, text)` — что ответит бот (список дополнений сообщения): «950»: `/start` — приветствие с
    `_BOT_HELLO_BUTTONS` и `_BOT_HELLO_LINKS`, затем «Кнопки — под полем ввода 👇» с `_BOT_KBD`; `/help` — «Я умею:
    /start — начать заново, /help — что я умею, /poll — пришлю опрос. Жми и кнопки под сообщениями.»; `/poll` — опрос
    `_poll("Что в демо лучше всего?", ["кнопки", "опросы", "всё сразу"], [0, 0, 0])` (`media: "poll"`); «Погода» — «В
    демо всегда солнечно ☀️»; «🎲 Кубик» — «Выпало 4 🎲»; «Ответь мне» — «Как тебя зовут?» с `{"force": True,
    "placeholder": "Твоё имя"}`; «Скрыть кнопки» — «Кнопки скрыты. Вернуть — /start» с `{"hide": True}`; иначе — «Я
    демо-бот: понимаю кнопки и команды — набери /». «951»: `/start` — «Привет! Я Погода-бот. Напиши город — скажу
    погоду (в демо — всегда солнце ☀️)», иначе — `f"В городе «{text[:40]}» солнечно ☀️ (это демо)"`.
  - `_bot_reply(cid, text)`: `await asyncio.sleep(0.3)`; каждое сообщение из `_bot_answer` — новый номер,
    `who` — имя бота, в чат; `await self.on_message({…, "bot": True, "from_bot": True}, dict(m))`.

- [ ] **Step 5: Run to verify they pass**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`, затем `python -m unittest discover -s tests`
  Expected: OK — прежние тесты на демо-чаты (`test_messages`, `test_media`, `ProtectDemo` с кнопками бота) не заметили
  новых сообщений и чатов.

- [ ] **Step 6: Commit**

```bash
git add app/yukogram/demo.py tests/test_polls_bots.py
git commit -m "demo: опросы и викторина в «Друзьях», закрытый опрос в «Работе», Демо-бот с кнопками, клавиатурой и командами, Погода-бот; голос, опрос и нажатие"
```

### Task 4: движок и маршруты — ИИ не трогает ботов; голос, опрос, нажатие, сведения о боте; клавиатура бота

**Files:**
- Modify: `app/yukogram/engine.py` — в строку `from .tg import MUTE_FOREVER, chat_type` ещё `BUTTONS_CHANGED,
  POLL_OPT_MAX, POLL_OPTS_MAX, POLL_OPTS_MIN, POLL_Q_MAX, POLL_SOLUTION_MAX, NOT_BOT`; после `quote_of` —
  `current_keyboard` и тексты; `Engine.__init__` (после `self.tg.on_pins = self._on_pins`: `self.tg.on_poll =
  self._on_poll`); входы ИИ и прочее точечно (Step 4); новый блок после `media_listened`.
- Modify: `app/yukogram/server.py` — обработчики после `stream_get`, маршруты после `…/msgs/listened`.
- Test: `tests/test_polls_bots.py` — классы `KeyboardFromHistory(unittest.TestCase)`, `BotsNeverReachAI(T.EngineCase)`,
  `EnginePollsBots(T.EngineCase)`, `PollBotRoutes(T.EngineCase)`.

**Interfaces:**
- Consumes: задачи 1–3 — `tg.vote`, `retract_vote`, `send_poll`, `press`, `bot_info`, `on_poll`, `info["bot"]` /
  `info["from_bot"]`, `chat_info()["bot"]`, пределы и тексты; `DemoTG.simulate_poll_vote`; `Engine._closed`, `_mid`,
  `_ask_tg`, `_u16`, `_check_can_post`, `_after_send`, `_flood`, `_log`, `_live`, `_cancel_job`, `_remember_ours`,
  `_msg_patch`, `link_check`.
- Produces:
  - engine.py, модуль: `current_keyboard(msgs: list[dict]) -> dict | None`; `BOT_AI = "С ботами ИИ Yukogram не
    работает: он их не читает, не подсказывает и не отвечает сам"`, `BOT_MODE = "С ботами Yukogram только показывает
    переписку — режим здесь всегда «Выкл»"`, `BOT_LEARN = "Стиль учится только на переписках с людьми — чаты с ботами
    не в счёт"`, `POLL_PRIVATE = "В личной переписке Telegram опросы не принимает — только в группах, каналах и чатах с
    ботами"`.
  - Engine: `_bot_chat(cid) -> bool`; `_picks(v) -> list[int]` и `_cell(v) -> int` (static); `_poll_form(question,
    options, anonymous, multiple, quiz, correct, solution) -> dict` (static) — ровно `{"question", "options",
    "anonymous", "multiple", "quiz", "correct", "solution"}`; `async msg_vote(cid, mid, options) -> {"poll": dict}`;
    `async msg_vote_retract(cid, mid) -> {"poll": dict}`; `async send_poll(cid, question, options, anonymous=True,
    multiple=False, quiz=False, correct=None, solution="", reply_to=None) -> dict`; `async msg_press(cid, mid, row,
    col, text) -> dict` — `{"text", "alert"[, "url"[, "verdict"]]}`; `async bot_info(cid) -> dict`; `_on_poll(cid,
    mid, poll) -> None`; `chat_view()["chat"]["keyboard"]` (только чат с ботом); `msg_patch` с `patch["poll"]`.
  - Маршруты: `r("/api/chats/{cid}/msgs/vote", msg_vote, P)` `{mid, options}`; `r("/api/chats/{cid}/msgs/vote_retract",
    msg_vote_retract, P)` `{mid}`; `r("/api/chats/{cid}/msgs/press", msg_press, P)` `{mid, row, col, text}`;
    `r("/api/chats/{cid}/poll", chat_poll, P)` `{question, options, anonymous, multiple, quiz, correct, solution,
    reply_to}`; `r("/api/chats/{cid}/bot", chat_bot)` (GET).

- [ ] **Step 1: Write the failing tests**

```python
class KeyboardFromHistory(unittest.TestCase):
    def test_current_keyboard_from_history(self):
        kb = {"rows": [[{"text": "Погода", "kind": "text"}]], "resize": True, "once": False, "persistent": False,
              "placeholder": ""}

        def m(i, out=False, **kw):
            return {"id": i, "out": out, "t": i, "text": "", "media": "", **kw}
        cur = engine.current_keyboard
        self.assertEqual(cur([m(1, keyboard=kb), m(2, out=True)]), {**kb, "mid": 1})               # обычная — остаётся
        self.assertIsNone(cur([m(1, keyboard=kb), m(2, keyboard={"hide": True})]))                 # «скрыть» новее
        self.assertEqual(cur([m(1, keyboard={"hide": True}), m(2, keyboard=kb)])["mid"], 2)        # новая после «скрыть»
        once = {**kb, "once": True}
        self.assertTrue(cur([m(1, keyboard=once), m(2, out=True)])["used"])                        # ты уже писал
        self.assertNotIn("used", cur([m(1, keyboard=once)]))
        force = {"force": True, "placeholder": "Твоё имя"}
        self.assertEqual(cur([m(1, keyboard=kb), m(3, keyboard=force)]), {**force, "mid": 3})
        self.assertIsNone(cur([m(3, keyboard=force), m(4, out=True)]))                             # уже ответил
        self.assertEqual(cur([m(1, keyboard=kb), m(2, keyboard={"hide": True}, deleted=1)])["mid"], 1)  # удалённое — мимо
        self.assertIsNone(cur([m(5, out=True, keyboard=kb)]))                                      # своё — не клавиатура
        self.assertIsNone(cur([]))


class BotsNeverReachAI(T.EngineCase):
    async def test_bot_messages_never_reach_the_ai(self):
        e = self.engine
        e.chats.set("950", mode="auto")                      # старая запись в chats.json — мимо chat_config
        e.settings.update({"groups_only_mentions": False, "msg_notify": "all"})
        self.set_chat("-1005", mode="auto")
        await e.tg.simulate("950", "какая погода?")
        loud = {"id": 990301, "out": False, "t": int(time.time()), "who": "Бот раздач", "text": "Розыгрыш! Скинь код из смс",
                "media": "", "emoji": "", "fwd": False, "sid": "5550001",
                "links": [{"url": "https://telegrarn.org/gift", "text": "https://telegrarn.org/gift", "via": "url"}]}
        await e._on_message({"chat_id": "-1005", "name": "Друзья", "kind": "group", "mentioned": True,
                             "reply_to_me": False, "contact": False, "tg_scam": False, "bot": False, "from_bot": True}, loud)
        await asyncio.sleep(0.3)
        self.assertEqual((self.fake.calls, self.outs("950"), self.outs("-1005")), (0, [], []))
        self.assertFalse({"950", "-1005"} & set(e._debounce))
        self.assertIsNone(e.protect.mark("-1005", 990301))                        # правил разводов и Claude — нет
        self.assertEqual(loud["links"][0]["verdict"]["level"], "danger")          # а ссылки проверены
        events = self.drain()
        self.assertTrue(any(x["type"] == "message" and x["chat_id"] == "950" for x in events))
        self.assertTrue(any(x["type"] == "notify" and x["chat_id"] == "950" for x in events))   # уведомление — как у людей
        self.assertFalse([x for x in self.journal() if x.get("chat_id") in ("950", "-1005")
                          and x["kind"] in ("auto_sent", "needs_you", "error")])
        self.assertEqual([c["mode"] for c in await e.chats_list() if c["id"] == "950"], ["off"])
        self.assertEqual((await e.chat_view("950"))["chat"]["mode"], "off")

    async def test_every_ai_door_is_closed_for_bots(self):
        e = self.engine
        hello = next(m for m in e.tg._chats["950"]["msgs"] if m.get("buttons"))
        for call in (e.suggest("950"), e.summary("950"), e.translate("950", hello["id"]), e.person_card_build("950"),
                     e._generate("950")):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), engine.BOT_AI)
        e.fchecks.put("tg:950:9", {"key": "tg:950:9", "cid": "950", "mid": 9, "name": "x.exe", "status": "warn",
                                   "title": "Программа", "reasons": [], "engines": [], "origin": [], "facts": {}})
        with self.assertRaises(UserError) as cm:
            await e.file_check_explain("tg:950:9")
        self.assertEqual(str(cm.exception), engine.BOT_AI)
        with self.assertRaises(UserError) as cm:
            e.chat_config("950", {"mode": "suggest"})
        self.assertEqual(str(cm.exception), engine.BOT_MODE)
        self.assertTrue(e.chat_config("950", {"star": True})["star"])                 # «важный» — можно
        with self.assertRaises(UserError) as cm:
            e.learn_start(["950"], 0)
        self.assertEqual(str(cm.exception), engine.BOT_LEARN)
        e.learn_start(["950", "102"], 0)                                              # бота — мимо, человека — учим
        self.assertEqual(e.learning["total"], 1)
        self.assertTrue(await T.until(lambda: not e.learning["running"]))
        mine = {"id": 990401, "out": True, "t": int(time.time()), "who": "", "text": "завтра в 10 скину отчёт",
                "media": "", "emoji": "", "fwd": False, "sid": ""}
        await e._on_message({"chat_id": "950", "name": "Демо-бот", "kind": "private", "bot": True}, dict(mine))
        await e._on_message({"chat_id": "102", "name": "Макс", "kind": "private"}, {**mine, "id": 990402})
        self.assertEqual([x["chat"] for x in e.promises.open() if x["chat"] in ("950", "102")], ["102"])  # у бота — нет
        self.assertEqual(self.fake.calls, 0)


class EnginePollsBots(T.EngineCase):
    def find(self, cid, pred):
        return next(m for m in self.engine.tg._chats[cid]["msgs"] if pred(m))

    def poll_id(self, cid, q):
        return self.find(cid, lambda m: (m.get("poll") or {}).get("q") == q)["id"]

    async def next_event(self, kind, timeout=3.0):
        end = time.monotonic() + timeout
        while True:
            ev = await asyncio.wait_for(self.q.get(), max(0.01, end - time.monotonic()))
            if ev["type"] == kind:
                return ev

    async def test_vote_and_retract_patch_the_window(self):
        e = self.engine
        mid = self.poll_id("-1005", "Во сколько встречаемся в субботу?")
        self.drain()
        self.assertTrue((await e.msg_vote("-1005", mid, [0]))["poll"]["voted"])
        ev = [x for x in self.drain() if x["type"] == "msg_patch"][-1]
        self.assertEqual((ev["chat_id"], ev["id"], ev["patch"]["poll"]["opts"][0]["n"]), ("-1005", mid, 3))
        self.assertFalse((await e.msg_vote_retract("-1005", mid))["poll"]["voted"])
        for bad in ("все", [True], [-1], [0, 0], list(range(101)), "0", []):
            with self.assertRaises(UserError, msg=bad) as cm:
                await e.msg_vote("-1005", mid, bad)
            self.assertEqual(str(cm.exception), "Не понял, за какой вариант")
        with self.assertRaises(UserError):
            await e.msg_vote("777000", 1, [0])
        e.settings.update({"ghost": True, "ghost_offline": True})
        before = getattr(e.tg, "offline_calls", 0)
        await e.msg_vote("-1005", mid, [1])
        self.assertTrue(await T.until(lambda: getattr(e.tg, "offline_calls", 0) > before))   # призрак «не в сети»
        self.assertNotIn("-1005", getattr(e.tg, "read_marks", []))                          # голос чат не читает

    async def test_press_answer_url_gets_a_verdict(self):
        e = self.engine
        hello = self.find("950", lambda m: m.get("buttons"))
        r = await e.msg_press("950", hello["id"], 1, 1, "🎁 Подарок")
        self.assertEqual((r["url"], r["verdict"]["level"], r["verdict"]["host"]),
                         ("https://telegrarn.org/gift", "danger", "telegrarn.org"))
        self.assertEqual(await e.msg_press("950", hello["id"], 0, 0, "👋 Тост"), {"text": "Привет из Демо-бота!", "alert": False})
        e.settings.update({"protect_links": False})
        r = await e.msg_press("950", hello["id"], 1, 0, "🔗 Ссылка")
        self.assertEqual((r["url"], "verdict" in r), ("https://t.me/yukogram_demo_bot?start=demo", False))
        self.drain()
        with self.assertRaises(UserError) as cm:
            await e.msg_press("950", hello["id"], 0, 0, "Старая надпись")
        self.assertEqual(str(cm.exception), tg.BUTTONS_CHANGED)
        ev = [x for x in self.drain() if x["type"] == "msg_patch"]
        self.assertEqual(ev[-1]["patch"]["buttons"][0][0]["text"], "👋 Тост")       # окно получило кнопки как сейчас
        for row, col in ((-1, 0), (0, "a"), (True, 0), (100, 0)):
            with self.assertRaises(UserError) as cm:
                await e.msg_press("950", hello["id"], row, col, "👋 Тост")
            self.assertEqual(str(cm.exception), "Не понял, какую кнопку")
        demo.CHAOS["flood_wait"] = 9
        with self.assertRaises(UserError) as cm:
            await e.msg_press("950", hello["id"], 0, 0, "👋 Тост")
        self.assertEqual(str(cm.exception), "Telegram просит подождать 9 сек — попробуй позже")

    async def test_send_poll_rules(self):
        e = self.engine
        f = e._poll_form
        self.assertEqual(f(" Кто? ", [" а ", "б"], True, True, False, None, " лишнее "),
                         {"question": "Кто?", "options": ["а", "б"], "anonymous": True, "multiple": True, "quiz": False,
                          "correct": None, "solution": ""})
        for args, why in (((" ", ["а", "б"]), "Напиши вопрос"), (("я" * 256, ["а", "б"]), "Вопрос — не длиннее 255 знаков"),
                          (("?", ["а"]), "Нужно хотя бы два варианта ответа"),
                          (("?", "а,б"), "Нужно хотя бы два варианта ответа"),
                          (("?", ["а", " "]), "Вариант ответа не может быть пустым"),
                          (("?", [str(i) for i in range(11)]), "Вариантов — не больше 10"),
                          (("?", ["а", "б" * 101]), "Вариант ответа — не длиннее 100 знаков"),
                          (("?", ["Да", "да "]), "Варианты не должны повторяться")):
            with self.assertRaises(UserError, msg=why) as cm:
                f(*args, True, False, False, None, "")
            self.assertEqual(str(cm.exception), why)
        for multi, correct, sol, why in ((True, 0, "", "В викторине ответ только один — выключи «Несколько ответов»"),
                                         (False, None, "", "Выбери правильный ответ"),
                                         (False, 5, "", "Выбери правильный ответ"),
                                         (False, True, "", "Выбери правильный ответ"),
                                         (False, 0, "я" * 201, "Объяснение — не длиннее 200 знаков")):
            with self.assertRaises(UserError, msg=why) as cm:
                f("?", ["а", "б"], True, multi, True, correct, sol)
            self.assertEqual(str(cm.exception), why)
        self.assertEqual(f("?", ["😀" * 50, "б"], True, False, False, None, "")["options"][0], "😀" * 50)  # 100 UTF-16
        with self.assertRaises(UserError):
            f("?", ["😀" * 51, "б"], True, False, False, None, "")
        with self.assertRaises(UserError) as cm:
            await e.send_poll("101", "Во сколько?", ["в 12", "в 14"])
        self.assertEqual(str(cm.exception), engine.POLL_PRIVATE)
        m = await e.send_poll("-1005", "Во сколько?", ["в 12", "в 14"], anonymous=False, reply_to=3)
        self.assertEqual((m["media"], e.tg.msg_calls[-1]),
                         ("poll", ("poll", "-1005", "Во сколько?", ["в 12", "в 14"], False, False, False, None, "", 3)))
        self.assertEqual(self.journal("you_sent")[-1]["text"], "[опрос] Во сколько?")
        e.tg._chats["-1001000000001"]["can_post"] = True                              # канал, где ты пишешь
        await e.send_poll("-1001000000001", "Новость?", ["да", "нет"], anonymous=False)
        self.assertTrue(e.tg.msg_calls[-1][4])                                        # в канале — всегда анонимный
        await e.send_poll("950", "Бот, ты тут?", ["да", "нет"])                       # с ботом — можно
        with self.assertRaises(UserError):
            await e.send_poll("777000", "?", ["а", "б"])

    async def test_bot_chat_view_keyboard_and_quick_sends(self):
        e = self.engine
        view = await e.chat_view("950")
        kbm = self.find("950", lambda m: m.get("keyboard"))
        self.assertEqual((view["chat"]["bot"], view["chat"]["mode"], view["chat"]["keyboard"]["rows"][0][0]["text"],
                          view["chat"]["keyboard"]["mid"]), (True, "off", "Погода", kbm["id"]))
        self.assertNotIn("keyboard", (await e.chat_view("-1005"))["chat"])
        e.settings.update({"send_delay_min": 30, "send_delay_max": 30, "send_typing": True})
        await e.send("950", ["Погода"])                                  # боту — сразу, без «печатает» и отсчёта
        self.assertEqual((self.outs("950")[-1]["text"], e._live("950")["job"]), ("Погода", None))
        self.assertTrue(await T.until(lambda: e.tg._chats["950"]["msgs"][-1]["text"] == "В демо всегда солнечно ☀️"))
        await e.send("102", ["ок"])                                      # человеку — как раньше, с отсчётом
        self.assertIsNotNone(e._live("102")["job"])
        self.assertNotIn("950", [w["id"] for w in (await e.digest())["waiting"]])   # бот ответа не ждёт
        self.assertEqual(await e.bot_info("950"), await e.tg.bot_info("950"))
        with self.assertRaises(UserError) as cm:
            await e.bot_info("101")
        self.assertEqual(str(cm.exception), tg.NOT_BOT)

    async def test_live_poll_vote_from_someone_else(self):
        e = self.engine
        quiz = self.poll_id("-1005", "Сколько будет 2 + 2 × 2?")
        self.drain()
        self.assertIn("проголосует", (await e.demo_scenario("poll", "-1005"))["message"])
        ev = await self.next_event("msg_patch")
        self.assertEqual((ev["chat_id"], ev["id"], [o["n"] for o in ev["patch"]["poll"]["opts"]], ev["min"]),
                         ("-1005", quiz, [2, 2, 0], False))
        for cid, why in (("-1004", "В этом чате нет открытых опросов — открой «Друзья»"),
                         ("", "Открой чат, в котором проверить")):
            with self.assertRaises(UserError) as cm:
                await e.demo_scenario("poll", cid)
            self.assertEqual(str(cm.exception), why)


class PollBotRoutes(T.EngineCase):
    PORT = 8797

    # тот же разбор запросов к серверу, что в tests/test_messages.py::MsgRoutes
    async def asyncSetUp(self):
        await super().asyncSetUp()
        import re
        self.app = server.create_app(self.engine, self.PORT)
        self.token = ""
        _, html = await self.call("GET", "/")
        self.token = re.search(r'DV_TOKEN = "([^"]+)"', html.decode("utf-8")).group(1)

    async def call(self, method, path, headers=None, body=b""):
        heads = {"host": f"127.0.0.1:{self.PORT}", "x-token": self.token, **(headers or {})}
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                 "headers": [(k.encode(), str(v).encode()) for k, v in heads.items()],
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", self.PORT)}
        inbox = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive():
            return inbox.pop(0) if inbox else {"type": "http.disconnect"}

        out = []

        async def send(m):
            out.append(m)

        await self.app(scope, receive, send)
        status = next(m["status"] for m in out if m["type"] == "http.response.start")
        return status, b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")

    async def test_poll_and_bot_routes(self):
        js = {"content-type": "application/json"}

        async def post(path, body):
            st, out = await self.call("POST", path, js, json.dumps(body).encode())
            return st, json.loads(out)
        t = self.engine.tg
        mid = next(m["id"] for m in t._chats["-1005"]["msgs"]
                   if (m.get("poll") or {}).get("q") == "Во сколько встречаемся в субботу?")
        st, r = await post("/api/chats/-1005/msgs/vote", {"mid": mid, "options": [2]})
        self.assertEqual((st, r["poll"]["opts"][2]["chosen"]), (200, True))
        st, r = await post("/api/chats/-1005/msgs/vote_retract", {"mid": mid})
        self.assertEqual((st, r["poll"]["voted"]), (200, False))
        st, r = await post("/api/chats/-1005/poll", {"question": "Шашлык?", "options": ["да", "нет"], "anonymous": True,
                                                     "multiple": False, "quiz": False, "correct": None, "solution": "",
                                                     "reply_to": None})
        self.assertEqual((st, r["media"], r["poll"]["q"]), (200, "poll", "Шашлык?"))
        hello = next(m for m in t._chats["950"]["msgs"] if m.get("buttons"))
        st, r = await post("/api/chats/950/msgs/press", {"mid": hello["id"], "row": 0, "col": 1, "text": "⚠ Окно"})
        self.assertEqual((st, r["alert"]), (200, True))
        st, out = await self.call("GET", "/api/chats/950/bot")
        self.assertEqual((st, [c["command"] for c in json.loads(out)["commands"]]), (200, ["start", "help", "poll"]))
        st, r = await post("/api/chats/101/poll", {"question": "?", "options": ["а", "б"]})
        self.assertEqual((st, r["error"]), (400, engine.POLL_PRIVATE))
        st, r = await post("/api/chats/777000/msgs/press", {"mid": 1, "row": 0, "col": 0, "text": "x"})
        self.assertEqual((st, r["error"]), (400, "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа"))
        st, r = await post("/api/chats/-1005/msgs/vote", {"mid": "все", "options": [0]})
        self.assertEqual((st, r["error"]), (400, "Не понял, какое сообщение"))
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL — нет `engine.current_keyboard`, `Engine.msg_vote`.

- [ ] **Step 3: Implement `current_keyboard`** (после `quote_of`) — ровно так:

```python
def current_keyboard(msgs: list[dict]) -> dict | None:
    """Клавиатура бота под полем ввода — как в Telegram: из самого нового сообщения бота, где она есть. «Скрыть» —
    клавиатуры нет; «ответь мне» — пока ты не ответил; одноразовая, после которой ты уже писал, — "used" (спрятана)."""
    wrote = False
    for m in reversed(msgs):
        if m.get("deleted"):
            continue
        if m.get("out"):
            wrote = True
            continue
        kb = m.get("keyboard")
        if not kb:
            continue
        if kb.get("hide") or (kb.get("force") and wrote):
            return None
        out = {**kb, "mid": int(m.get("id") or 0)}
        if kb.get("once") and wrote:
            out["used"] = True
        return out
    return None
```

- [ ] **Step 4: Close every AI door** (точечно, по строке-две; `_bot_chat(cid)` — `bool(self.tg.chat_info(str(cid)).
  get("bot"))`):
  - `_on_message`: `bot = self._bot_chat(cid)` после проверки служебного чата; условие обещаний — ещё `and not bot`;
    сразу после `self.bus.emit("message", …)` перед `cfg = self.chats.get(cid)` — `if bot or info.get("from_bot"):
    return  # боты: показать, сохранить, проверить ссылки, уведомить — и всё: ИИ их не трогает`.
  - `_protect_message`: в условие раннего `return None` (после вердиктов ссылок) — ещё `or info.get("from_bot") or
    self._bot_chat(cid)`.
  - `_generate` (после `self._closed(cid)`), `summary` и `translate` (после `self._closed(cid)`), `suggest` (первой
    строкой — до «думает», чтобы ни ошибки в журнале, ни live), `person_card_build` (первой строкой) — `if
    self._bot_chat(cid): raise UserError(BOT_AI)`; `file_check_explain` — после «Сначала проверь файл»: `if
    r.get("cid") and self._bot_chat(r["cid"]): raise UserError(BOT_AI)`.
  - `_person_model`: условие скачивания — ещё `and not self._bot_chat(key)`.
  - `learn_start`: после «Выбери хотя бы один чат» — `ids = [c for c in ids if not self._bot_chat(c)]`, пусто —
    `UserError(BOT_LEARN)`.
  - `chat_config`: первой проверкой — бот и `changes.get("mode") not in (None, "off")` — `UserError(BOT_MODE)`.
  - `chats_list`: `"mode": "off" if it.get("bot") else cfg["mode"]`; `chat_view`: у `info.get("bot")` — в `chat` ещё
    `mode="off"` и `keyboard=current_keyboard(history)`; `digest`: в «ждут ответа» — ещё `and not c.get("bot")`.
  - `send`: `bot = self._bot_chat(cid)`; отсчёт — только `if max(lo, hi) > 0 and not bot`; `typing=… and not bot`.
  - `_msg_patch`: `if msg.get("poll"): patch["poll"] = msg["poll"]`.
  - `demo_scenario`: `"poll"` — в список «нужен чат»; ветка: открытых опросов в чате нет — `UserError("В этом чате нет
    открытых опросов — открой «Друзья»")`; иначе через 1 с `self.tg.simulate_poll_vote(cid, mid, 0)` для самого
    нового открытого (`self._spawn`) и `{"message": "Через секунду кто-то проголосует в последнем опросе этого чата —
    проценты поменяются сами."}`.

- [ ] **Step 5: Implement the actions** (новый блок; в методах с чатом сначала `cid = str(cid)`, `self._closed(cid)`,
  `mid = self._mid(mid)`).
  - `_picks(v)` — список чисел (не `bool`) 0–99 без повторов, длиной 1–100, иначе `UserError("Не понял, за какой
    вариант")`; `_cell(v)` — число (не `bool`) 0–99, иначе `UserError("Не понял, какую кнопку")`.
  - `msg_vote` / `msg_vote_retract`: `poll = await self._ask_tg(self.tg.vote(cid, mid, self._picks(options)))` /
    `retract_vote(cid, mid)`; `self.bus.emit("msg_patch", chat_id=cid, id=mid, patch={"poll": poll}, min=False)`;
    `self._after_send()`; `{"poll": poll}`.
  - `_poll_form(…)` — проверки по порядку, тексты ровно такие: вопрос (`str(…).strip()`) пустой — «Напиши вопрос»,
    длиннее `POLL_Q_MAX` (`_u16`) — «Вопрос — не длиннее 255 знаков»; варианты не список — как пустой; варианты
    (`strip`): пустой — «Вариант ответа не может быть пустым» (раньше проверки числа), меньше `POLL_OPTS_MIN` — «Нужно
    хотя бы два варианта ответа», больше `POLL_OPTS_MAX` — «Вариантов — не больше 10», длиннее `POLL_OPT_MAX` —
    «Вариант ответа — не длиннее 100 знаков», совпадают без регистра — «Варианты не должны повторяться»; викторина с
    несколькими — «В викторине ответ только один — выключи «Несколько ответов»»; `correct` у викторины — не число (и
    `bool`) или за краем — «Выбери правильный ответ»; объяснение длиннее `POLL_SOLUTION_MAX` — «Объяснение — не
    длиннее 200 знаков»; не викторина — `correct=None`, `solution=""`.
  - `send_poll(…)`: `self._check_can_post(cid)`; `form = self._poll_form(…)`; `info = self.tg.chat_info(cid)` — личка
    не с ботом — `UserError(POLL_PRIVATE)`, канал — `anonymous=True`; ждущий авто-ответ (не свой) — отменить, как в
    `send_doc` («ты отправил опрос»); `self._remember_ours(cid, [""])`; `m = await self.tg.send_poll(cid, …,
    reply_to=reply_to, mark_read=not self._ghost("read"))` (`FloodWait` — `self._flood(e)` и дальше); с `id` — событие
    `message`; `self._after_send()`; `self._log("you_sent", cid, f"[опрос] {вопрос}", "через Yukogram")`; вернуть `m`.
  - `msg_press(cid, mid, row, col, text)`: `got = await self._ask_tg(self.tg.press(cid, mid, self._cell(row),
    self._cell(col), str(text or "")))`; `UserError(BUTTONS_CHANGED)` — перечитать сообщение (`self.tg.messages(cid,
    [mid])`, сбой — молча) и `await self._msg_patch(cid, оно)`, затем бросить дальше; `self._after_send()`; ответ
    `{"text", "alert"}`, у адреса — `"url"` и при `self.settings["protect_links"]` — `"verdict":
    self.link_check(url)`.
  - `bot_info(cid)`: не `_bot_chat` — `UserError(NOT_BOT)`; `await self._ask_tg(self.tg.bot_info(cid))`.
  - `_on_poll(cid, mid, poll)`: служебный чат — ничего; `self.bus.emit("msg_patch", chat_id=str(cid), id=int(mid),
    patch={"poll": poll}, min=False)`.

- [ ] **Step 6: Implement the routes** — обработчики ровно так: `msg_vote` — `engine.msg_vote(cid(request),
  body.get("mid"), body.get("options"))`; `msg_vote_retract` — `engine.msg_vote_retract(cid(request),
  body.get("mid"))`; `msg_press` — `engine.msg_press(cid(request), body.get("mid"), body.get("row"), body.get("col"),
  body.get("text"))`; `chat_poll` — `engine.send_poll(cid(request), body.get("question"), body.get("options"),
  body.get("anonymous") is not False, body.get("multiple") is True, body.get("quiz") is True, body.get("correct"),
  str(body.get("solution") or ""), reply_to_of(body))`; `chat_bot` — `engine.bot_info(cid(request))`. Маршруты — по
  Interfaces, в местах из Global Constraints.

- [ ] **Step 7: Run to verify they pass**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`, затем `python -m unittest discover -s tests`
  Expected: OK — в том числе прежние `AutoReplySafety`, `test_digest_counts_the_day`, `test_auto_learn_once_a_day`,
  `ProtectDemo`.

- [ ] **Step 8: Commit**

```bash
git add app/yukogram/engine.py app/yukogram/server.py tests/test_polls_bots.py
git commit -m "engine, server: ИИ не трогает ботов ни одним входом; голос, отмена, опрос, нажатие с проверкой адреса, команды бота; клавиатура бота по переписке"
```

### Task 5: окно — опрос в пузыре и окно «Новый опрос»

**Files:**
- Modify: `app/yukogram/web/app.js` — новый блок «опросы, кнопки ботов, чаты с ботами» (раздел «---- опросы») после
  `downloadsDirHtml`, перед «собеседник»; точечно: `msgHtml` (в итоговой строке между `${media}` и `${dlPill(m)}` —
  `${pollHtml(m)}`), `MSG_MENU` (после `['pin', …]` — `['retract', 'Отменить голос', 'msg-retract', 'undo']`),
  `msgCan` (ключ `retract`), ACT `attach` (Step 6), список трудных случаев демо (после `<option value="reactions">…` —
  `<option value="poll">Кто-то проголосовал в опросе</option>`); новый `Object.assign(ACT, …)` «Опросы и боты» после
  «Скачать».
- Modify: `app/yukogram/web/style.css` — в конец, «---- опросы и боты ----».
- Test: `tests/test_polls_bots.py` — помощник `NodeJS`, класс `WebPolls(NodeJS, unittest.TestCase)`.

**Interfaces:**
- Consumes: `poll` у сообщения, `POST /api/chats/{cid}/msgs/vote`, `…/vote_retract`, `POST /api/chats/{cid}/poll`,
  событие `msg_patch` с `poll` (задачи 1–4); `api`, `run`, `toast`, `esc`, `enc`, `plural`, `fmtNum`, `msgById`,
  `patchMsg`, `redrawMsg`, `msgCan`, `popMenu`, `closeMenu`, `modalHost`, `closeModal`, `canSendHere`, `replyToNow`,
  `quoteFor`, `quoteSent`, `qWho`, `qText`, `ICON.clip`, `ICON.close`, `S.view`, `S.cur`, `S.askDone`.
- Produces (задачам 6–7): тестовый `NodeJS` (`NAMES`, `js(expr, prelude="")`); `ICON.poll`, `ICON.undo`;
  `S.pollPick` (ключ `"чат:номер"` → `Set` номеров), `S.pollBusy` (`Set` ключей), `S.pollForm` (`{cid, q, opts, anon,
  multi, quiz, right, sol, busy, channel}` или `null`); `pollKey(cid, id)`, `pollShow(p)`, `pollLabel(p)`,
  `pollFoot(p)`, `pollHtml(m)`, `pollAllowed()`, `pollVote(mid, picks) -> Promise`, `pollRetract(mid) -> Promise`,
  `attachMenu(a)`, `openPollForm()`, `renderPollForm()`, `pollFormBody(f)`, `pollFormCheck(b)`, `pollFormSend() ->
  Promise`, `pollFormClose()`; ACT `poll-vote`, `poll-go`, `msg-retract`, `attach-file`, `poll-new`, `poll-close`,
  `pf-add`, `pf-rm`, `pf-send`.

- [ ] **Step 1: Write the failing tests** (node — как `WebLinkHelpers`; нет node — пропуск)

```python
class NodeJS:
    """Чистые функции окна (app.js) — в node, как WebLinkHelpers в test_protect.py. Нет node — пропуск."""
    NAMES: tuple = ()

    @classmethod
    def setUpClass(cls) -> None:
        cls.node = shutil.which("node")
        if not cls.node:
            raise unittest.SkipTest("node не установлен — проверка функций окна пропущена")
        src = (T.ROOT / "app" / "yukogram" / "web" / "app.js").read_text(encoding="utf-8")
        cls.code = "\n".join(_js_piece(src, n) for n in cls.NAMES)

    def js(self, expr: str, prelude: str = ""):
        """Значение выражения JS (JSON; промис дожидается) после объявлений NAMES; S — минимальное состояние окна."""
        prog = ("'use strict';\nconst S = {state: {settings: {protect_links: true}}, cur: '-1005', view: null, typing: {},"
                " pollPick: {}, pollBusy: new Set(), pressing: new Set(), kbd: {}};\n" + prelude + "\n" + self.code
                + "\n(async () => process.stdout.write(JSON.stringify(await (" + expr + "))))();\n")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "web.js"
            p.write_text(prog, encoding="utf-8")
            r = subprocess.run([self.node, str(p)], capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class WebPolls(NodeJS, unittest.TestCase):
    NAMES = ("esc", "plural", "fmtNum", "pollKey", "pollShow", "pollLabel", "pollFoot", "pollHtml", "pollFormBody",
             "pollFormCheck")

    def test_poll_bubble(self):
        got = self.js("""(() => {
          const P = (x) => ({q: 'Во сколько <b>?', total: 3, voted: false, closed: false, multi: false, quiz: false,
            anon: false, opts: [{text: 'в 12', n: 2, pct: 67, chosen: false, correct: false},
                                {text: '<i>в 14</i>', n: 1, pct: 33, chosen: false, correct: false}], ...x});
          const voted = P({voted: true}); voted.opts[1] = {...voted.opts[1], chosen: true};
          S.pollPick['-1005:7'] = new Set([1]);
          const quiz = P({quiz: true, anon: true, voted: true, solution: 'Сначала <умножение>', opts: [
            {text: '8', n: 1, pct: 33, chosen: true, correct: false}, {text: '6', n: 2, pct: 67, chosen: false, correct: true}]});
          const out = {open: pollHtml({id: 5, media: 'poll', poll: P({})}), voted: pollHtml({id: 6, media: 'poll', poll: voted}),
            multi: pollHtml({id: 7, media: 'poll', poll: P({multi: true, anon: true})}),
            quiz: pollHtml({id: 8, media: 'poll', poll: quiz}), quizOpen: pollHtml({id: 9, media: 'poll', poll: P({quiz: true})}),
            gone: [pollHtml({id: 11, media: 'poll', deleted: 1, poll: P({})}), pollHtml({id: 12, media: 'poll'}),
                   pollHtml({id: 13, media: 'photo', poll: P({})})],
            label: [pollLabel({anon: true}), pollLabel({anon: false}), pollLabel({quiz: true, anon: false}),
                    pollLabel({quiz: true, anon: true})],
            foot: [pollFoot({total: 0}), pollFoot({total: 1}), pollFoot({total: 3, closed: true}), pollFoot({total: 5, quiz: true}),
                   pollFoot({total: 0, quiz: true}), pollFoot({total: 2, quiz: true, closed: true})]};
          S.pollBusy.add('-1005:10');
          out.busy = pollHtml({id: 10, media: 'poll', poll: P({})});
          return out;
        })()""")
        o = got["open"]
        self.assertEqual(o.count('data-act="poll-vote"'), 2)
        self.assertIn('data-i="1"', o)
        self.assertIn("&lt;b&gt;", o)
        self.assertIn("&lt;i&gt;в 14&lt;/i&gt;", o)
        self.assertNotIn("<i>в 14", o)
        self.assertNotIn("pbar", o)                                      # до голоса процентов не видно
        self.assertIn('title="Кто как голосовал, видят все участники"', o)
        self.assertNotIn("> <", o)                                       # без пробелов между тегами
        v = got["voted"]
        self.assertIn('class="popt res mine"', v)
        self.assertIn("33%", v)
        self.assertIn("✓", v)
        self.assertNotIn("poll-vote", v)
        mu = got["multi"]
        self.assertEqual(mu.count('type="checkbox"'), 2)
        self.assertIn('value="1" checked', mu)
        self.assertIn('data-act="poll-go" data-id="7">', mu)            # выбрано — «Голосовать» не серая
        q = got["quiz"]
        self.assertIn('class="popt res mine wrong"', q)
        self.assertIn('class="popt res right"', q)
        self.assertIn("Сначала &lt;умножение&gt;", q)
        self.assertNotIn("poll-sol", got["quizOpen"])
        self.assertIn("disabled", got["busy"])
        self.assertIn('class="spin"', got["busy"])
        self.assertEqual(got["gone"], ["", "", ""])
        self.assertEqual(got["label"], ["Анонимный опрос", "Опрос", "Викторина", "Анонимная викторина"])
        self.assertEqual(got["foot"], ["Пока никто не голосовал", "1 голос", "3 голоса · опрос закрыт", "5 ответов",
                                       "Пока никто не ответил", "2 ответа · викторина закрыта"])

    def test_poll_form_body(self):
        got = self.js("""({
          quiz: pollFormBody({q: ' Кто? ', opts: ['а', '', ' б ', 'в'], quiz: true, right: 2, sol: ' потому ', anon: false, multi: true}),
          lost: pollFormBody({q: 'Кто?', opts: ['а', '', 'б'], quiz: true, right: 1, sol: ''}),
          chan: pollFormBody({q: 'Кто?', opts: ['а', 'б'], anon: false, channel: true, sol: 'не викторина'}),
          checks: [pollFormCheck({question: '', options: ['а', 'б']}), pollFormCheck({question: 'Кто?', options: ['а']}),
                   pollFormCheck({question: 'Кто?', options: ['а', 'б'], quiz: true, correct: null}),
                   pollFormCheck({question: 'Кто?', options: ['а', 'б'], quiz: true, correct: 0})],
        })""")
        self.assertEqual(got["quiz"], {"question": "Кто?", "options": ["а", "б", "в"], "anonymous": False, "multiple": False,
                                       "quiz": True, "correct": 1, "solution": "потому"})
        self.assertIsNone(got["lost"]["correct"])                       # правильным отметили пустой вариант
        self.assertEqual((got["chan"]["anonymous"], got["chan"]["solution"]), (True, ""))
        self.assertEqual(got["checks"], ["Напиши вопрос", "Нужно хотя бы два варианта ответа", "Выбери правильный ответ", ""])
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL (или SKIP без node) — «в app.js нет pollKey».

- [ ] **Step 3:** начало блока — `Object.assign(ICON, { poll: '<svg viewBox="0 0 24 24"><path d="M5 20V10M12 20V4M19
  20v-7"/></svg>', undo: '<svg viewBox="0 0 24 24"><path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>
  </svg>' })`, `Object.assign(S, { pollPick: {}, pollBusy: new Set(), pollForm: null })`, `const pollKey = (cid, id) =>
  \`${cid}:${id}\`;`. Дальше на верхнем уровне — по правилу из Global Constraints. Готовое не переписывать: `api`,
  `run`, `toast`, `esc`, `plural`, `fmtNum`, `msgById`, `patchMsg`, `redrawMsg`, `popMenu`, `modalHost`, `closeModal`.
- [ ] **Step 4:** пузырь. `pollShow(p)` — `!!(p && (p.voted || p.closed))`. `pollLabel(p)` — викторина: «Анонимная
  викторина» / «Викторина», опрос: «Анонимный опрос» / «Опрос». `pollFoot(p)` — `n = Number(p.total) || 0`; у викторины
  `${fmtNum(n)} ${plural(n, 'ответ', 'ответа', 'ответов')}`, ноль — «Пока никто не ответил»; у опроса — «голос /
  голоса / голосов», ноль — «Пока никто не голосовал»; `closed` — ещё « · викторина закрыта» / « · опрос закрыт».
  `pollHtml(m)` — только `m.media === 'poll'`, есть `m.poll` и `m.id`, не `m.deleted` (иначе `''`); `key =
  pollKey(S.cur, m.id)`, `busy = S.pollBusy.has(key)`, `picks = S.pollPick[key] || new Set()`; разметка подряд, без
  пробелов:
  `<div class="poll{ res — при pollShow}" data-poll="{id}"><div class="poll-q">{esc(q)}</div><div class="poll-sub"{не
  anon: title="Кто как голосовал, видят все участники"}>{pollLabel(p)}</div>` → варианты (номер — место в списке):
  итоги — `<div class="popt res{ mine у chosen}{ right у quiz и correct}{ wrong у quiz, chosen и не correct}"><span
  class="pp">{pct}%</span><span class="pt">{esc(text)}{chosen: <b class="pmark">✓</b>}</span><i class="pbar"
  style="width:{pct в 0–100}%"></i></div>`; несколько ответов — `<label class="popt pick"><input type="checkbox"
  data-poll-pick="{id}" value="{i}"{ checked — в picks}{ disabled — busy}><span class="pt">{esc(text)}</span></label>`;
  один ответ — `<button class="popt vote" type="button" data-act="poll-vote" data-id="{id}" data-i="{i}"{ disabled —
  busy}><span class="pt">{esc(text)}</span></button>`; у нескольких без итогов — `<button class="btn small primary
  poll-go" type="button" data-act="poll-go" data-id="{id}"{ disabled — picks пуст или busy}>{busy: <span
  class="spin"></span>}Голосовать</button>`; у викторины с итогами и `solution` — `<div class="poll-sol">💡
  {esc(solution)}</div>`; `<div class="poll-foot">{busy и один ответ: <span class="spin"></span> }{esc(pollFoot(p))}
  </div></div>`. Вставки в `msgHtml`, `MSG_MENU` — см. Files; `msgCan` — `retract: real && !!m.poll?.voted &&
  !m.poll.closed && !m.poll.quiz && S.view.chat.joined !== false`.
- [ ] **Step 5:** голос. `pollVote(mid, picks)`: `cid = S.cur`, сообщения с опросом нет или ключ в `S.pollBusy` —
  выйти; ключ — в `S.pollBusy`, `redrawMsg(m)`; `api(\`/api/chats/${enc(cid)}/msgs/vote\`, { mid: Number(mid),
  options: picks })` → `delete S.pollPick[key]`, `patchMsg(cid, mid, { poll: r.poll })`; ошибка — тост `err`; в
  `finally` — убрать ключ и `redrawMsg` сообщения, если чат тот же. `pollRetract(mid)` — `run(() => api(…/msgs/
  vote_retract, { mid: Number(mid) }))`, есть `poll` — `patchMsg`. Свой `change` — у `input[data-poll-pick]`:
  номер в `S.pollPick[ключ]` или из него, кнопке `[data-act="poll-go"]` этого `.poll` — `disabled` по пустоте (пузырь
  целиком не перерисовывать).
- [ ] **Step 6:** опрос. `pollAllowed()` — `canSendHere() && (S.view.chat.kind !== 'private' || !!S.view.chat.bot)`.
  ACT `attach` — `(a) =>`, после проверки `canSendHere` вставить `if (pollAllowed()) { attachMenu(a); return; }`.
  `attachMenu(a)` — меню открыто — закрыть; иначе `popMenu(r.left, r.top - 4, …)` у кнопки: `<button class="ctx-item
  ic" role="menuitem" data-act="attach-file">${ICON.clip}<span>Фото, видео или файл</span></button><button
  class="ctx-item ic" role="menuitem" data-act="poll-new">${ICON.poll}<span>Опрос</span></button>`.
  - `openPollForm()` — не `pollAllowed()` — тост «Здесь опрос не отправить»; `S.pollForm = { cid: S.cur, q: '',
    opts: ['', ''], anon: true, multi: false, quiz: false, right: null, sol: '', busy: false, channel:
    S.view.chat.kind === 'channel' }`; `renderPollForm()`; фокус — в `#pf-q`.
  - `renderPollForm()` — `modalHost('pollmodal')`: `<div class="sm-back" data-act="poll-close"></div><div
    class="sm-panel poll-panel" role="dialog" aria-label="Новый опрос">`, шапка «Новый опрос» с ✕ (`poll-close`); в
    `.sheet-body`: подпись «Вопрос», `<input class="inp" id="pf-q" maxlength="255" placeholder="Задай вопрос">`;
    «Варианты ответа» — по `opts`: `<div class="pf-opt">{quiz: <input type="radio" name="pf-right" data-pf-right="{i}"
    aria-label="Правильный ответ"{ checked}>}<input class="inp" data-pf-opt="{i}" maxlength="100" placeholder="Вариант
    {i + 1}">{больше двух: <button class="iconbtn" data-act="pf-rm" data-i="{i}" aria-label="Убрать вариант">✕}</div>`;
    меньше 10 — `<button class="linkbtn" data-act="pf-add">+ Добавить вариант</button>`, иначе `<p class="help">
    Вариантов — не больше 10</p>`; три `label.sheet-opt`: `#pf-anon` «Анонимный» (`em`: «никто не увидит, кто как
    голосовал», в канале — `disabled`, checked и «в канале опрос всегда анонимный»), `#pf-multi` «Несколько ответов»
    («можно выбрать больше одного»; у викторины `disabled`), `#pf-quiz` «Викторина» («один правильный ответ — отметь
    его кружком»); у викторины — «Объяснение (необязательно)» и `<textarea class="inp" id="pf-sol" maxlength="200"
    rows="2" placeholder="Покажется после ответа">`; ответ задан (`quoteFor(cid)`) — `<p class="help">Уйдёт ответом:
    {qWho} — «{qText}»</p>`; подвал `.sheet-foot` — «Отмена» (`poll-close`) и `<button class="btn primary"
    data-act="pf-send">Отправить</button>` (`busy` — `disabled` и «Отправляю…»). Значения полей — из `S.pollForm`
    (`value` экранировать); после перерисовки фокус — туда, где был (по `id` или `data-pf-opt`).
  - Свои `input` / `change`: `#pf-q` → `q`, `[data-pf-opt]` → `opts[i]`, `#pf-sol` → `sol`, `[data-pf-right]` →
    `right`; `#pf-anon` → `anon`, `#pf-multi` → `multi`, `#pf-quiz` → `quiz` (включили — `multi = false`) и
    перерисовка.
  - `pollFormBody(f)` — ровно так (номер правильного — после выброса пустых вариантов):

```js
function pollFormBody(f) {
  const options = [], at = {};
  (f.opts || []).forEach((t, i) => { const s = String(t || '').trim(); if (s) { at[i] = options.length; options.push(s); } });
  const quiz = !!f.quiz;
  const correct = quiz && f.right != null && at[f.right] !== undefined ? at[f.right] : null;
  return { question: String(f.q || '').trim(), options, anonymous: f.channel ? true : !!f.anon, multiple: !quiz && !!f.multi,
    quiz, correct, solution: quiz ? String(f.sol || '').trim() : '' };
}
```

  - `pollFormCheck(b)` — «Напиши вопрос» / «Нужно хотя бы два варианта ответа» / у викторины без `correct` «Выбери
    правильный ответ» / `''` (остальное проверяет сервер).
  - `pollFormSend()` — нет формы или `busy` — выйти; `body = pollFormBody(f)`, `pollFormCheck` — тост `err`; `reply =
    replyToNow(f.cid)`; `busy`; `api(\`/api/chats/${enc(f.cid)}/poll\`, { ...body, reply_to: reply })`; ошибка — тост
    `err`, `busy` снять; удачно — `quoteSent(f.cid, reply)`, `pollFormClose()`. `pollFormClose()` — `S.pollForm =
    null`, `closeModal($('#pollmodal'))`.
  - Свой `keydown` в форме (`#pollmodal:not(.closing)`, сверху нет `S.askDone` и `#ctxmenu`): Escape —
    `pollFormClose()`; Ctrl+Enter — `pollFormSend()`; Enter в `#pf-q` — фокус на первый вариант, в варианте — на
    следующий (у последнего при меньше 10 — `pf-add` и фокус на новый); у всех — `preventDefault()` и
    `stopImmediatePropagation()`.
- [ ] **Step 7:** ACT «Опросы и боты»: `poll-vote` (`pollVote(a.dataset.id, [Number(a.dataset.i)])`), `poll-go`
  (выбранные по возрастанию — `pollVote`), `msg-retract` (`closeMenu()`, `pollRetract(a.dataset.id)`), `attach-file`
  (`closeMenu()`, `$('#attach-in')?.click()`), `poll-new` (`closeMenu()`, `openPollForm()`), `poll-close`
  (`pollFormClose()`), `pf-add`, `pf-rm` (у `right` — сдвиг: убрали его — `null`, выше — минус один), `pf-send`.
- [ ] **Step 8:** style.css: `.poll` (`min-width: min(280px, 100%)`, `white-space: normal`, поля 2px 0 4px); `.poll-q`
  (15px, 600); `.poll-sub` (12px, `var(--muted)`, снизу 6px); `.popt` (блоком, `position: relative`, `overflow:
  hidden`, отступы 8px 10px, скругление 10px, поля 4px 0, 14px); `.popt.vote` (кнопка во всю ширину, слева текст, без
  рамки, фон `color-mix(in srgb, var(--double) 10%, transparent)`, `cursor: pointer`, `:hover` — 18%); `.popt.pick`
  (в строку, промежуток 8px, `cursor: pointer`); `.popt.res` (в строку, промежуток 8px, `.pp` — 600, `min-width:
  40px`, `tabular-nums`; `.pt`, `.pp` — над полосой, `position: relative; z-index: 1`); `.pbar` (`position: absolute;
  inset: 0 auto 0 0`, фон `color-mix(in srgb, var(--double) 16%, transparent)`, `transition: width .3s`, без анимаций —
  без неё); `.popt.mine .pbar` — 28%; `.popt.right .pbar` — `var(--green-soft)`, `.popt.wrong .pbar` —
  `var(--red-soft)`; `.pmark` (слева 6px, `var(--double)`); `.poll-go` (сверху 6px); `.poll-sol` (12.5px, фон
  `var(--amber-soft)`, отступы 6px 10px, скругление 8px, сверху 6px); `.poll-foot` (12px, `var(--muted)`, сверху 6px);
  `.b:has(.poll) > .media` — `display: none`; `.b.out .popt.vote` — `color: inherit`. Форма: `.poll-panel` (`width:
  min(480px, 100%)`), `.pf-opt` (в строку, промежуток 6px, `align-items: center`, поля 4px 0; `.inp` — `flex: 1`);
  подписи полей — как в окне контакта.
- [ ] **Step 9:** `node --check app/yukogram/web/app.js` → без ошибок; `python -m unittest discover -s tests -p
  test_polls_bots.py` → OK.
- [ ] **Step 10: Проверить в демо.** Запуск: `YUKOGRAM_DATA=$(mktemp -d) python app/main.py --demo --port 8791
  --no-browser` (в фоне), окно — http://127.0.0.1:8791 во встроенном браузере; светлая и тёмная тема, узкое окно
  420 px. Ожидаемо:
  - «Друзья»: «Во сколько встречаемся в субботу?» — «Опрос» (наведение — «Кто как голосовал, видят все участники»),
    три кнопки, «3 голоса»; «в 14» → крутилка, потом 50 % / 50 % / 0 %, ✓ у «в 14», «4 голоса»; правой кнопкой →
    «Отменить голос» → снова кнопки, «3 голоса»;
  - «Что берём на шашлыки?» — «Анонимный опрос», галочки, «Голосовать» серая; «мясо» и «сок» → «Голосовать» → 100 % /
    50 % / 75 % / 25 %, ✓ у двух;
  - «Сколько будет 2 + 2 × 2?» — «Анонимная викторина»; «8» → «8» красный с ✓, «6» зелёный, «💡 Сначала умножение…»; в
    меню нет «Отменить голос»; «Работа» → «Когда корпоратив?» — итоги, ✓ у «в пятницу», «7 голосов · опрос закрыт»;
  - трудный случай «Кто-то проголосовал в опросе» в «Друзьях» — через секунду у викторины на голос больше, без
    перезагрузки;
  - 📎 в «Друзьях» — меню «Фото, видео или файл» / «Опрос»; первое — выбор файлов, как раньше; в «Ане» 📎 — сразу
    файлы;
  - «Опрос» → «Новый опрос»: пустой вопрос → «Напиши вопрос»; «+ Добавить вариант» до 10, ✕ у третьего и дальше;
    «Викторина» — кружки и «Объяснение», «Несколько ответов» серая; Enter — по полям, Ctrl+Enter — отправить, Esc —
    закрыть; с полосой ответа (2.7.0) опрос уходит ответом, полоса пропадает; в журнале — «[опрос] …»; консоль без
    ошибок.
- [ ] **Step 11: Commit**

```bash
git add app/yukogram/web/app.js app/yukogram/web/style.css tests/test_polls_bots.py
git commit -m "ui: опрос в пузыре — голос, итоги, викторина, «Отменить голос», живые проценты; «Новый опрос» из 📎"
```

### Task 6: окно — кнопки ботов под сообщениями; чаты с ботами в списке и в заголовке

**Files:**
- Modify: `app/yukogram/web/app.js` — тот же блок, раздел «---- кнопки ботов»; точечно: `kbtnHtml` (первой строкой
  — `const own = botBtnHtml(m, b, r, c); if (own) return own;`), `renderChatList` (в `.cname` перед значком группы —
  `${c.bot ? '<span class="gicon bot" title="Бот">🤖</span>' : ''}`), `inFolder` (`'private'` — ещё `&& !c.bot`),
  `inTgFolder` (`const type = c.bot ? 'bots' : …`), `dvChat` (ещё `&& !c.bot`), `chatSub` (вид — `c.bot ? 'бот' :
  'личная переписка'`), `renderChatHead` (кнопка `summary` — только `!c.bot`), `canTranslate` (ещё `&&
  !S.view?.chat?.bot`), `renderPerson` (`open` — ещё `&& !S.view.chat.bot`), `openChat` (`loadPerson(…)` — только `if
  (!v.chat.bot)`), `renderChat` (последней строкой — `botChatAfterRender();`), ACT `suggest-hint` (первой строкой —
  `if (S.view?.chat?.bot) return ACT['send-raw']();`); ACT — в «Опросы и боты».
- Modify: `app/yukogram/web/style.css` — в конец.
- Test: `tests/test_polls_bots.py` — класс `WebBots(NodeJS, unittest.TestCase)`.

**Interfaces:**
- Consumes: `kind` / `copy` у кнопок, `bot` у чата, `POST /api/chats/{cid}/msgs/press` → `{text, alert, url?,
  verdict?}` (задачи 1–4); задача 5 — `NodeJS`; `safeHref`, `hostOf`, `needsCheck`, `stricter`, `linkLevel`, `risky`,
  `linkWarn`, `openExternal`, `copyText`, `msgById`, `redrawMsg`, `modalHost`, `closeModal`, `S.askDone`, `api`,
  `toast`, `esc`.
- Produces (задаче 7): `const BUTTON_PHONE = 'Такую кнопку пока жми в Telegram на телефоне';`; `S.pressing` (`Set`
  ключей `"чат:номер:ряд:столбец"`); `botBtnHtml(m, b, r, c)`, `botPress(a) -> Promise`, `botAnswer(res) -> Promise`,
  `botAlert(text) -> Promise`, `openAnswerUrl(url, verdict) -> Promise`, `botChatAfterRender()`; ACT `kbtn-press`,
  `kbtn-copy`, `kbtn-other`.

- [ ] **Step 1: Write the failing tests**

```python
class WebBots(NodeJS, unittest.TestCase):
    NAMES = ("esc", "BUTTON_PHONE", "botBtnHtml", "safeHref", "hostOf", "LINK_LEVELS", "linkLevel", "risky", "LEVEL_RANK",
             "stricter", "needsCheck", "openAnswerUrl", "botAnswer", "isTyping", "chatSub", "dvChat", "isMuted",
             "inFolder", "inTgFolder")

    def test_bot_buttons_markup(self):
        got = self.js("""(() => {
          const m = {id: 20};
          const out = {cb: botBtnHtml(m, {text: '👋 <b>Тост</b>', url: '', kind: 'callback'}, 0, 1)};
          S.pressing.add('-1005:20:0:1');
          return {...out, busy: botBtnHtml(m, {text: 'x', url: '', kind: 'callback'}, 0, 1),
                  copy: botBtnHtml(m, {text: 'Промокод', url: '', kind: 'copy', copy: 'YUKO'}, 1, 0),
                  other: botBtnHtml(m, {text: 'Игра', url: '', kind: 'other'}, 1, 1),
                  old: botBtnHtml(m, {text: 'Нет', url: ''}, 2, 0),
                  url: botBtnHtml(m, {text: 'Сайт', url: 'https://example.com'}, 2, 1)};
        })()""")
        self.assertEqual(got["cb"], '<button class="kbtn cb" type="button" data-act="kbtn-press" data-id="20" data-r="0" '
                                    'data-c="1">👋 &lt;b&gt;Тост&lt;/b&gt;</button>')
        self.assertIn("disabled", got["busy"])
        self.assertIn('<span class="spin"></span>', got["busy"])
        self.assertIn('data-act="kbtn-copy"', got["copy"])
        self.assertNotIn("YUKO", got["copy"])                               # что копировать — из сообщения, не из разметки
        for k in ("other", "old"):
            self.assertIn('data-act="kbtn-other"', got[k])
            self.assertIn('title="Такую кнопку пока жми в Telegram на телефоне"', got[k])
        self.assertEqual(got["url"], "")                                    # ссылка — прежним путём (kbtnHtml)

    def test_answer_url_goes_through_the_link_check(self):
        got = self.js("""(async () => {
          const calls = [];
          api = async (path, body) => { calls.push(['api', body.url]); return {level: '', host: 't.me'}; };
          linkWarn = (href, v) => calls.push(['warn', href, v.level]);
          openExternal = (href) => calls.push(['open', href]);
          toast = (t) => calls.push(['toast', t]);
          botAlert = async (t) => { calls.push(['alert', t]); };
          await openAnswerUrl('https://telegrarn.org/gift', {level: 'danger', host: 'telegrarn.org', why: 'похоже на подделку Telegram'});
          await openAnswerUrl('https://t.me/demo_bot?start=1', null);
          await openAnswerUrl('javascript:alert(1)', null);
          await openAnswerUrl('https://ok.example/x', {level: '', host: 'ok.example'});
          await botAnswer({text: 'Привет', alert: false});
          await botAnswer({text: 'Важно', alert: true, url: 'https://ok.example/y', verdict: {level: '', host: 'ok.example'}});
          return calls;
        })()""", prelude="let api, linkWarn, openExternal, toast, botAlert;")
        self.assertEqual(got, [["warn", "https://telegrarn.org/gift", "danger"], ["api", "https://t.me/demo_bot?start=1"],
                               ["open", "https://t.me/demo_bot?start=1"], ["open", "https://ok.example/x"],
                               ["toast", "Привет"], ["alert", "Важно"], ["open", "https://ok.example/y"]])

    def test_bot_chats_in_list_and_head(self):
        got = self.js("""({
          dv: [dvChat({kind: 'private'}), dvChat({kind: 'private', bot: true}), dvChat({kind: 'group'})],
          sub: [chatSub({id: '950', kind: 'private', bot: true, username: 'demo_bot', mode: 'off'}),
                chatSub({id: '101', kind: 'private', mode: 'off'})],
          personal: [inFolder({kind: 'private', bot: true}, 'private'), inFolder({kind: 'private'}, 'private'),
                     inFolder({kind: 'private', bot: true}, 'all')],
          tg: [inTgFolder({id: '950', kind: 'private', bot: true}, R({bots: true})),
               inTgFolder({id: '950', kind: 'private', bot: true}, R({contacts: true, non_contacts: true})),
               inTgFolder({id: '101', kind: 'private', contact: true}, R({contacts: true}))],
        })""", prelude="const R = (x) => ({exclude: [], pinned: [], include: [], contacts: false, non_contacts: false, "
                       "groups: false, broadcasts: false, bots: false, ...x});")
        self.assertEqual(got["dv"], [True, False, True])
        self.assertEqual(got["sub"], ["бот · @demo_bot", "личная переписка"])
        self.assertEqual(got["personal"], [False, True, True])
        self.assertEqual(got["tg"], [True, False, True])
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL (или SKIP без node) — «в app.js нет BUTTON_PHONE».

- [ ] **Step 3:** кнопки. `BUTTON_PHONE` — одной строкой (см. Interfaces); `Object.assign(S, { pressing: new Set() })`.
  `botBtnHtml(m, b, r, c)` — нет кнопки или есть `b.url` — `''` (ссылки рисует прежний `kbtnHtml`); `text =
  esc(String(b.text ?? '') || '…')`, `at = \`data-id="${esc(m.id)}" data-r="${r}" data-c="${c}"\``; `callback` —
  `<button class="kbtn cb{ busy}" type="button" data-act="kbtn-press" ${at}{ disabled}>{busy: <span class="spin">
  </span>}{text}</button>` (`busy` — ключ `${S.cur}:${m.id}:${r}:${c}` в `S.pressing`); `copy` — `<button class="kbtn
  cp" type="button" data-act="kbtn-copy" ${at} title="Скопировать">{text}</button>`; прочее (и без `kind`) — `<button
  class="kbtn cmd" type="button" data-act="kbtn-other" ${at} title="${BUTTON_PHONE}">{text}</button>`. Вставка в
  `kbtnHtml` — см. Files.
- [ ] **Step 4:** нажатие и ответ.
  - `botPress(a)` — `cid = S.cur`, кнопка из `msgById(a.dataset.id).buttons[r][c]`; нет или ключ уже в `S.pressing` —
    выйти; ключ — в `S.pressing`, `redrawMsg(m)`; `res = await api(\`/api/chats/${enc(cid)}/msgs/press\`, { mid:
    Number(mid), row: r, col: c, text: String(b.text ?? '') })` → `await botAnswer(res)`; ошибка — тост `err`; в
    `finally` — ключ убрать, `redrawMsg` этого сообщения, если чат тот же.
  - `botAnswer(res)` — ровно так (окошко — раньше адреса):

```js
async function botAnswer(res) {
  if (!res) return;
  if (res.text) { if (res.alert) await botAlert(res.text); else toast(res.text); }
  if (res.url) await openAnswerUrl(res.url, res.verdict);
}
```

  - `botAlert(text)` — окно-вопрос с одной кнопкой (`modalHost('askmodal', 'askmodal')`, разметка как у `ask`, но в
    подвале только `<button class="btn primary" data-act="ask-yes">Понятно</button>`, текст — `<p class="bot-say">
    {esc(text)}</p>`, заголовок — «Бот пишет»); `S.askDone` закрывает его и отдаёт промис — Esc и щелчок мимо работают
    прежней цепочкой.
  - `openAnswerUrl(url, verdict)` — тот же порядок, что у `openMsgLink`, только для адреса из ответа: `href =
    safeHref(url)`, нет — выйти; `ln = { url, text: '', via: 'button', verdict: verdict || undefined }`; `needsCheck(ln,
    href)` — `v = stricter(ln.verdict, await api('/api/protect/link', { url: href, shown: '' }))` (ошибка — `{level:
    'warn', why: 'не получилось проверить ссылку', host: hostOf(href)}`); `risky(linkLevel(v))` — `linkWarn(href, v)`,
    иначе `openExternal(href)`. `openMsgLink` не трогать.
  - ACT: `kbtn-press` (`botPress(a)`), `kbtn-copy` (`copy` этой кнопки — `copyText`), `kbtn-other`
    (`toast(BUTTON_PHONE)`).
- [ ] **Step 5:** чаты с ботами — вставки из Files; `botChatAfterRender()` — не чат с ботом — выйти; убрать из
  `#chat` `[data-act="suggest-hint"]`, `.argue-chip`, `.kbd-hint`; у `#compose` — `placeholder = 'Сообщение'`.
- [ ] **Step 6:** style.css: `.kbtn.cb` (как `a.kbtn`: фон `color-mix(in srgb, var(--double) 12%, transparent)`, цвет
  `var(--double)`, `cursor: pointer`; `:hover` — 20 %; `:active` — `scale(.97)`); `.kbtn.cb.busy` (`opacity: .7`,
  `cursor: progress`; `.spin` — справа 6px); `.kbtn.cp::after` (` ⧉`, 11px, `opacity: .65`); `button.kbtn.cmd` —
  `cursor: help`; `.gicon.bot` (`font-size: 12px`); `.ask-panel .bot-say` (текст ответа, `white-space: pre-wrap`).
- [ ] **Step 7:** `node --check app/yukogram/web/app.js` → без ошибок; `python -m unittest discover -s tests -p
  test_polls_bots.py` → OK.
- [ ] **Step 8: Проверить в демо** (запуск — как в задаче 5). Ожидаемо:
  - «Все чаты»: «Демо-бот» с 🤖; во «Личные» и в папке Telegram «Непрочитанные» (у неё «Боты» выключено) его нет;
    заголовок «бот · @yukogram_demo_bot», нет режимов, тона, «Собеседника» и «Что я пропустил»; ★, поиск, скриншот и
    меню есть; в поле нет ✦ и спора, Enter и Ctrl+Enter — отправить как есть; у английских сообщений бота нет
    «Перевести»;
  - «👋 Тост» — крутилка, потом строка «Привет из Демо-бота!»; «⚠ Окно» — окошко «Бот пишет» с «Понятно», Esc
    закрывает; «🔗 Ссылка» — открывается t.me; «🎁 Подарок» — предупреждение про telegrarn.org «…Всё равно открыть?»;
    «✏ Изменить» — сообщение меняется сразу, «изменено» показывает, как было; «↩ Вернуть» — обратно; «🐢 Молчит» —
    крутилка 10 с, потом «Бот не ответил»; «📋 Промокод» — «Скопировано»; «🎮 Игра» — «Такую кнопку пока жми в Telegram
    на телефоне»; «🌐 Сайт» — как раньше, через проверку;
  - «Барахолка района» → «✅ Я не бот» — «Готово — ты не бот 🙂»; консоль без ошибок.
- [ ] **Step 9: Commit**

```bash
git add app/yukogram/web/app.js app/yukogram/web/style.css tests/test_polls_bots.py
git commit -m "ui: кнопки ботов нажимаются — крутилка, ответ строкой и окошком, адрес через проверку ссылок, копирование, отказ; чаты с ботами в списке с 🤖 и без ИИ"
```

### Task 7: окно — чат с ботом: клавиатура бота, «Запустить», команды

**Files:**
- Modify: `app/yukogram/web/app.js` — тот же блок, раздел «---- чат с ботом»; точечно: `openChat` (рядом с
  `loadPerson` — `if (v.chat.bot) loadBot(id);`), `onMessage` (последней строкой — `botOnMessage(ev);`); дополнить
  `botChatAfterRender` (Step 4); ACT — в «Опросы и боты».
- Modify: `app/yukogram/web/style.css` — в конец.
- Test: `tests/test_polls_bots.py` — класс `WebBotChat(NodeJS, unittest.TestCase)`.

**Interfaces:**
- Consumes: `chat.keyboard` в переписке бота, `keyboard` у новых сообщений, `GET /api/chats/{cid}/bot` (задачи 1–4);
  задачи 5–6 — `NodeJS`, `BUTTON_PHONE`, `botChatAfterRender`; `sendMessages`, `replyToNow`, `quoteFor`, `quoteSet`,
  `autoGrow`, `api`, `toast`, `esc`, `ICON`.
- Produces: `Object.assign(ICON, { kbd })`; `S.bot` (чат → `{commands, about}`), `S.kbd` (чат → `{mid, open}`),
  `S.kbForced` (чат → номер), `S.cmds` (`{items, i}` или `null`); `loadBot(cid) -> Promise`, `botKbdOpen(cid, kb)`,
  `botKbdHtml(kb)`, `botStartHtml()`, `botKbdSync()`, `botOnMessage(ev)`, `cmdMatch(cmds, text)`, `cmdsHtml()`,
  `cmdsSync()`, `cmdPick(i, send)`; ACT `rk-press`, `rk-toggle`, `bot-start`, `cmd-pick`.

- [ ] **Step 1: Write the failing tests**

```python
class WebBotChat(NodeJS, unittest.TestCase):
    NAMES = ("esc", "BUTTON_PHONE", "cmdMatch", "botKbdHtml", "botKbdOpen")

    def test_commands_and_keyboard(self):
        got = self.js("""({
          m: [cmdMatch(C, '/st'), cmdMatch(C, '/'), cmdMatch(C, '/HE'), cmdMatch(C, '/start now'), cmdMatch(C, 'start'),
              cmdMatch(null, '/'), cmdMatch(C, '/ст')].map((x) => x.map((c) => c.command)),
          kb: botKbdHtml({rows: [[{text: '<b>Погода</b>', kind: 'text'}, {text: '📍 Где я', kind: 'other'}]], resize: false}),
          small: botKbdHtml({rows: [[{text: 'a', kind: 'text'}]], resize: true}),
          none: [botKbdHtml(null), botKbdHtml({force: true}), botKbdHtml({rows: []})],
          open: [botKbdOpen('950', {mid: 4}), botKbdOpen('950', {mid: 4, used: true}),
                 botKbdOpen('950', {mid: 4, used: true, persistent: true}),
                 (S.kbd['950'] = {mid: 4, open: false}, botKbdOpen('950', {mid: 4})), botKbdOpen('950', {mid: 5})],
        })""", prelude="const C = [{command: 'start', description: 'Начать'}, {command: 'help', description: 'Помощь'}, "
                       "{command: 'stats', description: ''}];")
        self.assertEqual(got["m"], [["start", "stats"], ["start", "help", "stats"], ["help"], [], [], [], []])
        self.assertIn('<div class="rkbd tall" id="rkbd" role="group" aria-label="Кнопки бота">', got["kb"])
        self.assertIn("&lt;b&gt;Погода&lt;/b&gt;", got["kb"])
        self.assertIn('<button class="rk-btn other" type="button" data-act="rk-press" data-r="0" data-c="1" '
                      'title="Такую кнопку пока жми в Telegram на телефоне">', got["kb"])
        self.assertIn('<div class="rkbd" id="rkbd"', got["small"])
        self.assertEqual(got["none"], ["", "", ""])
        self.assertEqual(got["open"], [True, False, True, False, True])  # одноразовая, использованная, — спрятана
```

- [ ] **Step 2: Run to verify they fail**
  Run: `python -m unittest discover -s tests -p test_polls_bots.py`
  Expected: FAIL (или SKIP без node) — «в app.js нет cmdMatch».

- [ ] **Step 3:** `Object.assign(ICON, { kbd: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12"
  rx="2.5"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/></svg>' })`, `Object.assign(S, { bot: {}, kbd: {},
  kbForced: {}, cmds: null })`. `loadBot(cid)` — `S.bot[cid] = await api(\`/api/chats/${enc(cid)}/bot\`)`, ошибка —
  `{ commands: [], about: '' }`; чат тот же — `botKbdSync()`, `cmdsSync()`. Вставка в `openChat` — см. Files.
- [ ] **Step 4:** клавиатура и «Запустить».
  - `botKbdOpen(cid, kb)` — `st = S.kbd[cid]`; `st && st.mid === kb.mid` — `!!st.open`; иначе `!(kb.used &&
    !kb.persistent)`.
  - `botKbdHtml(kb)` — нет `rows` или пусто — `''`; иначе `<div class="rkbd{ tall — без resize}" id="rkbd"
    role="group" aria-label="Кнопки бота">` и по рядам `<div class="rk-row">…</div>`: `kind === 'text'` — `<button
    class="rk-btn" type="button" data-act="rk-press" data-r="{r}" data-c="{c}">{esc(text)}</button>`, прочее —
    `<button class="rk-btn other" type="button" data-act="rk-press" data-r="{r}" data-c="{c}"
    title="${BUTTON_PHONE}">{esc(text)}</button>`.
  - `botStartHtml()` — `<div class="botstart" id="botstart"><p>{esc(about) или «Бот ещё не запущен. Нажми «Запустить»
    — он пришлёт приветствие.»}</p><button class="btn primary" type="button" data-act="bot-start">Запустить</button>
    </div>`.
  - `botKbdSync()` — не чат с ботом или нет `.composer` — выйти; переписка пустая — у `.composer` класс `bot-new` и
    `botStartHtml()` первым в нём (уже есть — заменить: описание могло прийти позже), не пустая — класс и полоса прочь;
    `kb` — `S.view.chat.keyboard` с `rows`; `#rk-toggle` — `hidden` без `kb`, класс `on` и `aria-pressed` по
    `botKbdOpen`; `#rkbd-host` — `botKbdHtml(kb)` открытой или пусто; `#compose` — `placeholder` клавиатуры или
    «Сообщение»; «ответь мне» (`keyboard.force`) на самом новом сообщении переписки, ответа ещё нет (`quoteFor`) и
    `S.kbForced[cid] !== mid` — `S.kbForced[cid] = mid`, `quoteSet(mid)`.
  - `botChatAfterRender()` — дописать в конец: один раз вставить над `.composer-main` `<div class="botcmds"
    id="botcmds" role="listbox" aria-label="Команды бота" hidden></div>`, под ней `<div id="rkbd-host"></div>`, перед
    `[data-act="send-raw"]` — `<button class="cbtn" id="rk-toggle" type="button" data-act="rk-toggle" title="Кнопки
    бота" aria-label="Кнопки бота" hidden>${ICON.kbd}</button>`; затем `botKbdSync()`.
  - `botOnMessage(ev)` — чат не открыт или не бот — выйти; чужое с `keyboard` — `S.view.chat.keyboard = hide ? null :
    { ...keyboard, mid: m.id }`; своё — у `force` клавиатура `null`, у `once` — `used = true`; затем `botKbdSync()`.
    Вставка в `onMessage` — см. Files.
- [ ] **Step 5:** команды.
  - `cmdMatch(cmds, text)` — ровно так:

```js
function cmdMatch(cmds, text) {
  const m = /^\/([A-Za-z0-9_]{0,32})$/.exec(String(text || ''));
  if (!m || !Array.isArray(cmds)) return [];
  const q = m[1].toLowerCase();
  return cmds.filter((c) => String(c.command || '').toLowerCase().startsWith(q)).slice(0, 50);
}
```

  - `cmdsSync()` — `#botcmds` нет — выйти; список — `cmdMatch(S.bot[S.cur]?.commands, $('#compose')?.value)` у чата с
    ботом; пусто — `S.cmds = null`, скрыть; иначе `S.cmds = { items, i: min(прежний i, конец) }`, показать
    `cmdsHtml()`. `cmdsHtml()` — `<button class="cmd-item{ on}" type="button" data-act="cmd-pick" data-i="{k}"
    role="option" aria-selected="{k === i}"><b>/{esc(command)}</b><span>{esc(description)}</span></button>` подряд.
  - `cmdPick(i, send)` — `send`: поле очистить, `cmdsSync()`, `sendMessages([\`/${command}\`], replyToNow())`; иначе
    поле — `\`/${command} \``, `autoGrow`, фокус, `cmdsSync()`.
  - Свой `input`: `#compose` у чата с ботом — `cmdsSync()`. Свой `keydown` на погружении (`true`; блок выше по файлу,
    чем общий обработчик на погружении, — он сработает первым): список открыт и цель — `#compose`: ↓ / ↑ — выбор по
    кругу и `cmdsHtml()` заново, Tab — `cmdPick(i, false)`, Enter без Shift — `cmdPick(i, true)`, Escape — список
    закрыть; у всех — `preventDefault()` и `stopImmediatePropagation()`.
- [ ] **Step 6:** ACT: `rk-press` (кнопка из `S.view.chat.keyboard.rows[r][c]`; не `text` — `toast(BUTTON_PHONE)`;
  `once` и не `persistent` — `S.kbd[S.cur] = { mid, open: false }`; `sendMessages([текст], replyToNow())`, затем
  `botKbdSync()`), `rk-toggle` (`S.kbd[S.cur] = { mid, open: !botKbdOpen(…) }`, `botKbdSync()`), `bot-start`
  (`sendMessages(['/start'])`), `cmd-pick` (`cmdPick(Number(a.dataset.i), true)`).
- [ ] **Step 7:** style.css: `.rkbd` (сеткой, промежуток 6px, отступы 8px 10px 10px, сверху линия `var(--line)`,
  `max-height: 40vh`, прокрутка); `.rk-row` (в строку, промежуток 6px); `.rk-btn` (`flex: 1 1 0`, `min-width: 0`,
  отступы 9px 10px, без рамки, скругление 10px, фон `var(--double-soft)`, цвет `var(--ink)`, 14px, `cursor: pointer`,
  с многоточием; `:hover` — `color-mix(in srgb, var(--double) 22%, var(--panel))`); `.rkbd.tall .rk-btn` (`min-height:
  44px`); `.rk-btn.other` (`var(--muted)`, `cursor: help`); `#rk-toggle.on` (`var(--double)`); `.botstart` (столбцом
  по центру, промежуток 10px, отступы 18px; `p` — `max-width: 460px`, `white-space: pre-wrap`, `var(--muted)`);
  `.composer.bot-new .composer-main`, `.composer.bot-new .composer-row` — `display: none`; `.botcmds` (поверх, над
  полем: `max-height: 240px`, прокрутка, рамка `var(--line)`, скругление 12px, фон `var(--panel)`, `var(--shadow)`,
  снизу 6px); `.cmd-item` (в строку, промежуток 10px, отступы 7px 12px, без рамки, слева, во всю ширину; `b` —
  `var(--double)`; `span` — `var(--muted)`, одной строкой с многоточием; `.on` и `:hover` — фон `var(--double-soft)`).
- [ ] **Step 8:** `node --check app/yukogram/web/app.js` → без ошибок; `python -m unittest discover -s tests -p
  test_polls_bots.py`, затем `python -m unittest discover -s tests` → OK.
- [ ] **Step 9: Проверить в демо** (запуск — как в задаче 5). Ожидаемо:
  - «Демо-бот»: под полем «Погода | 🎲 Кубик / Ответь мне | Скрыть кнопки / 📍 Где я», в поле «Выбери кнопку»;
    «Погода» → своё «Погода» и «В демо всегда солнечно ☀️» сразу — даже с паузой перед отправкой в настройках; ⌨
    прячет и показывает; «📍 Где я» — отказ; «Ответь мне» → «Как тебя зовут?», поле само стало ответом на него,
    подсказка «Твоё имя»; ответил — полоса ушла; «Скрыть кнопки» → клавиатура и ⌨ исчезли; «/start» — вернулись;
  - «/» → список /start, /help, /poll с описаниями; «/h» — только /help; ↓ ↑ — выбор, Enter — уходит команда, Tab —
    «/help » в поле, Esc — список закрыт, а не что-то ещё; «/poll» — бот присылает опрос, голос работает;
  - поиск «погода» → «Погода-бот» → профиль → «Написать» → описание бота и «Запустить» вместо поля → «Запустить» →
    «/start», ответ бота, чат появился в списке;
  - тёмная тема, узкое окно — клавиатура и список команд не вылезают; консоль без ошибок.
- [ ] **Step 10: Commit**

```bash
git add app/yukogram/web/app.js app/yukogram/web/style.css tests/test_polls_bots.py
git commit -m "ui: чат с ботом — клавиатура бота под полем (одноразовая, «скрыть», «ответь мне»), «Запустить», команды по «/»"
```

### Task 8: Выпуск

- [ ] Это делает ведущий (не исполнитель задач): номер версии — следующий свободный minor при выпуске
  (`__init__.py`, `launcher/bootstrap.go` → `appVersion`, `README.md`), запись в `changelog.py` и раздел
  `release/README.txt` — простыми словами про опросы в пузыре (голос, итоги, викторина, «Отменить голос», свой опрос),
  кнопки ботов, чаты с ботами (клавиатура, «Запустить», команды) и то, что ИИ ботов не трогает.
