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
        t._note_poll(FRIENDS, poll_msg(14, pid=78, quiz=True, chosen=(0,), correct=(1,), solution="Сначала умножение"))
        await t._on_poll(types.UpdateMessagePoll(poll_id=78, results=results((1, 1, 0), min_=True)))  # ответил другой
        self.assertEqual((got[-1][2].get("solution"), [o["correct"] for o in got[-1][2]["opts"]]),
                         ("Сначала умножение", [False, True, False]))   # «min» — без объяснения: остаётся прежнее
        t.on_poll = lambda *a: 1 / 0
        with self.assertLogs(tg.log, "ERROR"):
            await t._on_poll(types.UpdateMessagePoll(poll_id=77, results=results((2, 1, 0))))   # сбой не роняет
        with mock.patch.object(tg, "POLL_KEEP", 2):
            for pid in (101, 102, 103):
                t._note_poll(FRIENDS, poll_msg(pid, pid=pid))
        self.assertEqual(sorted(t._polls), [102, 103])                   # помним не больше POLL_KEEP
