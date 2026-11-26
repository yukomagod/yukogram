"""Действия с сообщениями как в Telegram: ответы, пересланные, правка, удаление, пересылка, закреп, реакции.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_messages.py -v
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon
from test_protect import FakeMsg  # noqa: E402 — только то, что читает tg.msg_dict

from yukogram import demo, tg  # noqa: E402
from yukogram.archive import Archive  # noqa: E402
from yukogram.config import UserError  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


class MsgDictFields(unittest.TestCase):
    def test_reply_forward_pin_reactions(self):
        from telethon import types
        m = FakeMsg("иду")
        m.reply_to = types.MessageReplyHeader(reply_to_msg_id=5)
        m.pinned = True
        m.reactions = types.MessageReactions(results=[
            types.ReactionCount(reaction=types.ReactionEmoji("👍"), count=3, chosen_order=0),
            types.ReactionCount(reaction=types.ReactionEmoji("❤"), count=1),
            types.ReactionCount(reaction=types.ReactionCustomEmoji(document_id=9), count=2),  # свои эмодзи (Premium) — нет
            types.ReactionCount(reaction=types.ReactionPaid(), count=5)])                     # платные звёзды — нет
        m.fwd_from = types.MessageFwdHeader(date=NOW, from_id=types.PeerChannel(777))
        m.forward = SimpleNamespace(sender=None, chat=types.Channel(id=777, title="Читы и моды FREE", photo=None, date=None))
        d = tg.msg_dict(m)
        self.assertEqual((d["reply_to"], d["pinned"], d["fwd"], d["fwd_name"], d["my_reaction"]),
                         (5, True, True, "Читы и моды FREE", "👍"))
        self.assertEqual(d["reactions"], [{"e": "👍", "n": 3, "my": True}, {"e": "❤", "n": 1, "my": False}])
        hidden = FakeMsg("пересланное")
        hidden.fwd_from = types.MessageFwdHeader(date=NOW, from_name="Скрытый Человек")  # скрыл ссылку на себя
        self.assertEqual(tg.msg_dict(hidden)["fwd_name"], "Скрытый Человек")
        plain = tg.msg_dict(FakeMsg("привет"))
        for k in ("reply_to", "pinned", "fwd_name", "reactions", "my_reaction", "styled"):
            self.assertNotIn(k, plain)

    def test_topic_and_other_chat_replies_are_not_quotes(self):
        from telethon import types

        def with_header(header):
            m = FakeMsg("x")
            m.reply_to = header
            return tg.msg_dict(m)
        self.assertNotIn("reply_to", with_header(types.MessageReplyHeader(forum_topic=True, reply_to_msg_id=100)))
        self.assertEqual(with_header(types.MessageReplyHeader(forum_topic=True, reply_to_msg_id=120,
                                                              reply_to_top_id=100))["reply_to"], 120)  # ответ в теме
        self.assertNotIn("reply_to", with_header(types.MessageReplyHeader(reply_to_msg_id=5,
                                                                          reply_to_peer_id=types.PeerChannel(9))))
        self.assertNotIn("reply_to", with_header(types.MessageReplyStoryHeader(peer=types.PeerUser(5), story_id=3)))

    def test_reply_header_from_the_send_request(self):
        # своё сообщение, которое Telethon собрал из короткого ответа Telegram: «ответ на» у него — из запроса
        # (InputReplyToMessage); ответ в другой чат и на историю — по-прежнему не цитата
        from telethon import types

        def with_header(header):
            m = FakeMsg("в 7")
            m.reply_to = header
            return tg.msg_dict(m)
        self.assertEqual(with_header(types.InputReplyToMessage(reply_to_msg_id=7))["reply_to"], 7)
        self.assertNotIn("reply_to", with_header(types.InputReplyToMessage(
            reply_to_msg_id=7, reply_to_peer_id=types.InputPeerUser(102, 1))))
        self.assertNotIn("reply_to", with_header(types.InputReplyToStory(peer=types.InputPeerUser(5, 1), story_id=3)))

    def test_min_reactions_are_marked(self):
        from telethon import types
        m = FakeMsg("пост")
        m.reactions = types.MessageReactions(results=[
            types.ReactionCount(reaction=types.ReactionEmoji("👍"), count=7)], min=True)
        d = tg.msg_dict(m)
        self.assertEqual((d["reactions"], d["reactions_min"]), ([{"e": "👍", "n": 7, "my": False}], True))
        self.assertNotIn("my_reaction", d)                                   # какая твоя — Telegram не сказал
        m.reactions = types.MessageReactions(results=[
            types.ReactionCount(reaction=types.ReactionEmoji("👍"), count=7, chosen_order=0)])
        d = tg.msg_dict(m)
        self.assertEqual(d["my_reaction"], "👍")
        self.assertNotIn("reactions_min", d)

    def test_styled_edit_hide_and_broken_parts(self):
        from telethon import types
        m = FakeMsg("жирно")
        m.entities = [types.MessageEntityBold(offset=0, length=5)]
        m.edit_date, m.edit_hide = NOW, True                 # Telegram просит не показывать «изменено»
        d = tg.msg_dict(m)
        self.assertTrue(d["styled"])
        self.assertNotIn("edit_t", d)
        e = FakeMsg("поправил")
        e.edit_date = NOW
        self.assertEqual(tg.msg_dict(e)["edit_t"], int(NOW.timestamp()))
        auto = FakeMsg("http://a.example")
        auto.entities = [types.MessageEntityUrl(offset=0, length=16)]   # такие Telegram найдёт и в новом тексте
        self.assertNotIn("styled", tg.msg_dict(auto))

        class Odd(FakeMsg):
            @property
            def reactions(self):
                raise RuntimeError("odd")

            @property
            def forward(self):
                raise RuntimeError("odd")

            @property
            def reply_to(self):
                raise RuntimeError("odd")
        o = Odd("x")
        o.fwd_from = types.MessageFwdHeader(date=NOW)
        d = tg.msg_dict(o)
        self.assertEqual((d["text"], d["fwd"], d["fwd_name"]), ("x", True, ""))
        self.assertNotIn("reactions", d)
        self.assertNotIn("reply_to", d)

    def test_msg_rights(self):
        from telethon import types
        full = {"delete_any": True, "pin": True, "noforwards": False}
        none = {"delete_any": False, "pin": False, "noforwards": False}
        self.assertEqual(tg.msg_rights(types.User(id=101, access_hash=1), "private"), full)
        basic = types.Chat(id=4, title="Работа", photo=None, participants_count=3, date=None, version=1, noforwards=True)
        self.assertEqual(tg.msg_rights(basic, "group"), {"delete_any": False, "pin": True, "noforwards": True})
        banned = types.ChatBannedRights(until_date=None, pin_messages=True)
        sg = types.Channel(id=2, title="Дота", photo=None, date=None, megagroup=True, default_banned_rights=banned)
        self.assertFalse(tg.msg_rights(sg, "group")["pin"])                    # участникам закреплять нельзя
        sg2 = types.Channel(id=2, title="Дота", photo=None, date=None, megagroup=True, default_banned_rights=banned,
                            admin_rights=types.ChatAdminRights(delete_messages=True, pin_messages=True))
        self.assertEqual(tg.msg_rights(sg2, "group"), full)
        news = types.Channel(id=1, title="Новости", photo=None, date=None, broadcast=True)
        self.assertEqual(tg.msg_rights(news, "channel"), none)
        editor = types.Channel(id=1, title="Новости", photo=None, date=None, broadcast=True,
                               admin_rights=types.ChatAdminRights(edit_messages=True))
        self.assertTrue(tg.msg_rights(editor, "channel")["pin"])               # в канале закрепляет тот, кто правит посты
        self.assertEqual(tg.msg_rights(None, "group"), none)                   # ничего не знаем — ничего и не можем
        self.assertEqual(tg.msg_rights(None, "private"), full)
        own = types.Channel(id=3, title="Мой", photo=None, date=None, megagroup=True, creator=True)
        self.assertEqual(tg.msg_rights(own, "group"), full)


class TgMessages(TgCase):
    def msg(self, mid, text="", out=False, peer=None, **kw):
        from telethon import types
        return types.Message(id=mid, peer_id=peer or types.PeerUser(101), date=NOW, message=text, out=out, **kw)

    def store(self, t, msgs):
        """Поддельный get_messages: по номерам (чужих нет — None, как у Telethon) и закреплённые по фильтру."""
        calls = []

        async def get_messages(peer, limit=None, ids=None, filter=None, **kw):
            calls.append({"peer": peer, "limit": limit, "ids": ids, "filter": filter})
            if ids is not None:
                return [next((m for m in msgs if m.id == i), None) for i in ids]
            return [m for m in msgs if filter is None or m.pinned][:limit]
        t.client.get_messages = get_messages
        return calls

    def upd(self, *updates):
        from telethon import types
        return types.Updates(updates=list(updates), users=[], chats=[], date=NOW, seq=0)

    async def test_messages_by_ids_and_rights(self):
        from telethon import types
        t, asked = await self._tg()
        calls = self.store(t, [self.msg(5, "привет"), self.msg(6, "как ты", out=True)])
        got = await t.messages("101", [5, 6, 7])
        self.assertEqual([(m["id"], m["out"], m["text"]) for m in got], [(5, False, "привет"), (6, True, "как ты")])
        self.assertEqual((calls[-1]["ids"], calls[-1]["peer"]), ([5, 6, 7], types.InputPeerUser(101, 1)))
        self.assertEqual(t.rights("101"), {"delete_any": True, "pin": True, "noforwards": False})
        self.assertEqual(t.rights("-4"), {"delete_any": False, "pin": True, "noforwards": False})
        self.assertEqual(t.rights("-1001000000001"), {"delete_any": False, "pin": False, "noforwards": False})
        self.assertEqual(t.rights("-999"), {"delete_any": False, "pin": False, "noforwards": False})  # незнакомая группа
        with self.assertRaises(UserError):
            await t.messages("777000", [1])
        self.assertEqual(len(calls), 1)
        self.assertEqual(asked, [])

    async def test_edit_sends_plain_text_and_reads_the_result(self):
        from telethon import errors, functions, types
        edited = self.msg(6, "новый текст", out=True, edit_date=NOW)
        t, asked = await self._tg({functions.messages.EditMessageRequest: self.upd(
            types.UpdateEditMessage(message=edited, pts=1, pts_count=1))})
        d = await t.edit_message("101", 6, "новый текст")
        req = asked[-1]
        self.assertEqual((req.peer, req.id, req.message, req.entities, req.no_webpage),
                         (types.InputPeerUser(101, 1), 6, "новый текст", None, None))
        self.assertEqual((d["id"], d["text"], d["edit_t"]), (6, "новый текст", int(NOW.timestamp())))
        t.client.replies[functions.messages.EditMessageRequest] = self.upd()
        self.assertIsNone(await t.edit_message("101", 6, "ещё"))              # не вернул сообщение — соберёт движок
        for err, text in ((errors.MessageEditTimeExpiredError(request=None),
                           "Это сообщение уже не изменить: Telegram даёт менять сообщения 48 часов"),
                          (errors.MessageNotModifiedError(request=None), "Текст не изменился"),
                          (errors.MessageAuthorRequiredError(request=None), "Изменить можно только своё сообщение")):
            t.client.replies[functions.messages.EditMessageRequest] = err
            with self.assertRaises(UserError) as cm:
                await t.edit_message("101", 6, "ещё")
            self.assertEqual(str(cm.exception), text)
        t.client.replies[functions.messages.EditMessageRequest] = errors.FloodWaitError(request=None, capture=17)
        with self.assertRaises(tg.FloodWait) as cm:
            await t.edit_message("101", 6, "ещё")
        self.assertEqual(cm.exception.seconds, 17)

    async def test_delete_by_chat_type(self):
        from telethon import functions, types
        done = types.messages.AffectedMessages(pts=1, pts_count=1)
        t, asked = await self._tg({functions.messages.DeleteMessagesRequest: done,
                                   functions.channels.DeleteMessagesRequest: done})
        await t.delete_messages("101", [5, 6], revoke=True)
        self.assertEqual((type(asked[-1]), asked[-1].id, asked[-1].revoke),
                         (functions.messages.DeleteMessagesRequest, [5, 6], True))
        await t.delete_messages("-4", [7], revoke=False)
        self.assertFalse(asked[-1].revoke)
        await t.delete_messages("-1001000000002", [8], revoke=False)         # супергруппа — всегда у всех
        self.assertEqual((type(asked[-1]), asked[-1].channel, asked[-1].id),
                         (functions.channels.DeleteMessagesRequest, types.InputChannel(1000000002, 2), [8]))
        n = len(asked)
        for call in (t.delete_messages("777000", [1], True), t.delete_messages("-77", [1], True)):
            with self.assertRaises(UserError):                               # служебный чат, неизвестная группа
                await call
        self.assertEqual(len(asked), n)

    async def test_forward_request_and_result(self):
        from telethon import errors, functions, types
        fwd = self.msg(900, "в субботу у Лены", out=True, peer=types.PeerUser(102),
                       fwd_from=types.MessageFwdHeader(date=NOW, from_name="Аня"))
        t, asked = await self._tg({functions.messages.ForwardMessagesRequest: self.upd(
            types.UpdateMessageID(id=900, random_id=1), types.UpdateNewMessage(message=fwd, pts=1, pts_count=1))})
        got = await t.forward_messages("101", [5], "102", drop_author=False)
        req = asked[-1]
        self.assertEqual((req.from_peer, req.id, req.to_peer, bool(req.drop_author), len(req.random_id)),
                         (types.InputPeerUser(101, 1), [5], types.InputPeerUser(102, 1), False, 1))
        self.assertEqual([(m["id"], m["out"], m["fwd"], m["fwd_name"]) for m in got], [(900, True, True, "Аня")])
        await t.forward_messages("101", [5, 6], "-4", drop_author=True)
        self.assertTrue(asked[-1].drop_author)
        t.client.replies[functions.messages.ForwardMessagesRequest] = errors.ChatForwardsRestrictedError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.forward_messages("-4", [5], "102")
        self.assertEqual(str(cm.exception), "В этом чате запрещено пересылать сообщения — так решили его админы")

    async def test_slow_mode_is_said_in_russian(self):
        """Медленный режим группы у любого действия через _run — по-русски и со временем: код SLOWMODE_WAIT_N Telethon
        узнаёт по шаблону, и таблицы кодов его не находят. Причина — прежняя ошибка Telethon; это не «подожди» Telegram
        для всего аккаунта (FloodWait)."""
        from telethon import errors, functions
        t, asked = await self._tg({functions.messages.ForwardMessagesRequest:
                                   errors.SlowModeWaitError(request=None, capture=25)})
        with self.assertRaises(UserError) as cm:
            await t.forward_messages("101", [5], "-1001000000002")
        self.assertEqual((str(cm.exception), type(cm.exception.__cause__), isinstance(cm.exception, tg.FloodWait)),
                         ("В этом чате медленный режим: следующее можно отправить через 25 сек",
                          errors.SlowModeWaitError, False))

    async def test_slow_mode_on_a_text_message_too(self):
        """Обычный текст (send, у него свои отказы) — тем же русским текстом, что действия через _run и файлы."""
        from telethon import errors
        t, _ = await self._tg()

        async def send_message(peer, text, **kw):
            raise errors.SlowModeWaitError(request=None, capture=25)
        t.client.send_message = send_message
        with self.assertRaises(UserError) as cm:
            await t.send("-1001000000002", ["ещё одно"], mark_read=False)
        self.assertEqual((str(cm.exception), type(cm.exception.__cause__), isinstance(cm.exception, tg.FloodWait)),
                         ("В этом чате медленный режим: следующее можно отправить через 25 сек",
                          errors.SlowModeWaitError, False))

    async def test_pin_unpin_and_pinned_list(self):
        from telethon import functions, types
        left = [types.messages.AffectedHistory(pts=1, pts_count=1, offset=3),
                types.messages.AffectedHistory(pts=2, pts_count=1, offset=0)]
        t, asked = await self._tg({functions.messages.UpdatePinnedMessageRequest: self.upd(),
                                   functions.messages.UnpinAllMessagesRequest: lambda r: left.pop(0)})
        await t.pin("101", 5, notify=False, both=False)
        r = asked[-1]
        self.assertEqual((r.peer, r.id, bool(r.silent), bool(r.unpin), bool(r.pm_oneside)),
                         (types.InputPeerUser(101, 1), 5, True, False, True))
        await t.pin("-4", 7, notify=True, both=False)                        # «только у себя» бывает лишь в личке
        self.assertEqual((bool(asked[-1].silent), bool(asked[-1].pm_oneside)), (False, False))
        await t.unpin("-4", 7)
        self.assertEqual((asked[-1].id, bool(asked[-1].unpin)), (7, True))
        await t.unpin("-4")                                                  # все сразу: Telegram открепляет кусками
        self.assertEqual(sum(isinstance(x, functions.messages.UnpinAllMessagesRequest) for x in asked), 2)
        calls = self.store(t, [self.msg(9, "новое", pinned=True), self.msg(8, "так"), self.msg(3, "старое", pinned=True)])
        self.assertEqual([m["id"] for m in await t.pinned("101")], [9, 3])
        self.assertEqual((calls[-1]["limit"], type(calls[-1]["filter"])), (20, types.InputMessagesFilterPinned))

    async def test_set_and_remove_reaction(self):
        from telethon import errors, functions, types
        rs = types.MessageReactions(results=[types.ReactionCount(reaction=types.ReactionEmoji("🔥"), count=2,
                                                                 chosen_order=1)])
        t, asked = await self._tg({functions.messages.SendReactionRequest: self.upd(
            types.UpdateMessageReactions(peer=types.PeerUser(101), msg_id=5, reactions=rs))})
        self.assertEqual(await t.set_reaction("101", 5, "🔥"), ([{"e": "🔥", "n": 2, "my": True}], "🔥"))
        self.assertEqual((asked[-1].msg_id, asked[-1].reaction), (5, [types.ReactionEmoji(emoticon="🔥")]))
        t.client.replies[functions.messages.SendReactionRequest] = self.upd()
        self.assertIsNone(await t.set_reaction("101", 5, ""))
        self.assertEqual(asked[-1].reaction, [])                             # пустой список — снять свою
        t.client.replies[functions.messages.SendReactionRequest] = errors.ReactionInvalidError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.set_reaction("-4", 5, "🤡")
        self.assertEqual(str(cm.exception), "В этом чате такую реакцию поставить нельзя")

    async def test_same_reaction_and_unknown_message_number(self):
        from telethon import errors, functions
        t, _ = await self._tg({functions.messages.SendReactionRequest: errors.MessageNotModifiedError(request=None),
                               functions.messages.EditMessageRequest: errors.MsgIdInvalidError(request=None)})
        self.assertIsNone(await t.set_reaction("101", 5, "👍"))              # такая уже стоит — ничего не поменялось
        with self.assertRaises(UserError) as cm:
            await t.edit_message("101", 999, "x")
        self.assertEqual(str(cm.exception), "Telegram не нашёл это сообщение — может, его уже удалили")

    async def test_reactions_and_pins_from_the_phone(self):
        from telethon import types
        t, _ = await self._tg()
        seen = []
        t.on_reactions = lambda *a: seen.append(("r",) + a)
        t.on_pins = lambda *a: seen.append(("p",) + a)
        min_rs = types.MessageReactions(results=[types.ReactionCount(reaction=types.ReactionEmoji("👍"), count=4)],
                                        min=True)
        await t._on_reactions(types.UpdateMessageReactions(peer=types.PeerChannel(1000000002), msg_id=7, reactions=min_rs))
        await t._on_pins(types.UpdatePinnedChannelMessages(channel_id=1000000002, messages=[3, 4], pts=1, pts_count=2,
                                                           pinned=True))
        await t._on_pins(types.UpdatePinnedMessages(peer=types.PeerUser(101), messages=[5], pts=1, pts_count=1))
        await t._on_reactions(types.UpdateMessageReactions(peer=types.PeerUser(777000), msg_id=1, reactions=min_rs))
        self.assertEqual(seen, [("r", "-1001000000002", 7, [{"e": "👍", "n": 4, "my": False}], "", True),
                                ("p", "-1001000000002", [3, 4], True), ("p", "101", [5], False)])  # служебного нет

    async def test_sent_text_reply_has_its_quote(self):
        # в личке Telegram отвечает на отправку коротко (UpdateShortSentMessage), и сообщение Telethon собирает сам:
        # «ответ на» у него — InputReplyToMessage из запроса. Отправляет настоящий send_message Telethon
        from telethon import types
        from telethon._updates import EntityCache
        from telethon.client.buttons import ButtonMethods
        from telethon.client.messageparse import MessageParseMethods
        from telethon.client.messages import MessageMethods
        from telethon.client.users import UserMethods
        t, _ = await self._tg()
        requests = []

        class Telethon(MessageMethods, MessageParseMethods, ButtonMethods, UserMethods):
            _self_id, _mb_entity_cache, _parse_mode = 1, EntityCache(), None

            async def get_input_entity(self, peer):
                return peer

            async def __call__(self, request):                             # «Telegram» отвечает коротко
                requests.append(request)
                return types.UpdateShortSentMessage(id=900 + len(requests), pts=1, pts_count=1, date=NOW, out=True)
        t.client.send_message = Telethon().send_message
        got = await t.send("101", ["в 7", "у входа"], mark_read=False, reply_to=7, pace={"gap": 0})
        self.assertEqual([type(r.reply_to).__name__ for r in requests], ["InputReplyToMessage", "NoneType"])
        self.assertEqual([(m["id"], m["out"], m["text"], m.get("reply_to")) for m in got],
                         [(901, True, "в 7", 7), (902, True, "у входа", None)])   # ответом — только первое

    async def test_edit_refreshes_the_chat_list(self):
        from telethon import functions, types
        edited = self.msg(6, "новый текст", out=True, edit_date=NOW)
        t, _ = await self._tg({functions.messages.EditMessageRequest: self.upd(
            types.UpdateEditMessage(message=edited, pts=1, pts_count=1))})
        self.assertGreater(t._dialogs_cache[0], 0)                            # список чатов только что загружен
        await t.edit_message("101", 6, "новый текст")
        self.assertEqual(t._dialogs_cache[0], 0.0)                            # под чатом — уже новый текст


class DemoMessages(T.EngineCase):
    def mid(self, cid, text):
        return next(m["id"] for m in self.engine.tg._chats[cid]["msgs"] if m["text"] == text)

    async def test_demo_chats_have_replies_forwards_reactions_pins(self):
        t = self.engine.tg
        msgs = {m["text"]: m for m in await t.history("-1005", 50)}
        self.assertEqual(msgs["аня не грусти, я буду точно"]["reply_to"],
                         self.mid("-1005", "я немного расстроилась, если честно, я же всё подготовила"))
        cheat = next(m for m in msgs.values() if m["media"] == "file")
        self.assertEqual((cheat["fwd"], cheat["fwd_name"]), (True, "Читы и моды FREE"))
        job = msgs["мне сегодня наконец ответили с новой работы, взяли!!"]
        self.assertEqual((job["reactions"], job["my_reaction"]),
                         ([{"e": "🔥", "n": 2, "my": False}, {"e": "❤", "n": 1, "my": True}], "❤"))
        self.assertEqual([m["text"] for m in await t.pinned("-1005")],
                         ["только давайте в этот раз никто не сольётся в последний момент, пожалуйста",
                          "народ, кто в субботу на шашлыки? я всё организую!!"])   # новые сверху
        self.assertEqual(next(m for m in await t.history("101", 50) if m["text"] == "в 7 вроде")["reply_to"],
                         self.mid("101", "напомни, во сколько у Кати др?"))
        self.assertEqual(t.rights("-1005"), {"delete_any": True, "pin": True, "noforwards": False})
        self.assertEqual(t.rights("-1004"), {"delete_any": False, "pin": False, "noforwards": True})
        self.assertEqual(t.rights("101"), {"delete_any": True, "pin": True, "noforwards": False})
        self.assertEqual(t.rights("-1001000000001"), {"delete_any": False, "pin": False, "noforwards": False})
        self.assertEqual([m["id"] for m in await t.messages("101", [2, 1, 999])], [2, 1])
        self.assertEqual(await t.messages("101", []), [])

    async def test_demo_sends_reply(self):
        t = self.engine.tg
        sent = await t.send("101", ["ответ", "и ещё"], reply_to=1)
        self.assertEqual([m.get("reply_to") for m in sent], [1, None])         # ответом — только первое, как в Telegram
        self.assertEqual((await t.send_doc("101", "900001", reply_to=2))["reply_to"], 2)

    async def test_demo_actions_record_calls(self):
        t = self.engine.tg
        mid = (await t.send("101", ["опечатка"]))[0]["id"]
        self.assertEqual((await t.edit_message("101", mid, "без опечатки"))["text"], "без опечатки")
        job = self.mid("-1005", "мне сегодня наконец ответили с новой работы, взяли!!")
        self.assertEqual(await t.set_reaction("-1005", job, "🔥"), ([{"e": "🔥", "n": 3, "my": True}], "🔥"))  # ❤ ушла
        got = await t.forward_messages("101", [mid], "102", drop_author=False)
        self.assertEqual((got[0]["out"], got[0]["fwd"], got[0]["fwd_name"], got[0]["text"]),
                         (True, True, "Ты (демо)", "без опечатки"))
        hidden = await t.forward_messages("101", [mid], "102", drop_author=True)
        self.assertEqual((hidden[0]["fwd"], hidden[0]["fwd_name"]), (False, ""))
        await t.pin("101", mid, notify=False, both=True)
        self.assertEqual([m["id"] for m in await t.pinned("101")], [mid])
        await t.unpin("101")
        self.assertEqual(await t.pinned("101"), [])
        await t.delete_messages("101", [mid], revoke=True)
        self.assertEqual(await t.messages("101", [mid]), [])
        self.assertEqual([c[0] for c in t.msg_calls], ["edit", "react", "forward", "forward", "pin", "unpin", "delete"])
        self.assertEqual(t.msg_calls[-1], ("delete", "101", [mid], True))
        self.assertEqual(t.chat_calls, [])                                    # действия с чатом — отдельно

    async def test_demo_refusals_and_flood(self):
        t = self.engine.tg
        work = self.mid("-1004", "принято")
        with self.assertRaises(UserError) as cm:
            await t.forward_messages("-1004", [work], "102")
        self.assertEqual(str(cm.exception), "В этом чате запрещено пересылать сообщения — так решили его админы")
        with self.assertRaises(UserError) as cm:
            await t.set_reaction("-1004", work, "👍")
        self.assertEqual(str(cm.exception), "В этом чате такую реакцию поставить нельзя")
        for call in (t.edit_message("777000", 1, "x"), t.delete_messages("777000", [1], False), t.pin("777000", 1)):
            with self.assertRaises(UserError):
                await call
        demo.CHAOS["flood_wait"] = 20
        with self.assertRaises(tg.FloodWait):
            await t.pin("101", 1)
        self.assertEqual([c[0] for c in t.msg_calls], ["forward", "react"])   # дошло до «Telegram» и получило отказ

    async def test_demo_phone_reaction_and_pin(self):
        t = self.engine.tg
        seen = []
        t.on_reactions = lambda *a: seen.append(("r",) + a)
        t.on_pins = lambda *a: seen.append(("p",) + a)
        mid = self.mid("102", "го в доту вечером")
        await t.simulate_reaction("102", mid, "👍")
        await t.simulate_pin("102", mid, True)
        self.assertEqual(seen, [("r", "102", mid, [{"e": "👍", "n": 1, "my": False}], "", False),
                                ("p", "102", [mid], True)])
        self.assertTrue((await t.messages("102", [mid]))[0]["pinned"])


class ArchiveColumns(unittest.TestCase):
    OLD = """CREATE TABLE msgs (chat TEXT NOT NULL, id INTEGER NOT NULL, t INTEGER NOT NULL,
        out INTEGER NOT NULL DEFAULT 0, who TEXT NOT NULL DEFAULT '', sid TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL DEFAULT '', media TEXT NOT NULL DEFAULT '', emoji TEXT NOT NULL DEFAULT '',
        fwd INTEGER NOT NULL DEFAULT 0, dur INTEGER NOT NULL DEFAULT 0, ttl INTEGER NOT NULL DEFAULT 0,
        deleted INTEGER NOT NULL DEFAULT 0, edits TEXT NOT NULL DEFAULT '', edited INTEGER NOT NULL DEFAULT 0,
        photo TEXT NOT NULL DEFAULT '', chat_name TEXT NOT NULL DEFAULT '', PRIMARY KEY (chat, id))"""

    def test_old_archive_gets_new_columns(self):
        d = Path(tempfile.mkdtemp(prefix="yukogram-arch-"))
        self.addCleanup(shutil.rmtree, d, True)
        db = sqlite3.connect(str(d / "archive.db"))
        db.execute(self.OLD)
        db.execute("INSERT INTO msgs (chat, id, t, text) VALUES ('555', 1, 1, 'старая запись')")
        db.commit()
        db.close()
        a = Archive(d / "archive.db", d / "media")
        old = a.get("555", 1)
        self.assertEqual((old["text"], old["reply_to"], old["fwd_name"]), ("старая запись", 0, ""))
        a.add("555", [{"id": 2, "t": 2, "text": "ответ", "reply_to": 1, "fwd": True, "fwd_name": "Аня"}])
        a.close()
        b = Archive(d / "archive.db", d / "media")                           # второй запуск — колонки уже есть
        self.addCleanup(b.close)
        row = b.delete(None, [2])[0]
        self.assertEqual((row["reply_to"], row["fwd_name"]), (1, "Аня"))
        from yukogram.engine import _archived_msg
        m = _archived_msg(row)
        self.assertEqual((m["reply_to"], m["fwd_name"], m["fwd"]), (1, "Аня", True))


class EngineMessages(T.EngineCase):
    def mid(self, cid, text):
        return next(m["id"] for m in self.engine.tg._chats[cid]["msgs"] if m["text"] == text)

    async def test_view_has_quotes_and_rights(self):
        e = self.engine
        view = await e.chat_view("-1005")
        msgs = {m["text"]: m for m in view["messages"]}
        self.assertEqual(msgs["аня не грусти, я буду точно"]["reply"], {
            "id": self.mid("-1005", "я немного расстроилась, если честно, я же всё подготовила"), "who": "Аня",
            "out": False, "text": "я немного расстроилась, если честно, я же всё подготовила", "media": "", "emoji": "",
            "deleted": False})
        self.assertEqual(view["chat"]["rights"], {"type": "basic", "delete_any": True, "pin": True, "noforwards": False})
        self.assertEqual((await e.chat_view("101"))["chat"]["rights"]["type"], "private")
        self.assertEqual((await e.chat_pins("-1005"))["pins"][0]["text"],
                         "только давайте в этот раз никто не сольётся в последний момент, пожалуйста")

    async def test_quotes_come_from_page_archive_then_one_request(self):
        e = self.engine
        asked, real = [], e.tg.messages

        async def counting(cid, ids):
            asked.append(list(ids))
            return await real(cid, ids)
        e.tg.messages = counting
        e.archive.add(self.CHAT, [{"id": 3, "t": 1, "text": "во сколько", "out": True}])   # своя копия его знает
        e.archive.delete(None, [3])                                                        # … и его потом удалили
        page = [{"id": 900, "t": 2, "text": "в 12", "reply_to": 3}, {"id": 901, "t": 3, "text": "го", "reply_to": 4},
                {"id": 902, "t": 4, "text": "ок", "reply_to": 5}, {"id": 903, "t": 5, "text": "да", "reply_to": 900}]
        await e._attach_quotes(self.CHAT, page)
        self.assertEqual((page[0]["reply"]["text"], page[0]["reply"]["deleted"]), ("во сколько", True))
        self.assertEqual(page[3]["reply"]["text"], "в 12")                                 # с той же страницы
        self.assertEqual(asked, [[4, 5]])                                                  # остальное — одним запросом
        self.assertEqual((page[1]["reply"]["text"], page[2]["reply"]["text"]), ("в 12", "ок"))

    async def test_live_reply_gets_quote_from_own_copy(self):
        e = self.engine
        await e.chat_view(self.CHAT)                                       # переписку открывали — своя копия её знает
        q = self.mid(self.CHAT, "ну что, заходишь?")
        self.drain()
        await e._on_message({"chat_id": self.CHAT, "name": "Макс", "kind": "private", "mentioned": False,
                             "reply_to_me": False, "contact": True, "tg_scam": False},
                            {"id": 990010, "out": False, "t": int(time.time()), "who": "Макс", "text": "ну?",
                             "media": "", "emoji": "", "fwd": False, "sid": "102", "reply_to": q})
        msg = next(x for x in self.drain() if x["type"] == "message")["msg"]
        self.assertEqual(msg["reply"]["text"], "ну что, заходишь?")

    async def test_quote_of_filtered_message_hides_it(self):
        e = self.engine
        hidden = {"text": "скрыто фильтром", "media": "", "emoji": ""}
        await e.chat_view(self.CHAT)                                       # своя копия знает переписку
        e.settings.update({"filters": "заходишь\nАня"})
        q = self.mid(self.CHAT, "ну что, заходишь?")
        self.drain()
        await e._on_message({"chat_id": self.CHAT, "name": "Макс", "kind": "private", "mentioned": False,
                             "reply_to_me": False, "contact": True, "tg_scam": False},
                            {"id": 990011, "out": False, "t": int(time.time()), "who": "Макс", "text": "ну?",
                             "media": "", "emoji": "", "fwd": False, "sid": "102", "reply_to": q})
        msg = next(x for x in self.drain() if x["type"] == "message")["msg"]
        self.assertEqual(msg["reply"], {"id": q, "who": "Макс", "out": False, "deleted": False, **hidden})
        page = [{"id": 800, "t": 1, "out": False, "who": "Аня", "text": "", "media": "photo", "emoji": ""},
                {"id": 801, "t": 2, "out": True, "who": "", "text": "класс", "reply_to": 800}]
        await e._attach_quotes("101", page)                                 # фото Ани — фильтр по имени
        self.assertEqual({k: page[1]["reply"][k] for k in hidden}, hidden)
        pins = (await e.chat_pins("-1005"))["pins"]                         # и в полосе закреплённого
        self.assertEqual([{k: p[k] for k in hidden} for p in pins], [hidden, hidden])

    async def test_edit_own_message(self):
        e = self.engine
        sent = await e.tg.send(self.CHAT, ["приду в 7"])
        mid = sent[0]["id"]
        e.archive.add(self.CHAT, sent)                                     # как после открытия чата
        self.drain()
        r = await e.msg_edit(self.CHAT, mid, "  приду в 8  ")
        self.assertEqual((r["changed"], r["msg"]["text"]), (True, "приду в 8"))
        self.assertEqual(e.tg.msg_calls[-1], ("edit", self.CHAT, mid, "приду в 8"))
        evs = [x for x in self.drain() if x["type"] in ("edited", "msg_patch")]
        self.assertEqual([x["type"] for x in evs], ["edited", "msg_patch"])
        self.assertEqual(evs[1]["patch"]["edits"][0]["text"], "приду в 7")    # «изменено» и как было
        self.assertEqual(await e.msg_edit(self.CHAT, mid, "приду в 8"), {"changed": False, "msg": None})
        self.assertEqual(len([c for c in e.tg.msg_calls if c[0] == "edit"]), 1)
        self.assertTrue(e._is_ours(self.CHAT, "приду в 8"))                  # авто-режим не примет за «ответил сам»

    async def test_edit_refusals_before_any_request(self):
        e = self.engine
        mine = (await e.tg.send(self.CHAT, ["текст"]))[0]["id"]
        photo = e.tg._own_msg(self.CHAT, "photo", "подпись")["id"]
        voice = e.tg._own_msg(self.CHAT, "voice", "")["id"]
        fwd = (await e.tg.forward_messages("101", [1], self.CHAT, False))[0]["id"]
        e.tg.msg_calls.clear()
        for mid, text, why in ((self.mid(self.CHAT, "ну что, заходишь?"), "x", "Изменить можно только своё сообщение"),
                               (self.mid(self.CHAT, "го"), "x",
                                "Это сообщение уже не изменить: Telegram даёт менять сообщения 48 часов"),
                               (fwd, "x", "Пересланное сообщение изменить нельзя"),
                               (voice, "x", "Такое сообщение изменить нельзя"),
                               (mine, "   ", "Пустым сообщение быть не может — если оно не нужно, удали его"),
                               (mine, "я" * 4097, "Сообщение — не длиннее 4096 знаков"),
                               (photo, "я" * 1025, "Подпись — не длиннее 1024 знаков (с Telegram Premium — до 2048)"),
                               (999999, "x", "Сообщение не нашлось — может, его уже удалили"),
                               ("abc", "x", "Не понял, какое сообщение")):
            with self.assertRaises(UserError, msg=why) as cm:
                await e.msg_edit(self.CHAT, mid, text)
            self.assertEqual(str(cm.exception), why)
        with self.assertRaises(UserError):
            await e.msg_edit("777000", 1, "x")
        self.assertEqual(e.tg.msg_calls, [])                               # ни одного запроса к Telegram
        e.tg.me["premium"] = True
        with self.assertRaises(UserError) as cm:
            await e.msg_edit(self.CHAT, photo, "я" * 2049)
        self.assertEqual(str(cm.exception), "Подпись — не длиннее 2048 знаков")
        self.assertTrue((await e.msg_edit(self.CHAT, photo, ""))["changed"])  # подпись можно и убрать

    async def test_edit_takes_the_message_telegram_returned(self):
        e = self.engine
        sent = (await e.tg.send(self.CHAT, ["глянь https://example.com"]))[0]
        sent["links"] = [{"url": "https://example.com", "text": "https://example.com", "via": "url"}]
        answers = [{"id": sent["id"], "out": True, "t": sent["t"], "who": "", "text": "глянь", "media": "",
                    "emoji": "", "fwd": False, "edit_t": 1700000000}, None]

        async def edit(cid, mid, text):                                    # что ответил «Telegram»
            return answers.pop(0)
        e.tg.edit_message = edit
        r = await e.msg_edit(self.CHAT, sent["id"], "глянь")
        self.assertEqual((r["msg"]["links"], r["msg"]["edit_t"]), ([], 1700000000))  # прежняя ссылка не остаётся
        r = await e.msg_edit(self.CHAT, sent["id"], "глянь сюда")        # сообщение не вернул — собираем сами
        self.assertEqual(r["msg"]["text"], "глянь сюда")
        self.assertAlmostEqual(r["msg"]["edit_t"], time.time(), delta=5)

    async def test_own_delete_leaves_no_deleted_copy(self):
        e = self.engine
        e.settings.update({"notify_deleted": True})
        await self.incoming("удалю это")
        mid = e.tg._next
        self.assertIsNotNone(e.archive.get(self.CHAT, mid))
        self.drain()
        self.assertEqual(await e.msg_delete(self.CHAT, [mid], revoke=True), {"ids": [mid]})
        self.assertEqual(e.tg.msg_calls[-1], ("delete", self.CHAT, [mid], True))
        await e._on_deleted(None, [mid])                                    # отклик Telegram: в личке без чата
        self.assertEqual([x["type"] for x in self.drain() if x["type"] in ("deleted", "notify", "removed")],
                         ["removed"])
        self.assertIsNone(e.archive.get(self.CHAT, mid))
        self.assertEqual(e.archive_list("deleted")["items"], [])
        await self.incoming("а это удалит Макс")
        self.drain()
        await e.tg.simulate_delete(self.CHAT, [e.tg._next])                  # чужое удаление — как раньше
        kinds = [x["type"] for x in self.drain()]
        self.assertIn("deleted", kinds)
        self.assertIn("notify", kinds)

    async def test_echo_during_the_request_is_ours_too(self):
        e = self.engine
        await self.incoming("секрет")
        mid = e.tg._next
        real = e.tg.delete_messages

        async def with_echo(cid, ids, revoke):
            await e._on_deleted(None, list(ids))                             # «удалено» пришло, пока запрос идёт
            return await real(cid, ids, revoke)
        e.tg.delete_messages = with_echo
        self.drain()
        await e.msg_delete(self.CHAT, [mid])
        self.assertFalse([x for x in self.drain() if x["type"] in ("deleted", "notify")])
        self.assertIsNone(e.archive.get(self.CHAT, mid))
        e._own_del[(self.CHAT, 12345)] = time.monotonic() - 1                # срок вышел — уже не наше
        self.assertEqual(e._own_deleted(None, [12345]), set())

    async def test_own_delete_marks_by_chat_kind(self):
        e = self.engine
        far = time.monotonic() + 60
        e._own_del.update({("-1004", 7): far, ("101", 8): far, ("-1001000000002", 9): far})
        self.assertEqual(e._own_deleted(None, [7, 8, 9]), {7, 8})            # без чата — лички и обычные группы
        self.assertEqual(e._own_deleted("-1001000000002", [7, 8, 9]), {9})   # супергруппа — только её номера
        self.assertEqual(e._own_deleted("-1001000000001", [9]), set())

    async def test_failed_delete_is_not_remembered_as_ours(self):
        e = self.engine
        await self.incoming("не удалится")
        mid = e.tg._next
        demo.CHAOS["flood_wait"] = 30
        before = e._flood_until
        with self.assertRaises(UserError) as cm:
            await e.msg_delete(self.CHAT, [mid])
        self.assertEqual(str(cm.exception), "Telegram просит подождать 30 сек — попробуй позже")
        self.assertEqual((e._own_del, e._flood_until), ({}, before))          # удаление — не отправка: авто не встаёт
        self.assertIsNotNone(e.archive.get(self.CHAT, mid))
        self.drain()
        await e.tg.simulate_delete(self.CHAT, [mid])                          # потом удалил Макс — это видно
        self.assertIn("deleted", [x["type"] for x in self.drain()])

    async def test_delete_only_this_chats_messages_and_rights(self):
        e = self.engine
        anya = self.mid("101", "привет! как выходные?")
        maxs = (await e.tg.send(self.CHAT, ["моё"]))[0]["id"]
        with self.assertRaises(UserError) as cm:
            await e.msg_delete("101", [maxs])                                # номер из лички с Максом
        self.assertEqual(str(cm.exception), "Этих сообщений уже нет в Telegram")
        self.assertEqual(await e.msg_delete("101", [anya, maxs]), {"ids": [anya]})
        self.assertEqual(len(await e.tg.messages(self.CHAT, [maxs])), 1)    # у Макса всё на месте
        news = self.mid("-1001000000001", "Листай переписку вверх — старые сообщения подгружаются сами")
        with self.assertRaises(UserError) as cm:
            await e.msg_delete("-1001000000001", [news])
        self.assertEqual(str(cm.exception), "Чужие сообщения здесь удаляют только админы")
        work = self.mid("-1004", "принято")
        with self.assertRaises(UserError) as cm:
            await e.msg_delete("-1004", [work], revoke=True)
        self.assertEqual(str(cm.exception), "Удалить чужое сообщение у всех может только админ группы")
        await e.msg_delete("-1004", [work], revoke=False)                    # у себя — можно
        friends = self.mid("-1005", "красава")
        await e.msg_delete("-1005", [friends], revoke=True)                  # «Друзья»: ты админ
        for bad, why in (([], "Не понял, какие сообщения"), ("1", "Не понял, какие сообщения"),
                         ([0], "Не понял, какие сообщения"), ([True], "Не понял, какие сообщения"),
                         (list(range(1, 102)), "За раз — не больше 100 сообщений")):
            with self.assertRaises(UserError, msg=bad) as cm:
                await e.msg_delete(self.CHAT, bad)
            self.assertEqual(str(cm.exception), why)
        self.assertEqual([c[1:] for c in e.tg.msg_calls],
                         [("101", [anya], False), ("-1004", [work], False), ("-1005", [friends], True)])

    async def test_forward_to_several_chats(self):
        e = self.engine
        src = self.mid("-1005", "мне сегодня наконец ответили с новой работы, взяли!!")
        sends, real = [], e.tg.send

        async def spy(cid, msgs, **kw):
            sends.append((cid, msgs, kw.get("mark_read")))
            return await real(cid, msgs, **kw)
        e.tg.send = spy
        self.drain()
        r = await e.msg_forward("-1005", [src], ["102", "103", "-1001000000001"], drop_author=False, comment=" смотри ")
        self.assertEqual(r["sent"], ["Макс", "Мама"])
        self.assertEqual(r["failed"], [{"id": "-1001000000001", "name": "Новости Yukogram", "error": "В этот чат нельзя писать"}])
        mx = e.tg._chats["102"]["msgs"]
        self.assertEqual([(m["text"], m["fwd"]) for m in mx[-2:]],
                         [("смотри", False), ("мне сегодня наконец ответили с новой работы, взяли!!", True)])  # комментарий — первым
        self.assertEqual(mx[-1]["fwd_name"], "Аня")
        self.assertEqual(sends, [("102", ["смотри"], False), ("103", ["смотри"], False)])   # прочитанным не отмечаем
        self.assertEqual([x["chat_id"] for x in self.drain() if x["type"] == "message"], ["102", "102", "103", "103"])
        self.assertTrue(e._is_ours("103", "мне сегодня наконец ответили с новой работы, взяли!!"))
        last = self.journal()[-2:]
        self.assertEqual([x["kind"] for x in last], ["you_sent", "you_sent"])
        self.assertNotIn("наконец ответили", json.dumps(last, ensure_ascii=False))          # чужой текст — не в журнал

    async def test_forward_refusals(self):
        e = self.engine
        src = self.mid("101", "привет! как выходные?")
        for to, why in (([], "Выбери, куда переслать"),
                        ([str(100 + i) for i in range(11)], "Переслать можно сразу не больше чем в 10 чатов"),
                        (["777000"], "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа")):
            with self.assertRaises(UserError) as cm:
                await e.msg_forward("101", [src], to)
            self.assertEqual(str(cm.exception), why)
        with self.assertRaises(UserError) as cm:
            await e.msg_forward("-1004", [self.mid("-1004", "принято")], ["102"])
        self.assertEqual(str(cm.exception), "В этом чате запрещено пересылать сообщения — так решили его админы")
        with self.assertRaises(UserError) as cm:
            await e.msg_forward("101", [src], ["102"], comment="я" * 4097)
        self.assertEqual(str(cm.exception), "Комментарий — не длиннее 4096 знаков")
        self.assertEqual(e.tg.msg_calls, [])
        demo.CHAOS["flood_wait"] = 40
        r = await e.msg_forward("101", [src], ["102", "103"])
        self.assertEqual([f["id"] for f in r["failed"]], ["102", "103"])     # «подожди» — дальше не пробуем
        self.assertGreater(e._flood_until, time.time())                       # пересылка — как отправка: авто ждёт

    async def test_comment_went_but_forward_failed(self):
        e = self.engine
        src = self.mid("101", "привет! как выходные?")

        async def refuse(src_cid, ids, to, drop_author=False):              # Telegram отказал уже после комментария
            raise UserError("Это вложение переслать нельзя")
        e.tg.forward_messages = refuse
        r = await e.msg_forward("101", [src], ["102"], comment="глянь")
        self.assertEqual((r["sent"], r["failed"]),
                         ([], [{"id": "102", "name": "Макс", "error": "Это вложение переслать нельзя"}]))
        self.assertEqual(e.tg._chats["102"]["msgs"][-1]["text"], "глянь")
        last = self.journal()[-1]                                            # ушедший комментарий — в журнале
        self.assertEqual((last["kind"], last["chat_id"], last["text"], last["note"]),
                         ("you_sent", "102", "глянь", "через Yukogram"))

    async def test_pin_unpin_and_reactions(self):
        e = self.engine
        mid = self.mid("101", "в 7 вроде")
        self.drain()
        self.assertEqual(await e.msg_pin("101", mid, notify=False, both=True), {"ok": True})
        self.assertEqual(e.tg.msg_calls[-1], ("pin", "101", mid, False, True))
        self.assertEqual([(x["ids"], x["pinned"]) for x in self.drain() if x["type"] == "pins"], [([mid], True)])
        self.assertEqual([p["id"] for p in (await e.chat_pins("101"))["pins"]], [mid])
        await e.msg_unpin("101", None)                                       # все сразу
        self.assertEqual((e.tg.msg_calls[-1], (await e.chat_pins("101"))["pins"]), (("unpin", "101", None), []))
        with self.assertRaises(UserError) as cm:
            await e.msg_pin("-1004", self.mid("-1004", "принято"))
        self.assertEqual(str(cm.exception), "Закреплять сообщения здесь могут только админы")
        r = await e.msg_react("101", mid, "❤️")                               # с «вариантным» знаком — Telegram без него
        self.assertEqual(r, {"reactions": [{"e": "❤", "n": 1, "my": True}], "my_reaction": "❤"})
        patch = [x for x in self.drain() if x["type"] == "msg_patch"][-1]
        self.assertEqual((patch["id"], patch["patch"]["my_reaction"]), (mid, "❤"))
        self.assertEqual((await e.msg_react("101", mid, ""))["reactions"], [])   # снять
        for bad in ("🖕", "кот", "😂"):
            with self.assertRaises(UserError, msg=bad) as cm:
                await e.msg_react("101", mid, bad)
            self.assertEqual(str(cm.exception), "Такой реакции нет в Telegram")
        demo.CHAOS["flood_wait"] = 25
        before = e._flood_until
        with self.assertRaises(UserError) as cm:
            await e.msg_react("101", mid, "👍")
        self.assertEqual(str(cm.exception), "Telegram просит подождать 25 сек — попробуй позже")
        self.assertEqual(e._flood_until, before)                              # реакция — не отправка: авто не встаёт

    async def test_reaction_answer_without_counts_reads_the_message(self):
        e = self.engine
        mid = self.mid("101", "ездили на озеро, было классно")              # там твоя 😍

        async def silent(cid, mid, emoji):                                    # Telegram не прислал счётчики
            return None
        e.tg.set_reaction = silent
        self.drain()
        r = await e.msg_react("101", mid, "😍")
        self.assertEqual(r, {"reactions": [{"e": "😍", "n": 1, "my": True}], "my_reaction": "😍"})
        self.assertEqual([x["patch"] for x in self.drain() if x["type"] == "msg_patch"], [r])
        self.assertEqual(await e.msg_react("101", 999999, "👍"), {"reactions": [], "my_reaction": ""})

    async def test_phone_changes_reach_the_open_chat(self):
        e = self.engine
        mid = self.mid(self.CHAT, "го в доту вечером")
        self.drain()
        await e.tg.simulate_reaction(self.CHAT, mid, "👍")
        await e.tg.simulate_pin(self.CHAT, mid, True)
        await e.tg.simulate_edit(self.CHAT, mid, "го в доту в 10")
        evs = [(x["type"], x.get("patch"), x.get("ids")) for x in self.drain() if x["type"] in ("msg_patch", "pins")]
        self.assertEqual(evs[0], ("msg_patch", {"reactions": [{"e": "👍", "n": 1, "my": False}], "my_reaction": ""}, None))
        self.assertEqual(evs[1], ("pins", None, [mid]))
        self.assertEqual((evs[2][0], evs[2][1]["text"], evs[2][1]["pinned"]), ("msg_patch", "го в доту в 10", True))
        e.chat_config(self.CHAT, {"keep_deleted": "off"})                     # копию чата не храним — окно всё равно видит
        await e.tg.simulate_edit(self.CHAT, mid, "го в 11")
        self.assertEqual([x["type"] for x in self.drain() if x["type"] in ("edited", "msg_patch")], ["msg_patch"])

    async def test_demo_scenario_phone_reaction_and_pin(self):
        e = self.engine
        with self.assertRaises(UserError):
            await e.demo_scenario("reactions", "")
        mine = (await e.tg.send(self.CHAT, ["моё последнее"]))[0]["id"]
        self.drain()
        r = await e.demo_scenario("reactions", self.CHAT)
        self.assertEqual(r["message"], "Через секунду собеседник поставит 👍 на твоё последнее сообщение, ещё через "
                                       "две — закрепит его с телефона. Плашка реакции и полоса закреплённого появятся "
                                       "сами.")
        seen = []
        self.assertTrue(await T.until(lambda: seen.extend(self.drain()) or any(x["type"] == "pins" for x in seen),
                                      timeout=6))
        patch = next(x for x in seen if x["type"] == "msg_patch")
        pins = next(x for x in seen if x["type"] == "pins")
        self.assertEqual((patch["id"], patch["patch"]["reactions"], pins["ids"], pins["pinned"]),
                         (mine, [{"e": "👍", "n": 1, "my": False}], [mine], True))

    async def test_edit_with_min_reactions_keeps_own_mark(self):
        e = self.engine
        mid = self.mid(self.CHAT, "го в доту вечером")
        info = {"chat_id": self.CHAT, "name": "Макс", "kind": "private"}
        base = {"id": mid, "out": False, "t": int(time.time()), "who": "Макс", "text": "го в доту в 10", "media": "",
                "emoji": "", "fwd": False, "sid": "102", "edit_t": int(time.time())}
        self.drain()
        await e._on_edited(info, {**base, "reactions": [{"e": "👍", "n": 7, "my": False}], "reactions_min": True})
        ev = next(x for x in self.drain() if x["type"] == "msg_patch")
        self.assertTrue(ev["min"])                                           # какая твоя — Telegram не сказал
        self.assertEqual(ev["patch"]["reactions"], [{"e": "👍", "n": 7, "my": False}])  # счётчики — свежие
        self.assertNotIn("my_reaction", ev["patch"])                         # своя отметка в окне — прежняя
        await e._on_edited(info, {**base, "reactions": [{"e": "👍", "n": 7, "my": True}], "my_reaction": "👍"})
        ev = next(x for x in self.drain() if x["type"] == "msg_patch")
        self.assertEqual((ev["min"], ev["patch"]["my_reaction"]), (False, "👍"))  # полные реакции — как есть
        e._on_reactions(self.CHAT, mid, [{"e": "👍", "n": 8, "my": False}], "", True)  # реакции с телефона — так же
        ev = next(x for x in self.drain() if x["type"] == "msg_patch")
        self.assertEqual((ev["min"], ev["patch"]), (True, {"reactions": [{"e": "👍", "n": 8, "my": False}]}))

    async def test_own_edit_with_min_reactions_leaves_the_mark(self):
        e = self.engine
        sent = (await e.tg.send(self.CHAT, ["приду в 7"]))[0]

        async def edit(cid, mid, text):                                     # реакции — без отметки «твоя»
            return {**sent, "text": text, "edit_t": 1700000000, "reactions": [{"e": "🔥", "n": 3, "my": False}],
                    "reactions_min": True}
        e.tg.edit_message = edit
        self.drain()
        r = await e.msg_edit(self.CHAT, sent["id"], "приду в 8")
        self.assertEqual(r["msg"]["text"], "приду в 8")
        for k in ("reactions", "my_reaction", "reactions_min"):
            self.assertNotIn(k, r["msg"])                                    # ответ окну реакций не трогает
        ev = next(x for x in self.drain() if x["type"] == "msg_patch")
        self.assertEqual((ev["min"], ev["patch"]["reactions"]), (True, [{"e": "🔥", "n": 3, "my": False}]))
        self.assertNotIn("my_reaction", ev["patch"])

    async def test_edit_drops_the_styled_mark(self):
        e = self.engine
        sent = (await e.tg.send(self.CHAT, ["жирно"]))[0]
        e.tg._find_msg(e.tg._chats[self.CHAT], sent["id"])["styled"] = True   # было оформление
        self.drain()
        r = await e.msg_edit(self.CHAT, sent["id"], "уже не жирно")
        self.assertIs(r["msg"]["styled"], False)                             # правка — обычный текст
        ev = next(x for x in self.drain() if x["type"] == "msg_patch")
        self.assertIs(ev["patch"]["styled"], False)

    async def test_service_chat_is_found_by_number(self):
        from yukogram.engine import Engine
        e = self.engine
        why = "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа"
        for bad in ("777000", "0777000", " 0777000 ", 777000):
            with self.assertRaises(UserError, msg=repr(bad)) as cm:
                Engine._closed(bad)
            self.assertEqual(str(cm.exception), why)
        for ok in ("abc", "", None, "-777000", "7770000"):
            Engine._closed(ok)                                               # не номер или другой чат — не служебный
        for to in (["0777000"], ["102", "00777000"]):
            with self.assertRaises(UserError, msg=repr(to)) as cm:
                Engine._targets(to)
            self.assertEqual(str(cm.exception), why)
        self.assertEqual(Engine._targets(["0102", "102", 103, "-01005"]), ["102", "103", "-1005"])  # один чат — раз
        sends, real = [], e.tg.send

        async def spy(cid, msgs, **kw):
            sends.append(cid)
            return await real(cid, msgs, **kw)
        e.tg.send = spy
        src = self.mid("101", "привет! как выходные?")
        for call in (e.msg_forward("101", [src], ["0777000"], comment="смотри"), e.send("0777000", ["какой код?"])):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), why)
        self.assertEqual((sends, e.tg.msg_calls), ([], []))                  # ни комментария, ни пересылки

    async def test_own_delete_marks_do_not_pile_up(self):
        e = self.engine
        e.settings.update({"archive_on": False})       # без своей копии «удалено» не разбирается — чистит само удаление
        e._own_del[("101", 12345)] = time.monotonic() - 1                    # срок вышел
        await self.incoming("удалю это")
        mid = e.tg._next
        await e.msg_delete(self.CHAT, [mid])
        self.assertEqual(list(e._own_del), [(self.CHAT, mid)])


class MsgRoutes(T.EngineCase):
    PORT = 8796

    # тот же разбор запросов к серверу, что в tests/test_contacts.py::ContactRoutes
    async def asyncSetUp(self):
        await super().asyncSetUp()
        import re
        from yukogram import server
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

    async def test_message_routes(self):
        js = {"content-type": "application/json"}

        async def post(path, body):
            return await self.call("POST", path, js, json.dumps(body).encode())
        mine = (await self.engine.tg.send("101", ["опечатка"]))[0]["id"]
        st, body = await post("/api/chats/101/msgs/edit", {"mid": mine, "text": "без опечатки"})
        self.assertEqual((st, json.loads(body)["changed"]), (200, True))
        st, body = await post("/api/chats/101/msgs/react", {"mid": mine, "emoji": "👍"})
        self.assertEqual(json.loads(body)["my_reaction"], "👍")
        st, _ = await post("/api/chats/101/msgs/pin", {"mid": mine, "notify": False, "both": True})
        self.assertEqual(st, 200)
        st, body = await self.call("GET", "/api/chats/101/pins")
        self.assertEqual(json.loads(body)["pins"][0]["id"], mine)
        st, _ = await post("/api/chats/101/msgs/unpin", {"mid": None})
        self.assertEqual(st, 200)
        st, body = await post("/api/chats/101/msgs/forward", {"ids": [mine], "to": ["102"], "drop_author": True,
                                                               "comment": ""})
        self.assertEqual(json.loads(body)["sent"], ["Макс"])
        st, body = await post("/api/chats/101/msgs/delete", {"ids": [mine], "revoke": True})
        self.assertEqual((st, json.loads(body)["ids"]), (200, [mine]))
        st, body = await post("/api/chats/101/msgs/delete", {"ids": "все"})
        self.assertEqual((st, json.loads(body)["error"]), (400, "Не понял, какие сообщения"))
        st, body = await post("/api/chats/777000/msgs/react", {"mid": 1, "emoji": "👍"})
        self.assertEqual((st, json.loads(body)["error"]),
                         (400, "Служебный чат Telegram Yukogram не открывает: туда приходят коды входа"))
        self.assertEqual([c[0] for c in self.engine.tg.msg_calls], ["edit", "react", "pin", "unpin", "forward", "delete"])

    async def test_unpin_all_only_on_explicit_null(self):
        js = {"content-type": "application/json"}
        t = self.engine.tg
        mid = (await t.send("101", ["закреплённое"]))[0]["id"]
        await t.pin("101", mid)
        for body in (b"{}", b'{"notify": true}'):
            st, out = await self.call("POST", "/api/chats/101/msgs/unpin", js, body)
            self.assertEqual((st, json.loads(out)["error"]), (400, "Не понял, что открепить"))
        st, out = await self.call("POST", "/api/chats/101/msgs/unpin")                   # и вовсе без тела
        self.assertEqual((st, json.loads(out)["error"]), (400, "Не понял, что открепить"))
        self.assertEqual([c for c in t.msg_calls if c[0] == "unpin"], [])                # ничего не откреплено
        self.assertEqual([m["id"] for m in await t.pinned("101")], [mid])
        st, _ = await self.call("POST", "/api/chats/101/msgs/unpin", js, json.dumps({"mid": None}).encode())
        self.assertEqual((st, t.msg_calls[-1], await t.pinned("101")), (200, ("unpin", "101", None), []))
