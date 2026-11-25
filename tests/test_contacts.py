"""Контакты и свой профиль как в Telegram: контакты, «Мой профиль», конфиденциальность.

Запуск из корня репозитория:  python -m unittest discover -s tests -p test_contacts.py -v
"""
from __future__ import annotations

import datetime as dt
import json
import time
import unittest
from types import SimpleNamespace

import test_safety as T  # noqa: F401 — пути к app/ и временная папка данных, до импорта yukogram
from test_chats import TgCase  # noqa: E402 — настоящий tg.TG с поддельным клиентом Telethon

from yukogram import demo, tg  # noqa: E402
from yukogram.config import UserError  # noqa: E402


class ContactHelpers(unittest.TestCase):
    def test_contact_dict_and_seen(self):
        from telethon import types
        was = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=30)
        lena = types.User(id=301, first_name="Лена", last_name="Смирнова", username="lena_s", phone="972500000301",
                          status=types.UserStatusOffline(was_online=was), mutual_contact=True, access_hash=5)
        c = tg.contact_dict(lena)
        self.assertEqual({k: v for k, v in c.items() if k != "status"},
                         {"id": "301", "name": "Лена Смирнова", "first_name": "Лена", "last_name": "Смирнова",
                          "username": "lena_s", "phone": "+972500000301", "online": False,
                          "seen": int(was.timestamp()), "mutual": True})
        self.assertTrue(c["status"].startswith("был(а) "))
        self.assertFalse(tg.contact_dict(lena, mutual=False)["mutual"])        # из списка контактов — его флаг
        anya = tg.contact_dict(types.User(id=101, first_name="Аня", access_hash=1, status=types.UserStatusOnline(
            expires=dt.datetime.now(dt.timezone.utc))))
        self.assertEqual((anya["status"], anya["online"], anya["phone"], anya["last_name"], anya["mutual"]),
                         ("в сети", True, "", "", False))
        self.assertAlmostEqual(anya["seen"], time.time(), delta=5)
        self.assertEqual(tg.contact_dict(types.User(id=302, first_name="Катя", access_hash=1))["status"], "был(а) давно")
        self.assertEqual(tg.contact_item("9", "", "")["name"], "Без имени")
        self.assertEqual(tg.seen_info(types.UserStatusLastWeek())[:2], ("был(а) на этой неделе", False))
        self.assertLess(tg.seen_from("month")[2], tg.seen_from("week")[2])      # давнее — ниже в списке
        self.assertLess(tg.seen_from("week")[2], tg.seen_from("recently")[2])
        self.assertLess(tg.seen_from("recently")[2], tg.seen_from("online")[2])

    def test_person_id(self):
        self.assertEqual(tg.person_id(" 0101 ", 1), "101")
        service = "Со служебным чатом Telegram Yukogram ничего не делает"
        for bad, text in (("777000", service), ("0777000", service), ("1", "Это ты сам — себя в контакты не добавляют"),
                          ("-1004", "В контакты можно добавить только человека"),
                          ("abc", "В контакты можно добавить только человека"),
                          ("", "В контакты можно добавить только человека"),
                          ("0", "В контакты можно добавить только человека")):
            with self.assertRaises(UserError, msg=bad) as cm:
                tg.person_id(bad, 1)
            self.assertEqual(str(cm.exception), text)


