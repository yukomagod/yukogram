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

    async def test_press_counts_rows_like_the_window(self):
        """Ряды — как их видит окно (пустой ряд msg_dict не показывает); «кнопки поменялись» несёт то же свежее
        сообщение — движок отдаст окну кнопки как сейчас без второго запроса, данных кнопки в нём нет."""
        from telethon import functions, types
        t, asked = await self._bot_tg({functions.messages.GetBotCallbackAnswerRequest:
                                       types.messages.BotCallbackAnswer(cache_time=0, message="ок")})
        m = kb_msg(20)
        m.reply_markup.rows.insert(0, types.KeyboardButtonRow([]))
        calls = self.store(t, [m])
        self.assertEqual(tg.msg_dict(m)["buttons"][0][0]["text"], "👋 Тост")
        self.assertEqual(((await t.press("555", 20, 0, 0, "👋 Тост"))["text"], asked[-1].data), ("ок", b"toast"))
        with self.assertRaises(tg.ButtonsChanged) as cm:
            await t.press("555", 20, 0, 0, "Старая надпись")
        msg = cm.exception.msg
        self.assertEqual((str(cm.exception), msg["id"], msg["buttons"][0][0]["text"], calls, len(asked)),
                         (tg.BUTTONS_CHANGED, 20, "👋 Тост", [20, 20], 1))
        self.assertNotIn("toast", json.dumps(msg, ensure_ascii=False))

    async def test_send_doc_goes_the_same_way_as_a_poll(self):
        """Стикер и гифка (send_doc) идут к адресату тем же путём, что опрос: «прочитано» — только при mark_read,
        служебный чат — отказ без единого запроса."""
        from telethon import types
        t, asked = await self._bot_tg()
        sent = []

        async def send_file(peer, doc, reply_to=None):
            sent.append((peer, reply_to))
            return types.Message(id=41, peer_id=types.PeerUser(101), date=NOW, message="", out=True)
        t.client.send_file = send_file
        t._docs_owner, t._docs = "1", {"9": SimpleNamespace(id=9, attributes=[])}
        self.assertEqual((await t.send_doc("101", "9", reply_to=3, mark_read=False))["id"], 41)
        self.assertEqual((sent, asked), ([(types.InputPeerUser(101, 1), 3)], []))
        await t.send_doc("101", "9")
        self.assertEqual(asked, [("read", types.InputPeerUser(101, 1))])
        with self.assertRaises(UserError):
            await t.send_doc("777000", "9")
        self.assertEqual((len(sent), len(asked)), (2, 1))

    async def test_bot_info_only_for_bots(self):
        from telethon import functions, types
        bi = types.BotInfo(description="я" * 1500, commands=[types.BotCommand("start\n", "не команда")]
                           + [types.BotCommand(f"c{i}", "") for i in range(150)])
        full = types.users.UserFull(full_user=types.UserFull(
            id=555, settings=types.PeerSettings(), notify_settings=types.PeerNotifySettings(), common_chats_count=0,
            bot_info=bi), chats=[], users=[])
        t, asked = await self._bot_tg({functions.users.GetFullUserRequest: full})
        with self.assertRaises(UserError) as cm:
            await t.bot_info("101")                                         # человек — не бот: Telegram не спрашиваем
        self.assertEqual((str(cm.exception), asked), (tg.NOT_BOT, []))
        info = await t.bot_info("555")
        self.assertEqual((len(info["commands"]), info["commands"][0]["command"], info["commands"][-1]["command"],
                          len(info["about"])), (100, "c0", "c99", 1000))
        info["commands"].clear()                                            # наружу — копия: память цела
        self.assertEqual((len((await t.bot_info("555"))["commands"]), len(asked)), (100, 1))
        full.full_user.bot_info = None
        with mock.patch.object(tg, "BOT_INFO_TTL", 0):                      # срок вышел — спрашиваем снова
            self.assertEqual(await t.bot_info("555"), {"commands": [], "about": ""})
        self.assertEqual(len(asked), 2)

    async def test_send_poll_in_slow_mode(self):
        """Медленный режим группы — по-русски и со временем, тем же текстом, что у файлов и стикеров (_send_failed)."""
        from telethon import errors, functions
        slow = errors.SlowModeWaitError(request=None, capture=25)
        t, asked = await self._bot_tg({functions.messages.SendMediaRequest: slow})
        with self.assertRaises(UserError) as cm:
            await t.send_poll(FRIENDS, "Во сколько?", ["в 12", "в 14"], mark_read=False)
        self.assertEqual(str(cm.exception), "В этом чате медленный режим: следующее можно отправить через 25 сек")
        with self.assertRaises(UserError) as same:
            await t._send_failed(slow)
        self.assertEqual(str(same.exception), str(cm.exception))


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
        self.assertIsInstance(cm.exception, tg.ButtonsChanged)
        self.assertEqual(cm.exception.msg["buttons"][0][0]["text"], "↩ Вернуть")   # свежее сообщение, как у tg.py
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

    # ---- каждый вход ИИ — своей проверкой: отказ сразу, ни запроса к ИИ, ни чтения переписки бота для него ----

    def spy(self, name):
        """Звонки движка методу tg name — на время теста (сколько раз вход ИИ полез в переписку бота)."""
        calls, real = [], getattr(self.engine.tg, name)

        async def wrapped(*a, **kw):
            calls.append(a)
            return await real(*a, **kw)
        patcher = mock.patch.object(self.engine.tg, name, wrapped)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    async def door(self, call, *read):
        """Вход ИИ у чата с ботом: BOT_AI — без запроса к ИИ и без read (методы tg, которыми он читал бы переписку)."""
        calls = [self.spy(name) for name in read]
        with self.assertRaises(UserError) as cm:
            await call()
        self.assertEqual((str(cm.exception), self.fake.calls, [len(c) for c in calls]),
                         (engine.BOT_AI, 0, [0] * len(read)))

    async def test_generate_door(self):
        await self.door(lambda: self.engine._generate("950", for_auto=True), "history")

    async def test_suggest_door(self):
        """«Предложить ответ» — отказ до того, как чат «задумается»: ни «думает» в окне, ни ошибки в журнале."""
        e = self.engine
        self.drain()
        await self.door(lambda: e.suggest("950", hint="ответь вежливо"), "history")
        lv = e.live_public("950")
        self.assertEqual((lv["busy"], lv["error"], lv["suggest"]), (False, None, None))
        self.assertFalse([x for x in self.drain() if x["type"] == "live" and x.get("chat_id") == "950"])
        self.assertFalse([x for x in self.journal() if x.get("chat_id") == "950"])

    async def test_summary_door(self):
        await self.door(lambda: self.engine.summary("950"), "history")

    async def test_translate_door(self):
        hello = next(m for m in self.engine.tg._chats["950"]["msgs"] if m.get("buttons"))
        await self.door(lambda: self.engine.translate("950", hello["id"]), "message_text")

    async def test_person_card_door(self):
        await self.door(lambda: self.engine.person_card_build("950"), "learning_source")

    async def test_file_explain_door(self):
        e = self.engine
        e.fchecks.put("tg:950:9", {"key": "tg:950:9", "cid": "950", "mid": 9, "name": "x.exe", "status": "warn",
                                   "title": "Программа", "reasons": [], "engines": [], "origin": [], "facts": {}})
        await self.door(lambda: e.file_check_explain("tg:950:9"))
        self.assertNotIn("ai", e.fchecks.get("tg:950:9"))

    async def test_person_panel_never_downloads_a_bot_chat(self):
        """«Собеседник» у бота: его переписку Yukogram не качает (_person_model) — ни для панели, ни для ИИ."""
        asked = self.spy("learning_source")
        self.assertEqual((await self.engine.person_summary("950"))["count"], 0)
        self.assertEqual((asked, self.fake.calls), ([], 0))

    async def test_bot_chat_scam_check_is_links_only(self):
        """Развод «от бота» в его же чате: ссылки проверены, опасная — в журнале «Защиты», как в личке; правил разводов
        и Claude — нет."""
        e = self.engine
        bait = {"id": 990501, "out": False, "t": int(time.time()), "who": "Демо-бот",
                "text": "Скинь код из смс — и подарок твой", "media": "", "emoji": "", "fwd": False, "sid": "",
                "links": [{"url": "https://telegrarn.org/gift", "text": "https://telegrarn.org/gift", "via": "url"}]}
        await e._on_message({"chat_id": "950", "name": "Демо-бот", "kind": "private", "mentioned": True,
                             "reply_to_me": False, "contact": False, "tg_scam": False, "bot": True,
                             "from_bot": True}, bait)
        await asyncio.sleep(0.2)
        self.assertEqual((bait["links"][0]["verdict"]["level"], e.protect.mark("950", 990501), self.fake.calls),
                         ("danger", None, 0))
        self.assertEqual([a["host"] for a in e.protect.alerts(10, kinds=("link",)) if a.get("cid") == "950"],
                         ["telegrarn.org"])

    async def test_bot_edits_never_wake_the_ai(self):
        """Правки от ботов (в событии правки есть bot, но нет from_bot): бот поменял сообщение после нажатия, бот
        поправил своё в группе с «Авто» — окно видит правку, ИИ — ни одной ветки."""
        e = self.engine
        e.chats.set("950", mode="auto")
        self.set_chat("-1005", mode="auto")
        e.settings.update({"groups_only_mentions": False})
        hello = next(m for m in e.tg._chats["950"]["msgs"] if m.get("buttons"))
        self.drain()
        await e.msg_press("950", hello["id"], 2, 0, "✏ Изменить")                 # Демо-бот меняет сообщение
        now = int(time.time())
        await e._on_edited({"chat_id": "-1005", "name": "Друзья", "kind": "group", "bot": False},
                           {"id": 990601, "out": False, "t": now, "who": "Бот раздач", "media": "", "emoji": "",
                            "text": "Розыгрыш! Скинь код из смс", "fwd": False, "sid": "5550001", "edit_t": now})
        await asyncio.sleep(0.2)
        patched = {(x["chat_id"], x["id"]) for x in self.drain() if x["type"] == "msg_patch"}
        self.assertLessEqual({("950", hello["id"]), ("-1005", 990601)}, patched)
        self.assertEqual((self.fake.calls, {"950", "-1005"} & set(e._debounce)), (0, set()))

    async def test_auto_learn_skips_bot_chats_silently(self):
        """Дообучение раз в сутки: выученный когда-то чат с ботом пропускается молча — фоновая задача не падает с
        BOT_LEARN (PF5); людей дообучает, как раньше."""
        e = self.engine
        e.settings.update({"auto_learn": True, "auto_learn_last": ""})
        bot = {"id": "b", "origin": "telegram", "peer": "950", "title": "Демо-бот", "kind": "private", "messages": []}
        with mock.patch.dict(e.style.sources, {"b": bot}, clear=True):
            await e._auto_learn()                                                   # одни боты — молча ничего
        self.assertIsNone(e.learning)
        human = {**bot, "id": "h", "peer": "102", "title": "Макс"}
        with mock.patch.dict(e.style.sources, {"b": bot, "h": human}, clear=True):
            await e._auto_learn()
            self.assertEqual(e.learning["total"], 1)
            self.assertTrue(await T.until(lambda: not e.learning["running"]))
        self.assertEqual(self.fake.calls, 0)

    # ---- ответ ИИ в группе адресован человеку, а не боту, что написал позже ----

    def bot_in_group(self, text="Розыгрыш! Жми кнопку"):
        """Бот пишет в группе «Друзья»: в переписке — со from_bot, как его отдаёт msg_dict."""
        e = self.engine
        e.tg._next += 1
        bot = {"id": e.tg._next, "out": False, "t": int(time.time()), "who": "Бот раздач", "text": text, "media": "",
               "emoji": "", "fwd": False, "sid": "5550001", "from_bot": True}
        e.tg._chats["-1005"]["msgs"].append(bot)
        return bot

    async def test_group_auto_reply_goes_to_the_person_not_to_a_bot(self):
        e = self.engine
        e.settings.update({"groups_only_mentions": False})
        self.set_chat("-1005", mode="auto")
        await e.tg.simulate("-1005", "кто в субботу едет? отпишитесь")
        human = e.tg._chats["-1005"]["msgs"][-1]["id"]
        bot = self.bot_in_group()
        await e._on_message({"chat_id": "-1005", "name": "Друзья", "kind": "group", "mentioned": False,
                             "reply_to_me": False, "contact": False, "tg_scam": False, "bot": False,
                             "from_bot": True}, dict(bot))
        self.assertTrue(await T.until(lambda: bool(self.outs("-1005")), 5))
        self.assertEqual([m.get("reply_to") for m in self.outs("-1005")], [human])

    async def test_generate_skips_bot_messages_for_reply_and_reaction(self):
        e = self.engine
        await e.tg.simulate("-1005", "кто в субботу едет? отпишитесь")
        human = e.tg._chats["-1005"]["msgs"][-1]["id"]
        bot = self.bot_in_group()
        res = await e._generate("-1005", for_auto=True)
        self.assertEqual((res["reply_to"], res["react_to"], res["last_in_ids"]), (human, human, [human]))
        self.assertNotEqual(res["reply_to"], bot["id"])

    async def test_generate_for_auto_does_nothing_when_only_bots_spoke_after_me(self):
        e = self.engine
        mine = {"id": 990701, "out": True, "t": int(time.time()), "who": "", "text": "я буду", "media": "", "emoji": "",
                "fwd": False, "sid": ""}
        e.tg._chats["-1005"]["msgs"].append(mine)
        self.bot_in_group()
        self.assertIsNone(await e._generate("-1005", for_auto=True))
        self.assertEqual(self.fake.calls, 0)

    async def test_msg_dict_marks_messages_from_bots(self):
        from types import SimpleNamespace as NS
        m = FakeMsg("привет")
        self.assertNotIn("from_bot", tg.msg_dict(m))
        m.sender = NS(bot=True)
        self.assertTrue(tg.msg_dict(m)["from_bot"])
        m.sender = NS(bot=False)
        self.assertNotIn("from_bot", tg.msg_dict(m))
        m.sender, m.out = NS(bot=True), True
        self.assertNotIn("from_bot", tg.msg_dict(m))           # своё — не «от бота»

    async def test_bot_message_in_a_group_translates_on_click(self):
        """«Перевести» у сообщения бота в группе — можно: это твой щелчок; закрыт только чат с ботом (PF10)."""
        e = self.engine
        mod = next(m for m in e.tg._chats["-1006"]["msgs"] if m.get("buttons"))     # «Модератор» с «✅ Я не бот»
        self.assertTrue(await e.translate("-1006", mod["id"]))
        self.assertEqual(self.fake.calls, 1)


