"""Действия с сообщениями как в Telegram: ответы, пересланные, правка, удаление, пересылка, закреп, реакции.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_messages.py -v
"""
from __future__ import annotations

import datetime as dt
import unittest
from types import SimpleNamespace

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon
from test_protect import FakeMsg  # noqa: E402 — только то, что читает tg.msg_dict

from yukogram import demo, tg  # noqa: E402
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
