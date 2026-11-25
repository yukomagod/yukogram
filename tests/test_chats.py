"""Чаты как в Telegram: флаги чатов (закреп, архив, звук, «непрочитано»), папки Telegram, изменения с телефона.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_chats.py -v
"""
from __future__ import annotations

import asyncio  # noqa: F401
import datetime as dt
import json  # noqa: F401
import time
import unittest
from types import SimpleNamespace

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram

from yukogram import demo, tg  # noqa: E402,F401
from yukogram.config import UserError  # noqa: E402,F401


class TgCase(unittest.IsolatedAsyncioTestCase):
    """Настоящий tg.TG с поддельным клиентом Telethon: запросы копятся в asked, ответы — из replies."""

    async def _tg(self, replies=None, dialogs=None):
        from telethon import types, utils
        asked: list = []
        dialogs = dialogs or {}
        ents = [("Аня", types.User(id=101, contact=True, access_hash=1)),
                ("Макс", types.User(id=102, access_hash=1)),
                ("Работа", types.Chat(id=4, title="Работа", photo=None, participants_count=3,
                                      date=None, version=1)),
                ("Дота", types.Channel(id=1000000002, title="Дота", photo=None, date=None, megagroup=True,
                                       access_hash=2)),
                ("Новости", types.Channel(id=1000000001, title="Новости", photo=None, date=None, broadcast=True,
                                          access_hash=3)),
                ("Telegram", types.User(id=777000, access_hash=1))]

        class Client:
            def __init__(self):
                self.replies = dict(replies or {})

            async def __call__(self, request):
                asked.append(request)
                r = self.replies.get(type(request))
                if isinstance(r, BaseException):
                    raise r
                return r(request) if callable(r) else r

            async def iter_dialogs(self, limit=None):
                for name, ent in ents:
                    pid = utils.get_peer_id(ent)
                    extra = dialogs.get(abs(ent.id) if not isinstance(ent, types.Channel) else ent.id, {})
                    yield SimpleNamespace(
                        entity=ent, input_entity=utils.get_input_peer(ent), id=pid, name=name,
                        is_user=isinstance(ent, types.User),
                        is_group=isinstance(ent, types.Chat) or bool(getattr(ent, "megagroup", False)),
                        is_channel=isinstance(ent, types.Channel), message=None, date=None, unread_count=0,
                        pinned=bool(extra.get("pinned")), archived=extra.get("folder") == 1,
                        folder_id=extra.get("folder"),
                        dialog=SimpleNamespace(
                            notify_settings=types.PeerNotifySettings(mute_until=extra.get("mute")),
                            unread_mark=bool(extra.get("mark"))))

            async def send_read_acknowledge(self, peer):
                asked.append(("read", peer))

            async def get_messages(self, peer, limit=1):
                return [SimpleNamespace(id=77)]

        t = tg.TG({"tg_phone": ""}, None, lambda s: None)
        t.client = Client()
        t.state, t.me = "ready", {"id": 1}
        await t._load_dialogs()
        asked.clear()
        return t, asked


class FolderRules(unittest.TestCase):
    def test_folder_rule_from_telegram(self):
        from telethon import types
        f = types.DialogFilter(
            id=5, title=types.TextWithEntities(text="Работа", entities=[]),
            pinned_peers=[types.InputPeerChat(chat_id=4)],
            include_peers=[types.InputPeerUser(user_id=101, access_hash=1), types.InputPeerSelf()],
            exclude_peers=[types.InputPeerChannel(channel_id=1000000001, access_hash=2)],
            groups=True, exclude_muted=True, emoticon="💼")
        self.assertEqual(tg.folder_rule(f), {
            "id": 5, "title": "Работа", "emoticon": "💼", "pinned": ["-4"], "include": ["101"],
            "exclude": ["-1001000000001"], "contacts": False, "non_contacts": False, "groups": True,
            "broadcasts": False, "bots": False, "exclude_muted": True, "exclude_read": False,
            "exclude_archived": False})
        self.assertIsNone(tg.folder_rule(types.DialogFilterDefault()))
        shared = tg.folder_rule(types.DialogFilterChatlist(
            id=7, title=types.TextWithEntities(text=" ", entities=[]), pinned_peers=[],
            include_peers=[types.InputPeerUser(user_id=102, access_hash=1)]))
        self.assertEqual((shared["title"], shared["include"], shared["exclude"], shared["groups"]),
                         ("Папка", ["102"], [], False))

    def test_chat_type_by_id(self):
        self.assertEqual(tg.chat_type("101", "private"), "private")
        self.assertEqual(tg.chat_type("-1004", "group"), "basic")         # обычная группа, хоть и начинается с -100
        self.assertEqual(tg.chat_type("-1001000000002", "group"), "super")
        self.assertEqual(tg.chat_type("-1001000000001", "channel"), "channel")