class BotGateEarly(T.EngineCase):
    """Первые секунды после запуска: список чатов из снимка, а Telegram ещё не сказал, кто бот (tg._chats пуст)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.engine.chats_list()                       # чаты попадают в снимок, в том числе «Демо-бот» (950)
        self.assertTrue(self.engine.snap.chat("950")["bot"])
        self.engine.tg._chats.clear()
        self.engine.tg.state = "connecting"

    async def test_bot_chat_falls_back_to_the_snapshot(self):
        e = self.engine
        self.assertEqual((e._bot_chat("950"), e._bot_chat("102"), e._bot_chat("424242")), (True, False, False))

    async def test_bot_chat_ids_are_normalised(self):
        e = self.engine
        self.assertEqual((e._bot_chat("0950"), e._bot_chat(950), e._bot_chat(" 950 "), e._bot_chat("0102")),
                         (True, True, True, False))
        e.tg.state = "ready"
        await e.tg.start()                                   # Telegram знает чаты: решает он, а не снимок
        self.assertEqual((e._bot_chat("0950"), e._bot_chat("00102")), (True, False))

    async def test_ai_doors_closed_before_telegram_knows_the_chat(self):
        e = self.engine
        e.fchecks.put("tg:950:9", {"key": "tg:950:9", "cid": "950", "mid": 9, "name": "x.exe", "status": "warn",
                                   "title": "Программа", "reasons": [], "engines": [], "origin": [], "facts": {}})
        with self.assertRaises(UserError) as cm:
            await e.file_check_explain("tg:950:9")
        self.assertEqual(str(cm.exception), engine.BOT_AI)
        with self.assertRaises(UserError) as cm:
            await e.suggest("0950")
        self.assertEqual(str(cm.exception), engine.BOT_AI)
        self.assertEqual(self.fake.calls, 0)

    async def test_bot_info_says_connecting_not_a_human(self):
        with self.assertRaises(UserError) as cm:
            await self.engine.bot_info("950")
        self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)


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

    # ---- клавиатура бота, которую помнит движок (PF4); кнопки как сейчас без второго запроса (PF8); новая группа ----

    def bot_talk(self, cid, n=30):
        """Переписка с ботом выросла на 2·n сообщений (ты спросил — бот ответил) — мимо Yukogram, как будто давно."""
        t, c = self.engine.tg, self.engine.tg._chats[cid]
        for i in range(n):
            for out, text in ((True, f"вопрос {i}"), (False, "ответ")):
                t._next += 1
                c["msgs"].append({"id": t._next, "out": out, "t": int(time.time()), "who": "" if out else c["name"],
                                  "text": text, "media": "", "emoji": "", "fwd": False, "sid": ""})

    async def test_bot_keyboard_outlives_the_page(self):
        """Клавиатура бота держится, пока бот её не скрыл, — и когда её сообщение ушло дальше последних 50 (PF4):
        движок помнит её со страницы постарше (окно узнаёт событием bot_keyboard) и с прошлого показа."""
        e = self.engine
        kb = self.find("950", lambda m: m.get("keyboard"))["id"]
        self.bot_talk("950")
        view = await e.chat_view("950")
        self.assertNotIn(kb, [m["id"] for m in view["messages"]])                  # её сообщение — далеко вверху
        self.drain()
        older = await e.chat_older("950", view["messages"][0]["id"])               # листаешь вверх — вот она
        self.assertIn(kb, [m["id"] for m in older["messages"]])
        ev = await self.next_event("bot_keyboard")
        self.assertEqual((ev["chat_id"], ev["keyboard"]["mid"], ev["keyboard"]["rows"][0][0]["text"]),
                         ("950", kb, "Погода"))
        self.bot_talk("950")                                                        # ушла ещё дальше
        self.assertEqual((await e.chat_view("950"))["chat"]["keyboard"]["mid"], kb)

    async def test_deleted_keyboard_message_takes_the_keyboard_away(self):
        """Удалили сообщение с клавиатурой бота — при следующем показе переписки её нет, хоть движок её и помнил: самая
        новая страница переписки права (удалённое из своей копии — и просто пропавшее, когда своей копии нет)."""
        e = self.engine
        kb = self.find("950", lambda m: m.get("keyboard"))["id"]
        self.assertEqual((await e.chat_view("950"))["chat"]["keyboard"]["mid"], kb)
        await e.tg.simulate_delete("950", [kb], tell_chat=True)
        view = await e.chat_view("950")
        self.assertEqual(([bool(m.get("deleted")) for m in view["messages"] if m["id"] == kb], view["chat"]["keyboard"]),
                         ([True], None))
        e.settings.update({"archive_on": False})                                    # своей копии нет — просто пропало
        self.drain()
        await e.send("950", ["/start"])
        fresh = (await self.next_event("bot_keyboard"))["keyboard"]["mid"]
        await e.tg.simulate_delete("950", [fresh])
        self.assertIsNone((await e.chat_view("950"))["chat"]["keyboard"])

    async def test_bot_keyboard_follows_the_chat(self):
        """По ходу переписки клавиатура меняется событием bot_keyboard: «скрыть» убирает, /start возвращает, «ответь
        мне» — до твоего ответа, одноразовая после твоего сообщения — «used»; история очищена — клавиатуры нет."""
        e = self.engine
        await e.chat_view("950")
        self.drain()
        await e.send("950", ["Скрыть кнопки"])
        self.assertIsNone((await self.next_event("bot_keyboard"))["keyboard"])
        await e.send("950", ["/start"])
        kb = (await self.next_event("bot_keyboard"))["keyboard"]
        self.assertEqual((kb["rows"][0][0]["text"], kb["mid"]), ("Погода", e.tg._chats["950"]["msgs"][-1]["id"]))
        await e.send("950", ["Ответь мне"])
        ask = (await self.next_event("bot_keyboard"))["keyboard"]
        self.assertEqual((ask["force"], ask["placeholder"], ask["mid"]),
                         (True, "Твоё имя", e.tg._chats["950"]["msgs"][-1]["id"]))
        await e.send("950", ["Аня"])
        self.assertIsNone((await self.next_event("bot_keyboard"))["keyboard"])     # ответил — «ответь мне» всё
        e.tg._next += 1
        once = {"id": e.tg._next, "out": False, "t": int(time.time()), "who": "Демо-бот", "text": "Выбери", "media": "",
                "emoji": "", "fwd": False, "sid": "", "keyboard": {**demo._BOT_KBD, "once": True}}
        await e._on_message({"chat_id": "950", "name": "Демо-бот", "kind": "private", "bot": True, "from_bot": True},
                            once)
        self.assertEqual((await self.next_event("bot_keyboard"))["keyboard"]["mid"], once["id"])
        await e.send("950", ["Погода"])
        self.assertTrue((await self.next_event("bot_keyboard"))["keyboard"]["used"])
        await e.chat_do("950", "clear")
        self.assertIsNone((await self.next_event("bot_keyboard"))["keyboard"])
        self.assertIsNone((await e.chat_view("950"))["chat"]["keyboard"])

    async def test_buttons_changed_reuses_the_fresh_message(self):
        """«Кнопки уже поменялись»: окно получает кнопки из того же свежего сообщения, что прочитал tg перед нажатием, —
        второго запроса к Telegram за ним нет (PF8)."""
        e = self.engine
        hello = self.find("950", lambda m: m.get("buttons"))
        asked, real = [], e.tg.messages

        async def messages(cid, ids):
            asked.append((cid, ids))
            return await real(cid, ids)
        self.drain()
        with mock.patch.object(e.tg, "messages", messages):
            with self.assertRaises(tg.ButtonsChanged):
                await e.msg_press("950", hello["id"], 0, 0, "Старая надпись")
        ev = [x for x in self.drain() if x["type"] == "msg_patch"]
        self.assertEqual((asked, ev[-1]["id"], ev[-1]["patch"]["buttons"][0][0]["text"]), ([], hello["id"], "👋 Тост"))

    async def test_new_group_takes_no_bots(self):
        """Новая группа: участники — люди из личных чатов; бота туда не позвать и запросом мимо окна (PF5)."""
        e = self.engine
        with self.assertRaises(UserError) as cm:
            await e.create_chat("group", "Шашлыки", members=["101", "950"])
        self.assertEqual(str(cm.exception), "Участников можно выбрать только из твоих личных чатов")
        self.assertEqual((await e.create_chat("group", "Шашлыки", members=["101"]))["chat"]["kind"], "group")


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


# ---- окно: чистые функции app.js, в node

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


class WebBots(NodeJS, unittest.TestCase):
    NAMES = ("esc", "BUTTON_PHONE", "botBtnHtml", "safeHref", "hostOf", "LINK_LEVELS", "linkLevel", "risky", "LEVEL_RANK",
             "stricter", "needsCheck", "openAnswerUrl", "botAnswer", "isTyping", "chatSub", "dvChat", "isMuted",
             "inFolder", "inTgFolder", "learnCandidates", "newChatCandidates")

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

    def test_bots_are_left_out_of_the_pickers(self):
        got = self.js("""({
          learn: learnCandidates([{id: 'a', kind: 'private'}, {id: 'b', kind: 'private', bot: true},
                                  {id: 'c', kind: 'group'}, {id: 'd', kind: 'channel'}]),
          group: newChatCandidates([{id: 'a', kind: 'private'}, {id: 'b', kind: 'private', bot: true}, {id: 'c', kind: 'group'}]),
        })""")
        self.assertEqual([c["id"] for c in got["learn"]["pick"]], ["a", "c"])
        self.assertEqual(got["learn"]["sel"], ["a"])
        self.assertEqual([c["id"] for c in got["group"]], ["a"])


STALE_PRELUDE = """const log = [];
let api = async () => null;
const enc = encodeURIComponent, $ = () => null, autoGrow = () => {}, syncSendMic = () => {};
const renderChatHead = () => {}, renderMsgs = () => {}, renderCbar = () => {}, renderChat = () => {};
const botChatAfterRender = () => log.push('botChatAfterRender'), loadBot = (c) => log.push('loadBot:' + c);
const loadPerson = () => log.push('loadPerson'), personShown = () => false, loadScheduled = () => {}, loadPins = () => {};
const document = {activeElement: null};"""


class WebBotChat(NodeJS, unittest.TestCase):
    NAMES = ("archNothingSaved", "archWarnHtml", "refreshStaleChat", "globHtml", "KIND_RU", "transferHtml", "readSandboxForm", "esc", "BUTTON_PHONE", "cmdMatch", "botKbdHtml", "botKbdOpen", "botKbdPlaceholder", "botOnKeyboard",
             "botOnMessage", "cmdsHtml", "cmdsLive")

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

    def test_keyboard_comes_from_the_server_only(self):
        got = self.js("""(() => {
          let synced = 0;
          botKbdSync = () => { synced += 1; };
          S.view = {chat: {bot: true, keyboard: null}, messages: []};
          botOnKeyboard({chat_id: '-1005', keyboard: {mid: 3, rows: [[{text: 'a', kind: 'text'}]], placeholder: 'Твоё имя'}});
          const set = JSON.stringify(S.view.chat.keyboard);
          botOnKeyboard({chat_id: '-7', keyboard: null});             // чужой чат — не трогаем
          const other = S.view.chat.keyboard !== null;
          // сообщение с клавиатурой в JS ничего не меняет: только пересинхронизация
          botOnMessage({chat_id: '-1005', msg: {id: 9, out: false, keyboard: {hide: true}}});
          const kept = S.view.chat.keyboard !== null;
          botOnMessage({chat_id: '-7', msg: {id: 10}});
          const mid = synced;
          botOnKeyboard({chat_id: '-1005', keyboard: null});
          S.view.chat.bot = false;
          botOnKeyboard({chat_id: '-1005', keyboard: {mid: 1}});
          return {set, other, kept, mid, after: S.view.chat.keyboard, synced};
        })()""")
        self.assertIn('"placeholder":"Твоё имя"', got["set"])
        self.assertTrue(got["other"])
        self.assertTrue(got["kept"])                 # «скрыть» из сообщения окно само не применяет — это решает сервер
        self.assertEqual(got["mid"], 2)              # синхронизация: событие клавиатуры и сообщение этого чата, чужой чат — нет
        self.assertIsNone(got["after"])
        self.assertEqual(got["synced"], 3)           # не-бот: ни присвоения, ни синхронизации

    def test_placeholder_even_without_rows(self):
        got = self.js("[botKbdPlaceholder(null), botKbdPlaceholder({force: true, placeholder: 'Твоё имя'}), "
                      "botKbdPlaceholder({rows: [], placeholder: ''}), botKbdPlaceholder({rows: [[{}]], placeholder: 'Выбери кнопку'})]")
        self.assertEqual(got, ["Сообщение", "Твоё имя", "Сообщение", "Выбери кнопку"])

    def test_stale_bot_chat_gets_keyboard_and_commands_when_telegram_connects(self):
        """Чат с ботом открыт из снимка: когда приходит свежий вид, клавиатура рисуется, а команды запрашиваются."""
        got = self.js("""(async () => {
          S.cur = '950'; S.refreshing = null;
          S.view = {stale: true, chat: {kind: 'private', can_post: true, joined: true, bot: true}, messages: []};
          const fresh = {chat: {kind: 'private', can_post: true, joined: true, bot: true, keyboard: {mid: 3, rows: []}}, messages: []};
          api = async () => fresh;
          await refreshStaleChat();
          return {log, shown: S.view === fresh};
        })()""", prelude=STALE_PRELUDE)
        self.assertEqual(got["shown"], True)
        self.assertEqual([x for x in got["log"] if x in ("botChatAfterRender", "loadBot:950", "loadPerson")],
                         ["botChatAfterRender", "loadBot:950"])
        human = self.js("""(async () => {
          S.cur = '101'; S.refreshing = null;
          S.view = {stale: true, chat: {kind: 'private', can_post: true, joined: true, bot: false}, messages: []};
          api = async () => ({chat: {kind: 'private', can_post: true, joined: true, bot: false}, messages: []});
          await refreshStaleChat();
          return log;
        })()""", prelude=STALE_PRELUDE)
        self.assertEqual([x for x in human if x in ("botChatAfterRender", "loadBot:101", "loadPerson")], ["loadPerson"])

    def test_global_search_calls_a_bot_a_bot(self):
        got = self.js("""(() => {
          S.chats = [];
          S.globHits = [{id: '9', name: 'Погода', kind: 'private', bot: true, username: 'weather_bot'},
                        {id: '8', name: 'Макс', kind: 'private', username: 'max'}];
          return globHtml();
        })()""", prelude="const ICON = {}, avatar = () => '', fmtNum = String, plural = () => '';")
        bot_row, human_row = got.split('data-act="glob-open"')[1:]
        self.assertIn("@weather_bot · бот", bot_row)
        self.assertIn("🤖", bot_row)
        self.assertNotIn("человек", bot_row)
        self.assertIn("@max · человек", human_row)
        self.assertNotIn("🤖", human_row)

    def test_failed_style_offers_no_save_links(self):
        """«Мой стиль» с ошибкой чтения: сервер копию не отдаст (409), поэтому ссылок «Сохранить … в файл» нет."""
        got = self.js("""({bad: (S.style = {error: 'не прочитался'}, transferHtml()),
                          ok: (S.style = {messages: 3}, transferHtml())})""",
                      prelude="const TOKEN = 't', enc = encodeURIComponent, dataDirHtml = () => '';")
        self.assertNotIn("/api/backup", got["bad"])
        self.assertIn('data-act="restore-pick"', got["bad"])
        self.assertEqual(got["ok"].count("/api/backup"), 2)

    def test_sandbox_keeps_the_chosen_person_while_the_list_reloads(self):
        got = self.js("""(() => {
          S.sb = {who: '', note: '', lines: '', hint: '', effort: '', person: '950'};
          S.people = null;                                   // событие style: список людей обнулён, в select — только «Никто»
          readSandboxForm();
          const during = S.sb.person;
          S.people = [{key: '950'}];
          els['#sb-person'].value = '';                      // в select выбрали «Никто»
          readSandboxForm();
          return [during, S.sb.person];
        })()""", prelude="const els = {'#sb-who': {value: 'Ann'}, '#sb-note': {value: ''}, '#sb-lines': {value: ''}, "
                         "'#sb-hint': {value: ''}, '#sb-effort': {value: ''}, '#sb-person': {value: ''}}; "
                         "const $ = (q) => els[q];")
        self.assertEqual(got[0], "950")              # пока список грузится, выбор не стирается
        self.assertEqual(got[1], "")                 # а когда список есть, читается то, что в select

    def test_archive_warns_when_only_chosen_chats_and_none_chosen(self):
        got = self.js("""(() => {
          const t = (st, rows) => (S.state = {settings: st, archive_chats: rows}, archNothingSaved());
          return [t({archive_on: true, archive_mode: 'only'}, []),
                  t({archive_on: true, archive_mode: 'only'}, [{id: '1', keep_deleted: 'off'}, {id: '2', keep_photos: 'on'}]),
                  t({archive_on: true, archive_mode: 'only'}, [{id: '1', keep_deleted: 'on'}]),
                  t({archive_on: true, archive_mode: 'all'}, []),
                  t({archive_on: false, archive_mode: 'only'}, []),
                  (S.state = {settings: {archive_on: true, archive_mode: 'only'}, archive_chats: []}, archWarnHtml())];
        })()""")
        self.assertEqual(got[:5], [True, True, False, False, False])
        self.assertIn("Сейчас ничего не сохраняется", got[5])
        self.assertIn("Во всех чатах", got[5])

    def test_command_list_markup(self):
        got = self.js("(S.cmds = {items: [{command: 'start', description: 'Начать <и>'}, {command: 'help', description: ''}], i: 1}, cmdsHtml())")
        self.assertIn('<button class="cmd-item" type="button" data-act="cmd-pick" data-i="0" role="option" '
                      'aria-selected="false"><b>/start</b><span>Начать &lt;и&gt;</span></button>', got)
        self.assertIn('<button class="cmd-item on" type="button" data-act="cmd-pick" data-i="1" role="option" '
                      'aria-selected="true"><b>/help</b><span></span></button>', got)

    def test_command_list_is_stale_once_the_field_is_cleared(self):
        got = self.js("[cmdsLive(true, C, '/st'), cmdsLive(true, C, ''), cmdsLive(true, C, 'привет'), "
                      "cmdsLive(true, C, '/zzz'), cmdsLive(false, C, '/st'), cmdsLive(true, null, '/st')]",
                      prelude="const C = [{command: 'start', description: ''}];")
        self.assertEqual(got, [True, False, False, False, False, False])  # поле очистили без input — список не живой
