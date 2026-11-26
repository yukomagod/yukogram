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
                                              "joined": True, "username": "", "bot": False, "deleted": False})  # написать можно и без переписки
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
            self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)  # подключается — так и говорим
        self.assertEqual(asked, [])


class DemoContacts(T.EngineCase):
    async def test_demo_contacts(self):
        t = self.engine.tg
        items = {c["id"]: c for c in await t.contacts()}
        self.assertEqual(set(items), {"101", "102", "103", "104", "301", "302"})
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


class PrivacyRules(unittest.TestCase):
    def test_privacy_rule(self):
        from telethon import types
        rule = tg.privacy_rule
        self.assertEqual(rule([types.PrivacyValueAllowAll()]), {"value": "all", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueAllowContacts()]), {"value": "contacts", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueAllowContacts(), types.PrivacyValueDisallowAll()]),
                         {"value": "contacts", "exceptions": False})
        self.assertEqual(rule([]), {"value": "nobody", "exceptions": False})
        self.assertEqual(rule([types.PrivacyValueDisallowUsers(users=[101]), types.PrivacyValueAllowAll()]),
                         {"value": "all", "exceptions": True})
        self.assertEqual(rule([types.PrivacyValueAllowChatParticipants(chats=[4]), types.PrivacyValueDisallowAll()]),
                         {"value": "nobody", "exceptions": True})

    def test_privacy_input_keeps_exceptions(self):
        from telethon import types
        users = [types.User(id=101, access_hash=11), types.User(id=102, access_hash=12)]
        rules = [types.PrivacyValueAllowUsers(users=[101]), types.PrivacyValueDisallowChatParticipants(chats=[4]),
                 types.PrivacyValueDisallowUsers(users=[102]), types.PrivacyValueAllowContacts(),
                 types.PrivacyValueDisallowAll()]
        self.assertEqual(tg.privacy_input(rules, users, "nobody"), [
            types.InputPrivacyValueAllowUsers(users=[types.InputUser(101, 11)]),
            types.InputPrivacyValueDisallowChatParticipants(chats=[4]),
            types.InputPrivacyValueDisallowUsers(users=[types.InputUser(102, 12)]),
            types.InputPrivacyValueDisallowAll()])                              # исключения — те же и в том же порядке
        self.assertEqual(tg.privacy_input([types.PrivacyValueAllowAll()], [], "contacts"),
                         [types.InputPrivacyValueAllowContacts()])
        self.assertEqual(tg.privacy_input([], [], "all"), [types.InputPrivacyValueAllowAll()])
        for odd in ([types.PrivacyValueAllowUsers(users=[999])],               # человека нет в ответе — потерялся бы
                    [SimpleNamespace()]):                                       # незнакомое правило
            with self.assertRaises(UserError) as cm:
                tg.privacy_input(odd, users, "all")
            self.assertEqual(str(cm.exception), "Не получилось сохранить исключения — поменяй это в Telegram на телефоне")