class TgFlags(TgCase):
    async def test_load_dialogs_carries_flags(self):
        forever = dt.datetime.fromtimestamp(tg.MUTE_FOREVER, dt.timezone.utc)
        t, _ = await self._tg(dialogs={101: {"pinned": True, "mute": forever, "mark": True}, 4: {"folder": 1}})
        items = {c["id"]: c for c in await t._load_dialogs()}
        self.assertNotIn("777000", items)
        a = items["101"]
        self.assertEqual((a["pinned"], a["archived"], a["muted_until"], a["unread_mark"], a["contact"]),
                         (True, False, tg.MUTE_FOREVER, True, True))
        self.assertEqual((items["-4"]["archived"], items["-4"]["muted_until"], items["102"]["contact"]), (True, 0, False))
        self.assertEqual(t.chat_flags("-4"), {"pinned": False, "archived": True, "muted_until": 0, "unread_mark": False})
        self.assertTrue(t.muted("101"))
        t._chats["101"]["muted_until"] = int(time.time()) - 5             # срок «на 1 час» вышел — звук снова есть
        self.assertFalse(t.muted("101"))
        self.assertFalse(t.muted("999"))                                   # незнакомый чат — со звуком
        self.assertEqual(t.chat_flags("999"), {"pinned": False, "archived": False, "muted_until": 0,
                                               "unread_mark": False})

    async def test_phone_changes_update_flags(self):
        from telethon import functions, types
        t, asked = await self._tg({functions.messages.GetDialogFiltersRequest: types.messages.DialogFilters(filters=[])})
        await t.folders()
        got = []
        t.on_flags = lambda cid, flags: got.append((cid, flags))
        forever = dt.datetime.fromtimestamp(tg.MUTE_FOREVER, dt.timezone.utc)
        for u in (types.UpdateNotifySettings(peer=types.NotifyPeer(types.PeerUser(101)),
                                             notify_settings=types.PeerNotifySettings(mute_until=forever)),
                  types.UpdateNotifySettings(peer=types.NotifyUsers(),           # общие настройки — не про чат
                                             notify_settings=types.PeerNotifySettings(mute_until=forever)),
                  types.UpdateDialogPinned(peer=types.DialogPeer(types.PeerChat(4)), pinned=True),
                  types.UpdateDialogPinned(peer=types.DialogPeerFolder(folder_id=1), pinned=True),  # сам архив
                  types.UpdateDialogUnreadMark(peer=types.DialogPeer(types.PeerUser(101)), unread=True),
                  types.UpdateFolderPeers(folder_peers=[types.FolderPeer(types.PeerChannel(1000000002), 1)],
                                          pts=1, pts_count=1),
                  types.UpdatePeerBlocked(peer_id=types.PeerUser(102), blocked=True),
                  types.UpdateDialogFilters()):
            await t._on_chat_update(u)
        self.assertEqual(got, [("101", {"muted_until": tg.MUTE_FOREVER}), ("-4", {"pinned": True}),
                               ("101", {"unread_mark": True}), ("-1001000000002", {"archived": True}), (None, {})])
        self.assertTrue(t.muted("101") and t.chat_flags("-4")["pinned"] and t.chat_flags("-1001000000002")["archived"])
        self.assertEqual(t._dialogs_cache[0], 0.0)                         # следующий список — свежий из Telegram
        self.assertIsNone(t._folders_cache)                                 # и папки тоже
        n = len(asked)
        self.assertTrue(await t.is_blocked("102"))                         # из обновления, без запроса
        self.assertEqual(len(asked), n)

    async def test_sub_list_updates_do_not_touch_the_chat(self):
        from telethon import types
        t, asked = await self._tg()
        got = []
        t.on_flags = lambda cid, flags: got.append((cid, flags))
        t._own_docs()
        t._blocked["102"] = (time.monotonic(), False)
        await t._on_chat_update(types.UpdatePeerBlocked(peer_id=types.PeerUser(102), blocked=True,
                                                        blocked_my_stories_from=True))   # «скрыть истории», не чёрный список
        self.assertFalse(await t.is_blocked("102"))
        await t._on_chat_update(types.UpdateDialogUnreadMark(peer=types.DialogPeer(types.PeerUser(101)), unread=True,
                                                             saved_peer_id=types.PeerUser(5)))  # тема, не весь чат
        self.assertFalse(t.chat_flags("101")["unread_mark"])
        self.assertEqual(got, [])
        self.assertEqual(asked, [])

    async def test_is_blocked_asks_once(self):
        from telethon import errors, functions
        t, asked = await self._tg({functions.users.GetFullUserRequest:
                                   SimpleNamespace(full_user=SimpleNamespace(blocked=True))})
        self.assertTrue(await t.is_blocked("101"))
        self.assertTrue(await t.is_blocked("101"))
        self.assertFalse(await t.is_blocked("-4"))                          # группу не блокируют — и не спрашиваем
        self.assertFalse(await t.is_blocked("777000"))
        self.assertEqual(len(asked), 1)                                     # 5 минут — из памяти
        t.client.replies[functions.users.GetFullUserRequest] = errors.FloodWaitError(request=None, capture=9)
        with self.assertLogs("yukogram.tg", "WARNING"):
            self.assertFalse(await t.is_blocked("102"))                     # Telegram отказал — меню всё равно откроется

    async def test_folders_cached_per_account_and_never_break_the_list(self):
        from telethon import errors, functions, types
        f = types.DialogFilter(id=2, title=types.TextWithEntities(text="Близкие", entities=[]), pinned_peers=[],
                               include_peers=[types.InputPeerUser(user_id=101, access_hash=1)], exclude_peers=[])
        t, asked = await self._tg({functions.messages.GetDialogFiltersRequest:
                                   types.messages.DialogFilters(filters=[types.DialogFilterDefault(), f])})
        self.assertEqual([x["title"] for x in await t.folders()], ["Близкие"])
        (await t.folders())[0]["include"].append("666")                     # отдаёт копии
        self.assertEqual((await t.folders())[0]["include"], ["101"])
        self.assertEqual(len(asked), 1)                                     # 5 минут — из памяти
        t._folders_cache = (0.0, t._folders_cache[1])                       # время вышло, а Telegram просит подождать
        t.client.replies[functions.messages.GetDialogFiltersRequest] = errors.FloodWaitError(request=None, capture=20)
        with self.assertLogs("yukogram.tg", "WARNING"):
            self.assertEqual([x["title"] for x in await t.folders()], ["Близкие"])  # прежние папки, список жив
            t.me = {"id": 2}                                                # другой аккаунт — чужих папок не видно
            self.assertEqual(await t.folders(), [])