class TgContacts(TgCase):
    def list_reply(self):
        from telethon import types
        users = [types.User(id=101, first_name="Аня", phone="972500000101", contact=True, mutual_contact=True,
                            access_hash=1, status=types.UserStatusRecently()),
                 types.User(id=102, first_name="Макс", phone="972500000102", contact=True, access_hash=1),
                 types.User(id=301, first_name="Лена", last_name="Смирнова", contact=True, access_hash=5,
                            status=types.UserStatusLastWeek()),
                 types.User(id=666, first_name="Удалённый", deleted=True, access_hash=6)]
        return types.contacts.Contacts(contacts=[types.Contact(101, True), types.Contact(102, True),
                                                 types.Contact(301, False), types.Contact(666, False)],
                                       saved_count=0, users=users)

    async def test_contacts_list_registers_chats(self):
        from telethon import functions
        t, asked = await self._tg({functions.contacts.GetContactsRequest: self.list_reply()})
        items = {c["id"]: c for c in await t.contacts()}
        self.assertEqual(set(items), {"101", "102", "301"})                    # удалённых аккаунтов нет
        self.assertEqual(asked[-1].hash, 0)
        self.assertEqual((items["301"]["name"], items["301"]["mutual"], items["101"]["phone"]),
                         ("Лена Смирнова", False, "+972500000101"))
        self.assertEqual(t.chat_info("301"), {"name": "Лена Смирнова", "kind": "private", "can_post": True,
                                              "joined": True, "username": ""})  # написать можно и без переписки
        n = len(asked)
        self.assertTrue(await t.is_contact("301") and await t.is_contact("102"))
        self.assertEqual(len(asked), n)                                         # уже знаем — без запросов

    async def test_is_contact_sources(self):
        from telethon import errors, functions, types
        t, asked = await self._tg()
        self.assertTrue(await t.is_contact("101"))                             # из списка чатов — без запроса
        self.assertFalse(await t.is_contact("102"))
        self.assertTrue(await t.is_contact("102", known=True))                 # свежий ответ профиля важнее списка
        self.assertEqual(asked, [])
        t._remember(types.User(id=888, first_name="Кира", access_hash=8))      # нашли поиском
        t.client.replies[functions.users.GetUsersRequest] = [types.User(id=888, contact=True, access_hash=8)]
        self.assertTrue(await t.is_contact("888"))
        self.assertTrue(await t.is_contact("888"))
        self.assertEqual(len(asked), 1)                                         # ответ помним
        for not_person in ("-4", "777000", "1", "0777000", "abc"):            # группа, служебный чат, ты сам
            self.assertFalse(await t.is_contact(not_person))
        self.assertEqual(len(asked), 1)
        t._remember(types.User(id=889, first_name="Тихий", access_hash=9))
        t.client.replies[functions.users.GetUsersRequest] = errors.FloodWaitError(request=None, capture=9)
        with self.assertLogs("yukogram.tg", "WARNING") as logs:
            self.assertFalse(await t.is_contact("889"))                        # Telegram отказал — меню всё равно откроется
        self.assertIn("FloodWaitError", logs.output[0])
        t.me = {"id": 2}                                                        # другой аккаунт — чужих ответов не помним
        t.client.replies[functions.users.GetUsersRequest] = [types.User(id=888, contact=False, access_hash=8)]
        self.assertFalse(await t.is_contact("888"))

    async def test_import_contact(self):
        from telethon import functions, types

        def found(req):
            c = req.contacts[0]
            return types.contacts.ImportedContacts(
                imported=[types.ImportedContact(user_id=401, client_id=c.client_id)], popular_invites=[],
                retry_contacts=[], users=[types.User(id=401, first_name=c.first_name, last_name=c.last_name,
                                                     phone="972500000401", contact=True, access_hash=4)])
        t, asked = await self._tg({functions.contacts.ImportContactsRequest: found})
        got = await t.import_contact("+972500000401", "Серёжа", "Волков")
        sent = asked[-1].contacts[0]
        self.assertEqual((sent.phone, sent.first_name, sent.last_name), ("+972500000401", "Серёжа", "Волков"))
        self.assertEqual((got["id"], got["name"], got["phone"]), ("401", "Серёжа Волков", "+972500000401"))
        self.assertTrue(t.chat_info("401")["joined"] and await t.is_contact("401"))
        self.assertEqual(t._dialogs_cache[0], 0.0)                               # список чатов — свежий
        t.client.replies[functions.contacts.ImportContactsRequest] = types.contacts.ImportedContacts(
            imported=[], popular_invites=[], retry_contacts=[], users=[])
        self.assertIsNone(await t.import_contact("+972500009999", "Никто", ""))   # такого номера в Telegram нет
        t.client.replies[functions.contacts.ImportContactsRequest] = lambda r: types.contacts.ImportedContacts(
            imported=[], popular_invites=[], retry_contacts=[r.contacts[0].client_id], users=[])
        with self.assertRaises(UserError) as cm:
            await t.import_contact("+972500000402", "Вика", "")
        self.assertEqual(str(cm.exception), "Telegram сейчас не дал добавить этот номер — попробуй позже")

    async def test_import_contact_filters_answer(self):
        from telethon import functions, types

        def answer(user):
            return lambda r: types.contacts.ImportedContacts(
                imported=[types.ImportedContact(user_id=user.id, client_id=r.contacts[0].client_id)],
                popular_invites=[], retry_contacts=[], users=[user])
        me = types.User(id=1, first_name="Я", is_self=True, access_hash=1)
        t, _ = await self._tg({functions.contacts.ImportContactsRequest: answer(me)})
        before = dict(t._chats)
        with self.assertRaises(UserError) as cm:
            await t.import_contact("+972500000001", "Я", "")
        self.assertEqual(str(cm.exception), "Это ты сам — себя в контакты не добавляют")
        self.assertEqual(t._chats, before)
        t.client.replies[functions.contacts.ImportContactsRequest] = answer(
            types.User(id=555, first_name="Бот", bot=True, access_hash=5))
        self.assertIsNone(await t.import_contact("+972500000555", "Бот", ""))
        self.assertNotIn("555", t._chats)

    async def test_contacts_map_expires_and_fresh_wins(self):
        from telethon import functions, types
        t, asked = await self._tg({functions.contacts.GetContactsRequest: self.list_reply()})
        await t.contacts()
        self.assertTrue(await t.is_contact("301"))
        t.client.replies[functions.contacts.GetContactsRequest] = types.contacts.Contacts(
            contacts=[types.Contact(101, True)], saved_count=0,
            users=[types.User(id=101, first_name="Аня", contact=True, access_hash=1)])
        await t.contacts()                                                      # 301 пропал из полного списка
        t._chats["301"].pop("contact")
        n = len(asked)
        self.assertFalse(await t.is_contact("301"))
        self.assertEqual(len(asked), n)
        self.assertTrue(await t.is_contact("101"))
        self.assertFalse(await t.is_contact("101", known=False))                # свежий ответ побеждает устаревший
        self.assertFalse(await t.is_contact("101"))
        self.assertTrue(await t.is_contact("101", known=True))
        self.assertTrue(await t.is_contact("101"))

    async def test_save_and_delete_contact(self):
        from telethon import functions, types

        def upd(*users):
            return types.Updates(updates=[], users=list(users), chats=[], date=None, seq=0)
        t, asked = await self._tg({
            functions.contacts.GetContactsRequest: self.list_reply(),
            functions.contacts.AddContactRequest: lambda r: upd(types.User(
                id=r.id.user_id, first_name=r.first_name, last_name=r.last_name, contact=True, access_hash=1)),
            functions.contacts.DeleteContactsRequest: upd(types.User(id=102, first_name="Макс", access_hash=1))})
        await t.contacts()
        got = await t.save_contact("102", "Максим", "Котов")
        req = asked[-1]
        self.assertEqual((req.id, req.first_name, req.last_name, req.phone, bool(req.add_phone_privacy_exception)),
                         (types.InputUser(102, 1), "Максим", "Котов", "972500000102", False))  # свой номер не открываем
        self.assertEqual((got["name"], t.chat_info("102")["name"]), ("Максим Котов", "Максим Котов"))
        t._remember(types.User(id=888, first_name="Кира", access_hash=8))
        await t.save_contact("888", "Кира", "")                                 # из профиля: номера не знаем
        self.assertEqual(asked[-1].phone, "")
        self.assertTrue(t.chat_info("888")["joined"] and await t.is_contact("888"))  # теперь ей можно писать
        self.assertEqual(await t.delete_contact("102"), {"id": "102", "name": "Макс"})
        self.assertEqual(asked[-1].id, [types.InputUser(102, 1)])
        self.assertFalse(await t.is_contact("102"))
        self.assertEqual((t.chat_info("102")["name"], t._dialogs_cache[0]), ("Макс", 0.0))

    async def test_contact_guards(self):
        t, asked = await self._tg()
        for call in (t.save_contact("777000", "Т", ""), t.delete_contact("777000"), t.save_contact("-4", "Работа", ""),
                     t.delete_contact("1")):
            with self.assertRaises(UserError):
                await call
        self.assertEqual(asked, [])
        t.state = "connecting"
        for call in (t.contacts(), t.import_contact("+972500000401", "Серёжа", ""), t.is_contact("101")):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), "Сначала подключи Telegram в настройках")
        self.assertEqual(asked, [])