class TgProfile(TgCase):
    def full(self, photo=None, **me):
        from telethon import types
        user = types.User(id=1, is_self=True, access_hash=1,
                          **{"first_name": "Кирилл", "username": "kirill", "phone": "972501112233", **me})
        return types.users.UserFull(full_user=types.UserFull(
            id=1, settings=types.PeerSettings(), notify_settings=types.PeerNotifySettings(), common_chats_count=0,
            about="люблю доту", profile_photo=photo), chats=[], users=[user])

    async def test_my_profile_and_update(self):
        from telethon import functions, types
        photo = types.Photo(id=5, access_hash=6, file_reference=b"r", date=None, sizes=[], dc_id=2)
        me = {"first_name": "Кирилл", "last_name": None, "username": "kirill"}

        def change(r):
            if isinstance(r, functions.account.UpdateProfileRequest):
                me.update(first_name=r.first_name, last_name=r.last_name or None)
            else:
                me.update(username=r.username or None)
            return types.User(id=1, is_self=True, access_hash=1, **me)
        t, asked = await self._tg({functions.users.GetFullUserRequest: lambda r: self.full(photo, **me),
                                   functions.account.UpdateProfileRequest: change,
                                   functions.account.UpdateUsernameRequest: change})
        said = []
        t.on_status = said.append
        self.assertEqual(await t.my_profile(), {"id": "1", "first_name": "Кирилл", "last_name": "",
                                                "about": "люблю доту", "username": "kirill", "phone": "+972501112233",
                                                "premium": False, "photo": True})
        self.assertEqual(asked[-1].id, types.InputUserSelf())
        await t.update_profile("Кирилл", "Иванов", "")
        upd = next(r for r in asked if isinstance(r, functions.account.UpdateProfileRequest))
        self.assertEqual((upd.first_name, upd.last_name, upd.about), ("Кирилл", "Иванов", ""))  # "" — убрать «о себе»
        self.assertEqual((t.me["name"], said[-1]["me"]["name"]), ("Кирилл Иванов", "Кирилл Иванов"))  # окно узнаёт сразу
        self.assertEqual((await t.set_username("kirill_2"))["username"], "kirill_2")
        self.assertEqual(t.me["username"], "kirill_2")
        self.assertEqual((await t.set_username(""))["username"], "")            # пустое — убрать @
        self.assertEqual(asked[-2].username, "")

    async def test_username_errors_in_plain_russian(self):
        from telethon import errors, functions
        t, asked = await self._tg({functions.account.CheckUsernameRequest: True,
                                   functions.account.UpdateUsernameRequest: errors.UsernameOccupiedError(request=None)})
        self.assertTrue(await t.check_username("kirill_new"))
        self.assertEqual(asked[-1].username, "kirill_new")
        with self.assertRaises(UserError) as cm:
            await t.set_username("kirill_new")
        self.assertEqual(str(cm.exception), "Это имя пользователя уже занято")
        t.client.replies[functions.account.CheckUsernameRequest] = errors.UsernamePurchaseAvailableError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.check_username("kotik")
        self.assertEqual(str(cm.exception), "Это имя продаётся на Fragment — его можно только купить")
        t.client.replies[functions.account.UpdateUsernameRequest] = errors.FloodWaitError(request=None, capture=120)
        with self.assertRaises(tg.FloodWait) as cm:
            await t.set_username("kirill_new")
        self.assertEqual(cm.exception.seconds, 120)

    async def test_photo_set_delete_and_show(self):
        from telethon import errors, functions, types
        photo = types.Photo(id=5, access_hash=6, file_reference=b"r", date=None, sizes=[], dc_id=2)
        t, asked = await self._tg({functions.users.GetFullUserRequest: self.full(photo),
                                   functions.photos.UploadProfilePhotoRequest: SimpleNamespace(photo=photo),
                                   functions.photos.DeletePhotosRequest: [5]})
        uploaded, names = [], []

        async def upload_file(path, **kw):
            uploaded.append(path)
            names.append(kw.get("file_name"))
            return types.InputFile(id=9, parts=1, name="me.jpg", md5_checksum="")

        async def download_profile_photo(who, file=None, download_big=False):
            return demo.demo_png(16, 16) if who == "me" and file is bytes and download_big else None
        t.client.upload_file, t.client.download_profile_photo = upload_file, download_profile_photo
        jpg = T.DATA / "me.jpg"
        jpg.write_bytes(bytes([0xFF, 0xD8, 0xFF]) + b"0" * 32)
        self.assertTrue((await t.set_photo(str(jpg)))["photo"])
        up = next(r for r in asked if isinstance(r, functions.photos.UploadProfilePhotoRequest))
        self.assertEqual((uploaded, up.file.id, up.video, bool(up.fallback)), ([str(jpg)], 9, None, False))
        png = T.DATA / "me2.png"
        png.write_bytes(demo.demo_png(16, 16))
        await t.set_photo(str(png))
        self.assertEqual(names, ["photo.jpg", "photo.png"])                     # тип — по байтам, не по имени .bin
        await t.delete_photo()
        gone = next(r for r in asked if isinstance(r, functions.photos.DeletePhotosRequest))
        self.assertEqual(gone.id, [types.InputPhoto(5, 6, b"r")])               # снимаем именно текущее
        self.assertEqual(await t.my_photo(), ("image/png", demo.demo_png(16, 16)))
        t.client.replies[functions.users.GetFullUserRequest] = self.full(types.PhotoEmpty(id=0))
        with self.assertRaises(UserError) as cm:
            await t.delete_photo()
        self.assertEqual(str(cm.exception), "Фото профиля и так нет")
        t.client.replies[functions.photos.UploadProfilePhotoRequest] = errors.PhotoCropSizeSmallError(request=None)
        with self.assertRaises(UserError) as cm:
            await t.set_photo(str(jpg))
        self.assertEqual(str(cm.exception), "Фото слишком маленькое — выбери побольше")
        with self.assertRaises(UserError) as cm:                                # файла нет — «не открыть»
            await t.set_photo(str(T.DATA / "нет.jpg"))
        self.assertEqual(str(cm.exception), "Не получилось открыть эту картинку — выбери другую")

        async def lost(path, **kw):
            raise ConnectionError("нет связи")
        t.client.upload_file = lost
        with self.assertRaises(ConnectionError):                                # обрыв связи — не «плохая картинка»
            await t.set_photo(str(jpg))

        async def broken(*a, **kw):
            raise ConnectionError("нет связи")
        t.client.download_profile_photo = broken
        with self.assertLogs("yukogram.tg", "WARNING") as logs:
            self.assertIsNone(await t.my_photo())                               # нет фото или нет связи — None
        self.assertIn("ConnectionError", logs.output[0])

    async def test_privacy_read_and_set_keeps_exceptions(self):
        from telethon import functions, types
        now = {types.InputPrivacyKeyStatusTimestamp: [types.PrivacyValueAllowContacts()],
               types.InputPrivacyKeyPhoneNumber: [types.PrivacyValueAllowUsers(users=[101]),
                                                  types.PrivacyValueDisallowAll()]}
        t, asked = await self._tg({
            functions.account.GetPrivacyRequest: lambda r: types.account.PrivacyRules(
                rules=now.get(type(r.key), [types.PrivacyValueAllowAll()]), chats=[],
                users=[types.User(id=101, access_hash=11)]),
            functions.account.SetPrivacyRequest: lambda r: types.account.PrivacyRules(
                rules=[types.PrivacyValueAllowUsers(users=[101]), types.PrivacyValueAllowContacts()], chats=[],
                users=[])})
        got = await t.privacy()
        self.assertEqual(list(got), ["last_seen", "phone", "photo", "forwards", "calls", "invites"])
        self.assertEqual((got["last_seen"], got["phone"], got["calls"]),
                         ({"value": "contacts", "exceptions": False}, {"value": "nobody", "exceptions": True},
                          {"value": "all", "exceptions": False}))
        self.assertEqual([type(r.key).__name__ for r in asked], [
            "InputPrivacyKeyStatusTimestamp", "InputPrivacyKeyPhoneNumber", "InputPrivacyKeyProfilePhoto",
            "InputPrivacyKeyForwards", "InputPrivacyKeyPhoneCall", "InputPrivacyKeyChatInvite"])
        self.assertEqual(await t.set_privacy("phone", "contacts"), {"value": "contacts", "exceptions": True})
        self.assertIsInstance(asked[-2], functions.account.GetPrivacyRequest)  # исключения — свежие, прямо перед сохранением
        s = asked[-1]
        self.assertIsInstance(s.key, types.InputPrivacyKeyPhoneNumber)
        self.assertEqual(s.rules, [types.InputPrivacyValueAllowUsers(users=[types.InputUser(101, 11)]),
                                   types.InputPrivacyValueAllowContacts()])
        n = len(asked)
        for key, value in (("voice", "nobody"), ("phone", "friends")):        # такой настройки или варианта нет
            with self.assertRaises(UserError):
                await t.set_privacy(key, value)
        self.assertEqual(len(asked), n)

    async def test_needs_telegram(self):
        t, asked = await self._tg()
        t.state = "connecting"
        for call in (t.my_profile(), t.update_profile("Я", "", ""), t.check_username("kirill"), t.privacy(),
                     t.set_privacy("phone", "all"), t.delete_photo()):
            with self.assertRaises(UserError) as cm:
                await call
            self.assertEqual(str(cm.exception), tg.CONNECTING_TEXT)  # подключается — так и говорим
        self.assertIsNone(await t.my_photo())
        self.assertEqual(asked, [])