class DemoFlags(T.EngineCase):
    async def test_demo_flags_and_folders(self):
        t = self.engine.tg
        items = {c["id"]: c for c in await t.dialogs()}
        self.assertTrue(items["103"]["pinned"] and items["103"]["contact"])
        self.assertTrue(items["-1001000000001"]["archived"])
        self.assertEqual(items["-1004"]["muted_until"], tg.MUTE_FOREVER)
        self.assertFalse(items["-1005"]["pinned"] or items["-1005"]["archived"] or items["-1005"]["unread_mark"])
        self.assertTrue(t.muted("-1004"))
        self.assertFalse(t.muted("101"))
        self.assertEqual(t.chat_flags("103"), {"pinned": True, "archived": False, "muted_until": 0, "unread_mark": False})
        folders = await t.folders()
        self.assertEqual([(f["id"], f["title"]) for f in folders], [(2, "Близкие"), (3, "Непрочитанные")])
        self.assertEqual((folders[0]["pinned"], folders[0]["include"], folders[0]["exclude"], folders[0]["groups"]),
                         (["103"], ["101"], ["-1004"], True))
        self.assertTrue(folders[1]["exclude_read"] and folders[1]["exclude_archived"] and folders[1]["contacts"])
        folders[0]["title"] = "испорчено"                                  # копии — данные демо не портятся
        self.assertEqual((await t.folders())[0]["title"], "Близкие")
        self.assertFalse(await t.is_blocked("101"))


