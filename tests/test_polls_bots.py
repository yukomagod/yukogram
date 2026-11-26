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