class DemoProfile(T.EngineCase):
    async def test_demo_profile_and_privacy(self):
        t = self.engine.tg
        p = await t.my_profile()
        self.assertEqual((p["id"], p["first_name"], p["last_name"], p["username"], p["photo"], p["premium"]),
                         ("1", "Ты", "(демо)", "demo", True, False))
        await t.update_profile("Ты", "Новый", "о себе")
        self.assertEqual(((await t.my_profile())["about"], t.status()["me"]["name"]), ("о себе", "Ты Новый"))
        self.assertFalse(await t.check_username("max_dota"))
        self.assertTrue(await t.check_username("new_name"))
        with self.assertRaises(UserError) as cm:
            await t.check_username("yukogram")
        self.assertEqual(str(cm.exception), "Это имя продаётся на Fragment — его можно только купить")
        with self.assertRaises(UserError):
            await t.set_username("max_dota")
        self.assertEqual(((await t.set_username("new_name"))["username"], t.me["username"]), ("new_name", "new_name"))
        self.assertIn(("username", "new_name"), t.profile_calls)
        self.assertEqual((await t.my_photo())[0], "image/png")
        png = T.DATA / "me.png"
        png.write_bytes(demo.demo_png(24, 24))
        self.assertTrue((await t.set_photo(str(png)))["photo"])
        self.assertEqual(await t.my_photo(), ("image/png", png.read_bytes()))
        self.assertFalse((await t.delete_photo())["photo"])
        self.assertIsNone(await t.my_photo())
        with self.assertRaises(UserError):
            await t.delete_photo()                                              # фото и так нет
        self.assertEqual((await t.privacy())["phone"], {"value": "nobody", "exceptions": True})
        self.assertEqual(await t.set_privacy("phone", "contacts"), {"value": "contacts", "exceptions": True})
        self.assertEqual((await t.privacy())["phone"]["value"], "contacts")
        self.assertEqual(t.profile_calls[-1], ("privacy", "phone", "contacts"))

    async def test_demo_profile_flood_wait_once(self):
        t = self.engine.tg
        demo.CHAOS["flood_wait"] = 30
        with self.assertRaises(tg.FloodWait):
            await t.update_profile("Ты", "", "")
        self.assertEqual(demo.CHAOS["flood_wait"], 0)
        self.assertEqual(t.profile_calls, [])
        await t.update_profile("Ты", "", "")
        self.assertEqual(t.profile_calls, [("profile", "Ты", "", "")])