class TgActions(TgCase):
    async def test_mute_keeps_other_settings(self):
        from telethon import functions, types
        cur = types.PeerNotifySettings(show_previews=False, silent=True, other_sound=types.NotificationSoundDefault(),
                                       stories_muted=True)
        t, asked = await self._tg({functions.account.GetNotifySettingsRequest: cur})
        until = int(time.time()) + 3600
        self.assertEqual(await t.set_mute("101", until), until)
        req = asked[-1]
        self.assertIsInstance(req, functions.account.UpdateNotifySettingsRequest)
        self.assertEqual(req.peer, types.InputNotifyPeer(types.InputPeerUser(101, 1)))
        s = req.settings
        self.assertEqual((s.mute_until, s.show_previews, s.silent, s.stories_muted), (until, False, True, True))
        self.assertIsInstance(s.sound, types.NotificationSoundDefault)    # мелодию и прочее не трогаем
        self.assertTrue(t.muted("101"))
        self.assertEqual(await t.set_mute("101", 0), 0)
        self.assertEqual(asked[-1].settings.mute_until, 0)                  # 0 — «включить звук», а не «не менять»
        self.assertFalse(t.muted("101"))
        self.assertEqual(t._dialogs_cache[0], 0.0)

    async def test_pin_archive_mark_and_read(self):
        from telethon import functions, types
        t, asked = await self._tg()
        await t.set_pinned("101", True)
        self.assertIsInstance(asked[-1], functions.messages.ToggleDialogPinRequest)
        self.assertEqual((asked[-1].peer, asked[-1].pinned), (types.InputDialogPeer(types.InputPeerUser(101, 1)), True))
        self.assertTrue(t.chat_flags("101")["pinned"])
        await t.set_archived("-4", True)
        fp = asked[-1].folder_peers[0]
        self.assertIsInstance(asked[-1], functions.folders.EditPeerFoldersRequest)
        self.assertEqual((fp.peer, fp.folder_id), (types.InputPeerChat(4), 1))
        await t.set_archived("-4", False)
        self.assertEqual(asked[-1].folder_peers[0].folder_id, 0)
        self.assertFalse(t.chat_flags("-4")["archived"])
        await t.set_unread_mark("101", True)
        self.assertIsInstance(asked[-1], functions.messages.MarkDialogUnreadRequest)
        self.assertTrue(asked[-1].unread and t.chat_flags("101")["unread_mark"])
        n = len(asked)
        await t.read_chat("101")
        self.assertEqual(asked[n], ("read", types.InputPeerUser(101, 1)))
        self.assertFalse(asked[n + 1].unread)                               # и метку «непрочитанный» снять
        self.assertFalse(t.chat_flags("101")["unread_mark"])
        n = len(asked)
        await t.read_chat("101")
        self.assertEqual(len(asked), n + 1)                                 # метки нет — только «прочитано»

    async def test_clear_repeats_until_done(self):
        from telethon import functions, types
        parts = [types.messages.AffectedHistory(pts=1, pts_count=1, offset=5),
                 types.messages.AffectedHistory(pts=2, pts_count=1, offset=0)]
        t, asked = await self._tg({functions.messages.DeleteHistoryRequest: lambda r: parts.pop(0)})
        await t.clear_history("101", both=True)
        hist = [r for r in asked if isinstance(r, functions.messages.DeleteHistoryRequest)]
        self.assertEqual(len(hist), 2)                                      # Telegram чистит кусками — до offset == 0
        self.assertEqual((hist[0].max_id, hist[0].just_clear, hist[0].revoke), (0, True, True))
        await t.clear_history("-1001000000002")                           # супергруппа — у себя, до последнего
        self.assertIsInstance(asked[-1], functions.channels.DeleteHistoryRequest)
        self.assertEqual((asked[-1].max_id, bool(asked[-1].for_everyone)), (77, False))
        with self.assertRaises(UserError):
            await t.clear_history("-1001000000001")                       # канал — только отписаться
        endless = types.messages.AffectedHistory(pts=1, pts_count=1, offset=9)
        t2, asked2 = await self._tg({functions.messages.DeleteHistoryRequest: endless})
        with self.assertRaises(UserError) as cm:
            await t2.clear_history("-4")
        self.assertEqual(str(cm.exception), "Telegram очистил не всё — нажми «Очистить историю» ещё раз")
        self.assertEqual(sum(isinstance(r, functions.messages.DeleteHistoryRequest) for r in asked2), 100)

    async def test_delete_and_leave_by_chat_type(self):
        from telethon import functions, types
        done = types.messages.AffectedHistory(pts=1, pts_count=1, offset=0)
        t, asked = await self._tg({functions.messages.DeleteHistoryRequest: done})
        await t.delete_chat("101")
        self.assertIsInstance(asked[-1], functions.messages.DeleteHistoryRequest)
        self.assertFalse(asked[-1].just_clear or asked[-1].revoke)
        self.assertFalse(t.chat_info("101")["joined"])
        await t.delete_chat("-4")                                         # обычная группа: выйти и удалить
        kick = next(r for r in asked if isinstance(r, functions.messages.DeleteChatUserRequest))
        self.assertEqual((kick.chat_id, kick.user_id), (4, types.InputUserSelf()))
        self.assertIsInstance(asked[-1], functions.messages.DeleteHistoryRequest)
        await t.leave("-1001000000002")
        self.assertIsInstance(asked[-1], functions.channels.LeaveChannelRequest)
        self.assertFalse(t.chat_info("-1001000000002")["joined"])
        for wrong in (t.delete_chat("-1001000000001"), t.leave("102"), t.leave("-4")):
            with self.assertRaises(UserError):
                await wrong

    async def test_block_and_service_chat(self):
        from telethon import functions, types
        t, asked = await self._tg()
        await t.set_blocked("101", True)
        self.assertEqual((type(asked[-1]), asked[-1].id), (functions.contacts.BlockRequest, types.InputPeerUser(101, 1)))
        self.assertTrue(await t.is_blocked("101"))                         # из памяти, без запроса
        await t.set_blocked("101", False)
        self.assertIsInstance(asked[-1], functions.contacts.UnblockRequest)
        self.assertEqual(len(asked), 2)
        with self.assertRaises(UserError):
            await t.set_blocked("-4", True)                                # группу не блокируют
        for call in (t.set_mute("777000", 0), t.set_pinned("777000", True), t.set_archived("777000", True),
                     t.set_unread_mark("777000", True), t.read_chat("777000"), t.clear_history("777000"),
                     t.delete_chat("777000"), t.set_blocked("777000", True)):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), "Со служебным чатом Telegram Yukogram ничего не делает")
        self.assertEqual(len(asked), 2)

    async def test_create_group_invites_and_reports_missing(self):
        from telethon import errors, functions, types
        ch = types.Channel(id=55, title="Дача", photo=types.ChatPhotoEmpty(), date=None, access_hash=9,
                           megagroup=True, creator=True)
        invited = types.messages.InvitedUsers(updates=types.Updates(updates=[], users=[], chats=[], date=None, seq=0),
                                              missing_invitees=[types.MissingInvitee(user_id=102)])
        t, asked = await self._tg({functions.channels.CreateChannelRequest: SimpleNamespace(chats=[ch]),
                                   functions.channels.InviteToChannelRequest: invited})
        r = await t.create_chat("group", "Дача", "", ["101", "102"])
        self.assertEqual(r, {"id": "-1000000000055", "name": "Дача", "kind": "group", "missing": ["102"]})
        mk = next(x for x in asked if isinstance(x, functions.channels.CreateChannelRequest))
        self.assertEqual((mk.title, bool(mk.megagroup), bool(mk.broadcast)), ("Дача", True, False))
        self.assertEqual([u.user_id for u in asked[-1].users], [101, 102])
        self.assertEqual(t.chat_info(r["id"]), {"name": "Дача", "kind": "group", "can_post": True, "joined": True,
                                                "username": ""})
        self.assertEqual(t._dialogs_cache[0], 0.0)
        t.client.replies[functions.channels.InviteToChannelRequest] = errors.PeerFloodError(request=None)
        with self.assertLogs(tg.log, "WARNING"):
            r2 = await t.create_chat("group", "Дача 2", "", ["101"])  # приглашение не прошло — группа всё равно есть
        self.assertEqual((r2["id"], r2["missing"]), ("-1000000000055", ["101"]))
        t.client.replies[functions.channels.CreateChannelRequest] = SimpleNamespace(chats=[types.Channel(
            id=56, title="Канал", photo=types.ChatPhotoEmpty(), date=None, access_hash=9, broadcast=True, creator=True)])
        r3 = await t.create_chat("channel", "Канал", "о жизни")
        self.assertEqual((r3["kind"], bool(asked[-1].broadcast), asked[-1].about), ("channel", True, "о жизни"))

    async def test_errors_in_plain_russian(self):
        from telethon import errors, functions
        t, _ = await self._tg({
            functions.messages.ToggleDialogPinRequest: errors.PinnedDialogsTooMuchError(request=None),
            functions.folders.EditPeerFoldersRequest: errors.FloodWaitError(request=None, capture=30),
            functions.channels.CreateChannelRequest: errors.ChannelsTooMuchError(request=None),
            functions.contacts.BlockRequest: errors.RPCError(request=None, message="SOMETHING_ODD", code=400)})
        with self.assertRaises(UserError) as cm:
            await t.set_pinned("101", True)
        self.assertEqual(str(cm.exception), "Закреплено уже слишком много чатов — сначала открепи какой-нибудь")
        self.assertFalse(t.chat_flags("101")["pinned"])                    # не вышло — флаг прежний
        with self.assertRaises(tg.FloodWait) as cm:
            await t.set_archived("101", True)
        self.assertEqual(cm.exception.seconds, 30)
        with self.assertRaises(UserError) as cm:
            await t.create_chat("group", "Дача", "", ["101"])
        self.assertEqual(str(cm.exception), "Ты уже в слишком многих группах и каналах — выйди из ненужных и попробуй снова")
        with self.assertRaises(UserError) as cm:
            await t.set_blocked("101", True)
        self.assertTrue(str(cm.exception).startswith("Telegram не заблокировал"))