class DemoContacts(T.EngineCase):
    async def test_demo_contacts(self):
        t = self.engine.tg
        items = {c["id"]: c for c in await t.contacts()}
        self.assertEqual(set(items), {"101", "102", "103", "301", "302"})
        self.assertEqual((items["301"]["name"], items["101"]["status"], items["101"]["online"]),
                         ("Лена Смирнова", "в сети", True))
        self.assertTrue(t.chat_info("301")["joined"])                          # написать можно, хоть переписки нет
        self.assertEqual(await t.history("301"), [])
        self.assertNotIn("301", {c["id"] for c in await t.dialogs()})          # пустой чат — не в списке, как в Telegram
        self.assertTrue(await t.is_contact("102"))
        self.assertFalse(await t.is_contact("888"))
        self.assertIsNone(await t.import_contact("+972500009999", "Никто", ""))
        new = await t.import_contact("+972500000401", "Серёжа", "")
        self.assertEqual((new["id"], new["name"]), ("401", "Серёжа"))
        self.assertTrue(t.chat_info("401")["joined"])
        await t.save_contact("888", "Кира", "Публичная")
        self.assertTrue(await t.is_contact("888") and t.chat_info("888")["joined"])
        await t.save_contact("102", "Максим", "")
        self.assertEqual(t.chat_info("102")["name"], "Максим")
        self.assertEqual(await t.delete_contact("102"), {"id": "102", "name": "Макс"})
        self.assertFalse(await t.is_contact("102"))
        self.assertIn("102", {c["id"] for c in await t.dialogs()})             # переписка остаётся
        self.assertEqual([c[0] for c in t.contact_calls], ["import", "import", "save", "save", "delete"])
        with self.assertRaises(UserError):
            await t.delete_contact("777000")
        demo.CHAOS["flood_wait"] = 30
        with self.assertRaises(tg.FloodWait):
            await t.save_contact("101", "Аня", "")