class EngineContacts(T.EngineCase):
    async def test_contacts_sorted_like_telegram(self):
        self.assertEqual([c["id"] for c in await self.engine.contacts_list()], ["101", "102", "104", "301", "103", "302"])

    async def test_add_contact_normalizes_phone_and_checks(self):
        e = self.engine
        for phone, first, last in (("12345", "Вася", ""), ("050 123 4567", "Вася", ""), ("+12345678901234567", "Вася", ""),
                                   ("+972500000401", "  ", ""), ("+972500000401", "я" * 65, ""),
                                   ("+972500000401", "Вася", "я" * 65)):
            with self.assertRaises(UserError, msg=(phone, first, last)):
                await e.contact_add(phone, first, last)
        self.assertEqual(e.tg.contact_calls, [])                                # к Telegram с этим не ходили
        with self.assertRaises(UserError) as cm:
            await e.contact_add("+972 50 000-99-99", "Никто", "")
        self.assertEqual(str(cm.exception), "Такого номера нет в Telegram — или человек не даёт находить себя по номеру")
        r = await e.contact_add(" 00972 (50) 000-04-01 ", " Серёжа ", " Волков ")
        self.assertEqual(e.tg.contact_calls[-1], ("import", "+972500000401", "Серёжа", "Волков"))
        self.assertEqual((r["contact"]["id"], r["contact"]["name"]), ("401", "Серёжа Волков"))
        self.assertIn("401", {c["id"] for c in await e.contacts_list()})
        self.assertNotIn("500000401", json.dumps(list(e.journal.recent), ensure_ascii=False))    # номер — не в журнал

    async def test_rename_delete_and_refusals(self):
        e = self.engine
        r = await e.contact_save("102", " Максим ", "")
        self.assertEqual((r["contact"]["name"], e.tg.chat_info("102")["name"]), ("Максим", "Максим"))
        self.assertEqual(next(c for c in await e.chats_list() if c["id"] == "102")["name"], "Максим")
        self.assertEqual(await e.contact_delete("102"), {"id": "102", "name": "Макс"})
        for bad in ("777000", "0777000", "-1004", "1", "abc", ""):
            with self.assertRaises(UserError, msg=bad):
                await e.contact_delete(bad)
            with self.assertRaises(UserError, msg=bad):
                await e.contact_save(bad, "Имя", "")
        self.assertEqual([c[0] for c in e.tg.contact_calls], ["save", "delete"])
        demo.CHAOS["flood_wait"] = 45
        before = e._flood_until
        with self.assertRaises(UserError) as cm:
            await e.contact_save("101", "Аня", "")
        self.assertEqual(str(cm.exception), "Telegram просит подождать 45 сек — попробуй позже")
        self.assertEqual(e._flood_until, before)                                # авто-ответы не встают

    async def test_menu_and_profile_know_contacts(self):
        e = self.engine
        self.assertTrue((await e.chat_menu("101"))["contact"])
        self.assertFalse((await e.chat_menu("888"))["contact"])                 # человек из поиска
        self.assertFalse((await e.chat_menu("-1004"))["contact"])               # группа — не человек
        self.assertFalse((await e.profile("888"))["contact"])
        await e.contact_save("888", "Кира", "")
        self.assertTrue((await e.profile("888"))["contact"])
        menu = await e.chat_menu("888")
        self.assertTrue(menu["contact"] and "mute" in menu["can"])              # контакт — можно писать и всё остальное
        await e.contact_delete("101")
        self.assertFalse((await e.chat_menu("101"))["contact"])
        self.assertFalse((await e.profile("101"))["contact"])

    async def test_contact_does_not_apply_to_self_bots_deleted(self):
        e = self.engine
        e.tg._chats["1"] = {**demo._chat("Ты", "private", [])}                  # свой аккаунт
        e.tg._chats["901"] = {**demo._chat("Бот", "private", []), "bot": True}
        e.tg._chats["902"] = {**demo._chat("Удалённый аккаунт", "private", []), "deleted": True}
        e.tg._chats["777000"] = {**demo._chat("Telegram", "private", [])}
        for cid in ("1", "901", "902", "777000"):
            self.assertIsNone((await e.chat_menu(cid))["contact"], cid)
            self.assertIsNone((await e.profile(cid))["contact"], cid)
        self.assertIsNotNone((await e.chat_menu("101"))["contact"])             # у обычного человека — да/нет
        self.assertFalse((await e.profile("888"))["contact"])

    async def test_add_own_number_refused(self):
        e = self.engine
        e.tg.status = lambda: {"state": "ready", "phone": "+972 50 000-01-01", "me": e.tg.me}
        with self.assertRaises(UserError) as cm:
            await e.contact_add("00972500000101", "Я", "")
        self.assertEqual(str(cm.exception), "Это ты сам — себя в контакты не добавляют")
        self.assertEqual(e.tg.contact_calls, [])

    async def test_my_profile_checks(self):
        e = self.engine
        p = await e.me_profile()
        self.assertEqual((p["first_name"], p["about_max"]), ("Ты", 70))
        for first, last, about in (("", "", ""), ("я" * 65, "", ""), ("Ты", "я" * 65, "")):
            with self.assertRaises(UserError):
                await e.me_save(first, last, about)
        with self.assertRaises(UserError) as cm:
            await e.me_save("Ты", "", "я" * 71)
        self.assertEqual(str(cm.exception), "«О себе» — не длиннее 70 знаков (с Telegram Premium — до 140)")
        p = await e.me_save("  Ты  ", "Новый", "  люблю \n  доту  ")
        self.assertEqual((p["first_name"], p["last_name"], p["about"]), ("Ты", "Новый", "люблю доту"))
        self.assertEqual(e.tg.status()["me"]["name"], "Ты Новый")
        e.tg.me["premium"] = True
        self.assertEqual((await e.me_profile())["about_max"], 140)
        self.assertEqual(len((await e.me_save("Ты", "", "я" * 140))["about"]), 140)
        with self.assertRaises(UserError) as cm:
            await e.me_save("Ты", "", "я" * 141)
        self.assertEqual(str(cm.exception), "«О себе» — не длиннее 140 знаков")

    async def test_username_rules(self):
        e = self.engine
        rules = {"abc": "Имя пользователя — не короче 5 знаков", "a" * 33: "Имя пользователя — не длиннее 32 знаков",
                 "кирилл": "Можно только латинские буквы, цифры и _",
                 "1kirill": "Имя пользователя начинается с латинской буквы",
                 "_kirill": "Имя пользователя начинается с латинской буквы",
                 "kirill_": "Имя пользователя не может кончаться на _"}
        for name, text in rules.items():
            self.assertEqual(await e.me_username_check(name), {"ok": False, "text": text})
            with self.assertRaises(UserError) as cm:
                await e.me_username_save(name)
            self.assertEqual(str(cm.exception), text)
        self.assertEqual(await e.me_username_check("@Demo"), {"ok": True, "text": "Это твоё имя пользователя"})
        self.assertEqual(await e.me_username_check(""), {"ok": True, "text": "Без имени пользователя тебя не найдут по @"})
        self.assertEqual(e.tg.profile_calls, [])                                # с этим к Telegram не ходили
        self.assertEqual(await e.me_username_check("max_dota"), {"ok": False, "text": "Это имя уже занято"})
        self.assertEqual(await e.me_username_check("yukogram"),
                         {"ok": False, "text": "Это имя продаётся на Fragment — его можно только купить"})
        self.assertEqual(await e.me_username_check("new_name"), {"ok": True, "text": "Свободно"})
        self.assertEqual((await e.me_username_save("@New_Name"))["username"], "new_name")   # демо хранит строчными
        n = len(e.tg.profile_calls)
        await e.me_username_save("new_name")                                    # то же имя в другом регистре — без запроса
        self.assertEqual(len(e.tg.profile_calls), n)
        demo.CHAOS["flood_wait"] = 90
        self.assertEqual(await e.me_username_check("other_name"),
                         {"ok": False, "text": "Telegram просит подождать 90 сек — проверь позже"})
        self.assertEqual(e._flood_until, 0)
        self.assertEqual((await e.me_username_save(""))["username"], "")        # пустое — убрать @

    async def test_photo_upload_checks_and_cleanup(self):
        e = self.engine
        uploads = T.DATA / "tmp" / "uploads"

        async def body(data):
            yield data
        png = demo.demo_png(64, 64)
        self.assertTrue((await e.me_photo_set(body(png), "я.png", "image/png", len(png)))["photo"])
        self.assertEqual(await e.me_photo(), ("image/png", png))
        self.assertEqual(list(uploads.iterdir()), [])                           # временный файл стёрт
        gif = b"GIF89a" + b"\0" * 64
        with self.assertRaises(UserError) as cm:
            await e.me_photo_set(body(gif), "кот.jpg", "image/jpeg", len(gif))  # тип — по самим байтам
        self.assertEqual(str(cm.exception), "Фото профиля — картинка JPG или PNG")
        with self.assertRaises(UserError) as cm:
            await e.me_photo_set(body(b""), "big.png", "image/png", 11 * 2**20)
        self.assertEqual(str(cm.exception), "Фото — не больше 10 МБ")
        demo.CHAOS["flood_wait"] = 30
        with self.assertRaises(UserError):
            await e.me_photo_set(body(png), "я.png", "image/png", len(png))      # Telegram отказал — файл всё равно стёрт
        self.assertEqual(list(uploads.iterdir()), [])
        avatars = T.DATA / "avatars"
        avatars.mkdir(exist_ok=True)
        (avatars / "1.jpg").write_bytes(b"old")
        self.assertFalse((await e.me_photo_delete())["photo"])
        self.assertFalse((avatars / "1.jpg").exists())                         # старое фото не останется в кеше
        self.assertIsNone(await e.me_photo())

    async def test_privacy(self):
        e = self.engine
        rules = await e.tg_privacy()
        self.assertEqual([r["key"] for r in rules], ["last_seen", "phone", "photo", "forwards", "calls", "invites"])
        self.assertEqual(rules[1], {"key": "phone", "value": "nobody", "exceptions": True,
                                    "choices": ["all", "contacts", "nobody"]})
        self.assertEqual(rules[5]["choices"], ["all", "contacts"])              # в группы — без «Никто», как в Telegram
        self.assertEqual((await e.tg_privacy_set("last_seen", "nobody"))["rule"]["value"], "nobody")
        for key, value in (("invites", "nobody"), ("voice", "all"), ("phone", "friends"), ("phone", None)):
            with self.assertRaises(UserError):
                await e.tg_privacy_set(key, value)
        self.assertEqual([c for c in e.tg.profile_calls if c[0] == "privacy"], [("privacy", "last_seen", "nobody")])
        e.tg._pv["invites"] = {"value": "nobody", "exceptions": False}         # так поставили на телефоне
        self.assertEqual((await e.tg_privacy())[5]["choices"], ["all", "contacts", "nobody"])  # окно его покажет