class DemoActions(T.EngineCase):
    async def items(self):
        return {c["id"]: c for c in await self.engine.tg.dialogs()}

    async def test_demo_actions_change_list(self):
        t = self.engine.tg
        await t.set_pinned("101", True)
        await t.set_mute("101", tg.MUTE_FOREVER)
        await t.set_archived("102", True)
        await t.set_unread_mark("-1005", True)
        items = await self.items()
        self.assertEqual((items["101"]["pinned"], items["101"]["muted_until"]), (True, tg.MUTE_FOREVER))
        self.assertTrue(items["102"]["archived"] and items["-1005"]["unread_mark"])
        await t.read_chat("101")
        self.assertEqual((await self.items())["101"]["unread"], 0)
        await t.clear_history("102")
        self.assertIn("102", await self.items())                           # очищенный чат остаётся в списке
        self.assertEqual([m["text"] for m in await t.history("102")], ["История очищена"])
        await t.delete_chat("101")
        await t.leave("-1001000000001")
        items = await self.items()
        self.assertFalse({"101", "-1001000000001"} & set(items))
        self.assertFalse(t.chat_info("101")["joined"])
        with self.assertRaises(UserError):
            await t.leave("-1004")                                         # обычная группа — «Удалить чат»
        self.assertEqual([c[0] for c in t.chat_calls],
                         ["pin", "mute", "archive", "unread", "read", "clear", "delete", "leave"])

    async def test_demo_create(self):
        t = self.engine.tg
        r = await t.create_chat("group", "Дача", "", ["101", "102"])
        self.assertEqual((r["name"], r["kind"], r["missing"]), ("Дача", "group", ["102"]))  # Макс не даёт звать себя
        self.assertIn(r["id"], await self.items())
        self.assertTrue(t.chat_info(r["id"])["can_post"])
        self.assertEqual([m["text"] for m in await t.history(r["id"])], ["Группа «Дача» создана"])

    async def test_demo_clear_reports_only_fresh_messages_and_guards(self):
        t = self.engine.tg
        gone: list = []

        async def on_deleted(chat, ids):
            gone.append((chat, ids))
        t.on_deleted = on_deleted
        sent = await t.send("101", ["привет"])
        await t.clear_history("101")
        self.assertEqual(gone, [(None, [sent[0]["id"]])])                 # сид-номера повторяются в чатах — их не называем
        for call in (t.set_mute("777000", 0), t.clear_history("777000"), t.leave("101"), t.set_blocked("-1004", True)):
            with self.assertRaises(UserError):
                await call
        self.assertEqual([c[0] for c in t.chat_calls], ["clear"])

    async def test_demo_service_chat_with_leading_zero(self):
        with self.assertRaises(UserError):
            await self.engine.tg.set_mute("0777000", 0)
        self.assertEqual(self.engine.tg.chat_calls, [])


