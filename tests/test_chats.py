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