class ContactRoutes(T.EngineCase):
    PORT = 8799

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

    async def test_contact_and_profile_routes(self):
        js = {"content-type": "application/json"}
        st, body = await self.call("GET", "/api/contacts")
        self.assertEqual((st, json.loads(body)["contacts"][0]["id"]), (200, "101"))
        st, body = await self.call("POST", "/api/contacts/add", js,
                                   json.dumps({"phone": "+972500000401", "first_name": "Серёжа"}).encode())
        self.assertEqual((st, json.loads(body)["contact"]["id"]), (200, "401"))
        st, body = await self.call("POST", "/api/contacts/401/save", js,
                                   json.dumps({"first_name": "Сергей", "last_name": "Волков"}).encode())
        self.assertEqual(json.loads(body)["contact"]["name"], "Сергей Волков")
        st, body = await self.call("POST", "/api/contacts/401/delete", js, b"{}")
        self.assertEqual((st, json.loads(body)["id"]), (200, "401"))
        st, body = await self.call("POST", "/api/contacts/777000/delete", js, b"{}")
        self.assertEqual((st, json.loads(body)["error"]), (400, "Со служебным чатом Telegram Yukogram ничего не делает"))
        st, body = await self.call("GET", "/api/me")
        self.assertEqual((st, json.loads(body)["about_max"]), (200, 70))
        st, body = await self.call("POST", "/api/me/save", js,
                                   json.dumps({"first_name": "Ты", "last_name": "", "about": "привет"}).encode())
        self.assertEqual(json.loads(body)["about"], "привет")
        st, body = await self.call("POST", "/api/me/username/check", js, json.dumps({"username": "max_dota"}).encode())
        self.assertEqual(json.loads(body), {"ok": False, "text": "Это имя уже занято"})
        st, body = await self.call("POST", "/api/me/username/save", js, json.dumps({"username": "new_name"}).encode())
        self.assertEqual(json.loads(body)["username"], "new_name")
        png = demo.demo_png(32, 32)
        st, body = await self.call("POST", "/api/me/photo/set", {"content-type": "application/octet-stream",
                                                                 "x-filename": "me.png", "x-mime": "image/png",
                                                                 "content-length": len(png)}, png)
        self.assertEqual((st, json.loads(body)["photo"]), (200, True))
        self.assertEqual(await self.call("GET", "/api/me/photo"), (200, png))
        st, _ = await self.call("POST", "/api/me/photo/delete", js, b"{}")
        self.assertEqual(st, 200)
        self.assertEqual((await self.call("GET", "/api/me/photo"))[0], 404)
        st, body = await self.call("GET", "/api/me/privacy")
        self.assertEqual(len(json.loads(body)["rules"]), 6)
        st, body = await self.call("POST", "/api/me/privacy/set", js, json.dumps({"key": "calls", "value": "nobody"}).encode())
        self.assertEqual(json.loads(body)["rule"]["value"], "nobody")
        st, body = await self.call("GET", "/api/chats/101/menu")
        self.assertTrue(json.loads(body)["contact"])