class TgActionsGuards(TgCase):
    DONE = None

    def done(self):
        from telethon import types
        return types.messages.AffectedHistory(pts=1, pts_count=1, offset=0)

    async def test_unknown_group_is_refused_not_taken_for_private(self):
        from telethon import functions
        t, asked = await self._tg({functions.messages.DeleteHistoryRequest: self.done()})
        for call in (t.delete_chat("-77", both=True), t.clear_history("-77", both=True), t.leave("-77"),
                     t.set_blocked("-77", True)):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), "Не нашёл этот чат в списке — обнови список чатов и попробуй снова")
        self.assertEqual(asked, [])                                        # ничего опасного не отправлено

    async def test_group_missing_from_cache_is_found_after_refresh(self):
        from telethon import functions
        t, asked = await self._tg({functions.messages.DeleteHistoryRequest: self.done()})
        del t._chats["-4"]
        await t.delete_chat("-4", both=True)                               # обычная группа: выходим, а не revoke
        kinds = [type(r) for r in asked]
        self.assertIn(functions.messages.DeleteChatUserRequest, kinds)
        self.assertFalse(asked[-1].revoke)

    async def test_revoke_only_for_private(self):
        from telethon import functions
        t, asked = await self._tg({functions.messages.DeleteHistoryRequest: self.done()})
        await t.clear_history("-4", both=True)
        self.assertFalse(asked[-1].revoke)
        await t.delete_chat("101", both=True)
        self.assertTrue(asked[-1].revoke and not asked[-1].just_clear)

    async def test_delete_group_already_left_still_wipes(self):
        from telethon import errors, functions
        t, asked = await self._tg({
            functions.messages.DeleteChatUserRequest: errors.UserNotParticipantError(request=None),
            functions.messages.DeleteHistoryRequest: self.done()})
        await t.delete_chat("-4")
        self.assertIsInstance(asked[-1], functions.messages.DeleteHistoryRequest)
        self.assertFalse(t.chat_info("-4")["joined"])

    async def test_delete_group_left_but_wipe_failed_is_marked_left(self):
        from telethon import errors, functions
        t, asked = await self._tg({
            functions.messages.DeleteHistoryRequest: errors.RPCError(request=None, message="ODD", code=400)})
        with self.assertRaises(UserError):
            await t.delete_chat("-4")
        self.assertFalse(t.chat_info("-4")["joined"])                      # вышли насовсем — повтор не упрётся в «не участник»

    async def test_retry_hint_names_the_pressed_button(self):
        from telethon import functions, types
        endless = types.messages.AffectedHistory(pts=1, pts_count=1, offset=9)
        t, _ = await self._tg({functions.messages.DeleteHistoryRequest: endless})
        with self.assertRaises(UserError) as cm:
            await t.delete_chat("101")
        self.assertIn("«Удалить чат»", str(cm.exception))
        with self.assertRaises(UserError) as cm:
            await t.clear_history("101")
        self.assertIn("«Очистить историю»", str(cm.exception))

    async def test_failed_notify_read_sends_no_update(self):
        from telethon import errors, functions
        t, asked = await self._tg({
            functions.account.GetNotifySettingsRequest: errors.RPCError(request=None, message="ODD", code=400)})
        with self.assertRaises(UserError):
            await t.set_mute("101", 0)
        self.assertFalse(any(isinstance(r, functions.account.UpdateNotifySettingsRequest) for r in asked))

    async def test_service_chat_with_leading_zero(self):
        t, asked = await self._tg()
        with self.assertRaises(UserError):
            await t.delete_chat("0777000")
        self.assertEqual(asked, [])
